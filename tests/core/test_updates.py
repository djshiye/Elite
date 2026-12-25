"""Where an installed Elite comes from decides whether it can be updated (elite.updates)."""

import subprocess
import unittest
from unittest import mock

from helpers import REPO  # noqa: F401  (environment first)

from elite import updates


class ModuleUpdates(unittest.TestCase):
    def test_the_version_you_have_is_the_packages_not_the_one_elite_was_built_with(self):
        with mock.patch("elite.modules.package_versions", return_value={"spawn": "9.8.7", "clipperino": None}):
            got = {m["id"]: m for m in updates.module_updates([("spawn", "9.9.0-1.fc45"), ("clipperino", "9.9.1-1"),
                                                              ("something-else", "1")])}
        self.assertEqual(set(got), {"spawn", "clipperino"})
        self.assertEqual((got["spawn"]["installed"], got["spawn"]["available"]), ("9.8.7", "9.9.0"))
        # Not installed as a package: the version Elite was built with.
        self.assertNotIn(got["clipperino"]["installed"], ("", "None"))

    def test_a_renamed_package_is_still_the_module(self):
        with mock.patch("elite.modules.package_versions", return_value={"fedora-glass": "2.0.0"}):
            for both in ([("fedora-glass", "2.0.1-1"), ("everglass", "2.0.2-1")],
                         [("everglass", "2.0.2-1"), ("fedora-glass", "2.0.1-1")]):
                got = updates.module_updates(both)
                self.assertEqual([(m["id"], m["installed"], m["available"]) for m in got],
                                 [("fedora-glass", "2.0.0", "2.0.2")])
        self.assertTrue(updates.is_elite_package("everglass"))
        self.assertFalse(updates.is_elite_package("evergreen"))
        with mock.patch("elite.modules.package_name", lambda m: {"fedora-glass": "everglass"}.get(m, m)):
            self.assertIn(" everglass ", updates._manual_command("fedora"))
            self.assertNotIn("fedora-glass", updates._manual_command("fedora"))


class FromRepository(unittest.TestCase):
    def test_package_ids_from_the_real_backends(self):
        cases = {
            # apt (aptcc): "manual:" or "auto:", then origin-suite-component; "local" when no repository has it
            "elite;0.1.0-1;all;manual:local": False,
            "elite;0.1.0-1;all;auto:local": False,
            "elite;0.1.0-1;all;manual:elite-stable-": True,
            "elite;0.1.0-1;all;manual:Ubuntu-resolute-universe": True,
            # dnf: "installed:" and the repository it came from; "@commandline" is a file
            "elite;0.1.0-1.fc45;noarch;installed:@commandline": False,
            "elite;0.1.0-1.fc45;noarch;installed": False,
            "elite;0.1.0-1.fc45;noarch;installed:copr:copr.fedorainfracloud.org:djshiye:elite": True,
            "elite;0.1.0-1.fc45;noarch;installed:elite": True,
            # not installed, or a backend that writes only the repository
            "elite;0.2.0-1.fc45;noarch;elite": True,
            "elite;0.1.0-1.fc45;noarch;@commandline": False,
            "elite;0.1.0-1.fc45;noarch;local": False,
            "elite;0.1.0-1.fc45;noarch;": False,
            "elite;0.1.0-1": False,
        }
        for pid, expected in cases.items():
            with self.subTest(pid=pid):
                self.assertIs(updates.from_repository(pid), expected)


class Kit(updates.PackageKit):
    """PackageKit with one list of waiting updates after the other."""
    def __init__(self, waiting=(), known=(), fails=False):
        super().__init__()
        self.waiting, self.known, self.fails, self.installed = list(waiting), list(known), fails, []

    def available(self):
        return True

    def refresh(self):
        pass

    def elite_updates(self):
        return self.waiting[0] if self.waiting else []

    def update(self, package_ids):
        if self.fails and self.installed:
            raise updates.UpdateError("offline")
        self.installed.append(self.waiting.pop(0))

    def _transaction(self, *_args):
        return {"packages": self.known}


class FromARepository(unittest.TestCase):
    """As PackageKit 1.3 answers on Ubuntu 26.10, where Elite's repository, which names no suite, is "local" too."""
    HERE = (updates.PK_INFO_INSTALLED, "elite;0.9.1-1+gnome51;amd64;manual:local")

    def test_ubuntu_with_the_newest_elite_is_up_to_date(self):
        pk = Kit(known=[self.HERE, (updates.PK_INFO_AVAILABLE, "elite;0.9.0-1+gnome51;amd64;local")])
        for ask in (updates.check, updates.apply):
            info = ask(packagekit=pk, family="debian")
            self.assertEqual((info.method, info.update_available, info.message),
                             ("packagekit", False, "Elite is up to date."))

    def test_an_elite_from_a_file_has_no_other_version(self):
        info = updates.check(packagekit=Kit(known=[self.HERE]), family="debian")
        self.assertEqual((info.method, info.message), ("file", updates.FROM_FILE))


class ANewNameTakesTwoSteps(unittest.TestCase):
    """As the live repositories answer: fedora-glass 2.0.0-0 brings the repository that has everglass 2.0.0-1."""
    FIRST = ["fedora-glass;2.0.0-0;all;local", "spawn;1.9.1-1;all;local"]
    SECOND = ["fedora-glass;2.0.0-1;all;local", "everglass;2.0.0-1;all;local"]

    def test_both_are_done_at_once(self):
        pk = Kit([self.FIRST, self.SECOND])
        info = updates.apply(packagekit=pk, family="debian")
        self.assertEqual(pk.installed, [self.FIRST, self.SECOND])
        self.assertEqual([(m["id"], m["available"]) for m in info.modules],
                         [("fedora-glass", "2.0.0"), ("spawn", "1.9.1")])

    def test_the_first_counts_when_the_second_cant_be_done_now(self):
        pk = Kit([self.FIRST, self.SECOND], fails=True)
        info = updates.apply(packagekit=pk, family="debian")
        self.assertEqual((pk.installed, info.update_available), ([self.FIRST], False))

    def test_only_for_a_module_that_was_renamed(self):
        pk = Kit([["spawn;1.9.1-1;all;local"], ["trayicons;1.4.2-1;all;local"]])
        updates.apply(packagekit=pk, family="debian")
        self.assertEqual(len(pk.installed), 1)


class Arch(unittest.TestCase):
    def run_pacman(self, returncode, stdout):
        return mock.patch.object(updates.subprocess, "run", return_value=subprocess.CompletedProcess(
            ["pacman"], returncode, stdout=stdout, stderr=""))

    def test_foreign_package_is_not_updated_by_pacman(self):
        with mock.patch.object(updates.os, "access", return_value=True), self.run_pacman(0, "elite\n") as run:
            info = updates.check(family="arch")
            self.assertEqual((info.method, info.update_available, info.command), ("file", None, None))
            self.assertEqual(info.message, updates.FROM_FILE_ARCH)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/pacman", "-Qmq", "elite"])
            result = updates.apply(family="arch")
            self.assertEqual(result.message, updates.FROM_FILE_ARCH)

    def test_package_from_the_repositories_updates_with_the_system(self):
        def fake(cmd, **_kw):
            if cmd[0] == "/usr/bin/pacman":
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 2, stdout="", stderr="")   # checkupdates: nothing new
        with mock.patch.object(updates.os, "access", return_value=True), \
                mock.patch.object(updates.subprocess, "run", side_effect=fake):
            info = updates.check(family="arch")
            self.assertEqual((info.method, info.update_available, info.command),
                             ("pacman", False, "sudo pacman -Syu"))
            result = updates.apply(family="arch")
            self.assertEqual(result.message, "On Arch, update Elite with the rest of the system: sudo pacman -Syu")

    def next_gnome(self, shell, elite):
        """check() where pacman's repositories have these versions of gnome-shell and Elite's dependency."""
        def fake(cmd, **_kw):
            if "-Si" not in cmd:
                return subprocess.CompletedProcess(cmd, 1 if cmd[0] == "/usr/bin/pacman" else 2, stdout="", stderr="")
            text = {"gnome-shell": shell, "elite": elite}[cmd[-1]]
            return subprocess.CompletedProcess(cmd, 0 if text else 1, stdout=text, stderr="")
        with mock.patch.object(updates.os, "access", return_value=True), \
                mock.patch.object(updates.subprocess, "run", side_effect=fake), \
                mock.patch.object(updates, "SUPPORTED_SHELLS", ("51",)):
            return updates.check(family="arch")

    def test_warns_before_a_gnome_elite_is_not_ready_for(self):
        def shell(v):
            return f"Repository      : extra\nName            : gnome-shell\nVersion         : {v}\n"

        def elite(v):
            return f"Name            : elite\nDepends On      : spawn  gnome-shell>={v}  unzip\n"
        info = self.next_gnome(shell("1:52.0-1"), elite("51"))
        self.assertEqual(info.next_gnome, "52")
        self.assertIn("GNOME 52", info.warning)
        self.assertIn("Your settings stay", info.warning)
        self.assertEqual(info.to_dict()["next_gnome"], "52")
        self.assertEqual(self.next_gnome(shell("1:52.0-1"), "").next_gnome, "52")
        for quiet in ((shell("1:51.3-1"), elite("51")),       # the GNOME they have
                      (shell("1:52.0-1"), elite("52")),       # the same update brings an Elite that is ready
                      (shell("1:52.0-1"), elite("1:52")),
                      ("", elite("51"))):                     # pacman can't say
            with self.subTest(quiet):
                info = self.next_gnome(*quiet)
                self.assertEqual((info.next_gnome, info.warning), (None, ""))

    def test_pacman_missing_or_failing_changes_nothing(self):
        with mock.patch.object(updates.os, "access", return_value=False):
            self.assertFalse(updates._arch_foreign())
        with mock.patch.object(updates.os, "access", return_value=True), \
                mock.patch.object(updates.subprocess, "run", side_effect=OSError("no pacman")):
            self.assertFalse(updates._arch_foreign())


if __name__ == "__main__":
    unittest.main()
