import json
import os
import unittest
from unittest import mock

from helpers import FakeServices, FakeShell, fresh_dirs, install_extension, load_registry, reset_keys

from elite import repair, setup, undo
from elite.modules import Manager
from elite.state import State

DOCK = "ubuntu-dock@ubuntu.com"
GOOD_ENTRY = "[Desktop Entry]\nType=Application\nName=Elite setup\nExec=elite setup\n"


class Repair(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.keys = reset_keys()
        for uuid in ("panel@test.example", "tray@test.example", "mouse@test.example", DOCK):
            install_extension(self.root, uuid)
        for uuid in ("glass@test.example", "windows@test.example"):
            install_extension(self.root, uuid, user=True)
        etc = self.root / "etc-xdg"
        (etc / "autostart").mkdir(parents=True)
        self.entry = etc / "autostart" / repair.AUTOSTART
        self.entry.write_text(GOOD_ENTRY)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_DIRS": str(etc)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shell = FakeShell(self.keys, self.root, session_mode=(DOCK,)).login()
        self.services = FakeServices()
        self.mgr = Manager(load_registry(), shell=self.shell, keys=self.keys, services=self.services)
        setup.run_setup(self.mgr, run_command=lambda _argv: None)
        self.commands = []

    def codes(self):
        return [f.key for f in repair.diagnose(self.mgr)]

    def repair(self, **kw):
        return repair.repair(self.mgr, run_command=self.commands.append, **kw)

    def test_a_healthy_desktop_has_nothing_to_fix(self):
        self.assertEqual(self.codes(), [])
        report = self.repair()
        self.assertEqual((report.results, report.remaining, report.ok, report.needs_relogin), ([], [], True, False))

    def test_one_that_failed_waits_for_a_login_once_another_version_is_there(self):
        self.keys.enable("windows@test.example")
        self.shell.errors_by_uuid["windows@test.example"] = "TypeError: x is undefined"
        self.assertEqual(self.codes(), ["stopped:windows"])
        install_extension(self.root, "windows@test.example", "0.9", user=True)
        self.assertEqual(self.codes(), ["relogin:windows"])

    def test_lost_extension_comes_back_and_on(self):
        """The 0.2.0 upgrade: an extensions.gnome.org module Elite had set up is gone from disk."""
        self.keys.enable("windows@test.example")
        self.lose("windows@test.example")
        self.assertEqual(self.codes(), ["not-installed:windows"])
        report = self.repair()
        self.assertTrue(report.ok, report.to_dict())
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])
        self.assertIn("windows@test.example", self.keys.enabled())
        self.assertEqual(report.remaining, [])

    def lose(self, uuid):
        import shutil
        shutil.rmtree(self.root / "data" / "gnome-shell" / "extensions" / uuid)
        self.shell.login()

    def ext_dir(self, uuid, base="data"):
        return self.root / base / "gnome-shell" / "extensions" / uuid

    def test_emptied_files_are_found_and_installed_again(self):
        """A forced power-off left Extension List and Deja Window with empty files (2026-12-21)."""
        d = self.ext_dir("windows@test.example")
        self.keys.enable("windows@test.example")
        good = (d / "metadata.json").read_text()
        (d / "schemas").mkdir()
        for name, data in (("metadata.json", b""), ("extension.js", b""), ("extension.js", b"\0" * 9000),
                           ("schemas/gschemas.compiled", b""), ("metadata.json", b'{"uuid": "wind')):
            (d / "metadata.json").write_text(good)
            (d / "extension.js").write_text("ok")
            (d / name).write_bytes(data)
            with self.subTest(name=name, data=data[:9]):
                self.assertEqual(self.codes(), ["files-damaged:windows"])
        self.shell.login()
        report = self.repair()
        self.assertTrue(report.ok, report.to_dict())
        self.assertTrue(report.needs_relogin)
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])
        self.assertIn("windows@test.example", self.keys.enabled())
        self.assertEqual(report.remaining, [])
        kept = list((self.root / "data" / "elite" / "backup").glob("*/windows@test.example/extension.js"))
        self.assertEqual(len(kept), 1)

    def test_emptied_files_come_back_from_the_copy_elite_kept(self):
        """Without a question or a download, and in the version you had: after going back, too."""
        uuid = "windows@test.example"
        self.keys.enable(uuid)
        meta = json.loads((self.ext_dir(uuid) / "metadata.json").read_text())
        (self.ext_dir(uuid) / "metadata.json").write_text(json.dumps(meta | {"version": 7}))      # the site's number
        undo.at_login(self.mgr.registry)
        good = (self.ext_dir(uuid) / "extension.js").read_bytes()
        self.assertTrue(undo.kept(self.mgr.registry.get("windows")))
        (self.ext_dir(uuid) / "extension.js").write_text("")
        (f,) = repair.diagnose(self.mgr)
        self.assertEqual((f.key, f.detail), ("files-damaged:windows",
                                             "Puts back the copy Elite kept of it. Your settings stay."))
        report = self.repair()
        self.assertTrue(report.ok and report.needs_relogin, report.to_dict())
        self.assertEqual((self.shell.remote_installs, report.remaining), ([], []))
        self.assertEqual((self.ext_dir(uuid) / "extension.js").read_bytes(), good)
        (self.ext_dir(uuid) / "extension.js").write_text("")
        with mock.patch.object(undo, "_swap", side_effect=undo.UndoError("There’s no space left on your disk.")):
            (r,) = self.repair().results
        self.assertEqual((r.ok, r.message), (False, "There’s no space left on your disk."))

    def test_emptied_files_stay_found_when_the_install_is_refused_or_offline(self):
        d = self.ext_dir("windows@test.example")
        (d / "extension.js").write_text("")
        self.shell.remote_answer = "cancelled"
        report = self.repair()
        self.assertTrue(report.results[0].declined)
        self.assertEqual([f.key for f in report.remaining], ["files-damaged:windows"])
        self.shell.remote_error = True
        report = self.repair()
        self.assertFalse(report.ok)
        self.assertEqual([f.key for f in report.remaining], ["files-damaged:windows"])

    def test_damaged_package_files_name_the_command(self):
        (self.ext_dir("tray@test.example", "sysdata") / "extension.js").write_text("")
        with mock.patch.object(repair, "_family", return_value="fedora"):
            found = repair.diagnose(self.mgr)
        self.assertEqual([(f.key, f.action) for f in found], [("files-damaged:tray", repair.MANUAL)])
        self.assertTrue(found[0].command.startswith("sudo dnf "))

    def test_an_empty_style_sheet_or_translation_is_fine(self):
        (self.ext_dir("windows@test.example") / "stylesheet.css").write_text("")
        self.assertEqual(self.codes(), [])

    def test_lost_extension_that_was_off_stays_off(self):
        self.keys.disable("windows@test.example")
        self.lose("windows@test.example")
        report = self.repair()
        self.assertTrue(report.ok)
        self.assertIn("windows@test.example", self.keys.disabled())
        self.assertIn("stays off", report.results[0].message)

    def test_saying_no_in_gnomes_dialog_is_no_failure_and_is_said(self):
        self.lose("windows@test.example")
        self.shell.remote_answer = "cancelled"
        report = self.repair()
        self.assertTrue(report.results[0].declined)
        self.assertEqual([f.key for f in report.remaining], ["not-installed:windows"])

    def test_offline_says_so_and_the_rest_is_still_fixed(self):
        self.lose("windows@test.example")
        self.shell.remote_error = True
        self.keys.set_user_extensions_enabled(False)
        report = self.repair()
        by = {r.finding.key: r for r in report.results}
        self.assertTrue(by["extensions-off:"].ok)
        self.assertFalse(by["not-installed:windows"].ok)
        self.assertIn("extensions.gnome.org", by["not-installed:windows"].message)
        self.assertTrue(self.keys.user_extensions_enabled())

    def test_setup_that_never_ran_runs(self):
        """What a login step GNOME skips leaves behind: installed modules nobody set up."""
        with State.locked(self.mgr.state_path) as st:
            st.set_up.clear()
        reset_keys()
        self.assertIn("not-set-up:panel", self.codes())
        report = self.repair()
        self.assertTrue(report.ok, report.to_dict())
        self.assertIn("panel@test.example", self.keys.enabled())
        self.assertEqual(self.codes(), [])

    def test_a_setup_at_work_is_not_a_problem(self):
        with State.locked(self.mgr.state_path) as st:
            st.set_up.clear()
        self.lose("windows@test.example")
        self.assertFalse(setup.running(self.mgr.state_path))
        with setup._marked_running(self.mgr.state_path):
            self.assertTrue(setup.running(self.mgr.state_path))
            self.assertEqual(self.codes(), [])
        self.assertNotEqual(self.codes(), [])

    def test_login_step(self):
        self.entry.write_text(GOOD_ENTRY + "X-GNOME-Autostart-Phase=Applications\n")      # Elite before 0.2.2
        (f,) = repair.diagnose(self.mgr)
        self.assertEqual((f.code, f.action), ("login-step-missing", repair.MANUAL))
        self.entry.write_text(GOOD_ENTRY)
        mine = self.root / "config" / "autostart" / repair.AUTOSTART
        mine.parent.mkdir()
        mine.write_text(GOOD_ENTRY)
        self.assertEqual(self.codes(), [])
        mine.write_text(GOOD_ENTRY + "Hidden=true\n")
        self.assertEqual(self.codes(), ["login-step:"])
        report = self.repair()
        self.assertTrue(report.ok and not mine.exists())
        self.assertIn("Hidden=true", mine.with_name(mine.name + ".elite-backup").read_text())

    def test_missing_login_step_is_only_reported(self):
        self.entry.unlink()
        (f,) = repair.diagnose(self.mgr)
        self.assertEqual((f.code, f.action), ("login-step-missing", repair.MANUAL))
        with mock.patch.dict(os.environ, {"ELITE_DEV": "1"}):
            self.assertEqual(self.codes(), [])

    def test_clash_turns_the_other_one_off(self):
        self.shell.enable(DOCK)
        self.assertEqual(self.codes(), ["clash:panel"])
        self.assertTrue(self.repair().ok)
        self.assertIn(DOCK, self.keys.disabled())
        self.assertEqual(self.codes(), [])

    def test_stopped_service_starts(self):
        self.services.units["test-mouse.service"]["active"] = False
        self.assertEqual(self.codes(), ["service-stopped:mouse"])
        self.assertTrue(self.repair().ok)
        self.assertTrue(self.services.is_active("test-mouse.service"))

    def test_a_module_turned_off_is_left_alone(self):
        self.mgr.disable("mouse")
        self.mgr.disable("panel")
        self.shell.errors_by_uuid["panel@test.example"] = "boom"
        self.assertEqual(self.codes(), [])

    def test_damaged_settings_file(self):
        f = self.root / "config" / "test-glass" / "settings.json"
        f.parent.mkdir(exist_ok=True)
        f.write_text("{half a file")
        self.assertEqual(self.codes(), ["settings-damaged:glass"])
        report = self.repair()
        self.assertTrue(report.ok and report.needs_relogin, report.to_dict())
        self.assertIsInstance(json.loads(f.read_text()), dict)
        (backup,) = f.parent.glob("settings.json.elite-backup-*")
        self.assertEqual(backup.read_text(), "{half a file")

    def test_a_link_in_place_of_the_settings_file_is_left_alone(self):
        f = self.root / "config" / "test-glass" / "settings.json"
        f.parent.mkdir(exist_ok=True)
        f.unlink(missing_ok=True)
        other = self.root / "elsewhere"
        other.write_text("not json")
        f.symlink_to(other)
        self.assertEqual(self.codes(), [])

    def test_second_copy_moves_to_the_backup_folder(self):
        install_extension(self.root, "panel@test.example", "9", user=True)
        self.shell.login()
        self.assertIn("second-copy:panel", self.codes())
        self.assertTrue(self.repair().ok)
        self.assertFalse((self.root / "data/gnome-shell/extensions/panel@test.example").exists())

    def test_failed_and_outdated_extensions_are_not_claimed_fixed(self):
        self.shell.errors_by_uuid["panel@test.example"] = "TypeError: boom"
        self.shell.out_of_date.add("tray@test.example")
        actions = {f.key: f.action for f in repair.diagnose(self.mgr)}
        self.assertEqual(actions, {"stopped:panel": repair.LOGIN, "out-of-date:tray": repair.MANUAL})
        report = self.repair()
        self.assertEqual(report.results, [])
        self.assertTrue(report.needs_relogin)

    def test_when_another_version_would_help(self):
        self.shell.errors_by_uuid["panel@test.example"] = "TypeError: boom"
        self.shell.out_of_date.add("tray@test.example")
        ways = {"panel": ("It was updated from 1.4 to 1.4.1. You can go back to the version before.",
                          "elite undo panel"),
                "tray": ("You went back from 1.5, so that one is skipped. You can use it again.",
                         "elite undo --newest tray")}
        with mock.patch.object(undo, "way_out", lambda _mgr, mid: ways[mid]):
            found = {f.key: (f.action, f.detail, f.command) for f in repair.diagnose(self.mgr)}
        what, command = ways["panel"]
        self.assertEqual(found, {
            "stopped:panel": (repair.MANUAL, f"{what} If a new login doesn’t help, this does.", command),
            "out-of-date:tray": (repair.MANUAL, *ways["tray"])})

    def test_arch_never_puts_the_skipped_version_back(self):
        """`pacman -S` would install the newest one, which is the one you went back from."""
        from elite import moduleversion
        address = "https://djshiye.github.io/trayicons/arch/trayicons-1.4-1-any.pkg.tar.xz"
        with mock.patch.object(repair, "_family", return_value="arch"), \
                mock.patch.object(repair._m, "package_versions", return_value={"trayicons": "1.4-1"}), \
                mock.patch.object(moduleversion.Pacman, "addresses", return_value=[address]) as asked, \
                mock.patch.object(moduleversion, "skipped", return_value={"trayicons": ["1.4.1-1"]}) as skipped:
            self.assertEqual(repair._reinstall("trayicons"), f"sudo pacman -U {address}")
            asked.assert_called_once_with("trayicons", "1.4-1")
            asked.return_value = ["https://a", "https://b"]
            self.assertEqual(repair._reinstall("trayicons"), "sudo pacman -U https://a || sudo pacman -U https://b")
            asked.side_effect = moduleversion.Failed("missing", "x")
            self.assertEqual(repair._reinstall("trayicons"), "")
            skipped.return_value = {}
            self.assertEqual(repair._reinstall("trayicons"), "sudo pacman -S trayicons")

    def test_only_the_asked_findings_are_fixed(self):
        self.services.units["test-mouse.service"]["active"] = False
        self.shell.enable(DOCK)
        steps = []
        report = self.repair(keys=["clash:panel"], on_step=lambda f: steps.append(f.key))
        self.assertEqual(steps, ["clash:panel"])
        self.assertEqual([f.key for f in report.remaining], ["service-stopped:mouse"])

    def test_package_module_gone_names_the_command(self):
        import shutil
        shutil.rmtree(self.root / "sysdata/gnome-shell/extensions/tray@test.example")
        self.shell.login()
        with mock.patch.object(repair, "_family", return_value="fedora"):
            (f,) = repair.diagnose(self.mgr)
        self.assertEqual((f.code, f.action, f.command), ("files-missing", repair.MANUAL, "sudo dnf install elite"))

    def test_without_gnome_shell_nothing_is_guessed(self):
        self.shell.running = False
        self.assertEqual(self.codes(), ["no-shell:"])
        self.assertEqual(self.repair().results, [])

    def test_report_has_no_home_folder(self):
        with mock.patch.dict(os.environ, {"HOME": "/home/someone"}):
            self.shell.errors_by_uuid["panel@test.example"] = "Error at /home/someone/.local/x.js"
            text = repair.text_report(self.mgr)
        self.assertNotIn("someone", text)
        self.assertIn("~/.local/x.js", text)
        self.assertIn("panel stopped working", text.lower())


if __name__ == "__main__":
    unittest.main()
