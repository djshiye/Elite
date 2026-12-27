import json
import os
import unittest

from helpers import FakeServices, FakeShell, fresh_dirs, install_extension, load_registry, reset_keys

from gi.repository import Gio

from elite import registry
from elite.modules import Manager, ModuleError
from elite.state import State

DOCK = "ubuntu-dock@ubuntu.com"
DASH_TO_DOCK = "dash-to-dock@micxgx.gmail.com"
INDICATORS = "ubuntu-appindicators@ubuntu.com"


class Base(unittest.TestCase):
    shell_running = True
    session_mode = (DOCK, INDICATORS)

    def setUp(self):
        self.root = fresh_dirs()
        self.keys = reset_keys()
        for uuid in ("panel@test.example", "tray@test.example", "mouse@test.example", "windows@test.example",
                     DOCK, DASH_TO_DOCK, INDICATORS):
            install_extension(self.root, uuid)
        self.shell = FakeShell(self.keys, self.root, running=self.shell_running,
                               session_mode=self.session_mode).login()
        self.services = FakeServices()
        self.reg = load_registry()
        self.mgr = Manager(self.reg, shell=self.shell, keys=self.keys, services=self.services)

    def status(self, mid):
        return {s.id: s for s in self.mgr.statuses()}[mid]

    def state(self):
        return State().load()


class Status(Base):
    def test_everything_off_after_install(self):
        st = {s.id: s for s in self.mgr.statuses()}
        self.assertEqual(st["panel"].state, "inactive")
        self.assertTrue(st["panel"].installed)
        self.assertFalse(st["panel"].enabled)
        self.assertEqual(st["panel"].disk_version, "1.0")
        # Everglass-like module: its app installs the extension per user, not done yet.
        self.assertEqual(st["glass"].state, "not-installed")
        self.assertFalse(st["glass"].shadowed)
        self.assertIs(st["mouse"].service_active, False)

    def test_json_shape(self):
        d = self.status("panel").to_dict()
        for key in ("id", "name", "state", "enabled", "installed", "error", "shadowed", "needs_relogin",
                    "clashing", "parts", "has_settings", "version"):
            self.assertIn(key, d)
        json.dumps(d)

    def test_unknown_module(self):
        with self.assertRaisesRegex(ModuleError, "no module called “nope”.*panel"):
            self.mgr.enable("nope")


class EnableDisable(Base):
    def test_enable_turns_off_what_it_replaces_and_disable_restores(self):
        self.keys.enable(DASH_TO_DOCK)
        res = self.mgr.enable("panel")
        self.assertTrue(res.changed)
        self.assertFalse(res.needs_relogin)
        self.assertIn("Turned off ubuntu-dock, which Test Panel replaces.", res.messages)
        self.assertEqual(self.status("panel").state, "active")
        self.assertFalse(self.shell.info(DOCK)["enabled"])        # session-mode extension, now overruled
        self.assertFalse(self.shell.info(DASH_TO_DOCK)["enabled"])
        self.assertEqual(sorted(self.state().replaced["panel"]), sorted([DOCK, DASH_TO_DOCK]))

        res = self.mgr.disable("panel")
        self.assertEqual(res.messages[0], "Test Panel is off.")
        self.assertIn("Turned ubuntu-dock back on.", res.messages)
        self.assertTrue(self.shell.info(DOCK)["enabled"])
        self.assertTrue(self.shell.info(DASH_TO_DOCK)["enabled"])
        self.assertNotIn("panel", self.state().replaced)
        self.assertEqual(self.status("panel").state, "inactive")

    def test_replaced_extension_that_is_off_is_left_alone(self):
        res = self.mgr.enable("panel")      # dash-to-dock installed but never enabled
        self.assertEqual(self.state().replaced["panel"], [DOCK])
        self.mgr.disable("panel")
        self.assertFalse(self.shell.info(DASH_TO_DOCK)["enabled"])
        self.assertTrue(res.changed)

    def test_user_choice_after_enable_is_respected(self):
        self.mgr.enable("panel")
        # The person turns the dock back on themselves, then off again by removing it from both lists.
        self.keys.enable(DOCK)
        self.mgr.disable("panel")
        self.assertTrue(self.shell.info(DOCK)["enabled"])

    def test_shared_replacement_stays_off_while_another_module_needs_it(self):
        data = registry.build_registry(load_registry.__globals__["MODULES"], "51")
        for m in data["modules"]:
            if m["id"] == "windows":
                m["replaces"] = [DOCK]
        reg = registry.from_dict(data)
        mgr = Manager(reg, shell=self.shell, keys=self.keys, services=self.services)
        mgr.enable("panel")
        mgr.enable("windows")                  # dock already off: nothing recorded for windows
        mgr.disable("panel")
        self.assertFalse(self.shell.info(DOCK)["enabled"])
        self.assertEqual(self.state().replaced.get("windows"), [DOCK])
        mgr.disable("windows")
        self.assertTrue(self.shell.info(DOCK)["enabled"])

    def test_enable_twice_reports_already_on(self):
        self.mgr.enable("windows")
        res = self.mgr.enable("windows")
        self.assertFalse(res.changed)
        self.assertEqual(res.messages, ["Test Windows was already on."])

    def test_a_module_in_error_waits_for_login_and_never_says_already_on(self):
        # GNOME 50 and 51 don't run a failed extension again in the same session (review, Orca pass).
        self.mgr.enable("windows")
        self.shell.errors_by_uuid["windows@test.example"] = "TypeError: broken on purpose"
        self.assertEqual(self.status("windows").state, "error")
        res = self.mgr.enable("windows")
        self.assertTrue(res.needs_relogin)
        self.assertEqual(res.messages, ["GNOME can't restart Test Windows while you're logged in. "
                                        "It starts again the next time you log in."])
        self.assertIn("windows@test.example", self.keys.enabled())

    def test_installed_during_this_session_waits_for_login(self):
        self.shell.known.discard("windows@test.example")
        res = self.mgr.enable("windows")
        self.assertTrue(res.needs_relogin)
        self.assertEqual(res.messages, ["Test Windows starts the next time you log in."])
        self.assertIn("windows@test.example", self.keys.enabled())
        st = self.status("windows")
        self.assertEqual(st.state, "waiting-for-login")
        issues = [i for i in self.mgr.health() if i.module_id == "windows"]
        self.assertEqual([i.code for i in issues], ["relogin"])

    def test_already_listed_but_installed_during_this_session_waits_for_login(self):
        # What Everglass's app does at first login: installs its extension and lists it as enabled itself.
        self.shell.known.discard("windows@test.example")
        self.keys.enable("windows@test.example")
        res = self.mgr.enable("windows")
        self.assertTrue(res.needs_relogin)
        self.assertEqual(res.messages, ["Test Windows starts the next time you log in."])
        self.assertEqual(self.status("windows").state, "waiting-for-login")

    def test_global_extensions_switch_is_turned_back_on(self):
        self.keys.set_user_extensions_enabled(False)
        self.assertIn("extensions-off", [i.code for i in self.mgr.health()])
        res = self.mgr.enable("windows")
        self.assertIn("Switched extensions back on in GNOME (they were all off).", res.messages)
        self.assertTrue(self.keys.user_extensions_enabled())

    def test_service_follows_the_module(self):
        self.mgr.enable("mouse")
        self.assertEqual(self.services.units["test-mouse.service"], {"enabled": "enabled", "active": True})
        self.assertTrue(self.status("mouse").service_active)
        self.services.units["test-mouse.service"]["active"] = False
        self.assertIn("service-stopped", [i.code for i in self.mgr.health()])
        self.mgr.disable("mouse")
        self.assertEqual(self.services.units["test-mouse.service"], {"enabled": "disabled", "active": False})

    def test_missing_service_is_a_clear_error(self):
        del self.services.units["test-mouse.service"]
        with self.assertRaisesRegex(ModuleError, "Test Mouse's background service could not start"):
            self.mgr.enable("mouse")

    def test_not_installed(self):
        with self.assertRaisesRegex(ModuleError, "Test Glass isn't set up yet"):
            self.mgr.enable("glass")
        reg = load_registry()
        import shutil
        shutil.rmtree(self.root / "sysdata" / "gnome-shell" / "extensions" / "windows@test.example")
        self.shell.login()
        with self.assertRaisesRegex(ModuleError, "Test Windows isn't installed yet. Elite installs it from "
                                                 "extensions.gnome.org"):
            Manager(reg, shell=self.shell, keys=self.keys, services=self.services).enable("windows")
        shutil.rmtree(self.root / "sysdata" / "gnome-shell" / "extensions" / "panel@test.example")
        self.shell.login()
        with self.assertRaisesRegex(ModuleError, "Test Panel isn't installed. Reinstall Elite"):
            Manager(reg, shell=self.shell, keys=self.keys, services=self.services).enable("panel")


class Offline(Base):
    """No GNOME Shell running (a terminal over SSH, or before login): only the keys are changed."""
    shell_running = False

    def test_enable_writes_keys_and_waits_for_login(self):
        res = self.mgr.enable("panel")
        self.assertTrue(res.needs_relogin)
        self.assertIn("Test Panel will start when you log in to GNOME.", res.messages)
        self.assertTrue(self.keys.is_enabled("panel@test.example"))
        # The session-mode dock may be on: installed and not disabled, so it is turned off and remembered.
        self.assertIn(DOCK, self.keys.disabled())
        self.assertEqual(self.status("panel").state, "unknown")
        self.assertTrue(self.status("panel").enabled)
        self.assertIn("no-shell", [i.code for i in self.mgr.health()])
        self.mgr.disable("panel")
        self.assertNotIn(DOCK, self.keys.disabled())
        self.assertFalse(self.keys.is_enabled("panel@test.example"))


class Problems(Base):
    def test_error_state_with_message(self):
        self.mgr.enable("windows")
        self.shell.errors_by_uuid["windows@test.example"] = "TypeError: x is undefined"
        st = self.status("windows")
        self.assertEqual(st.state, "error")
        self.assertEqual(st.error, "TypeError: x is undefined")
        msgs = [i.message for i in self.mgr.health() if i.code == "error"]
        self.assertEqual(msgs, ["Test Windows failed to start: TypeError: x is undefined"])

    def test_one_that_failed_waits_for_a_login_once_another_version_is_there(self):
        from elite import cli
        self.mgr.enable("windows")
        self.shell.errors_by_uuid["windows@test.example"] = "TypeError: x is undefined"
        self.assertFalse(self.status("windows").needs_relogin)
        install_extension(self.root, "windows@test.example", "0.9")           # an update, or going back (elite.undo)
        st = self.status("windows")
        self.assertEqual((st.state, st.needs_relogin), ("error", True))
        self.assertEqual((st.loaded_version, st.disk_version), ("1.0", "0.9"))
        self.assertEqual(cli._state_word(st), "On at next login")
        self.assertEqual([i.message for i in self.mgr.health() if i.module_id == "windows"],
                         ["Test Windows 0.9 is installed. Log out and back in to finish."])

    def test_out_of_date(self):
        self.shell.out_of_date.add("windows@test.example")
        self.assertEqual(self.status("windows").state, "out-of-date")
        self.assertIn("out-of-date", [i.code for i in self.mgr.health()])

    def test_user_copy_shadows_elite_and_can_be_trashed(self):
        install_extension(self.root, "panel@test.example", "0.9", user=True)
        self.shell.login()
        st = self.status("panel")
        self.assertTrue(st.shadowed)
        self.assertIn("shadowed", [i.code for i in self.mgr.health()])
        res = self.mgr.remove_user_copy("panel")
        self.assertTrue(res.needs_relogin)
        self.assertFalse((self.root / "data" / "gnome-shell" / "extensions" / "panel@test.example").exists())
        self.assertFalse(self.status("panel").shadowed)

    def test_app_installed_extension_is_not_a_stray_copy(self):
        install_extension(self.root, "glass@test.example", "1.7.14", user=True)
        self.shell.login()
        st = self.status("glass")
        self.assertFalse(st.shadowed)
        self.assertTrue(st.installed)
        self.assertEqual(st.disk_version, "1.7.14")
        self.mgr.enable("glass")
        self.assertEqual(self.status("glass").state, "active")
        self.assertNotIn("shadowed", [i.code for i in self.mgr.health()])

    def test_update_needs_relogin(self):
        self.mgr.enable("windows")
        install_extension(self.root, "windows@test.example", "2.0")   # package updated on disk
        st = self.status("windows")
        self.assertTrue(st.needs_relogin)
        self.assertEqual((st.loaded_version, st.disk_version), ("1.0", "2.0"))
        # What is installed now, not the version this Elite was built with.
        self.assertEqual(st.installed_version, "2.0")
        self.assertNotEqual(st.version, "2.0")
        self.assertEqual(st.to_dict()["installed_version"], "2.0")
        self.assertIn("Test Windows 2.0 is installed. Log out and back in to finish.",
                      [i.message for i in self.mgr.health()])

    def test_clash_reported(self):
        self.mgr.enable("panel")
        self.keys.enable(DOCK)   # turned back on behind Elite's back
        st = self.status("panel")
        self.assertEqual(st.clashing, [DOCK])
        self.assertIn("clash", [i.code for i in self.mgr.health()])

    def test_gnome_version_checks(self):
        self.shell.version = "52.alpha"
        self.assertIn("unsupported-gnome", [i.code for i in self.mgr.health()])
        self.shell.version = "50.3"   # support ended 2026-12-19
        self.assertIn("unsupported-gnome", [i.code for i in self.mgr.health()])
        self.shell.version = "51.2"
        codes = [i.code for i in self.mgr.health()]
        self.assertNotIn("wrong-build", codes)
        self.assertNotIn("unsupported-gnome", codes)


class SettingsAndReset(Base):
    def test_open_extension_prefs(self):
        self.mgr.open_settings("panel", parent_window="wayland:abc")
        self.assertEqual(self.shell.opened, [("panel@test.example", "wayland:abc")])

    def test_no_settings(self):
        with self.assertRaisesRegex(ModuleError, "has no settings to open"):
            self.mgr.open_settings("tray")

    def test_missing_app(self):
        with self.assertRaisesRegex(ModuleError, "Test Mouse's app isn't installed"):
            self.mgr.open_settings("mouse")

    def test_prefs_need_gnome(self):
        self.shell.running = False
        with self.assertRaisesRegex(ModuleError, "Log in to GNOME"):
            self.mgr.open_settings("panel")

    def test_reset_goes_back_to_elite_defaults(self):
        s = Gio.Settings.new("org.gnome.shell.extensions.elite-test")
        self.assertEqual(s.get_int("panel-size"), 48)        # Dino's value, from the schema override
        s.set_int("panel-size", 99)
        s.set_string("panel-position", "TOP")
        s.get_child("advanced").set_boolean("animate", False)
        res = self.mgr.reset("panel")
        self.assertEqual(res.messages, ["Test Panel is back to Elite's settings."])
        self.assertEqual(s.get_int("panel-size"), 48)
        self.assertEqual(s.get_string("panel-position"), "BOTTOM")
        self.assertTrue(s.get_child("advanced").get_boolean("animate"))
        self.assertIsNone(s.get_user_value("panel-size"))

    def test_reset_files_keeps_a_backup(self):
        dest = self.root / "config" / "test-glass" / "settings.json"
        res = self.mgr.reset("glass")
        self.assertIn("Reset with --files", res.messages[0])
        self.assertFalse(dest.exists())
        dest.parent.mkdir(parents=True)
        dest.write_text('{"blur": 99}\n')
        res = self.mgr.reset("glass", files=True)
        self.assertEqual(dest.read_text(), '{"blur": 12}\n')
        backups = list(dest.parent.glob("settings.json.elite-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), '{"blur": 99}\n')
        self.assertTrue(res.changed)

    def test_reset_refuses_links(self):
        dest = self.root / "config" / "test-glass" / "settings.json"
        dest.parent.mkdir(parents=True)
        target = self.root / "elsewhere.json"
        target.write_text("{}")
        dest.symlink_to(target)
        with self.assertRaisesRegex(ModuleError, "it is a link"):
            self.mgr.reset("glass", files=True)
        self.assertEqual(target.read_text(), "{}")


class Watch(Base):
    def test_state_changes_map_to_modules(self):
        seen = []
        handles = self.mgr.watch(seen.append)
        self.shell.subscribers[0]("panel@test.example", {})
        self.shell.subscribers[0](DOCK, {})
        self.shell.subscribers[0]("other@example.org", {})
        self.assertEqual(seen, ["panel", "panel"])
        self.keys.enable("x@y")
        self.assertIn(None, seen)
        self.mgr.unwatch(handles)


if __name__ == "__main__":
    unittest.main()


class InstalledRelease(unittest.TestCase):
    """The version shown is the release installed now, never an extensions.gnome.org upload counter."""

    def mod(self, origin="own", version="1.0", mid="mod"):
        return type("M", (), {"origin": origin, "version": version, "id": mid})()

    def test_rules(self):
        from unittest import mock

        from elite import modules
        with mock.patch.object(modules, "package_version", return_value=None):
            self.assertEqual(modules._release(self.mod(), {"version-name": "2.1.0", "version": 7}), "2.1.0")
            self.assertEqual(modules._release(self.mod(), {"version": 7}), "7")
            # Dash to Panel and Just Perfection number their releases as the site counts uploads.
            self.assertEqual(modules._release(self.mod("third-party", "v74"), {"version": 68}), "68")
            self.assertEqual(modules._release(self.mod("third-party", "38.0"), {"version": 38}), "38")
            # Deja Window (a commit pin) and Extension List (51.1): the counter isn't a release number.
            self.assertIsNone(modules._release(self.mod("third-party", "e21a9b7df8cc"), {"version": 1}))
            self.assertIsNone(modules._release(self.mod("third-party", ""), {"version": 30}))
        with mock.patch.object(modules, "package_version", return_value="0.1.2"):
            # Dino's modules: their package says (SoundMix writes no version-name).
            self.assertEqual(modules._release(self.mod(), {"version": 1}), "0.1.2")
            self.assertIsNone(modules._release(self.mod("third-party", "e21a9b7df8cc"), {"version": 1}))

    def test_removal_command_names_the_package_a_file_came_with(self):
        from pathlib import Path
        from unittest import mock

        from elite import modules
        for tool, line, want in (
                ("pacman", "gnome-shell-extension-dash-to-panel", "sudo pacman -R gnome-shell-extension-dash-to-panel"),
                ("dpkg-query", "gnome-shell-extension-x: /usr/share/x", "sudo apt remove gnome-shell-extension-x"),
                ("rpm", "gnome-shell-extension-x", "sudo dnf remove gnome-shell-extension-x"),
                ("rpm", "file /usr/share/x is not owned by any package", ""),
                ("dpkg-query", "one, two: /usr/share/x", ""),
                ("pacman", "", "")):
            said = {f"/usr/bin/{tool}": [line] if line else []}
            asked = []
            modules._owner_cache.clear()
            with self.subTest(tool=tool, line=line), \
                    mock.patch.object(modules.os, "access", lambda p, _mode, said=said: p in said), \
                    mock.patch.object(modules, "_run_lines",
                                      lambda argv, said=said, asked=asked: asked.append(argv) or said[argv[0]]):
                self.assertEqual(modules.removal_command(Path("/usr/share/x")), want)
                modules.removal_command(Path("/usr/share/x"))
                self.assertEqual(len(asked), 1)                       # the app asks at every refresh
        modules._owner_cache.clear()

    def test_package_versions_read_each_package_manager_once(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from elite import modules
        calls = []

        def run(argv, **_kw):
            calls.append(argv)
            out = {"dpkg-query": "soundmix installed 1:0.1.2-1+gnome51\nspawn config-files 1.8.0-1\n",
                   "rpm": "soundmix 0.1.2\npackage spawn is not installed\n"}[os.path.basename(argv[0])]
            return mock.Mock(returncode=0, stdout=out)
        no_pacman = Path(tempfile.mkdtemp()) / "none"
        for tool in ("dpkg-query", "rpm"):
            modules._pkg_cache.clear()
            calls.clear()
            with mock.patch.object(modules, "_PACMAN_LOCAL", no_pacman), \
                    mock.patch.object(modules.os, "access", side_effect=lambda p, _m, tool=tool: p.endswith(tool)), \
                    mock.patch.object(modules.subprocess, "run", side_effect=run):
                got = modules.package_versions(["soundmix", "spawn", "../x"])
                self.assertEqual(got, {"soundmix": "0.1.2", "spawn": None}, tool)
                self.assertEqual(modules.package_version("soundmix"), "0.1.2")      # cached: no second run
            self.assertEqual(len(calls), 1, tool)
        # pacman: read from its local database, no program started.
        local = Path(tempfile.mkdtemp())
        (local / "spawn-1:1.8.3-1").mkdir()
        (local / "spawn-1:1.8.3-1" / "desc").write_text("%NAME%\nspawn\n\n%VERSION%\n1:1.8.3-1\n")
        (local / "spawn-extra-2.0-1").mkdir()
        (local / "spawn-extra-2.0-1" / "desc").write_text("%NAME%\nspawn-extra\n\n%VERSION%\n2.0-1\n")
        modules._pkg_cache.clear()
        with mock.patch.object(modules, "_PACMAN_LOCAL", local), \
                mock.patch.object(modules.subprocess, "run", side_effect=AssertionError("no program")):
            self.assertEqual(modules.package_versions(["spawn", "soundmix"]), {"spawn": "1.8.3", "soundmix": None})
            # A renamed package counts for its module. The old name can stay beside it, as an empty package.
            for name, version, called in (("fedora-glass", "1.9.2-1", "fedora-glass"),
                                          ("everglass", "2.0.1-1", "everglass"),
                                          ("fedora-glass", "2.0.0-1", "everglass")):
                (local / f"{name}-{version}").mkdir()
                (local / f"{name}-{version}" / "desc").write_text(f"%NAME%\n{name}\n\n%VERSION%\n{version}\n")
                modules._pkg_cache.clear()
                self.assertEqual(modules.package_name("fedora-glass"), called)
                self.assertEqual(modules.package_versions(["fedora-glass"]),
                                 {"fedora-glass": "2.0.1" if called == "everglass" else "1.9.2"})
        # An empty pacman folder on Ubuntu or Fedora (pacman is packaged there) must not hide dpkg or rpm.
        empty = Path(tempfile.mkdtemp())
        modules._pkg_cache.clear()
        calls.clear()
        with mock.patch.object(modules, "_PACMAN_LOCAL", empty), \
                mock.patch.object(modules.os, "access", side_effect=lambda p, _m: p.endswith("dpkg-query")), \
                mock.patch.object(modules.subprocess, "run", side_effect=run):
            self.assertEqual(modules.package_versions(["soundmix", "spawn"]), {"soundmix": "0.1.2", "spawn": None})
        self.assertEqual(len(calls), 1)
        modules._pkg_cache.clear()
