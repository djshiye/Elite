import json
import os
import shutil
import stat
import sys
import types
import unittest
from unittest import mock

from helpers import FakeServices, FakeShell, fresh_dirs, install_extension, load_registry, reset_keys

import elite
from elite import setup, takeover
from elite.modules import Manager, ModuleError
from elite.state import State

DOCK = "ubuntu-dock@ubuntu.com"


class Setup(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.keys = reset_keys()
        for uuid in ("panel@test.example", "tray@test.example", "mouse@test.example", "windows@test.example", DOCK):
            install_extension(self.root, uuid)
        self.shell = FakeShell(self.keys, self.root, session_mode=(DOCK,)).login()
        self.services = FakeServices()
        self.mgr = Manager(load_registry(), shell=self.shell, keys=self.keys, services=self.services)
        self.commands = []
        # A stand-in for the packaging part's elite.defaults, recording what setup asks of it.
        self.defaults_calls = []
        fake = types.ModuleType("elite.defaults")
        fake.apply_relocatable = lambda m: self.defaults_calls.append(("relocatable", m.id))
        fake.install_files = lambda m: self.defaults_calls.append(("files", m.id))
        self._saved = sys.modules.get("elite.defaults")
        sys.modules["elite.defaults"] = fake
        # `from . import defaults` reads the package attribute before sys.modules, and once another
        # test has imported the real elite.defaults that attribute is the real module.
        patcher = mock.patch.object(elite, "defaults", fake, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        if self._saved is None:
            sys.modules.pop("elite.defaults", None)
        else:
            sys.modules["elite.defaults"] = self._saved

    def fake_apply(self, argv):
        """What `fedora-glass apply` does: install the app's extension in the home folder."""
        self.commands.append(tuple(argv))
        install_extension(self.root, "glass@test.example", "1.7.14", user=True)
        self.shell.login()

    def run_setup(self, **kw):
        return setup.run_setup(self.mgr, run_command=self.fake_apply, **kw)

    def test_first_login_sets_everything_up_in_order(self):
        report = self.run_setup()
        self.assertTrue(report.ok, report.to_dict())
        ids = [m.module_id for m in report.modules]
        self.assertEqual(ids, ["glass", "mouse", "panel", "tray", "windows"])
        self.assertEqual(self.commands, [("/usr/bin/true", "apply")])
        self.assertEqual(self.defaults_calls, [("files", "glass"), ("relocatable", "panel")])
        st = {s.id: s for s in self.mgr.statuses()}
        for mid in ("glass", "mouse", "panel", "tray"):
            self.assertEqual(st[mid].state, "active", mid)
        self.assertEqual(st["windows"].state, "inactive")          # enabled_by_default: false
        self.assertFalse(self.shell.info(DOCK)["enabled"])          # replaced by the panel
        state = State().load()
        self.assertEqual(sorted(state.set_up), ids)
        self.assertEqual(state.replaced, {"panel": [DOCK]})

    def test_second_login_does_nothing(self):
        self.run_setup()
        report = self.run_setup()
        self.assertEqual(report.modules, [])

    def test_a_module_turned_off_stays_off(self):
        self.run_setup()
        self.mgr.disable("tray")
        self.run_setup()
        self.assertFalse(self.mgr.status("tray").enabled)

    def test_new_module_in_an_update_is_set_up_once(self):
        self.run_setup()
        with State.locked() as st:
            del st.set_up["windows"]
        report = self.run_setup()
        self.assertEqual([m.module_id for m in report.modules], ["windows"])

    def test_failures_retry_then_stop(self):
        def broken(argv):
            raise ModuleError("/usr/bin/true failed: no display")
        for attempt in range(1, 4):
            report = setup.run_setup(self.mgr, run_command=broken, only=["glass"])
            self.assertFalse(report.ok)
            self.assertEqual(State().load().failed["glass"]["attempts"], attempt)
        report = setup.run_setup(self.mgr, run_command=broken, only=["glass"])
        self.assertTrue(report.modules[0].skipped)
        report = self.run_setup(force=True, only=["glass"])
        self.assertTrue(report.ok)
        self.assertNotIn("glass", State().load().failed)

    def test_undo(self):
        self.run_setup()
        report = setup.undo(self.mgr)
        self.assertTrue(report.ok)
        self.assertTrue(self.shell.info(DOCK)["enabled"])
        self.assertFalse(self.mgr.status("panel").enabled)
        self.assertTrue(all("undone_at" in rec for rec in State().load().set_up.values()))
        # The login autostart runs setup again: what was undone stays undone.
        self.assertEqual(self.run_setup().modules, [])
        self.assertFalse(self.mgr.status("panel").enabled)
        # Asked for by name, setup does it all again.
        self.assertTrue(self.run_setup(force=True).ok)
        self.assertTrue(self.mgr.status("panel").enabled)

    WIN = "windows@test.example"

    def removed_and_installed_again(self):
        """The package's own file for a first install, an hour from now (records are to the second)."""
        stamp = self.root / "installed"
        stamp.touch()
        later = stamp.stat().st_mtime + 3600
        os.utime(stamp, (later, later))
        patcher = mock.patch.object(setup, "INSTALLED", stamp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def community(self):
        """The window module as extensions.gnome.org's: not there until setup installs it."""
        shutil.rmtree(self.root / "sysdata/gnome-shell/extensions" / self.WIN)
        self.shell.login()

    def on(self):
        return {s.id for s in self.mgr.statuses() if s.enabled}

    def test_installing_elite_again_sets_up_again_and_keeps_your_choices(self):
        self.run_setup()
        self.mgr.disable("tray")
        self.mgr.enable("windows")
        self.assertEqual(self.run_setup().modules, [])                # an update: nothing to do
        self.commands.clear()
        self.removed_and_installed_again()
        self.assertEqual(len(setup.pending(self.mgr)), 5)
        self.assertEqual(len(self.run_setup().modules), 5)
        self.assertEqual(self.on(), {"glass", "mouse", "panel", "windows"})
        self.assertEqual(self.commands, [("/usr/bin/true", "apply")])  # the glass look, gone with its package
        with mock.patch.object(setup, "now_iso", lambda: "2099-01-01T00:00:00+00:00"):
            self.run_setup()
        self.assertEqual(self.run_setup().modules, [])                # once

    def test_giving_up_ends_with_a_new_install(self):
        with State.locked() as st:
            st.failed["panel"] = {"attempts": 3, "at": "2026-01-01T00:00:00+00:00", "declined": True}
        self.assertTrue([m for m in self.run_setup().modules if m.skipped])
        self.assertNotIn("panel", setup.pending(self.mgr))
        self.removed_and_installed_again()
        self.assertIn("panel", setup.pending(self.mgr))
        self.assertFalse([m for m in self.run_setup().modules if m.skipped])
        self.assertIn("panel", self.on())

    def test_leave_takes_away_what_elite_installed_and_a_new_install_brings_it_back(self):
        self.community()
        self.run_setup()
        self.mgr.enable("windows")
        self.mgr.disable("tray")
        folder = self.root / "data/gnome-shell/extensions" / self.WIN
        self.assertEqual(setup.community_copies(self.mgr), [("windows", "Test Windows", "elite")])
        report = setup.leave(self.mgr)
        self.assertTrue(report.ok, report.to_dict())
        self.assertFalse(folder.exists())
        self.assertEqual(self.on(), set())
        self.assertTrue(self.shell.info(DOCK)["enabled"])
        self.assertTrue(setup.leave(self.mgr).ok)                    # twice changes nothing
        self.assertEqual(self.run_setup().modules, [])                # Elite still there: stays off
        self.removed_and_installed_again()
        self.run_setup()
        self.assertEqual(self.on(), {"glass", "mouse", "panel", "windows"})
        self.assertTrue(folder.exists())
        self.assertEqual(State().load().left["on"], [])

    def test_leave_keeps_what_you_had_before_elite(self):
        self.community()
        folder = install_extension(self.root, self.WIN, user=True)
        self.shell.login()
        self.keys.enable(self.WIN)
        self.run_setup()
        asked = []
        report = setup.leave(self.mgr, ask=lambda names: asked.append(names) or True)
        self.assertEqual((asked, folder.exists(), self.on()), ([], True, {"windows"}))
        self.assertIn("Test Windows stays, as you had it.", [msg for m in report.modules for msg in m.messages])

    def test_leaving_twice_forgets_nothing(self):
        folder = install_extension(self.root, self.WIN, user=True)
        self.shell.login()
        self.keys.enable(self.WIN)
        self.run_setup()
        self.mgr.disable("tray")
        was_on = self.on()
        setup.leave(self.mgr)
        setup.leave(self.mgr)                                        # the first removal didn't work out
        self.assertEqual((folder.exists(), self.on()), (True, {"windows"}))
        self.removed_and_installed_again()
        self.run_setup()
        self.assertEqual(self.on(), was_on)

    def test_a_removal_that_failed_is_turned_back(self):
        self.community()
        self.run_setup()
        self.mgr.enable("windows")
        self.mgr.disable("tray")
        was_on = self.on()
        setup.leave(self.mgr)
        self.assertTrue(self.run_setup(force=True).ok)               # as install.sh does then
        self.assertEqual(self.on(), was_on)
        self.run_setup(force=True, only=["tray"])                    # asked for by name
        self.assertIn("tray", self.on())

    def test_what_you_switched_after_an_undo_counts(self):
        self.run_setup()
        setup.undo(self.mgr)
        self.mgr.enable("tray")
        self.mgr.disable("tray")
        self.removed_and_installed_again()
        self.run_setup()
        self.assertNotIn("tray", self.on())
        self.assertIn("panel", self.on())

    def test_a_copy_you_installed_after_leaving_is_not_taken_away_unasked(self):
        self.community()
        self.run_setup()
        setup.leave(self.mgr)
        folder = install_extension(self.root, self.WIN, user=True)
        self.shell.login()
        self.removed_and_installed_again()
        self.run_setup()
        setup.leave(self.mgr)
        self.assertTrue(folder.exists())

    def test_leave_asks_where_nothing_says_whose_it_is(self):
        for answer in (None, False, True):
            with self.subTest(answer=answer):
                self.setUp()
                self.community()
                self.run_setup()
                self.mgr.enable("windows")
                with State.locked() as st:
                    del st.set_up["windows"]["from"]                 # as Elite 0.5 wrote it
                setup.leave(self.mgr, ask=None if answer is None else lambda names, a=answer: a)
                there = (self.root / "data/gnome-shell/extensions" / self.WIN).exists()
                self.assertEqual((there, self.on()), (not answer, set() if answer else {"windows"}))

    def test_leave_without_gnome_running(self):
        self.community()
        self.run_setup()
        self.shell.running = False
        real = self.root / "somewhere"
        folder = self.root / "data/gnome-shell/extensions" / self.WIN
        folder.rename(real)
        folder.symlink_to(real)
        self.assertTrue(setup.leave(self.mgr).ok)
        self.assertFalse(os.path.lexists(folder))
        self.assertTrue((real / "metadata.json").exists())           # a link goes, never what it points to

    def test_what_you_had_before_elite_is_kept(self):
        # Before Elite: the window module on (Elite's default is off), the panel and the glass off.
        self.keys.enable("windows@test.example")
        self.keys.disable("panel@test.example")
        self.keys.disable("glass@test.example")
        report = self.run_setup()
        self.assertTrue(report.ok, report.to_dict())
        st = {s.id: s for s in self.mgr.statuses()}
        self.assertEqual(st["windows"].state, "active")
        self.assertFalse(st["panel"].enabled)
        self.assertFalse(st["glass"].enabled)
        self.assertEqual(self.commands, [])                          # the glass look is not put on
        self.assertTrue(self.shell.info(DOCK)["enabled"])           # nothing replaced by an off panel
        self.assertIn("Test Panel stays off, as you had it.", [msg for m in report.modules for msg in m.messages])
        self.assertEqual(sorted(State().load().set_up), ["glass", "mouse", "panel", "tray", "windows"])
        # Defaults still fill what is empty, as for anyone.
        self.assertEqual(self.defaults_calls, [("files", "glass"), ("relocatable", "panel")])

    def test_a_separate_copy_that_was_off_stays_off(self):
        with State.locked() as st:
            st.taken_over["tray"] = [{"uuid": "tray@test.example", "from": "x", "backup": "y", "at": "z"}]
        self.run_setup()
        self.assertFalse(self.mgr.status("tray").enabled)
        self.assertTrue(self.mgr.status("mouse").enabled)

    def drop_system_copy(self, uuid):
        """What upgrading to Elite 0.2.0 does: its package no longer ships third-party extensions."""
        shutil.rmtree(self.root / "sysdata" / "gnome-shell" / "extensions" / uuid)
        self.shell.login()

    def test_missing_third_party_module_comes_from_gnome_extensions(self):
        self.keys.enable("windows@test.example")
        self.drop_system_copy("windows@test.example")
        report = self.run_setup(force=True, only=["windows"])
        self.assertTrue(report.ok, report.to_dict())
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])
        self.assertTrue((self.root / "data/gnome-shell/extensions/windows@test.example/metadata.json").is_file())
        self.assertEqual(self.mgr.status("windows").state, "active")
        # Its home-folder copy is Elite's, never a stray one to take over.
        self.assertFalse(self.mgr.status("windows").shadowed)
        self.assertEqual(takeover.separate_copies(self.mgr.registry), [])
        self.assertNotIn("shadowed", [i.code for i in self.mgr.health()])
        # Own modules never go through extensions.gnome.org.
        self.drop_system_copy("tray@test.example")
        self.run_setup(force=True, only=["tray"])
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])

    def test_cancelled_install_is_not_asked_again(self):
        self.drop_system_copy("windows@test.example")
        self.shell.remote_answer = "cancelled"
        report = self.run_setup()
        self.assertFalse(report.ok)
        windows = next(m for m in report.modules if m.module_id == "windows")
        self.assertIn("You chose not to install Test Windows", windows.errors[0])
        state = State().load()
        self.assertNotIn("windows", state.set_up)
        self.assertTrue(state.failed["windows"]["declined"])
        # The person said no: the next login doesn't ask again.
        self.shell.remote_answer = "successful"
        skipped = self.run_setup().modules
        self.assertEqual([(m.module_id, m.skipped) for m in skipped], [("windows", True)])
        self.assertIn("as you chose", skipped[0].messages[0])
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])     # asked once
        # Asked for by name, it is installed.
        self.assertTrue(self.run_setup(force=True, only=["windows"]).ok)
        self.assertTrue(self.mgr.status("windows").installed)

    def test_offline_install_is_not_counted_as_an_attempt(self):
        self.drop_system_copy("windows@test.example")
        self.shell.remote_error = True
        for _ in range(setup.MAX_ATTEMPTS + 1):
            report = self.run_setup()
            self.assertFalse(report.ok)
            windows = next(m for m in report.modules if m.module_id == "windows")
            # Plain words; the D-Bus error only in the log.
            self.assertEqual(windows.errors[0], "Couldn’t reach extensions.gnome.org to install Test Windows. "
                                                "Elite tries again at your next login.")
            self.assertEqual(windows.reason, "offline")
        self.assertEqual(State().load().failed["windows"]["attempts"], 0)
        self.shell.remote_error = False
        self.assertTrue(self.run_setup().ok)
        self.assertTrue(self.mgr.status("windows").installed)

    def test_a_dconf_failure_keeps_the_other_modules_results(self):
        import subprocess
        def boom(m):
            if m.id == "panel":
                raise subprocess.CalledProcessError(1, ["dconf", "load"])
            self.defaults_calls.append(("relocatable", m.id))
        sys.modules["elite.defaults"].apply_relocatable = boom
        report = self.run_setup()
        self.assertFalse(report.ok)
        state = State().load()
        self.assertIn("tray", state.set_up)
        self.assertNotIn("panel", state.set_up)
        self.assertEqual(state.failed["panel"]["attempts"], 1)

    def test_upgrade_from_older_elite_installs_and_keeps_off(self):
        # Set up by Elite 0.1.6 with the extension turned on, then off; the 0.2.0 upgrade took its system copy.
        self.keys.enable("windows@test.example")
        self.run_setup()
        self.mgr.disable("windows")
        with State.locked() as st:
            for rec in st.set_up.values():
                rec["elite_version"] = "0.1.6"
        self.drop_system_copy("windows@test.example")
        report = self.run_setup()
        self.assertTrue(report.ok, report.to_dict())
        self.assertEqual([m.module_id for m in report.modules], ["windows"])
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])
        self.assertFalse(self.mgr.status("windows").enabled)             # off, as the person had it

    def upgrade_that_lost_a_module(self, *, shells=("50", "51"), on=True):
        """The PC of 2026-12-21: Elite 0.1 took over the person's own copy, the 0.2 upgrade took Elite's
        copy away, and GNOME never ran `elite setup`, so nothing was ever recorded as set up."""
        uuid = "windows@test.example"
        own = install_extension(self.root, uuid, "46", user=True)
        meta = json.loads((own / "metadata.json").read_text())
        (own / "metadata.json").write_text(json.dumps(meta | {"shell-version": list(shells)}))
        backup = self.root / "data/elite/backup/20261211-161028" / uuid
        backup.parent.mkdir(parents=True)
        own.rename(backup)
        (self.keys.enable if on else self.keys.disable)(uuid)
        with State.locked() as st:
            st.taken_over["windows"] = [{"uuid": uuid, "from": str(own), "backup": str(backup), "version": "46",
                                         "elite_version": "51.1", "at": "2026-12-11T16:10:28+00:00", "seen": True}]
        self.drop_system_copy(uuid)
        self.assertFalse(self.mgr.status("windows").installed)
        return uuid, own, backup

    def login(self):
        """A login: elite-takeover.service, then GNOME Shell, then the autostart entry."""
        takeover.take_over(self.mgr.registry)
        back = takeover.bring_back(self.mgr.registry)
        self.shell.login()
        return back, self.run_setup()

    def test_upgrade_puts_the_persons_own_copy_back_without_asking(self):
        for before in ({}, {"elite_version": "0.1.6", "at": "x"}):       # setup never ran, or ran under 0.1
            with self.subTest(before=before):
                self.setUp()
                uuid, own, backup = self.upgrade_that_lost_a_module()
                if before:
                    with State.locked() as st:
                        st.set_up["windows"] = before
                self.shell.remote_error = True                            # and offline too
                back, report = self.login()
                self.assertEqual([b["module_id"] for b in back.brought_back], ["windows"])
                self.assertTrue(report.ok, report.to_dict())
                self.assertTrue((own / "metadata.json").is_file())
                self.assertFalse(backup.exists())
                self.assertEqual(self.mgr.status("windows").state, "active")
                self.assertEqual(self.shell.remote_installs, [])
                # Removed by the person later: neither step brings it back.
                shutil.rmtree(own)
                back, report = self.login()
                self.assertEqual((back.brought_back, self.shell.remote_installs), ([], []))

    def test_upgrade_keeps_an_own_copy_that_was_off_turned_off(self):
        self.upgrade_that_lost_a_module(on=False)
        back, report = self.login()
        self.assertEqual(len(back.brought_back), 1)
        self.assertTrue(report.ok, report.to_dict())
        self.assertFalse(self.mgr.status("windows").enabled)

    def test_upgrade_with_a_copy_for_another_gnome_installs_a_current_one(self):
        uuid, _, backup = self.upgrade_that_lost_a_module(shells=("48",))
        back, report = self.login()
        self.assertEqual(back.brought_back, [])
        self.assertTrue(backup.is_dir())
        self.assertTrue(report.ok, report.to_dict())
        self.assertEqual(self.shell.remote_installs, [uuid])
        self.assertEqual(self.mgr.status("windows").state, "active")

    def test_a_reinstalled_or_declined_module_is_not_brought_back(self):
        _, own, backup = self.upgrade_that_lost_a_module()
        with State.locked() as st:
            st.failed["windows"] = {"attempts": 3, "declined": True}
        self.assertEqual(takeover.bring_back(self.mgr.registry).brought_back, [])
        with State.locked() as st:
            st.failed.clear()
        install_extension(self.root, "windows@test.example", "47", user=True)    # Install pressed in the app
        self.assertEqual(takeover.bring_back(self.mgr.registry).brought_back, [])
        self.assertEqual(json.loads((own / "metadata.json").read_text())["version-name"], "47")
        self.assertTrue(backup.is_dir())

    def test_one_the_person_removed_after_0_2_0_stays_removed(self):
        self.drop_system_copy("windows@test.example")
        self.run_setup()
        shutil.rmtree(self.root / "data" / "gnome-shell" / "extensions" / "windows@test.example")
        self.shell.login()
        report = self.run_setup()
        self.assertEqual(report.modules, [])
        self.assertEqual(self.shell.remote_installs, ["windows@test.example"])

    def test_force_sets_up_again_whatever_was_before(self):
        self.keys.disable("panel@test.example")
        self.run_setup(force=True, only=["panel"])
        self.assertTrue(self.mgr.status("panel").enabled)

    def test_works_without_the_defaults_part(self):
        sys.modules.pop("elite.defaults", None)
        with mock.patch.dict(sys.modules, {"elite.defaults": None}):
            report = self.run_setup()
        self.assertTrue(report.ok)


class CommandChecks(unittest.TestCase):
    def test_real_system_program_is_accepted(self):
        setup.check_command(["/usr/bin/env", "true"])

    def test_refusals(self):
        for argv, why in ((["/tmp/x"], "not under /usr"), (["/usr/../tmp/x"], "not under /usr"),
                          (["/usr/bin/definitely-not-here"], "not installed"), (["/usr/bin"], "not a program")):
            with self.assertRaisesRegex(ModuleError, why):
                setup.check_command(argv)

    def test_user_owned_or_writable_program_is_refused(self):
        real = os.stat("/usr/bin/env")
        fake = os.stat_result((real.st_mode | stat.S_IWOTH,) + tuple(real)[1:])
        with mock.patch("elite.setup.os.stat", return_value=fake):
            with self.assertRaisesRegex(ModuleError, "not a protected system file"):
                setup.check_command(["/usr/bin/env"])
        fake = os.stat_result(tuple(real)[:4] + (1000,) + tuple(real)[5:])
        with mock.patch("elite.setup.os.stat", return_value=fake):
            with self.assertRaisesRegex(ModuleError, "not a protected system file"):
                setup.check_command(["/usr/bin/env"])

    def test_command_failure_is_reported(self):
        with self.assertRaisesRegex(ModuleError, "/usr/bin/false failed"):
            setup._run_command(("/usr/bin/false",))
        setup._run_command(("/usr/bin/true",))


if __name__ == "__main__":
    unittest.main()
