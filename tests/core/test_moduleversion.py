"""The step that runs as root and changes the version of one module's package (elite.moduleversion).

The real package managers are asked in tests/smoke/undo-update; here it is the rules around them."""

import contextlib
import fcntl
import io
import json
import os
import re
import resource
import signal
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO

from elite import moduleversion as mv


class FakeManager:
    """A package manager with a repository, and a list of versions it leaves out."""

    family = "fake"

    def __init__(self, case, repo, installed):
        self.repo, self.now, self.lists = list(repo), installed, True
        self.fail: dict[str, Exception] = {}
        self.fail_after: dict[str, Exception] = {}
        self.installs_instead = self.rule = ""
        d = tempfile.TemporaryDirectory()
        case.addCleanup(d.cleanup)
        self.file = Path(d.name) / "skipped"

    @property
    def skips(self):
        return json.loads(mv._read(self.file) or "[]")

    def files(self):
        return [self.file]

    @contextlib.contextmanager
    def _step(self, step):
        if step in self.fail:
            raise self.fail[step]
        yield
        if step in self.fail_after:
            raise self.fail_after[step]

    def installed(self, module):
        return self.now

    def refresh(self, module):
        with self._step("refresh"):
            pass

    def available(self, module):
        return list(self.repo) if self.lists else None

    def install(self, module, version):
        with self._step("install"):
            self.now = self.installs_instead or version

    def newest(self, module):
        return max((v for v in self.repo if v not in self.skips), key=mv.order, default="")

    def upgrade(self, module, version):
        with self._step("upgrade"):
            self.now = self.installs_instead or version

    def skip(self, module, versions, back):
        with self._step("skip"):
            self.file.write_text(json.dumps(versions))

    def unskip(self, module):
        self.file.unlink(missing_ok=True)

    def in_the_way(self, module, skip):
        return self.rule


OLD, MID, NEW = REPO3 = ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"]


class Rules(unittest.TestCase):
    def setUp(self):
        self.pm = FakeManager(self, REPO3, NEW)
        patch = mock.patch.object(mv, "skipped", lambda fam=None: {"trayicons": self.pm.skips} if self.pm.skips else {})
        patch.start()
        self.addCleanup(patch.stop)

    def refused(self, code, fn, *args):
        with self.assertRaises(mv.Failed) as cm:
            fn(self.pm, *args)
        self.assertEqual(cm.exception.code, code, cm.exception.message)
        return cm.exception

    def back(self, to, was=""):
        return mv.back(self.pm, "trayicons", was or self.pm.now, to)

    def test_back_puts_it_in_place_and_skips_the_newer_one(self):
        self.assertEqual(self.back(MID), {"installed": MID, "skips": [NEW]})
        self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))

    def test_two_steps_back_skip_both(self):
        for lists in (True, False):                                  # Arch's index names only the newest version
            with self.subTest(lists=lists):
                self.pm.now, self.pm.lists = NEW, lists
                self.back(MID)
                self.assertEqual(self.back(OLD)["skips"], [MID, NEW])
                self.assertEqual((self.pm.now, self.pm.skips), (OLD, [MID, NEW]))

    def test_at_once_two_versions_back_skips_the_one_between(self):
        self.assertEqual(self.back(OLD)["skips"], [MID, NEW])

    def test_a_newer_release_than_the_installed_one_is_not_skipped(self):
        self.pm.repo.append("1.5-1.fc45")
        self.assertEqual(self.back(MID)["skips"], [NEW])

    def test_where_the_index_names_only_the_newest(self):
        self.pm.lists = False
        self.assertEqual(self.back(MID)["skips"], [NEW])

    def test_only_from_the_version_the_person_was_asked_about(self):
        self.pm.repo.append("1.4.2-1.fc45")
        self.pm.now = "1.4.2-1.fc45"                                 # an update, while the question was open
        self.assertIn("1.4.2 is installed by now", self.refused("changed", mv.back, "trayicons", NEW, MID).message)
        self.assertEqual((self.pm.now, self.pm.skips), ("1.4.2-1.fc45", []))

    def test_nor_when_it_changes_while_the_repository_is_asked(self):
        def slow(_module):
            self.pm.now = "1.4.2-1.fc45"                             # the system's own update is done in the meantime
            return [OLD, MID, NEW]
        with mock.patch.object(self.pm, "available", slow):
            self.refused("changed", mv.back, "trayicons", NEW, MID)
        self.assertEqual((self.pm.now, self.pm.skips), ("1.4.2-1.fc45", []))

    def test_what_it_refuses(self):
        for module in ("elite", "bash", "", "--help", "../trayicons", "dash-to-panel"):
            with self.subTest(module=module):
                self.refused("refused", mv.back, module, NEW, MID)
                self.refused("refused", mv.newest, module)
        for version in ("", "--force", "1.4", "1.٤-1", f"{MID} bash", f"{MID}\n", "../1.4-1", "/tmp/x-1.rpm",
                        "1:1.4-1", None):
            with self.subTest(version=version):
                self.refused("refused", mv.back, "trayicons", NEW, version)
                self.refused("refused", mv.back, "trayicons", version, MID)
        self.refused("refused", mv.back, "trayicons", NEW, NEW)
        self.refused("refused", mv.back, "trayicons", NEW, "1.5-1.fc45")      # a newer one
        self.assertEqual(self.refused("missing", mv.back, "trayicons", NEW, "1.2-1.fc45").message, mv.GONE)
        self.pm.now = ""
        self.refused("refused", mv.back, "trayicons", NEW, MID)
        self.refused("refused", mv.newest, "trayicons")
        self.assertEqual((self.pm.now, self.pm.skips), ("", []))

    def test_back_is_all_or_nothing(self):
        self.pm.fail["install"] = mv.Failed("download", "no connection")
        self.refused("download", mv.back, "trayicons", NEW, MID)
        self.assertEqual((self.pm.now, self.pm.skips), (NEW, []))
        self.assertFalse(self.pm.file.exists())
        self.pm.fail = {"skip": mv.Failed("failed", "x", "the reason")}
        self.assertEqual(self.refused("failed", mv.back, "trayicons", NEW, MID).detail, "the reason")
        self.assertEqual(self.pm.now, NEW)
        self.pm.fail = {}
        self.pm.skip = lambda *_: None                                 # said yes, did nothing
        self.assertIn(NEW, self.refused("failed", mv.back, "trayicons", NEW, MID).detail)
        self.assertEqual(self.pm.now, NEW)

    def test_a_second_step_back_that_fails_keeps_the_first(self):
        self.back(MID)
        for failure in (mv.Failed("busy", "x"), OSError("disk full"), KeyboardInterrupt()):
            self.pm.fail["install"] = failure
            self.assertRaises(type(failure), mv.back, self.pm, "trayicons", MID, OLD)
            self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))
        self.assertEqual([p.name for p in self.pm.file.parent.iterdir()], ["skipped"])

    def test_done_is_done_whatever_the_package_manager_says_about_it(self):
        """dnf and apt end with an error after the change as well: when a script of the bad version fails as it is
        taken away, or because of some other package that is half installed. Reported as a failure, with the skip
        taken back, the bad version would come again with the next update."""
        error = mv.Failed("failed", "Your package manager couldn’t put it back.", "scriptlet failed, exit status 1")
        self.pm.fail_after = {"install": error, "upgrade": error}
        self.assertEqual(self.back(MID), {"installed": MID, "skips": [NEW]})
        self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))
        self.assertEqual(mv.newest(self.pm, "trayicons"), {"installed": NEW, "skips": []})
        self.assertEqual((self.pm.now, self.pm.skips), (NEW, []))
        self.pm.installs_instead = OLD                                   # an error and something else is no success
        self.refused("failed", mv.back, "trayicons", NEW, MID)

    def test_a_rule_of_the_persons_own_that_gets_in_the_way(self):
        self.pm.rule = "You have a version lock of your own for it."
        self.assertEqual(self.refused("own-rule", mv.back, "trayicons", NEW, MID).message, self.pm.rule)
        self.assertEqual((self.pm.now, self.pm.skips), (NEW, []))

    def test_a_full_disk_leaves_what_was_skipped(self):
        """The file is written anew in place and cut off, and there is no room to write the old text again."""
        self.back(MID)

        def full(*_):
            raise OSError(28, "No space left on device")

        def cut_off(*_):
            self.pm.file.write_text("")
            beside.side_effect = full
            full()
        with mock.patch.object(mv, "_beside", side_effect=mv._beside) as beside, \
                mock.patch.object(self.pm, "skip", cut_off):
            self.assertRaises(OSError, mv.back, self.pm, "trayicons", MID, OLD)
        self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))
        with mock.patch.object(mv, "_beside", side_effect=full):          # none even for the copy: nothing is begun
            self.assertRaises(OSError, mv.back, self.pm, "trayicons", MID, OLD)
        self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))

    def test_it_says_so_when_another_version_came(self):
        self.pm.installs_instead = OLD
        self.refused("failed", mv.back, "trayicons", NEW, MID)

    def test_newest(self):
        for lists in (True, False):                                      # (pacman's index knows only the newest)
            self.pm.lists, self.pm.now = lists, NEW
            self.back(OLD)
            self.assertEqual(mv.newest(self.pm, "trayicons"), {"installed": NEW, "skips": []})
            self.assertEqual(self.pm.skips, [])
        with mock.patch.object(self.pm, "upgrade", side_effect=AssertionError("nothing to do")):
            self.assertEqual(mv.newest(self.pm, "trayicons"), {"installed": NEW, "skips": []})

    def test_newest_is_all_or_nothing_too(self):
        self.back(MID)
        for code in ("download", "busy"):
            self.pm.fail["upgrade"] = mv.Failed(code, "x")
            self.refused(code, mv.newest, "trayicons")
            self.assertEqual(self.pm.skips, [NEW])
        self.pm.fail = {}
        with mock.patch.object(self.pm, "available", return_value=None), \
                mock.patch.object(self.pm, "newest", return_value=""):        # its index couldn't be read
            self.refused("download", mv.newest, "trayicons")
        self.pm.installs_instead = OLD
        self.refused("failed", mv.newest, "trayicons")
        self.assertEqual(self.pm.skips, [NEW])
        self.pm.installs_instead = ""
        self.assertEqual(mv.newest(self.pm, "trayicons")["installed"], NEW)      # so trying again works

    def test_newest_says_so_when_a_rule_of_the_persons_own_is_in_the_way(self):
        self.back(MID)
        self.pm.rule = "You have a version lock of your own for it."
        self.assertEqual(self.refused("own-rule", mv.newest, "trayicons").message, self.pm.rule)
        self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))

    def test_newest_when_the_bad_release_was_withdrawn(self):
        self.back(OLD)
        self.pm.repo = [OLD, MID]                                        # NEW is gone: the one between is the newest
        self.assertEqual(mv.newest(self.pm, "trayicons"), {"installed": MID, "skips": []})
        self.assertEqual((self.pm.now, self.pm.skips), (MID, []))
        self.pm.repo, self.pm.now = REPO3, NEW
        self.back(MID)
        self.pm.repo = [OLD, MID]                                        # nothing newer is left
        self.assertIn("no newer version", self.refused("missing", mv.newest, "trayicons").message)
        self.assertEqual((self.pm.now, self.pm.skips), (MID, [NEW]))


class Versions(unittest.TestCase):
    def test_the_real_ones(self):
        for v in ("1.4.1-1.fc45", "2.0.4-1+gnome51", "0.1.2-1", "1.15.1-1", "1.7.20-1.fc45"):
            self.assertTrue(mv.is_version(v), v)
        self.assertEqual(sorted(["1.10-1", "1.9-2", "1.9-1", "1.4.1-1", "1.4-1"], key=mv.order),
                         ["1.4-1", "1.4.1-1", "1.9-1", "1.9-2", "1.10-1"])
        self.assertEqual([mv.upstream(v) for v in ("1.4.1-1.fc45", "2.0.4-1+gnome51", "1.4", "1:1.4-1")],
                         ["1.4.1", "2.0.4", "1.4", "1.4"])

    def test_the_modules_are_elites_packages(self):
        from elite.updates import MODULE_PACKAGES
        self.assertEqual(mv.MODULES, MODULE_PACKAGES)

    def test_a_package_that_was_renamed(self):
        self.assertEqual(mv.packages("fedora-glass"), ("everglass", "fedora-glass"))
        self.assertEqual(mv.packages("spawn"), ("spawn",))
        self.assertEqual([mv.module_of(p) for p in ("everglass", "fedora-glass", "spawn", "bash")],
                         ["fedora-glass", "fedora-glass", "spawn", "bash"])
        self.assertTrue(mv.allowed("fedora-glass", "1.9.2-1"))
        self.assertTrue(mv.allowed("everglass", "2.0.0-1.fc45"))
        self.assertFalse(mv.allowed("everglass", "2.0.0-0.fc45"))        # the last one under the old name
        self.assertFalse(mv.allowed("everglass", "1.9.2-1"))             # that one is another package

    def test_back_and_newest_go_by_the_name_the_package_has_here(self):
        for names, name in ((("fedora-glass",), "fedora-glass"), (("everglass",), "everglass"),
                            (("everglass", "fedora-glass"), "everglass")):
            with self.subTest(names=names):
                pm = FakeManager(self, REPO3, NEW)
                asked = []
                pm.installed = lambda p, pm=pm, names=names: pm.now if p in names else ""

                def noting(real, asked=asked):
                    return lambda package, *more: (asked.append(package), real(package, *more))[1]
                for step in ("refresh", "available", "install", "skip", "upgrade", "in_the_way"):
                    setattr(pm, step, noting(getattr(pm, step)))
                with mock.patch.object(mv, "skipped",
                                       lambda fam=None, pm=pm: {"fedora-glass": pm.skips} if pm.skips else {}):
                    self.assertEqual(mv.back(pm, "fedora-glass", NEW, MID)["skips"], [NEW])
                    self.assertEqual(mv.newest(pm, "fedora-glass"), {"installed": NEW, "skips": []})
                self.assertEqual(set(asked), {name})

    def test_which_family(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "os-release"
            for text, fam in (("ID=fedora\n", "fedora"), ('ID="ubuntu"\nID_LIKE=debian\n', "debian"),
                              ("ID=arch\n", "arch"), ("ID=cachyos\nID_LIKE=arch\n", "arch"),
                              ("ID=opensuse\nID_LIKE='suse'\n", ""), ("", "")):
                f.write_text(text)
                self.assertEqual(mv.family(str(f)), fam, text)
        self.assertRaises(mv.Failed, mv.manager, "")


class Files(unittest.TestCase):
    """Where each package manager is told what to leave out."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.asked: dict[str, str] = {}                              # the answers of pacman and pacman-conf
        for name, new in (("VERSIONLOCK", self.dir / "versionlock.toml"),
                          ("APT_PREF", self.dir / "apt/preferences.d/00-elite-skip.pref"),
                          ("PACMAN_CONF", self.dir / "pacman.conf"), ("PACMAN_HOOKS", self.dir / "hooks"),
                          ("_ask", lambda argv: self.asked.get(argv[-1], ""))):
            p = mock.patch.object(mv, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.hook = self.dir / "hooks" / "elite-skip.hook"

    # What someone may have in there: locks and a comment of their own, one of them for a module.
    LOCKS = ('# mine, keep\nversion = "1.0"\n\n[[packages]]\nname = "kernel"   # until the driver works\n'
             'comment = "Added by \'versionlock add\' command on 2026-12-01"\n[[packages.conditions]]\nkey = "evr"\n'
             'comparator = "="\nvalue = "6.17.1-300.fc45"\n\n[[packages]]\nname = "spawn"\n'
             '[[packages.conditions]]\nkey = "evr"\ncomparator = "!="\nvalue = "1.8.3-1.fc45"\n')

    def allows(self, evr, name="trayicons"):
        """Whether dnf may install this version: one entry has to allow it, by all of its conditions."""
        mine = [e for e in tomllib.loads(mv.VERSIONLOCK.read_text())["packages"] if e["name"] == name]
        by = {"<": lambda a, b: a < b, ">=": lambda a, b: a >= b}

        def key(text):                                               # as rpm orders 1.4.1-1.fc45 and 1.4.1-2
            version, release = text.split("-")
            return [int(n) for n in version.split(".")], [int(n) for n in re.findall(r"\d+", release)]
        return any(all(by[c["comparator"]](key(evr), key(c["value"])) for c in e["conditions"]) for e in mine)

    def test_dnf_skips_what_lies_between(self):
        pm = mv.Dnf()
        pm.skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
        self.assertEqual(mv.skipped("fedora"), {"trayicons": ["1.4.1-1.fc45"]})
        # The same bad release built again for the next Fedora is skipped too. A corrected one isn't.
        for version, allowed in (("1.3-1.fc45", True), ("1.4-1.fc45", True), ("1.4-1.fc46", True),
                                 ("1.4.1-1.fc45", False), ("1.4.1-1.fc46", False),
                                 ("1.4.1-2.fc45", True), ("1.4.2-1.fc45", True), ("1.10-1.fc45", True)):
            self.assertIs(self.allows(version), allowed, version)
        pm.skip("trayicons", ["1.4-1.fc45", "1.4.1-1.fc45"], "1.3-1.fc45")       # one more step back
        self.assertEqual(mv.skipped("fedora"), {"trayicons": ["1.4-1.fc45", "1.4.1-1.fc45"]})
        self.assertEqual([self.allows(f"{v}-1.fc45") for v in ("1.3", "1.4", "1.4.1", "1.4.2")],
                         [True, False, False, True])
        pm.skip("wheelguard", ["1.15.1-1.fc45"], "1.15-1.fc45")
        pm.unskip("trayicons")
        self.assertEqual(mv.skipped("fedora"), {"wheelguard": ["1.15.1-1.fc45"]})
        self.assertEqual(stat.S_IMODE(mv.VERSIONLOCK.stat().st_mode), 0o644)

    def test_what_is_skipped_counts_for_the_module_under_either_name(self):
        for pm, path, text in ((mv.Dnf(), mv.VERSIONLOCK, ""), (mv.Apt(), mv.APT_PREF, None),
                               (mv.Pacman(), mv.PACMAN_CONF, self.CONF)):
            with self.subTest(family=pm.family):
                if text is not None:
                    path.write_text(text)
                pm.skip("fedora-glass", ["1.9.2-1"], "1.9.1-1")            # from before the change of name
                pm.skip("everglass", ["2.0.1-1"], "2.0.0-1")
                self.assertEqual(mv.skipped(pm.family), {"fedora-glass": ["1.9.2-1", "2.0.1-1"]})
                self.assertEqual(set(mv._skipped(pm.family)), {"fedora-glass", "everglass"})
                pm.skip("trayicons", ["1.4.1-1"], "1.4-1")
                mv._unskip(pm, "fedora-glass")
                self.assertEqual(mv.skipped(pm.family), {"trayicons": ["1.4.1-1"]})

    def test_pacman_finds_a_renamed_package_in_the_section_it_has(self):
        for sections, package, section in (("core\nfedora-glass\n", "everglass", "fedora-glass"),
                                           ("core\nfedora-glass\neverglass\n", "everglass", "everglass"),
                                           ("core\neverglass\n", "fedora-glass", "everglass"),
                                           ("core\nspawn\n", "spawn", "spawn"), ("core\n", "spawn", "spawn")):
            self.asked["--repo-list"] = sections
            self.assertEqual(mv.Pacman()._repository(package), section, (sections, package))

    def test_dnf_locks_of_ones_own_stay_to_the_letter(self):
        pm = mv.Dnf()
        line = 'version = "1.0"\n'                                       # dnf reads no file without it, so it gets one
        for own, kept in ((self.LOCKS, self.LOCKS), (f"{self.LOCKS}\n\n# the end\n\n",) * 2, (line, line), ("", line),
                          ("version='1.0'", "version='1.0'"), (self.LOCKS.replace(line, ""), self.LOCKS)):
            with self.subTest(own=own):
                mv.VERSIONLOCK.write_text(own)
                self.assertEqual(mv.skipped("fedora"), {})               # spawn's is not Elite's
                pm.skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
                pm.skip("spawn", ["1.8.4-1.fc45"], "1.8.3-1.fc45")
                self.assertEqual(set(mv.skipped("fedora")), {"trayicons", "spawn"})
                self.assertTrue(mv.VERSIONLOCK.read_text().startswith(kept), mv.VERSIONLOCK.read_text())
                pm.unskip("trayicons")
                pm.unskip("spawn")
                self.assertEqual(mv.VERSIONLOCK.read_text().removesuffix("\n"), kept.removesuffix("\n"))

    def test_every_byte_of_ones_own_stays(self):
        """Line ends of Windows, one of them or all, and a comment above a lock that stands below Elite's."""
        for own in (self.LOCKS.replace("\n", "\r\n"), self.LOCKS.replace("# mine, keep\n", "# mine, keep\r\n")):
            mv.VERSIONLOCK.write_bytes(own.encode())
            mv.Dnf().skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
            self.assertEqual(mv.skipped("fedora"), {"trayicons": ["1.4.1-1.fc45"]})
            mv.Dnf().unskip("trayicons")
            self.assertEqual(mv.VERSIONLOCK.read_bytes().decode(), own)
        mv.VERSIONLOCK.write_text(self.LOCKS)
        mv.Dnf().skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
        more = '\n\n# never touch this one: the old printer needs it\n[[packages]]\nname = "cups"\n'
        with mv.VERSIONLOCK.open("a") as fh:
            fh.write(more)
        mv.Dnf().unskip("trayicons")
        self.assertEqual(mv.VERSIONLOCK.read_text(), self.LOCKS + more)
        for own in (self.CONF.replace("\n", "\r\n"), self.CONF.replace("Color\n", "Color\r\n")):
            mv.PACMAN_CONF.write_bytes(own.encode())
            mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
            self.assertEqual(mv.skipped("arch"), {"trayicons": ["1.4.1-1"]})
            mv.Pacman().unskip("trayicons")
            self.assertEqual(mv.PACMAN_CONF.read_bytes().decode(), own)

    def test_what_somebody_else_changes_meanwhile_stays_when_it_fails(self):
        """An undo can wait for minutes, for a site that doesn't answer. `dnf versionlock add` doesn't wait for it."""
        mine = ('\n[[packages]]\nname = "gimp"\ncomment = "mine"\n[[packages.conditions]]\nkey = "evr"\n'
                'comparator = "="\nvalue = "3.2-1.fc45"\n')
        for pm, path, text, add in (
                (mv.Dnf(), mv.VERSIONLOCK, self.LOCKS, lambda t: t + mine),
                (mv.Pacman(), mv.PACMAN_CONF, self.CONF, lambda t: t.replace("Color\n", "Color\nIgnorePkg = gimp\n"))):
            for first in ([], ["1.4.1-1"]):                               # nothing was skipped before, or one was
                with self.subTest(path=path.name, first=first):
                    path.write_text(text)
                    if first:
                        pm.skip("trayicons", first, "1.4-1")
                    before = path.read_text()
                    with self.assertRaises(ZeroDivisionError), mv._or_as_before(pm, "trayicons"):
                        pm.skip("trayicons", ["1.4-1", "1.4.1-1"], "1.3-1")
                        path.write_text(add(path.read_text()))
                        raise ZeroDivisionError
                    self.assertEqual(sorted(path.read_text().split("\n")), sorted(add(before).split("\n")))
                    self.assertEqual(mv.skipped(pm.family), {"trayicons": first} if first else {})
                    self.assertEqual(self.hook.exists(), bool(first) and pm.family == "arch")
                    self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith(".")], [])
                    if first:
                        pm.unskip("trayicons")

    def test_a_link_stays_when_it_fails(self):
        for there in (True, False):                                      # to an empty file, and to none
            real = self.dir / "real.toml"
            real.write_text("") if there else real.unlink()
            mv.VERSIONLOCK.unlink(missing_ok=True)
            mv.VERSIONLOCK.symlink_to(real)
            with self.assertRaises(ZeroDivisionError), mv._or_as_before(mv.Dnf(), "trayicons"):
                mv.Dnf().skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
                self.assertIn("trayicons", real.read_text())
                raise ZeroDivisionError
            self.assertTrue(mv.VERSIONLOCK.is_symlink())
            self.assertEqual(real.read_text() if real.exists() else None, "" if there else None)
            self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith(".")], [])

    def test_dnf_a_list_that_is_damaged_or_written_another_way_is_left_alone(self):
        for text in ("not toml [", 'packages = "x"', "packages = [1]",
                     'version = "1.0"\npackages = [{name = "kernel"}]\n'):          # fine for dnf, but not in blocks
            with self.subTest(text=text):
                mv.VERSIONLOCK.write_text(text)
                self.assertEqual(mv.skipped("fedora"), {})
                with self.assertRaises(mv.Failed) as cm:
                    mv.Dnf().skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
                self.assertIn("versionlock.toml, is damaged", cm.exception.message)
                self.assertEqual(mv.VERSIONLOCK.read_text(), text)

    def test_what_can_not_take_its_place_is_not_left_there(self):
        mv.VERSIONLOCK.mkdir()
        self.assertRaises(OSError, mv._write, mv.VERSIONLOCK, "x")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["versionlock.toml"])

    def test_a_file_that_can_not_be_read_is_not_an_empty_one(self):
        mv.VERSIONLOCK.write_text(self.LOCKS)
        with mock.patch.object(Path, "read_bytes", side_effect=OSError(5, "Input/output error")):
            self.assertEqual(mv.skipped("fedora"), {})
            self.assertRaises(OSError, mv.Dnf().skip, "trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
        self.assertEqual(mv.VERSIONLOCK.read_text(), self.LOCKS)

    def test_dnf_only_elites_own_entries_count_as_skipped(self):
        def entry(name, comment):
            return f'[[packages]]\nname = "{name}"\ncomment = "{comment}"\n'
        mv.VERSIONLOCK.write_text('version = "1.0"\n' + entry("trayicons", "Elite: skips 1.4.1-1.fc45,1.4-1.fc45,x")
                                  + entry("kernel", "Elite: skips 6.1-1") + entry("spawn", "Elite is great"))
        self.assertEqual(mv.skipped("fedora"), {"trayicons": ["1.4-1.fc45", "1.4.1-1.fc45"]})
        mv.VERSIONLOCK.write_bytes(b"[[packages]]\nname = 3\ncomment = [1]\n")
        self.assertEqual(mv.skipped("fedora"), {})
        mv.VERSIONLOCK.unlink()
        self.assertEqual(mv.skipped("fedora"), {})

    def test_rules_of_ones_own_are_noticed(self):
        mv.VERSIONLOCK.write_text(self.LOCKS)
        self.assertIn("dnf versionlock delete spawn", mv.Dnf().in_the_way("spawn", {"1.8.3-1.fc45"}))
        self.assertEqual(mv.Dnf().in_the_way("trayicons", {"1.4.1-1.fc45"}), "")
        for candidate, said in (("1.4.1-1", True), ("1.4-1", False), ("(none)", False)):
            self.asked["trayicons"] = f"trayicons:\n  Installed: 1.4.1-1\n  Candidate: {candidate}\n  Version table:\n"
            self.assertIs("apt install 1.4.1 whatever" in mv.Apt().in_the_way("trayicons", {"1.4.1-1"}), said)

    def test_apt_one_file_of_its_own(self):
        pm = mv.Apt()
        pm.skip("trayicons", ["1.4-1", "1.4.1-1"], "1.3-1")
        pm.skip("spawn", ["1.8.3-1+gnome51"], "1.8.2-1+gnome51")
        self.assertEqual(mv.skipped("debian"), {"spawn": ["1.8.3-1+gnome51"], "trayicons": ["1.4-1", "1.4.1-1"]})
        self.assertIn("\nPackage: trayicons\nPin: version 1.4.1-1\nPin-Priority: -1\n", mv.APT_PREF.read_text())
        self.assertEqual(stat.S_IMODE(mv.APT_PREF.stat().st_mode), 0o644)      # apt runs its downloads as another user
        pm.unskip("trayicons")
        self.assertEqual(mv.skipped("debian"), {"spawn": ["1.8.3-1+gnome51"]})
        pm.unskip("spawn")
        self.assertFalse(mv.APT_PREF.exists())
        pm.unskip("spawn")

    def test_apt_counts_only_the_modules_own_repository(self):
        source = self.dir / "trayicons.sources"
        source.write_text("Types: deb\nURIs: https://djshiye.github.io/trayicons/deb/\nSuites: stable\n")
        madison = (" trayicons | 1.4.1-1 | https://djshiye.github.io/trayicons/deb stable/main amd64 Packages\n"
                   " trayicons | 1.4-1 | https://djshiye.github.io/trayicons/deb stable/main amd64 Packages\n"
                   " trayicons | 9.9-1 | https://example.org/other stable/main amd64 Packages\n"
                   " trayicons | 9.8-1 | https://djshiye.github.io/trayicons/deb-not stable/main amd64 Packages\n")
        self.asked["trayicons"] = madison
        with mock.patch.object(mv.Apt, "_source", return_value=source):
            self.assertEqual(mv.Apt().available("trayicons"), ["1.4.1-1", "1.4-1"])
            # Everglass's source names a list of its two addresses, in a file of its package.
            mirrors = "mirror+file:/usr/share/fedora-glass/apt/everglass-mirrors.list"
            source.write_text(f"Types: deb\nURIs: {mirrors}\nSuites: ./\n")
            self.asked["trayicons"] = madison + f" trayicons | 1.5-1 | {mirrors} ./ Packages\n"
            self.assertEqual(mv.Apt().available("trayicons"), ["1.5-1"])
            source.write_text("Types: deb\nURIs: https://example.net/\n")       # nothing seen isn't "gone"
            with self.assertRaises(mv.Failed) as cm:
                mv.Apt().available("trayicons")
        self.assertEqual(cm.exception.code, "download")

    CONF = ("# /etc/pacman.conf\n[options]\nHoldPkg = pacman glibc\nIgnorePkg = linux\n#IgnorePkg =\nColor\n\n"
            "[trayicons]\nServer = https://djshiye.github.io/trayicons/arch\n")

    def test_pacman_two_lines_that_leave_no_trace(self):
        mv.PACMAN_CONF.write_text(self.CONF)
        mv.PACMAN_CONF.chmod(0o640)
        pm = mv.Pacman()
        pm.skip("trayicons", ["1.4.1-1"], "1.4-1")
        pm.skip("spawn", ["1.8.3-1"], "1.8.2-1")
        self.assertEqual(mv.skipped("arch"), {"trayicons": ["1.4.1-1"], "spawn": ["1.8.3-1"]})
        text = mv.PACMAN_CONF.read_text()
        self.assertRegex(text, r"(?m)^\[options\]\n# Elite: skips spawn [^\n]*\nIgnorePkg = spawn\n"
                               r"# Elite: skips trayicons")
        self.assertIn("IgnorePkg = linux\n", text)
        self.assertIn(f"Exec = {mv.HELPER} tidy\n", self.hook.read_text())
        pm.skip("trayicons", ["1.4-1", "1.4.1-1"], "1.3-1")            # one more step back: no second pair of lines
        self.assertEqual(len(re.findall("IgnorePkg = trayicons", mv.PACMAN_CONF.read_text())), 1)
        self.assertEqual(mv.skipped("arch")["trayicons"], ["1.4-1", "1.4.1-1"])
        pm.unskip("trayicons")
        self.assertTrue(self.hook.exists())
        pm.unskip("spawn")
        self.assertEqual((mv.PACMAN_CONF.read_text(), stat.S_IMODE(mv.PACMAN_CONF.stat().st_mode)), (self.CONF, 0o640))
        self.assertFalse(self.hook.exists())

    def test_pacman_conf_as_people_write_it(self):
        for conf in (self.CONF.replace("[options]", "  [options]\t"), self.CONF.replace("[options]", "[options] ")):
            mv.PACMAN_CONF.write_text(conf)
            mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
            self.assertEqual(mv.skipped("arch"), {"trayicons": ["1.4.1-1"]})
            mv.Pacman().unskip("trayicons")
            self.assertEqual(mv.PACMAN_CONF.read_text(), conf)
        mv.PACMAN_CONF.write_bytes(self.CONF.encode() + b"# caf\xe9\n")               # not UTF-8
        mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
        mv.Pacman().unskip("trayicons")
        self.assertEqual(mv.PACMAN_CONF.read_bytes(), self.CONF.encode() + b"# caf\xe9\n")
        mv.PACMAN_CONF.write_text("[core]\n")
        self.assertRaises(mv.Failed, mv.Pacman().skip, "trayicons", ["1.4.1-1"], "1.4-1")

    def test_pacman_looks_for_the_hook_where_it_is_told_to(self):
        mv.PACMAN_CONF.write_text(self.CONF)
        self.asked["HookDir"] = f"{self.dir}/own\n{self.dir}/more/\n"
        mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
        self.assertTrue((self.dir / "own" / "elite-skip.hook").is_file())
        self.assertFalse(self.hook.exists())
        mv.Pacman().unskip("trayicons")
        self.assertFalse((self.dir / "own" / "elite-skip.hook").exists())

    def test_pacman_never_skips_without_the_hook_that_ends_it(self):
        mv.PACMAN_CONF.write_text(self.CONF)
        with mock.patch.object(mv, "PACMAN_HOOKS", self.dir / "pacman.conf" / "hooks"), self.assertRaises(OSError):
            mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
        self.assertEqual(mv.PACMAN_CONF.read_text(), self.CONF)

    def test_pacman_ends_the_skip_when_a_newer_version_is_out(self):
        mv.PACMAN_CONF.write_text(self.CONF)
        pm = mv.Pacman()
        cases = (("1.4.1-1", "1.4-1", True), ("", "1.4-1", True),     # nothing newer, or its index can't be read
                 ("1.4.2-1", "1.4-1", False),                         # a newer one is out
                 ("1.4.1-1", "1.4.1-1", False), ("1.4.1-1", "", False))    # already past it, or removed
        for newest, installed, stays in cases:
            with self.subTest(newest=newest, installed=installed):
                pm.skip("trayicons", ["1.4.1-1"], "1.4-1")
                with mock.patch.object(pm, "newest", return_value=newest), \
                        mock.patch.object(pm, "installed", return_value=installed):
                    said = pm.tidy()
                self.assertEqual("trayicons" in mv.skipped("arch"), stays)
                self.assertEqual(said, ["trayicons 1.4.2-1 is out: your next pacman -Syu installs it."]
                                 if newest == "1.4.2-1" else [])

    def test_pacman_the_hook_goes_too_when_the_skip_went_another_way(self):
        """Somebody took over a new pacman.conf, without Elite's two lines."""
        pm = mv.Pacman()
        for end in (pm.tidy, mv._forget):
            mv.PACMAN_CONF.write_text(self.CONF)
            pm.skip("trayicons", ["1.4.1-1"], "1.4-1")
            mv.PACMAN_CONF.write_text(self.CONF)
            self.assertTrue(self.hook.exists())
            with mock.patch.object(mv, "manager", return_value=pm), \
                    mock.patch.object(mv, "LOCK", str(self.dir / "lock")):
                end()
            self.assertFalse(self.hook.exists())

    def test_a_link_stays_a_link(self):
        real = self.dir / "real.conf"
        real.write_text(self.CONF)
        mv.PACMAN_CONF.symlink_to(real)
        mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
        self.assertTrue(mv.PACMAN_CONF.is_symlink())
        self.assertIn("IgnorePkg = trayicons", real.read_text())
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith(".")], [])
        # By a relative link to a link, and by a folder that is one.
        (self.dir / "sub").mkdir()
        (self.dir / "way").symlink_to("sub")
        (self.dir / "sub" / "next").symlink_to("../real.conf")
        self.assertEqual(mv._real(self.dir / "way" / "next"), real.resolve())

    def test_a_link_through_a_folder_that_others_can_change_is_left_alone(self):
        """They could lead it elsewhere between two looks, and have root write what stands in their file there."""
        theirs = self.dir / "theirs"
        theirs.mkdir()
        (theirs / "versionlock.toml").write_text(self.LOCKS)
        mv.VERSIONLOCK.symlink_to(theirs / "versionlock.toml")
        for mode, refused in ((0o777, True), (0o775, True), (0o755, False)):
            theirs.chmod(mode)
            with self.subTest(mode=oct(mode)):
                if not refused:
                    mv.Dnf().skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
                    continue
                with self.assertRaises(mv.Failed) as cm:
                    mv.Dnf().skip("trayicons", ["1.4.1-1.fc45"], "1.4-1.fc45")
                self.assertEqual(cm.exception.code, "own-rule")
                self.assertEqual((theirs / "versionlock.toml").read_text(), self.LOCKS)
        if os.geteuid() == 0:
            os.chown(theirs, 1000, 1000)
        with mock.patch.object(mv.os, "geteuid", return_value=0), self.assertRaises(mv.Failed):
            mv._real(mv.VERSIONLOCK)                                     # somebody else's folder altogether
        loop = self.dir / "loop"
        loop.symlink_to("loop")
        self.assertRaises(OSError, mv._real, loop)


class Commands(unittest.TestCase):
    """What the package managers are asked to do, and what Elite makes of the answers."""

    def setUp(self):
        self.ran: list[list[str]] = []
        self.answers: dict[str, tuple[int, str]] = {}                # by a word of the command
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for name, new in (("_run", self.run_), ("RUN", d.name)):
            p = mock.patch.object(mv, name, new)
            p.start()
            self.addCleanup(p.stop)

    def run_(self, argv, *, timeout=None, errors=None):
        self.ran.append(argv)
        return next((a for word, a in self.answers.items() if word in argv), (0, ""))

    def failed(self, fn, *args):
        with self.assertRaises(mv.Failed) as cm:
            fn(*args)
        return cm.exception.code

    def test_dnf_only_the_modules_own_repository_and_never_without_it(self):
        self.answers["repoquery"] = (0, "1.4-1.fc45\n1.4.1-1.fc45\n")
        pm = mv.Dnf()
        self.assertEqual(pm.available("trayicons"), ["1.4-1.fc45", "1.4.1-1.fc45"])
        pm.install("trayicons", "1.4-1.fc45")
        pm.upgrade("trayicons", "1.4.1-1.fc45")
        self.assertEqual([argv[-2:] for argv in self.ran[1:]],
                         [["downgrade", "trayicons-1.4-1.fc45"], ["upgrade", "trayicons-1.4.1-1.fc45"]])
        for argv in self.ran:
            self.assertEqual(argv[:7], ["/usr/bin/dnf5", "-y", "--repo=trayicons",
                                        "--setopt=trayicons.skip_if_unavailable=False", "--setopt=exit_on_lock=True",
                                        "--setopt=trayicons.gpgcheck=True", "--setopt=trayicons.repo_gpgcheck=True"])

    def test_dnf_a_question_without_an_answer_is_never_gone(self):
        self.answers["repoquery"] = (1, "1.4-1.fc45\nFailed to download metadata (…) for repository trayicons")
        self.assertEqual(self.failed(mv.Dnf().available, "trayicons"), "download")
        self.answers["repoquery"] = (1, "Error parsing versionlock file")
        self.assertEqual(self.failed(mv.Dnf().available, "trayicons"), "failed")
        for out in ("", "warning: line 1: …\n"):                     # excludepkgs
            self.answers["repoquery"] = (0, out)
            with self.assertRaisesRegex(mv.Failed, "A rule of your own"):
                mv.Dnf().available("trayicons")
        self.answers["repoquery"] = (0, "warning: line 1: …\n1.4-1.fc45\n")
        self.assertEqual(mv.Dnf().available("trayicons"), ["1.4-1.fc45"])

    def test_dnf_errors_are_noticed(self):
        for out, code in (("Failed to obtain rpm transaction lock. Another transaction is in progress.", "busy"),
                          ("Curl error (6): Could not resolve hostname", "download"),
                          ("Problem: conflicting requests", "failed"),
                          ("At least 12MB more space needed on the / filesystem.", "disk"),
                          ("error: unpacking of archive failed: cpio: write failed - No space left on device", "disk")):
            self.answers = {"downgrade": (1, out), "upgrade": (1, out), "-q": (0, "1.4.1-1.fc45\n")}
            with self.subTest(out=out):
                self.assertEqual(self.failed(mv.Dnf().install, "trayicons", "1.4-1.fc45"), code)
                self.assertEqual(self.failed(mv.Dnf().upgrade, "trayicons", "1.4.1-1.fc45"), code)
        self.assertNotIn("-e", [arg for argv in self.ran for arg in argv])

    def test_dnf_a_replaced_version_that_rpm_could_not_let_go_of(self):
        """Its own removal script failed (%preun), so rpm lists both. The one that was replaced goes."""
        for what, version, replaced in (("downgrade", "1.4-1.fc45", "1.4.1-1.fc45"),
                                        ("upgrade", "1.4.1-1.fc45", "1.4-1.fc45")):
            self.ran.clear()
            self.answers = {what: (1, "scriptlet failed"), "--qf": (0, "1.4-1.fc45\n1.4.1-1.fc45\n")}
            with self.subTest(what=what):
                change = mv.Dnf().install if what == "downgrade" else mv.Dnf().upgrade
                self.assertEqual(self.failed(change, "trayicons", version), "failed")
                self.assertEqual(self.ran[-1], ["/usr/bin/rpm", "-e", "--noscripts", f"trayicons-{replaced}"])
        with self.assertRaises(mv.Failed) as cm:                     # and before anything is changed
            mv.Dnf().installed("trayicons")
        self.assertIn("two versions of it at once, 1.4-1.fc45 and 1.4.1-1.fc45", cm.exception.message)

    def test_apt_removes_nothing_and_asks_nothing(self):
        self.answers["-W"] = (0, "installed 1.4.1-1\n")
        pm = mv.Apt()
        self.assertEqual(pm.installed("trayicons"), "1.4.1-1")
        self.ran.clear()
        pm.install("trayicons", "1.4-1")
        pm.upgrade("trayicons", "1.4.1-1")
        self.ran = [argv for argv in self.ran if argv[0] == "/usr/bin/apt-get"]
        for argv in self.ran:
            self.assertTrue({"-y", "--no-remove", "--no-install-recommends", "Dpkg::Options::=--force-confold",
                             "APT::Get::AllowUnauthenticated=false", "Acquire::AllowInsecureRepositories=false"}
                            <= set(argv), argv)
        self.assertEqual([argv[-3:] for argv in self.ran], [["--allow-downgrades", "install", "trayicons=1.4-1"],
                                                            ["--only-upgrade", "install", "trayicons=1.4.1-1"]])
        for out, code in (("E: Could not get lock /var/lib/dpkg/lock-frontend", "busy"),
                          ("E: Failed to fetch https://…", "download"),
                          ("E: You don't have enough free space in /var/cache/apt/archives/.", "disk"),
                          ("E: Held packages were changed and -y was used without --allow-change-held-packages.",
                           "own-rule"),
                          ("E: x", "failed")):
            self.answers = {"install": (100, out)}
            with self.subTest(out=out):
                self.assertEqual(self.failed(pm.install, "trayicons", "1.4-1"), code)
                self.assertEqual(self.failed(pm.upgrade, "trayicons", "1.4.1-1"), code)
        for listed in ("deinstall 1.4-1", "installed", ""):
            self.answers = {"-W": (0, listed)}
            self.assertEqual(pm.installed("trayicons"), "")

    def test_apt_looks_again_when_it_has_waited_for_another_one(self):
        versions = ["installed 1.4-1\n", "installed 1.4.1-1\n"]          # before, and after the other one was done
        pm = mv.Apt()
        with mock.patch.object(mv, "_ask", lambda argv: versions.pop(0)):
            self.answers["install"] = (100, "E: Problem executing scripts DPkg::Pre-Invoke 'test …'")
            self.assertEqual(self.failed(pm.install, "trayicons", "1.3-1"), "changed")
        option = next(a for a in self.ran[-1] if a.startswith("DPkg::Pre-Invoke::=")).split("=", 1)[1]
        for now, ok in (("1.4-1", True), ("1.4.1-1", False), ("", False)):
            r = subprocess.run(["/bin/sh", "-c", f"ask() {{ echo '{now}'; }}; {option.replace('dpkg-query', 'ask')}"],
                               check=False)
            self.assertEqual(r.returncode == 0, ok, now)

    def test_apt_a_full_disk_is_no_bad_connection(self):
        self.answers["update"] = (100, "E: Write error - write (28: No space left on device)")
        with mock.patch.object(mv.Apt, "_source", return_value=Path(__file__)):
            self.assertEqual(self.failed(mv.Apt().refresh, "trayicons"), "disk")
            self.answers = {"madison": (100, "E: Write error - write (28: No space left on device)")}
            self.assertEqual(self.failed(mv.Apt().available, "trayicons"), "disk")

    def test_apt_never_trusts_a_source_without_a_signature(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(mv.Apt, "_source", return_value=Path(d) / "trayicons.sources") as source:
            for line, refused in (("Trusted: yes", True), ("trusted:yes", True), ("Trusted:\n yes", True),
                                  ("Trusted: 1", True), ("Trusted: no", False), ("# Trusted: yes", False)):
                source.return_value.write_text(f"Types: deb\nURIs: https://djshiye.github.io/x/\n{line}\nSuites: ./\n")
                self.ran.clear()
                with self.subTest(line=line):
                    if refused:
                        self.assertEqual(self.failed(mv.Apt().refresh, "trayicons"), "own-rule")
                        self.assertEqual(self.ran, [])
                    else:
                        mv.Apt().refresh("trayicons")
                        self.assertIn("Acquire::AllowInsecureRepositories=false", self.ran[0])

    ADDRESS = "https://djshiye.github.io/trayicons/arch/trayicons-1.4-1-any.pkg.tar.xz"

    def test_pacman_demands_a_signature_whatever_pacman_conf_says(self):
        self.answers = {"--repo=trayicons": (0, "https://djshiye.github.io/trayicons/arch\n"),
                        "-Sddp": (0, "trayicons-1.4.1-1-any.pkg.tar.xz\n"), "-Uddp": (0, "trayicons 1.4-1\n")}
        configs = []

        def run(argv, *, timeout=None, errors=None):
            if "--config" in argv:
                path = Path(argv[argv.index("--config") + 1])
                configs.append((path, path.read_text(), stat.S_IMODE(path.stat().st_mode)))
            return self.run_(argv, timeout=timeout)
        with mock.patch.object(mv, "_run", run):
            mv.Pacman().install("trayicons", "1.4-1")
            self.assertEqual([(argv[3], argv[-1]) for argv in self.ran[-2:]],
                             [("-Uddp", self.ADDRESS), ("-U", self.ADDRESS)])
            # The newest one comes the same way: "pacman -S" would go by the SigLevel of the module's own section.
            self.answers["-Uddp"] = (0, "trayicons 1.4.1-1\n")
            mv.Pacman().upgrade("trayicons", "1.4.1-1")
            self.assertEqual(self.ran[-1][3:], ["-U", "--noconfirm", self.ADDRESS.replace("1.4-1", "1.4.1-1")])
        self.assertEqual(len(configs), 4)
        for path, text, mode in configs:
            self.assertEqual(text, "Include = /etc/pacman.conf\n[options]\nRemoteFileSigLevel = Required TrustedOnly\n"
                                   "LocalFileSigLevel = Required TrustedOnly\n")
            self.assertEqual((mode, path.exists()), (0o600, False))

    def test_pacman_where_the_modules_site_keeps_a_version(self):
        def answers(server, name):
            self.answers = {"Server": (0, server), "-Sddp": (0, name)}
        answers("https://djshiye.github.io/trayicons/arch", "trayicons-1.4.1-1-any.pkg.tar.xz")
        self.assertEqual(mv.Pacman().addresses("trayicons", "1.4-1"), [self.ADDRESS])
        # Everglass's repository has two addresses, and Elite's own copy of the list holds no packages.
        answers("https://djshiye.github.io/fedora-glass/arch\nhttps://djshiye.github.io/everglass/arch\n"
                "file:///var/lib/elite/arch/fedora-glass", "everglass-2.0.2-1-any.pkg.tar.xz")
        self.assertEqual(mv.Pacman().addresses("everglass", "2.0.1-1"),
                         [f"https://djshiye.github.io/{n}/arch/everglass-2.0.1-1-any.pkg.tar.xz"
                          for n in ("fedora-glass", "everglass")])
        for server, name in (("http://djshiye.github.io/x", "trayicons-1.4.1-1-any.pkg.tar.xz"), ("", ""),
                             ("https://x.example", "bash-5.3-1-x86_64.pkg.tar.xz"),
                             ("https://x.example", "trayicons-1.4.1-1-any.pkg.tar.xz/../../x")):
            answers(server, name)
            with self.subTest(server=server, name=name):
                self.assertEqual(self.failed(mv.Pacman().addresses, "trayicons", "1.4-1"), "missing")

    def test_pacman_takes_the_address_that_answers(self):
        self.answers = {"Server": (0, "https://a.example/arch\nhttps://b.example/arch"),
                        "-Sddp": (0, "trayicons-1.4.1-1-any.pkg.tar.xz")}
        said = {"a": (1, "error: 404 Not Found"), "b": (0, "trayicons 1.4-1\n")}

        def run(argv, *, timeout=None, errors=None):
            if "-Uddp" not in argv:
                return self.run_(argv, timeout=timeout)
            self.ran.append(argv)
            return said[argv[-1].split("//")[1][0]]
        with mock.patch.object(mv, "_run", run):
            mv.Pacman().install("trayicons", "1.4-1")
            self.assertEqual(self.ran[-1][3:], ["-U", "--noconfirm", "https://b.example/arch/trayicons-1.4-1-any.pkg.tar.xz"])
            # Only a file that isn't there sends it on: never a refused signature.
            said["a"] = (1, "error: invalid or corrupted package (PGP signature)")
            self.ran.clear()
            self.failed(mv.Pacman().install, "trayicons", "1.4-1")
            self.assertEqual(len([a for a in self.ran if "-Uddp" in a]), 1)
            self.assertNotIn("--noconfirm", [arg for argv in self.ran for arg in argv])

    def test_pacman_asks_only_the_modules_own_repository(self):
        self.answers["-Si"] = (0, "Repository : trayicons\nName : trayicons\nVersion : 1.4.1-1\n")
        self.assertEqual(mv.Pacman().newest("trayicons"), "1.4.1-1")
        self.assertEqual(self.ran[-1][-2:], ["-Si", "trayicons/trayicons"])

    def test_pacman_another_package_than_the_one_asked_for_is_never_installed(self):
        for answer, code in (((0, "trayicons 9.9-1\n"), "refused"), ((0, "bash 1.4-1\n"), "refused"),
                             ((1, "error: 404 Not Found"), "missing"), ((1, "failed retrieving file"), "download"),
                             ((1, "error: '/x': unexpected system error"), "failed")):
            self.ran.clear()
            self.answers = {"Server": (0, "https://djshiye.github.io/trayicons/arch"),
                            "-Sddp": (0, "trayicons-1.4.1-1-any.pkg.tar.xz"), "-Uddp": answer}
            with self.subTest(answer=answer):
                self.assertEqual(self.failed(mv.Pacman().install, "trayicons", "1.4-1"), code)
                self.assertNotIn("--noconfirm", [arg for argv in self.ran for arg in argv])
        self.answers |= {"-Uddp": (0, "trayicons 1.4-1\n"), "-U": (1, "error: failed to prepare transaction")}
        self.assertEqual(self.failed(mv.Pacman().install, "trayicons", "1.4-1"), "failed")
        self.answers["-U"] = (1, "error: unable to lock database")
        self.assertEqual(self.failed(mv.Pacman().upgrade, "trayicons", "1.4-1"), "busy")


class Run(unittest.TestCase):
    def test_a_package_manager_gets_nothing_of_the_callers(self):
        with mock.patch.dict(os.environ, {"LD_PRELOAD": "/tmp/x.so", "DNF5_PLUGINS_DIR": "/tmp", "PATH": "/tmp"}):
            code, out = mv._run(["/bin/sh", "-c", "env; pwd; cat; ps -o sid= -p $$; echo \"pid $$\"; exit 3"])
        lines = out.split("\n")
        self.assertEqual(code, 3)
        given = {line.split("=")[0] for line in lines if "=" in line} - {"PWD", "SHLVL", "_", "OLDPWD"}
        self.assertEqual(given, set(mv.ENV))
        self.assertIn(f"PATH={mv.ENV['PATH']}", lines)
        self.assertIn("/", lines)
        session, pid = next((a.strip(), b.split()[1]) for a, b in zip(lines, lines[1:], strict=False)
                            if b.startswith("pid "))
        self.assertEqual(session, pid)                               # Ctrl-C in the terminal doesn't reach it

    def test_what_can_not_be_run(self):
        for argv, timeout in ((["/nowhere"], None), (["/bin/sleep", "5"], 0.05)):
            with self.assertRaises(mv.Failed) as cm:
                mv._run(argv, timeout=timeout)
            self.assertEqual(cm.exception.code, "failed")
        self.assertEqual(mv._ask(["/bin/sh", "-c", "echo x; exit 1"]), "")

    def test_a_warning_is_no_part_of_the_answer(self):
        argv = ["/bin/sh", "-c", "echo 'warning: directive ‘TotalDownload’ not recognized' >&2; echo trayicons 1.4.1-1"]
        self.assertEqual(mv._ask(argv), "trayicons 1.4.1-1\n")
        self.assertIn("TotalDownload", mv._run(argv)[1])                 # but it stays in what a failure is told with

    def test_the_callers_limits_do_not_hold(self):
        code = ("import resource, sys; sys.path.insert(0, sys.argv[1]); from elite import moduleversion as mv;"
                "resource.setrlimit(resource.RLIMIT_FSIZE, (4096, resource.getrlimit(resource.RLIMIT_FSIZE)[1]));"
                "mv._own_limits(); print(resource.getrlimit(resource.RLIMIT_FSIZE)[0])")
        hard = resource.getrlimit(resource.RLIMIT_FSIZE)[1]
        out = subprocess.run([sys.executable, "-c", code, str(REPO / "core")], capture_output=True, text=True,
                             check=True)
        if hard == resource.RLIM_INFINITY:
            self.assertEqual(out.stdout.strip(), str(resource.RLIM_INFINITY))


class Apart(unittest.TestCase):
    """What the caller leaves on the process that becomes the root step."""

    STATE = """
import os, resource, signal, sys, time
sys.path.insert(0, sys.argv[1])
from elite import moduleversion as mv
signal.signal(signal.SIGCHLD, signal.SIG_IGN)
signal.signal(signal.SIGTSTP, signal.SIG_IGN)
signal.pthread_sigmask(signal.SIG_BLOCK, (signal.SIGTERM, signal.SIGCHLD))
signal.setitimer(signal.ITIMER_REAL, 0.2)
os.setpriority(os.PRIO_PROCESS, 0, 5)
def main(argv):
    time.sleep(0.4)
    print(os.getsid(0) == os.getpid(), signal.getitimer(signal.ITIMER_REAL),
          signal.pthread_sigmask(signal.SIG_BLOCK, ()),
          signal.getsignal(signal.SIGCHLD) == signal.SIG_DFL, signal.getsignal(signal.SIGTSTP) == signal.SIG_DFL)
    if "die" in argv:
        os.kill(os.getpid(), signal.SIGKILL)
    return 3
def no_fork():
    raise BlockingIOError(11, "Resource temporarily unavailable")
mv.main = main
if "full" in sys.argv:
    os.fork = no_fork
sys.exit(mv.apart(sys.argv))
"""

    def test_nothing_of_it_reaches_the_step(self):
        for args, code in (((), 3), (("die",), 137), (("full",), 1)):
            r = subprocess.run([sys.executable, "-c", self.STATE, str(REPO / "core"), *args], capture_output=True,
                               text=True, timeout=20, check=False)
            self.assertEqual((r.returncode, r.stderr), (code, ""))
            if not args:
                self.assertEqual(r.stdout.strip(), "True (0.0, 0.0) set() True True")
            if "full" in args:                                           # no process to be had: an answer all the same
                self.assertEqual(json.loads(r.stdout)["detail"], "[Errno 11] Resource temporarily unavailable")


class Main(unittest.TestCase):
    def run_main(self, *args, uid=0, pm=None, lock=None):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()), mock.patch.object(mv.os, "geteuid", return_value=uid), \
                mock.patch.object(mv, "LOCK", lock or str(Path(d) / "lock")), \
                mock.patch.object(mv, "_own_limits") as self.limits, \
                mock.patch.object(mv.signal, "signal") as self.signal, \
                mock.patch.object(mv, "manager", return_value=pm or FakeManager(self, REPO3, NEW)):
            old = os.umask(0o022)
            try:
                code = mv.main(["elite-module-version", *args])
            finally:
                os.umask(old)
        return code, out.getvalue()

    def test_on_fedora_the_software_app_is_told_after_a_change_and_only_then(self):
        def told(*args, family="fedora"):
            pm = FakeManager(self, REPO3, NEW)
            pm.family = family
            with mock.patch.object(mv, "_software_reads_again") as again, \
                    mock.patch.object(mv, "skipped", lambda fam=None: {"trayicons": pm.skips} if pm.skips else {}):
                self.run_main("trayicons", *args, pm=pm)
            return again.call_count
        self.assertEqual(told("back", NEW, MID), 1)
        self.assertEqual(told("newest"), 1)
        self.assertEqual(told("back", MID, OLD), 0)                  # refused: another version is installed
        self.assertEqual(told("back", NEW, MID, family="debian"), 0)

    def test_the_software_service_reads_again_only_when_it_runs_and_nobody_waits(self):
        for says, started in (("(true,)\n", 1), ("(false,)\n", 0), ("", 0), (OSError("no gdbus"), 0)):
            with self.subTest(says=says), mock.patch.object(mv.subprocess, "Popen") as popen, \
                    mock.patch.object(mv, "_run", **({"side_effect": says} if isinstance(says, OSError)
                                                     else {"return_value": (0, says)})):
                mv._software_reads_again()
                self.assertEqual(popen.call_count, started)
                if started:
                    self.assertEqual(popen.call_args.args[0][-1], "refresh")
                    self.assertEqual(popen.return_value.method_calls, [])     # not waited for
                    self.assertTrue(popen.call_args.kwargs["start_new_session"])
                    # The answer goes through stdout: a program that kept it open would hold the caller up.
                    self.assertEqual({popen.call_args.kwargs[k] for k in ("stdin", "stdout", "stderr")},
                                     {subprocess.DEVNULL})

    def answer(self, *args, **kw):
        code, text = self.run_main(*args, **kw)
        self.assertEqual(text.count("\n"), 1)
        self.assertTrue(text.isascii())                              # whatever character set the caller reads it in
        return code, json.loads(text)

    BACK = ("trayicons", "back", NEW, MID)

    def test_only_root(self):
        self.assertEqual(self.run_main(*self.BACK, uid=1000), (2, ""))

    def test_every_answer_is_one_line_of_json(self):
        with mock.patch.object(mv, "skipped", return_value={"trayicons": [NEW]}):
            code, answer = self.answer(*self.BACK)
        self.assertEqual((code, answer), (0, {"ok": True, "installed": MID, "skips": [NEW]}))
        for args in ((), ("trayicons",), ("trayicons", "back"), ("trayicons", "back", MID), ("newest",), ("--help",),
                     ("bash", "back", "2-1", "1-1"), ("trayicons", "remove"), ("trayicons", "newest", "x"),
                     ("tidy", "x"), ("back", "trayicons", MID), ("newest", "trayicons")):
            with self.subTest(args=args):
                code, answer = self.answer(*args)
                self.assertEqual((code, answer["ok"], answer["code"]), (1, False, "refused"))
        for error, expected in ((OSError(28, "No space left on device"), ("disk", mv.FULL)),
                                (OSError(13, "Permission denied"), ("failed", mock.ANY)),
                                (ValueError("x"), ("failed", mock.ANY))):
            broken = FakeManager(self, REPO3, NEW)
            broken.refresh = mock.Mock(side_effect=error)
            code, answer = self.answer(*self.BACK, pm=broken)
            self.assertEqual((code, answer["code"], answer["message"]), (1, *expected))
            self.assertIn(str(error), answer["detail"])

    def test_nothing_the_caller_does_stops_it_half_way(self):
        self.answer(*self.BACK)
        self.limits.assert_called_once_with()
        held = {call.args[0]: call.args[1] for call in self.signal.call_args_list}
        self.assertEqual(set(held), {signal.SIGINT, signal.SIGTERM, signal.SIGHUP})
        # Not SIG_IGN, which every program it starts would inherit.
        self.assertTrue(all(callable(h) and h is not signal.SIG_IGN for h in held.values()))

    def test_tidy_never_disturbs_pacman(self):
        pm = mv.Pacman()
        for error in (OSError("x"), mv.Failed("failed", "x"), ValueError("x")):
            with mock.patch.object(pm, "tidy", side_effect=error):
                self.assertEqual(self.run_main("tidy", pm=pm), (0, ""))
        with mock.patch.object(pm, "tidy", return_value=["trayicons 1.4.2-1 is out"]):
            self.assertEqual(self.run_main("tidy", pm=pm), (0, "trayicons 1.4.2-1 is out\n"))
        self.assertEqual(self.run_main("tidy"), (0, ""))                 # not Arch

    def test_forget_leaves_nothing_skipped(self):
        """As Elite is removed: nobody would be left to say why a module gets no updates."""
        pm = FakeManager(self, REPO3, MID)
        pm.skip("trayicons", [NEW], MID)
        pm.unskip = mock.Mock()
        with mock.patch.object(mv, "skipped", return_value={"spawn": ["1-1"], "trayicons": [NEW]}):
            self.assertEqual(self.run_main("forget", pm=pm), (0, ""))
            self.assertEqual([c.args[0] for c in pm.unskip.call_args_list], ["spawn", "trayicons"])
            pm.unskip.side_effect = OSError("x")
            self.assertEqual(self.run_main("forget", pm=pm), (0, ""))
            # A change that hangs, or was stopped, doesn't keep it from that. Without Elite nobody could end the skip.
            pm.unskip = mock.Mock()
            with tempfile.NamedTemporaryFile() as held, mock.patch.object(mv, "FORGET_S", 0.1):
                fcntl.flock(held, fcntl.LOCK_EX)
                self.assertEqual(self.run_main("forget", pm=pm, lock=held.name), (0, ""))
            self.assertEqual(pm.unskip.call_count, 2)

    def test_two_at_once(self):
        with tempfile.NamedTemporaryFile() as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            code, answer = self.answer(*self.BACK, lock=held.name)
        self.assertEqual((code, answer["code"]), (1, "busy"))

    def test_the_lock_is_never_somebody_elses_file(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "target").write_text("x")
            (Path(d) / "lock").symlink_to(Path(d) / "target")
            code, answer = self.answer(*self.BACK, lock=str(Path(d) / "lock"))
        self.assertEqual((code, answer["code"]), (1, "failed"))


if __name__ == "__main__":
    unittest.main()
