"""The step that runs as root and changes the version of one module's package (elite.moduleversion).

The real package managers are asked in tests/smoke/undo-update; here it is the rules around them."""

import contextlib
import io
import json
import os
import re
import stat
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO  # noqa: F401  (environment first)

from elite import moduleversion as mv


class FakeManager:
    """A package manager with a repository, and a list of versions it leaves out."""

    family = "fake"

    def __init__(self, case, repo, installed):
        self.repo, self.now, self.lists = list(repo), installed, True
        self.fail: dict[str, Exception] = {}
        self.installs_instead = ""
        d = tempfile.TemporaryDirectory()
        case.addCleanup(d.cleanup)
        self.file = Path(d.name) / "skipped"

    @property
    def skips(self):
        return json.loads(mv._read(self.file) or "[]")

    def files(self):
        return [self.file]

    def _maybe_fail(self, step):
        if step in self.fail:
            raise self.fail[step]

    def installed(self, module):
        return self.now

    def refresh(self, module):
        pass

    def available(self, module):
        return list(self.repo) if self.lists else None

    def install(self, module, version):
        self._maybe_fail("install")
        self.now = self.installs_instead or version

    def upgrade(self, module):
        self._maybe_fail("upgrade")
        self.now = max((v for v in self.repo if v not in self.skips), key=mv.order)

    def skip(self, module, versions, back):
        self._maybe_fail("skip")
        self.file.write_text(json.dumps(versions))

    def unskip(self, module):
        self.file.unlink(missing_ok=True)


REPO3 = ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"]


class Rules(unittest.TestCase):
    def setUp(self):
        self.pm = FakeManager(self, REPO3, REPO3[-1])
        patch = mock.patch.object(mv, "skipped", lambda fam=None: {"trayicons": self.pm.skips} if self.pm.skips else {})
        patch.start()
        self.addCleanup(patch.stop)

    def refused(self, code, fn, *args):
        with self.assertRaises(mv.Failed) as cm:
            fn(self.pm, *args)
        self.assertEqual(cm.exception.code, code, cm.exception.message)
        return cm.exception

    def test_back_puts_it_in_place_and_skips_the_newer_one(self):
        self.assertEqual(mv.back(self.pm, "trayicons", "1.4-1.fc45"),
                         {"installed": "1.4-1.fc45", "skips": ["1.4.1-1.fc45"]})
        self.assertEqual((self.pm.now, self.pm.skips), ("1.4-1.fc45", ["1.4.1-1.fc45"]))

    def test_two_steps_back_skip_both(self):
        mv.back(self.pm, "trayicons", "1.4-1.fc45")
        self.assertEqual(mv.back(self.pm, "trayicons", "1.3-1.fc45")["skips"], ["1.4-1.fc45", "1.4.1-1.fc45"])
        self.assertEqual(self.pm.now, "1.3-1.fc45")

    def test_at_once_two_versions_back_skips_the_one_between(self):
        self.assertEqual(mv.back(self.pm, "trayicons", "1.3-1.fc45")["skips"], ["1.4-1.fc45", "1.4.1-1.fc45"])

    def test_a_newer_release_than_the_installed_one_is_not_skipped(self):
        self.pm.repo.append("1.5-1.fc45")
        self.assertEqual(mv.back(self.pm, "trayicons", "1.4-1.fc45")["skips"], ["1.4.1-1.fc45"])

    def test_where_the_index_names_only_the_newest(self):
        self.pm.lists = False                                        # Arch
        self.assertEqual(mv.back(self.pm, "trayicons", "1.4-1.fc45")["skips"], ["1.4.1-1.fc45"])

    def test_what_it_refuses(self):
        for module in ("elite", "bash", "", "--help", "../trayicons", "dash-to-panel"):
            with self.subTest(module=module):
                self.refused("refused", mv.back, module, "1.4-1.fc45")
                self.refused("refused", mv.newest, module)
        for version in ("", "--force", "1.4", "1.4-1.fc45 bash", "1.4-1.fc45\n", "../1.4-1", "/tmp/x-1.rpm", "1:1.4-1",
                        None):
            with self.subTest(version=version):
                self.refused("refused", mv.back, "trayicons", version)
        self.refused("refused", mv.back, "trayicons", "1.4.1-1.fc45")     # the one you have
        self.refused("refused", mv.back, "trayicons", "1.5-1.fc45")       # a newer one
        self.assertEqual(self.refused("missing", mv.back, "trayicons", "1.2-1.fc45").message, mv.GONE)
        self.pm.now = ""
        self.refused("refused", mv.back, "trayicons", "1.4-1.fc45")
        self.refused("refused", mv.newest, "trayicons")
        self.assertEqual((self.pm.now, self.pm.skips), ("", []))

    def test_back_is_all_or_nothing(self):
        self.pm.fail["install"] = mv.Failed("download", "no connection")
        self.refused("download", mv.back, "trayicons", "1.4-1.fc45")
        self.assertEqual((self.pm.now, self.pm.skips), ("1.4.1-1.fc45", []))
        self.assertFalse(self.pm.file.exists())
        self.pm.fail = {"skip": mv.Failed("failed", "x", "the reason")}
        self.assertEqual(self.refused("failed", mv.back, "trayicons", "1.4-1.fc45").detail, "the reason")
        self.assertEqual(self.pm.now, "1.4.1-1.fc45")
        self.pm.fail = {}
        self.pm.skip = lambda *_: None                                 # said yes, did nothing
        self.assertIn("1.4.1-1.fc45", self.refused("failed", mv.back, "trayicons", "1.4-1.fc45").detail)
        self.assertEqual(self.pm.now, "1.4.1-1.fc45")

    def test_a_second_step_back_that_fails_keeps_the_first(self):
        mv.back(self.pm, "trayicons", "1.4-1.fc45")
        for failure in (mv.Failed("busy", "x"), OSError("disk full")):
            self.pm.fail["install"] = failure
            self.assertRaises(type(failure), mv.back, self.pm, "trayicons", "1.3-1.fc45")
            self.assertEqual((self.pm.now, self.pm.skips), ("1.4-1.fc45", ["1.4.1-1.fc45"]))

    def test_it_says_so_when_another_version_came(self):
        self.pm.installs_instead = "1.3-1.fc45"
        self.refused("failed", mv.back, "trayicons", "1.4-1.fc45")

    def test_asking_for_the_same_again_changes_nothing(self):
        mv.back(self.pm, "trayicons", "1.4-1.fc45")
        self.assertEqual(mv.back(self.pm, "trayicons", "1.4-1.fc45")["skips"], ["1.4.1-1.fc45"])

    def test_newest(self):
        mv.back(self.pm, "trayicons", "1.3-1.fc45")
        self.assertEqual(mv.newest(self.pm, "trayicons"), {"installed": "1.4.1-1.fc45", "skips": []})
        self.assertEqual(self.pm.skips, [])

    def test_newest_is_all_or_nothing_too(self):
        mv.back(self.pm, "trayicons", "1.4-1.fc45")
        for code in ("download", "busy"):
            self.pm.fail["upgrade"] = mv.Failed(code, "x")
            self.refused(code, mv.newest, "trayicons")
            self.assertEqual(self.pm.skips, ["1.4.1-1.fc45"])
        with mock.patch.object(self.pm, "upgrade", lambda _module: None):     # its index couldn't be read
            self.refused("download", mv.newest, "trayicons")
        self.assertEqual(self.pm.skips, ["1.4.1-1.fc45"])
        self.pm.fail = {}
        self.assertEqual(mv.newest(self.pm, "trayicons")["installed"], "1.4.1-1.fc45")   # so trying again works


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
        for name, at in (("VERSIONLOCK", "versionlock.toml"), ("APT_PREF", "apt/preferences.d/00-elite-skip.pref"),
                         ("PACMAN_CONF", "pacman.conf"), ("PACMAN_HOOK", "hooks/elite-skip.hook")):
            p = mock.patch.object(mv, name, self.dir / at)
            p.start()
            self.addCleanup(p.stop)

    def test_dnf_only_the_modules_own_exact_versions_count(self):
        def entry(name, *conditions):
            return f'[[packages]]\nname = "{name}"\n' + "".join(
                f'[[packages.conditions]]\nkey = "{k}"\ncomparator = "{c}"\nvalue = "{v}"\n' for k, c, v in conditions)
        mv.VERSIONLOCK.write_text(
            'version = "1.0"\n' + entry("trayicons", ("evr", "!=", "1.4.1-1.fc45"))
            + entry("trayicons", ("evr", "!=", "0:1.4-1.fc45")) + entry("kernel", ("evr", "!=", "6.1-1"))
            + entry("spawn", ("evr", "=", "1.8.2-1.fc45")) + entry("soundmix", ("arch", "!=", "x")))
        tomllib.loads(mv.VERSIONLOCK.read_text())
        self.assertEqual(mv.skipped("fedora"), {"trayicons": ["1.4-1.fc45", "1.4.1-1.fc45"]})
        for broken in ("not toml [", 'packages = "x"', "packages = [1]", '[[packages]]\nconditions = 3\n', ""):
            mv.VERSIONLOCK.write_text(broken)
            self.assertEqual(mv.skipped("fedora"), {}, broken)
        mv.VERSIONLOCK.unlink()
        self.assertEqual(mv.skipped("fedora"), {})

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
        with mock.patch.object(mv.Apt, "_source", return_value=source), \
                mock.patch.object(mv, "_ask", return_value=madison):
            self.assertEqual(mv.Apt().available("trayicons"), ["1.4.1-1", "1.4-1"])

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
        self.assertIn(f"Exec = {mv.HELPER} tidy\n", mv.PACMAN_HOOK.read_text())
        pm.skip("trayicons", ["1.4-1", "1.4.1-1"], "1.3-1")            # one more step back: no second pair of lines
        self.assertEqual(len(re.findall("IgnorePkg = trayicons", mv.PACMAN_CONF.read_text())), 1)
        self.assertEqual(mv.skipped("arch")["trayicons"], ["1.4-1", "1.4.1-1"])
        pm.unskip("trayicons")
        self.assertTrue(mv.PACMAN_HOOK.exists())
        pm.unskip("spawn")
        self.assertEqual((mv.PACMAN_CONF.read_text(), stat.S_IMODE(mv.PACMAN_CONF.stat().st_mode)), (self.CONF, 0o640))
        self.assertFalse(mv.PACMAN_HOOK.exists())

    def test_pacman_never_skips_without_the_hook_that_ends_it(self):
        mv.PACMAN_CONF.write_text(self.CONF)
        with mock.patch.object(mv, "PACMAN_HOOK", self.dir / "pacman.conf" / "hooks" / "x.hook"), \
                self.assertRaises(OSError):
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

    def test_a_link_stays_a_link(self):
        real = self.dir / "real.conf"
        real.write_text(self.CONF)
        mv.PACMAN_CONF.symlink_to(real)
        mv.Pacman().skip("trayicons", ["1.4.1-1"], "1.4-1")
        self.assertTrue(mv.PACMAN_CONF.is_symlink())
        self.assertIn("IgnorePkg = trayicons", real.read_text())
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith(".")], [])


class PacmanFile(unittest.TestCase):
    """Which file it asks the module's site for, and what it does with an odd answer."""

    def ask(self, server="https://djshiye.github.io/trayicons/arch", name="trayicons-1.4.1-1-any.pkg.tar.xz"):
        return mock.patch.object(mv, "_ask", lambda argv: server if "pacman-conf" in argv[0] else name)

    def test_the_address(self):
        with self.ask():
            self.assertEqual(mv.Pacman()._address("trayicons", "1.4-1"),
                             "https://djshiye.github.io/trayicons/arch/trayicons-1.4-1-any.pkg.tar.xz")
        for server, name in (("http://djshiye.github.io/x", "trayicons-1.4.1-1-any.pkg.tar.xz"), ("", ""),
                             ("https://x.example", "bash-5.3-1-x86_64.pkg.tar.xz"),
                             ("https://x.example", "trayicons-1.4.1-1-any.pkg.tar.xz/../../x")):
            with self.subTest(server=server, name=name), self.ask(server, name), self.assertRaises(mv.Failed):
                mv.Pacman()._address("trayicons", "1.4-1")

    def test_another_package_than_the_one_asked_for_is_never_installed(self):
        for answer, code in (((0, "trayicons 9.9-1\n"), "refused"), ((0, "bash 1.4-1\n"), "refused"),
                             ((1, "error: 404 Not Found"), "missing"), ((1, "failed retrieving file"), "download")):
            with self.subTest(answer=answer), self.ask(), mock.patch.object(mv, "_run", return_value=answer) as run, \
                    self.assertRaises(mv.Failed) as cm:
                mv.Pacman().install("trayicons", "1.4-1")
            self.assertEqual(cm.exception.code, code)
            self.assertNotIn("--noconfirm", str(run.call_args_list))


class Main(unittest.TestCase):
    def run_main(self, *args, uid=0, pm=None, lock=None):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()), mock.patch.object(mv.os, "geteuid", return_value=uid), \
                mock.patch.object(mv, "LOCK", lock or str(Path(d) / "lock")), mock.patch.object(mv.signal, "signal"), \
                mock.patch.object(mv, "manager", return_value=pm or FakeManager(self, REPO3, REPO3[-1])):
            old = os.umask(0o022)
            try:
                code = mv.main(["elite-module-version", *args])
            finally:
                os.umask(old)
        return code, out.getvalue()

    def answer(self, *args, **kw):
        code, text = self.run_main(*args, **kw)
        self.assertEqual(text.count("\n"), 1)
        return code, json.loads(text)

    def test_only_root(self):
        self.assertEqual(self.run_main("back", "trayicons", "1.4-1.fc45", uid=1000), (2, ""))

    def test_every_answer_is_one_line_of_json(self):
        with mock.patch.object(mv, "skipped", return_value={"trayicons": ["1.4.1-1.fc45"]}):
            code, answer = self.answer("back", "trayicons", "1.4-1.fc45")
        self.assertEqual((code, answer), (0, {"ok": True, "installed": "1.4-1.fc45", "skips": ["1.4.1-1.fc45"]}))
        for args in ((), ("back",), ("back", "trayicons"), ("back", "bash", "1-1"), ("newest",),
                     ("remove", "trayicons"), ("newest", "trayicons", "x"), ("--help",)):
            with self.subTest(args=args):
                code, answer = self.answer(*args)
                self.assertEqual((code, answer["ok"], answer["code"]), (1, False, "refused"))
        broken = FakeManager(self, REPO3, REPO3[-1])
        broken.refresh = mock.Mock(side_effect=OSError(28, "No space left on device"))
        code, answer = self.answer("back", "trayicons", "1.4-1.fc45", pm=broken)
        self.assertEqual((code, answer["code"]), (1, "failed"))
        self.assertIn("No space left", answer["detail"])

    def test_tidy_never_disturbs_pacman(self):
        pm = mv.Pacman()
        with mock.patch.object(pm, "tidy", side_effect=OSError("x")):
            self.assertEqual(self.run_main("tidy", pm=pm), (0, ""))
        with mock.patch.object(pm, "tidy", return_value=["trayicons 1.4.2-1 is out"]):
            self.assertEqual(self.run_main("tidy", pm=pm), (0, "trayicons 1.4.2-1 is out\n"))
        self.assertEqual(self.run_main("tidy"), (0, ""))                 # not Arch

    def test_two_at_once(self):
        import fcntl
        with tempfile.NamedTemporaryFile() as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            code, answer = self.answer("back", "trayicons", "1.4-1.fc45", lock=held.name)
        self.assertEqual((code, answer["code"]), (1, "busy"))


if __name__ == "__main__":
    unittest.main()
