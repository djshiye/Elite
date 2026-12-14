"""Bugs found in the December 2026 bug hunt: each test failed before its fix."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import MODULES, REPO, fresh_dirs

from elite import cli, defaults, modules, updates
from elite.registry import RegistryError, build_registry, from_dict
from elite.shell import ShellError


class ResetKeepsYourFile(unittest.TestCase):
    """`elite reset --files` keeps the person's settings file as a backup."""

    def setUp(self):
        root = fresh_dirs()
        self.config = root / "config"
        os.environ["XDG_CONFIG_HOME"] = str(self.config)
        self.src = root / "shipped.conf"
        self.src.write_text("ELITE DEFAULT\n")
        self.dest = self.config / "app" / "app.conf"
        self.dest.parent.mkdir(parents=True)
        self.dest.write_text("MY OWN SETTINGS\n")

    def backups(self):
        return sorted(self.dest.parent.glob("app.conf.elite-backup-*"))

    def test_two_resets_in_the_same_second_keep_the_first_backup(self):
        with mock.patch.object(modules, "datetime") as dt:
            dt.now.return_value.strftime.return_value = "20261214-120000"
            b1 = modules._restore_file(self.src, "app/app.conf")
            b2 = modules._restore_file(self.src, "app/app.conf")
        self.assertNotEqual(b1, b2)
        self.assertEqual(b1.read_text(), "MY OWN SETTINGS\n")       # never overwritten by the second reset
        self.assertEqual(b2.read_text(), "ELITE DEFAULT\n")
        self.assertEqual(self.dest.read_text(), "ELITE DEFAULT\n")
        self.assertEqual(len(self.backups()), 2)

    def test_a_failed_reset_leaves_your_file_where_it_was(self):
        with self.assertRaises(modules.ModuleError):
            modules._restore_file(self.src.with_name("missing.conf"), "app/app.conf")
        self.assertEqual(self.dest.read_text(), "MY OWN SETTINGS\n")
        self.assertEqual(self.backups(), [])
        self.assertEqual([p.name for p in self.dest.parent.iterdir()], ["app.conf"])

    def test_the_restored_file_is_private(self):
        modules._restore_file(self.src, "app/app.conf")
        self.assertEqual(self.dest.stat().st_mode & 0o777, 0o600)


class CliNeverShowsATraceback(unittest.TestCase):
    def run_cli(self, exc, *argv):
        with mock.patch.object(cli, "cmd_list", side_effect=exc), \
                contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
            code = cli.main(["list", *argv])
        return code, err.getvalue(), out.getvalue()

    def test_shell_errors(self):
        code, err, _ = self.run_cli(ShellError("GNOME Shell's settings (org.gnome.shell) are not installed"))
        self.assertEqual(code, cli.EXIT_FAIL)
        self.assertIn("org.gnome.shell", err)

    def test_missing_program(self):
        code, err, _ = self.run_cli(FileNotFoundError(2, "No such file or directory", "dconf"))
        self.assertEqual(code, cli.EXIT_FAIL)
        self.assertIn("dconf", err)

    def test_failed_helper(self):
        code, err, _ = self.run_cli(subprocess.CalledProcessError(1, ["/usr/bin/dconf", "load"]))
        self.assertEqual(code, cli.EXIT_FAIL)
        self.assertIn("/usr/bin/dconf failed", err)

    def test_json_output_stays_json(self):
        code, _, out = self.run_cli(ShellError("no shell"), "--json")
        self.assertEqual(code, cli.EXIT_FAIL)
        self.assertEqual(json.loads(out), {"ok": False, "error": "no shell"})


class BlockedUpdatesAreNotOffered(unittest.TestCase):
    """PackageKit's BLOCKED is 9 (11 is UPDATING); severity may sit in the high bits."""

    def updates_for(self, packages):
        pk = updates.PackageKit.__new__(updates.PackageKit)
        with mock.patch.object(updates.PackageKit, "_transaction", return_value={"packages": packages}):
            return pk.elite_updates()

    def test_blocked(self):
        self.assertEqual(self.updates_for([(9, "elite;0.2.0-1;amd64;Elite")]), [])

    def test_blocked_with_a_severity(self):
        self.assertEqual(self.updates_for([((3 << 16) | 9, "elite;0.2.0-1;amd64;Elite")]), [])

    def test_normal_and_security_updates(self):
        pids = ["elite;0.2.0-1;amd64;Elite"]
        self.assertEqual(self.updates_for([(5, pids[0])]), pids)
        self.assertEqual(self.updates_for([(8, pids[0])]), pids)


class UnresolvedRegistry(unittest.TestCase):
    def test_a_registry_with_variants_left_is_refused_not_a_crash(self):
        data = build_registry(MODULES, "51", module_dir_prefix=Path("/usr/share/elite/modules"))
        tray = next(m for m in data["modules"] if m["upstream"].get("variant"))
        manifest = json.loads((MODULES / tray["id"] / "module.json").read_text())
        tray.clear()
        tray.update(manifest, module_dir="/usr/share/elite/modules/" + manifest["id"])
        with self.assertRaises(RegistryError) as cm:
            from_dict(data, source="registry.json")
        self.assertTrue(any("not resolved" in p for p in cm.exception.problems), cm.exception.problems)

    def test_cli_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "registry.json"
            data = build_registry(MODULES, "51", module_dir_prefix=Path("/usr/share/elite/modules"))
            del data["modules"][0]["version"]
            bad.write_text(json.dumps(data))
            with mock.patch.dict(os.environ, {"ELITE_REGISTRY": str(bad)}), \
                    contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
                code = cli.main(["list"])
        self.assertEqual(code, cli.EXIT_FAIL)
        self.assertIn("can't be read", err.getvalue())


class DefaultsFollowXdg(unittest.TestCase):
    def test_relative_config_home_is_ignored(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "relcfg"}):
            self.assertEqual(defaults.config_home(), Path.home() / ".config")
            self.assertEqual(defaults.config_home(), modules._config_home())

    def test_absolute_config_home(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/somewhere/cfg"}):
            self.assertEqual(defaults.config_home(), Path("/somewhere/cfg"))

    def test_dconf_is_the_systems_own(self):
        calls = []

        def run(argv, **kw):
            calls.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0, "", "")
        with mock.patch.object(defaults.subprocess, "run", side_effect=run):
            defaults.Dconf.is_empty("/org/x/")
            defaults.Dconf.load("/org/x/", "[/]\nk=1\n")
        self.assertEqual([c[0][0] for c in calls], ["/usr/bin/dconf", "/usr/bin/dconf"])
        self.assertTrue(all("timeout" in c[1] for c in calls))


class InstallPrefix(unittest.TestCase):
    def test_only_usr_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "install.py"), "--destdir", tmp,
                                  "--prefix", "/usr/local", "--shell", "51", "--modules", str(MODULES)],
                                 check=False, capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("must be /usr", res.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
