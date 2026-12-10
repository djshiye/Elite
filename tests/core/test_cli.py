import contextlib
import io
import json
import unittest
from unittest import mock

from helpers import FakeServices, FakeShell, fresh_dirs, install_extension, load_registry, reset_keys

from elite import cli, updates
from elite.modules import Manager


class Cli(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.keys = reset_keys()
        for uuid in ("panel@test.example", "tray@test.example", "mouse@test.example", "windows@test.example"):
            install_extension(self.root, uuid)
        self.shell = FakeShell(self.keys, self.root).login()
        self.mgr = Manager(load_registry(), shell=self.shell, keys=self.keys, services=FakeServices())
        patcher = mock.patch.object(cli, "_manager", return_value=self.mgr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_list(self):
        code, out, _ = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertIn("Elite ", out)
        self.assertIn("GNOME 51.1", out)
        self.assertRegex(out, r"Test Panel\s+Off")
        self.assertRegex(out, r"Test Glass\s+Missing")

    def test_list_json(self):
        code, out, _ = self.run_cli("list", "--json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(data["shell_running"])
        self.assertEqual([m["id"] for m in data["modules"]], ["glass", "mouse", "panel", "tray", "windows"])

    def test_enable_disable(self):
        code, out, _ = self.run_cli("enable", "panel", "windows")
        self.assertEqual(code, 0)
        self.assertIn("Test Panel is on.", out)
        self.assertIn("Test Windows is on.", out)
        code, out, _ = self.run_cli("disable", "windows", "--json")
        data = json.loads(out)
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["results"][0]["messages"], ["Test Windows is off."])

    def test_enable_unknown_fails_but_does_the_rest(self):
        code, out, err = self.run_cli("enable", "nope", "windows")
        self.assertEqual(code, 1)
        self.assertIn("There is no module called “nope”", err)
        self.assertIn("Test Windows is on.", out)

    def test_status_exit_code(self):
        code, out, _ = self.run_cli("status")
        self.assertEqual(code, 1)                       # glass is not set up yet
        self.assertIn("Test Glass isn't set up yet", out)
        code, out, _ = self.run_cli("status", "--json")
        self.assertIn("not-set-up", [i["code"] for i in json.loads(out)["issues"]])

    def test_settings(self):
        code, _, _ = self.run_cli("settings", "panel")
        self.assertEqual(code, 0)
        self.assertEqual(self.shell.opened, [("panel@test.example", "")])
        code, _, err = self.run_cli("settings", "tray")
        self.assertEqual(code, 1)
        self.assertIn("has no settings", err)

    def test_reset_asks_first(self):
        with mock.patch("sys.stdin", io.StringIO("")):
            code, _, err = self.run_cli("reset", "panel")
        self.assertEqual(code, 2)
        self.assertIn("--yes", err)
        code, out, _ = self.run_cli("reset", "panel", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("back to Elite's settings", out)

    def test_update_check_json(self):
        info = updates.UpdateInfo("packagekit", "0.1.0", True, available="0.2.0", message="Elite 0.2.0 is available.")
        with mock.patch.object(updates, "check", return_value=info):
            code, out, _ = self.run_cli("update", "--check", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"method": "packagekit", "installed": "0.1.0", "update_available": True,
                                           "available": "0.2.0", "command": None,
                                           "message": "Elite 0.2.0 is available."})

    def test_update_failure(self):
        with mock.patch.object(updates, "apply", side_effect=updates.UpdateError("The update was cancelled.")):
            code, _, err = self.run_cli("update")
        self.assertEqual(code, 1)
        self.assertIn("The update didn't finish: The update was cancelled.", err)

    def test_no_command_prints_help(self):
        code, out, _ = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("usage: elite", out)

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_cli("--version")
        self.assertEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
