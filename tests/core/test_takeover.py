import json
import os
import unittest
from unittest import mock

from helpers import FakeServices, FakeShell, fresh_dirs, install_extension, load_registry, reset_keys

from elite import takeover
from elite.modules import Manager
from elite.shell import ExtensionType
from elite.state import State

PANEL = "panel@test.example"


class Takeover(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.keys = reset_keys()
        for uuid in (PANEL, "mouse@test.example", "windows@test.example"):
            install_extension(self.root, uuid, "2.0")            # Elite's copies
        self.reg = load_registry()
        self.shell = FakeShell(self.keys, self.root)
        self.mgr = Manager(self.reg, shell=self.shell, keys=self.keys, services=FakeServices())
        self.user_ext = self.root / "data" / "gnome-shell" / "extensions"

    def test_a_separate_copy_is_moved_aside_and_recorded(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        self.keys.enable(PANEL)
        self.shell.login()
        self.assertEqual(self.shell.info(PANEL)["type"], ExtensionType.PER_USER)   # the duplicate wins
        report = takeover.take_over(self.reg)
        self.assertTrue(report.ok)
        self.assertEqual([(m.module_id, m.version, m.elite_version) for m in report.moved], [("panel", "1.5", "2.0")])
        self.assertFalse(os.path.lexists(self.user_ext / PANEL))
        backup = report.moved[0].backup
        self.assertEqual(json.loads((self.root / backup / "metadata.json").read_text())["version-name"], "1.5")
        self.assertTrue(backup.startswith(str(self.root / "data" / "elite" / "backup")))
        entry = State().load().taken_over["panel"][0]
        self.assertEqual((entry["from"], entry["version"], entry["seen"]), (str(self.user_ext / PANEL), "1.5", False))
        # Next login: Elite's copy loads, still on, nothing else changed.
        self.shell.login()
        self.assertEqual(self.shell.info(PANEL)["type"], ExtensionType.SYSTEM)
        self.assertIn(PANEL, self.keys.enabled())
        self.assertFalse(self.mgr.status("panel").shadowed)

    def test_nothing_to_do(self):
        report = takeover.take_over(self.reg)
        self.assertEqual((report.moved, report.left, report.errors), ([], [], []))
        self.assertEqual(takeover.separate_copies(self.reg), [])

    def test_check_lists_without_moving(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        found = takeover.separate_copies(self.reg)
        self.assertEqual([(c["module_id"], c["version"], c["elite_has_copy"]) for c in found], [("panel", "1.5", True)])
        self.assertTrue((self.user_ext / PANEL).is_dir())

    def test_a_copy_the_module_app_installs_is_left_alone(self):
        install_extension(self.root, "glass@test.example", "1.7", user=True)
        install_extension(self.root, "glass@test.example", "1.8")
        self.assertEqual(takeover.take_over(self.reg).moved, [])
        self.assertTrue((self.user_ext / "glass@test.example").is_dir())

    def test_a_copy_without_an_elite_copy_is_left_alone(self):
        install_extension(self.root, "tray@test.example", "3.0", user=True)   # Elite's isn't installed
        report = takeover.take_over(self.reg)
        self.assertEqual(report.left, [{"module_id": "tray", "reason": "no-elite-copy"}])
        self.assertTrue((self.user_ext / "tray@test.example").is_dir())

    def test_a_linked_copy_is_moved_as_a_link_and_its_target_kept(self):
        checkout = self.root / "work" / "panel-checkout"
        checkout.mkdir(parents=True)
        (checkout / "metadata.json").write_text(json.dumps({"uuid": PANEL, "version-name": "dev"}))
        self.user_ext.mkdir(parents=True)
        os.symlink(checkout, self.user_ext / PANEL)
        report = takeover.take_over(self.reg)
        backup = self.root / report.moved[0].backup
        self.assertTrue(backup.is_symlink())
        self.assertEqual(os.readlink(backup), str(checkout))
        self.assertTrue((checkout / "metadata.json").is_file())
        self.assertFalse(os.path.lexists(self.user_ext / PANEL))

    def test_a_dangling_link_is_moved_too(self):
        self.user_ext.mkdir(parents=True)
        os.symlink(self.root / "gone", self.user_ext / PANEL)
        self.assertEqual([m.module_id for m in takeover.take_over(self.reg).moved], ["panel"])
        self.assertFalse(os.path.lexists(self.user_ext / PANEL))

    def test_a_failed_move_is_reported_and_the_rest_carries_on(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        install_extension(self.root, "mouse@test.example", "1.0", user=True)
        real_move = takeover._move

        def move(src, dest):
            if src.name == PANEL:
                raise PermissionError(13, "Permission denied")
            real_move(src, dest)

        with mock.patch.object(takeover, "_move", move):
            report = takeover.take_over(self.reg)
        self.assertEqual([e["module_id"] for e in report.errors], ["panel"])
        self.assertIn("Permission denied", report.errors[0]["error"])
        self.assertEqual([m.module_id for m in report.moved], ["mouse"])
        self.assertTrue((self.user_ext / PANEL).is_dir())
        self.assertNotIn("panel", State().load().taken_over)

    def test_a_backup_never_overwrites_another(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        stamp = takeover._stamp()
        taken = self.root / "data" / "elite" / "backup" / stamp / PANEL
        taken.mkdir(parents=True)
        (taken / "keep").write_text("x")
        with mock.patch.object(takeover, "_stamp", return_value=stamp):
            report = takeover.take_over(self.reg)
        self.assertEqual(report.moved[0].backup, str(self.root / "data" / "elite" / "backup" / f"{stamp}-2" / PANEL))
        self.assertTrue((taken / "keep").is_file())

    def test_restore_brings_the_copy_back_and_keeps_it(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        msgs = takeover.restore("panel", self.reg)
        self.assertIn("Log out and back in", msgs[0])
        self.assertTrue((self.user_ext / PANEL / "metadata.json").is_file())
        self.assertIn("panel", State().load().own_copy)
        # Elite leaves it alone from now on, and says so as information, not as a problem.
        report = takeover.take_over(self.reg)
        self.assertEqual((report.moved, report.left), ([], [{"module_id": "panel", "reason": "own-copy"}]))
        self.shell.login()
        st = self.mgr.status("panel")
        self.assertTrue(st.shadowed and st.own_copy)
        codes = {i.code: i.severity for i in self.mgr.health()}
        self.assertEqual(codes.get("own-copy"), "info")
        self.assertNotIn("shadowed", codes)
        self.assertEqual(takeover.unseen(), [])

    def test_switching_back_to_elite_after_a_restore(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        takeover.restore("panel", self.reg)
        self.assertIn("next login", takeover.use_elite("panel", self.reg)[0])
        self.assertEqual([m.module_id for m in takeover.take_over(self.reg).moved], ["panel"])

    def test_restore_needs_a_backup_and_a_free_place(self):
        with self.assertRaisesRegex(takeover.TakeoverError, "no saved copy"):
            takeover.restore("panel", self.reg)
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        install_extension(self.root, PANEL, "1.6", user=True)
        with self.assertRaisesRegex(takeover.TakeoverError, "already a copy"):
            takeover.restore("panel", self.reg)

    def test_the_one_time_note(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        self.assertEqual([e["module_id"] for e in takeover.unseen()], ["panel"])
        # Installed again later (say from extensions.gnome.org) and taken over again: listed once, the latest.
        install_extension(self.root, PANEL, "1.6", user=True)
        takeover.take_over(self.reg)
        self.assertEqual([(e["module_id"], e["version"]) for e in takeover.unseen()], [("panel", "1.6")])
        takeover.mark_seen()
        self.assertEqual(takeover.unseen(), [])

    def test_what_can_be_put_back(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        install_extension(self.root, "mouse@test.example", "0.4", user=True)
        takeover.take_over(self.reg)
        takeover.mark_seen()
        self.assertEqual(sorted(e["module_id"] for e in takeover.restorable()), ["mouse", "panel"])
        takeover.restore("panel", self.reg)
        self.assertEqual([e["module_id"] for e in takeover.restorable()], ["mouse"])
        # A saved copy the person deleted themselves can't be put back.
        import shutil
        shutil.rmtree(takeover.restorable()[0]["backup"])
        self.assertEqual(takeover.restorable(), [])

    def test_the_login_notification_is_sent_once(self):
        sent = []

        def send(summary, body):
            sent.append((summary, body))
            return True

        self.assertFalse(takeover.notify(self.reg, send=send))          # nothing taken over: nothing to say
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        self.assertTrue(takeover.notify(self.reg, send=send))
        self.assertEqual(sent, [("Elite took over Test Panel",
                                 "Everything stays set up as before. Click for details.")])
        self.assertFalse(takeover.notify(self.reg, send=send))          # once
        self.assertEqual(len(sent), 1)
        # The app's note still shows: the notification only points to it.
        self.assertEqual([e["module_id"] for e in takeover.unseen()], ["panel"])
        install_extension(self.root, PANEL, "1.6", user=True)
        install_extension(self.root, "mouse@test.example", "0.4", user=True)
        takeover.take_over(self.reg)
        self.assertTrue(takeover.notify(self.reg, send=send))
        self.assertEqual(sent[-1][0], "Elite took over 2 extensions you already had")

    def test_a_notification_opens_its_page_in_the_app(self):
        from gi.repository import Gio

        calls = []

        class Bus:
            def call_sync(self, name, path, iface, method, params, *rest):
                calls.append((name, method, params.unpack()))

        with mock.patch.object(Gio, "bus_get_sync", return_value=Bus()):
            self.assertTrue(takeover._send_notification("Took over", "Details"))
            self.assertTrue(takeover._send_notification("Glass", "Turn it on", "login-glass"))
        (name, method, (app_id, note_id, note)), second = calls[0], calls[1]
        self.assertEqual((name, method, note_id), ("org.gtk.Notifications", "AddNotification", "takeover"))
        self.assertEqual(app_id, "io.github.djshiye.Elite")
        self.assertEqual((note["default-action"], note["default-action-target"]), ("app.show-page", "takeover"))
        self.assertEqual(second[2][2]["default-action-target"], "overview")

    def test_the_login_notification_waits_when_it_cant_show(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        self.assertFalse(takeover.notify(self.reg, send=lambda *_: False))
        self.assertFalse(takeover.notify(self.reg))      # the real one: no desktop session in tests
        self.assertTrue(takeover.notify(self.reg, send=lambda *_: True))

    def test_nothing_is_announced_for_what_the_person_did_or_already_saw(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        takeover.take_over(self.reg)
        takeover.mark_seen()
        self.assertFalse(takeover.notify(self.reg, send=lambda *_: self.fail("sent")))

    def test_use_elites_copy_from_the_app_moves_it_to_the_backup(self):
        install_extension(self.root, PANEL, "1.5", user=True)
        self.shell.login()
        self.assertIn("shadowed", [i.code for i in self.mgr.health()])
        res = self.mgr.remove_user_copy("panel")
        self.assertTrue(res.needs_relogin)
        self.assertIn("backup", res.messages[0])
        self.assertEqual(len(State().load().taken_over["panel"]), 1)
        self.assertEqual(takeover.unseen(), [])           # the person did it: no note about it later
        self.assertEqual([e["module_id"] for e in takeover.restorable()], ["panel"])
        self.shell.login()
        self.assertFalse(self.mgr.status("panel").shadowed)


if __name__ == "__main__":
    unittest.main()
