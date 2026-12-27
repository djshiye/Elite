"""One module takes over from those an earlier Elite had (succession.py): what was on or off, and the way back."""

import copy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import (
    MODULES,
    FakeServices,
    FakeShell,
    Gio,
    fresh_dirs,
    install_extension,
    load_registry,
    reset_keys,
)

from elite import registry, setup, succession, takeover
from elite.modules import Manager, ModuleError
from elite.state import State

NEW, DOCK = "panel@test.example", "ubuntu-dock@ubuntu.com"
OLD = {"bar": "old-bar@test.example", "tweaks": "old-tweaks@test.example", "memory": "old-memory@test.example"}
SUCCEEDS = [{"id": f"old-{part}", "name": f"Old {part.title()}", "uuid": uuid, "part": part}
            for part, uuid in OLD.items()]
SET_UP = {"elite_version": "0.9.3", "at": "2026-12-01T00:00:00+00:00"}


def successor_registry():
    data = registry.build_registry(MODULES, "51")
    panel = next(m for m in data["modules"] if m["id"] == "panel")
    panel["succeeds"] = copy.deepcopy(SUCCEEDS)
    panel["replaces"] += list(OLD.values())
    return registry.from_dict(data, source="fixtures")


class Succession(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.keys = reset_keys()
        install_extension(self.root, NEW, "1.0.0")
        install_extension(self.root, DOCK)
        self.shell = FakeShell(self.keys, self.root, session_mode=(DOCK,), running=False)
        self.mgr = Manager(successor_registry(), shell=self.shell, keys=self.keys, services=FakeServices())
        self.settings = Gio.Settings.new("org.gnome.shell.extensions.elite-test")
        self.user = self.root / "data/gnome-shell/extensions"

    def had(self, on=(), off=(), **record):
        """This person used an earlier Elite with these."""
        with State.locked() as st:
            for part in (*on, *off):
                install_extension(self.root, OLD[part], "3.1", user=True)
                st.set_up[f"old-{part}"] = {**SET_UP, "from": "elite", **record}
                (self.keys.enable if part in on else self.keys.disable)(OLD[part])

    def answer(self):
        """Open, no or yes; None: there is no question."""
        return (succession.offer(self.mgr, self.mgr.module("panel")) or {}).get("answer")

    def login(self, yes=True):
        """What the login step and then `elite setup` do. yes: they have said so to the question, if there was one."""
        self.shell.running = False
        if yes and self.answer() == "":
            succession._answer(self.mgr, self.mgr.module("panel"), "yes")
        errors = succession.at_login(self.mgr)
        self.shell.running = True
        self.shell.login()
        succession.hand_over_all(self.mgr)
        setup.run_setup(self.mgr, run_command=lambda argv: None)
        return errors

    def parts_off(self):
        return self.settings.get_strv("parts-off")

    def old_on(self):
        return [part for part, uuid in OLD.items() if self.keys.is_enabled(uuid)]

    def saved(self):
        """The old ones whose copy is in the backup folder."""
        root = takeover.backup_root()
        return sorted(part for part, uuid in OLD.items() for d in root.glob("*") if os.path.lexists(d / uuid))

    def ran(self):
        """What `elite setup` does after the login: the names of the copies it deleted."""
        gone, errors = succession.remove_copies(self.mgr, wait=0)
        self.assertEqual(errors, [])
        return gone

    def copies(self):
        return [part for part, uuid in OLD.items() if os.path.lexists(self.user / uuid)]

    def test_all_on(self):
        self.had(on=("bar", "tweaks", "memory"))
        self.keys.disable(DOCK)
        with State.locked() as st:
            st.replaced["old-bar"] = [DOCK]
        succession.agree(self.mgr, self.mgr.module("panel"))
        self.assertEqual(succession.at_login(self.mgr), [])
        # Before GNOME Shell starts: the new one on, the old ones off and out of the way.
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual((self.old_on(), self.copies(), self.parts_off()), ([], [], ["awake"]))
        self.login()
        self.assertEqual(self.mgr.status("panel").state, "active")
        st = State().load()
        self.assertEqual([e["succeeded_by"] for e in st.taken_over["old-bar"]], ["panel"])
        self.assertEqual(sorted(st.set_up["old-bar"]), ["at", "elite_version", "from"])      # an older Elite reads it
        # What the old one replaced comes back with the new one's switch.
        self.assertFalse(self.keys.is_enabled(DOCK))
        self.mgr.disable("panel")
        self.assertTrue(self.shell.info(DOCK)["enabled"])
        self.assertEqual(self.old_on(), [])

    def test_one_off_stays_off_as_a_part(self):
        self.had(on=("bar", "memory"), off=("tweaks",))
        self.login()
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual(self.parts_off(), ["awake", "tweaks"])

    def test_all_off_stays_off(self):
        self.had(off=OLD)
        self.login()
        self.assertFalse(self.keys.is_enabled(NEW))
        self.assertEqual(self.parts_off(), ["awake"])                 # turned on one day, it does its whole job
        self.assertEqual(self.old_on(), [])

    def test_removed_or_declined_counts_as_off_and_never_had_as_new(self):
        self.had(on=("bar",))
        with State.locked() as st:
            st.set_up["old-tweaks"] = dict(SET_UP)                    # set up once, then removed in GNOME's app
            st.failed["old-memory"] = {"attempts": 1}                 # never came: always offline
        self.keys.enable(OLD["tweaks"])
        self.login()
        self.assertEqual(self.parts_off(), ["awake", "tweaks"])
        self.setUp()
        self.had(on=("bar", "tweaks"))
        with State.locked() as st:
            st.failed["old-memory"] = {"attempts": 3, "declined": True}
        self.login()
        self.assertEqual(self.parts_off(), ["awake", "memory"])

    def test_a_copy_an_upgrade_took_away_was_on(self):
        with State.locked() as st:
            for part in OLD:
                st.set_up[f"old-{part}"] = {**SET_UP, "elite_version": "0.1.6"}
                self.keys.enable(OLD[part])
        self.login()
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual(self.parts_off(), ["awake"])

    def test_a_new_person_gets_everything(self):
        self.login()
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual((self.parts_off(), State().load().handed_over["panel"]["from"]), (["awake"], []))

    def test_once(self):
        self.had(on=("bar", "tweaks", "memory"))
        self.login()
        self.settings.set_strv("parts-off", ["bar"])
        install_extension(self.root, OLD["bar"], "4", user=True)      # they want the old one, by themselves
        self.keys.enable(OLD["bar"])
        self.login()
        self.assertEqual((self.parts_off(), self.old_on()), (["bar"], ["bar"]))
        self.assertTrue((self.user / OLD["bar"]).is_dir())

    def test_found_before_elite_did(self):
        self.had(on=("bar",), off=("tweaks", "memory"))
        self.keys.enable(NEW)
        self.login()
        self.assertEqual((self.parts_off(), self.old_on()), (["awake"], []))      # their own choice of parts
        self.setUp()
        self.had(on=("bar", "tweaks", "memory"))
        self.keys.disable(NEW)                                        # tried it, and turned it off
        self.login()
        self.assertFalse(self.keys.is_enabled(NEW))
        self.assertEqual(self.old_on(), list(OLD))
        self.assertEqual(len(self.copies()), 3)

    def test_not_before_the_new_package_is_there(self):
        self.had(on=("bar", "tweaks", "memory"))
        with mock.patch.object(succession, "system_extension_dir", lambda uuid: None):
            succession.at_login(self.mgr)
            self.assertIsNone(self.answer())
        self.assertEqual((self.old_on(), State().load().handed_over), (list(OLD), {}))

    def test_nothing_changes_until_they_answer(self):
        self.had(on=("bar", "memory"), off=("tweaks",))
        for _ in range(2):
            self.login(yes=False)
            self.assertEqual((self.answer(), self.old_on(), len(self.copies())), ("", ["bar", "memory"], 3))
            self.assertFalse(self.keys.is_enabled(NEW) or NEW in self.keys.disabled())
        self.assertNotIn("panel", setup.pending(self.mgr))
        self.assertEqual(self.parts_off(), ["awake"])
        setup.run_setup(self.mgr, force=True, run_command=lambda argv: None)   # everything anew isn't a yes either
        self.assertEqual(self.old_on(), ["bar", "memory"])
        self.assertEqual(self.mgr.status("panel").offer,
                         {"names": ["Old Bar", "Old Memory"], "answer": "", "packages": []})
        self.mgr.enable("panel")                                      # yes: at once, for this session knows it
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual((self.answer(), self.old_on(), self.parts_off()), (None, [], ["awake", "tweaks"]))
        self.login()
        self.assertEqual((self.copies(), State().load().offered), ([], {}))

    def test_no_is_kept_and_can_become_a_yes(self):
        self.had(on=("bar", "tweaks"), off=("memory",))
        self.login(yes=False)
        self.assertTrue(succession.decline(self.mgr, self.mgr.module("panel")))
        self.login(yes=False)
        self.assertEqual((self.answer(), self.old_on(), len(self.copies())), ("no", ["bar", "tweaks"], 3))
        self.keys.disable(OLD["bar"])                                 # what was on when the question came up counts
        self.mgr.enable("panel")
        self.assertEqual(self.parts_off(), ["awake", "memory"])
        self.assertFalse(succession.decline(self.mgr, self.mgr.module("panel")))

    def test_a_yes_waits_for_the_login_that_knows_the_new_one(self):
        """The package came while they were logged in: the old taskbar stays until the new one can start."""
        self.had(on=("bar", "tweaks", "memory"))
        self.shell.running = True
        self.shell.login()
        self.shell.known.discard(NEW)
        self.assertEqual(self.answer(), "")
        res = self.mgr.enable("panel")
        self.assertEqual((res.needs_relogin, res.messages), (True, ["Test Panel takes over the next time you log in."]))
        succession.hand_over_all(self.mgr)                            # `elite setup` in the same session
        setup.run_setup(self.mgr, run_command=lambda argv: None)
        self.assertEqual((self.answer(), self.old_on(), len(self.copies())), ("yes", list(OLD), 3))
        s = self.mgr.status("panel")
        self.assertEqual((s.enabled, s.state), (True, "waiting-for-login"))
        self.mgr.disable("panel")                                     # they change their mind, twice
        self.assertEqual((self.answer(), self.mgr.status("panel").enabled), ("no", False))
        self.mgr.enable("panel")
        self.login()
        self.assertEqual((self.keys.is_enabled(NEW), self.old_on(), self.copies()), (True, [], []))

    def test_a_yes_works_where_the_login_step_does_not_run(self):
        self.had(on=("bar",))
        succession._answer(self.mgr, self.mgr.module("panel"), "yes")
        self.shell.running = True
        self.shell.login()
        succession.hand_over_all(self.mgr)
        self.assertEqual((self.keys.is_enabled(NEW), self.old_on()), (True, []))

    def test_turned_on_in_gnomes_app_is_a_yes(self):
        self.had(on=("bar",), off=("tweaks", "memory"))
        self.login(yes=False)
        self.shell.enable(NEW)
        self.login(yes=False)
        self.assertEqual((self.answer(), self.old_on(), self.copies()), (None, [], []))

    def test_leaving_without_an_answer_keeps_them(self):
        self.had(on=("bar", "memory"))
        self.login(yes=False)
        report = setup.leave(self.mgr)
        self.assertTrue(report.ok)
        self.assertEqual((self.old_on(), len(self.copies())), (["bar", "memory"], 2))
        self.assertIn("You use Old Bar and Old Memory. GNOME’s Extensions app can remove them.",
                      [msg for r in report.modules for msg in r.messages])

    def test_installed_again_asks_again(self):
        self.had(on=("bar",))
        self.login(yes=False)
        succession.decline(self.mgr, self.mgr.module("panel"))
        stamp = self.root / "installed"
        stamp.touch()
        later = stamp.stat().st_mtime + 3600
        os.utime(stamp, (later, later))
        with mock.patch.object(setup, "INSTALLED", stamp):
            self.login(yes=False)
            self.assertEqual(self.answer(), "")
            self.assertEqual(self.old_on(), ["bar"])

    def test_while_gnome_runs_the_copies_wait_for_the_next_login(self):
        self.had(on=("bar", "tweaks"), off=("memory",))
        self.shell.running = True
        self.shell.login()
        self.assertEqual(self.old_on(), ["bar", "tweaks"])
        self.mgr.enable("panel")                                      # the app's switch, before a new login
        self.assertEqual((self.old_on(), self.parts_off()), ([], ["awake", "memory"]))
        self.assertEqual(len(self.copies()), 3)
        self.assertEqual(State().load().replaced, {"panel": [DOCK]})   # turning it off brings none of them back
        self.login()
        self.assertEqual(self.copies(), [])

    def test_a_copy_that_cannot_be_moved_is_tried_again(self):
        self.had(on=("bar", "tweaks", "memory"))
        real = takeover._move

        def stuck(src, dest):
            if src.name == OLD["bar"]:
                raise OSError("busy")
            real(src, dest)
        with mock.patch.object(takeover, "_move", stuck):
            errors = self.login()
        self.assertEqual([e["module_id"] for e in errors], ["old-bar"])
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual(self.old_on(), [])
        self.assertEqual(self.login(), [])
        self.assertEqual(self.copies(), [])

    def test_cut_off_half_way(self):
        """Whatever step it stops at, the next login ends where an undisturbed one does."""
        class Cut(Exception):
            pass
        for stop in range(1, 6):
            with self.subTest(stop=stop):
                self.setUp()
                self.had(on=("bar", "memory"), off=("tweaks",))
                left = [stop]

                def step(real, left=left):
                    def run(*a, **kw):
                        left[0] -= 1
                        if not left[0]:
                            raise Cut
                        return real(*a, **kw)
                    return run
                try:
                    with mock.patch.object(self.mgr, "_turn_on", step(self.mgr._turn_on)), \
                            mock.patch.object(self.mgr, "_turn_off", step(self.mgr._turn_off)), \
                            mock.patch.object(State, "add_replaced", step(State.add_replaced)):
                        succession.at_login(self.mgr)
                except Cut:
                    pass
                self.login()
                self.assertTrue(self.keys.is_enabled(NEW))
                self.assertEqual((self.parts_off(), self.old_on()), (["awake", "tweaks"], []))

    def test_elite_turned_off_stays_off(self):
        self.had(off=OLD, undone_at="2026-12-02T00:00:00+00:00")
        with State.locked() as st:
            st.data["left"] = {"on": ["old-bar", "old-memory"]}
        self.login()
        self.assertFalse(self.keys.is_enabled(NEW))
        self.assertEqual(self.parts_off(), ["awake", "tweaks"])
        # Everything on again, as it was: the new one, without the part that was off.
        setup.run_setup(self.mgr, force=True, run_command=lambda argv: None)
        self.assertTrue(self.keys.is_enabled(NEW))

    def test_one_turned_on_again_after_that_counts(self):
        self.had(on=("bar",), off=("tweaks", "memory"))
        with State.locked() as st:
            st.set_up["old-tweaks"]["undone_at"] = st.set_up["old-memory"]["undone_at"] = SET_UP["at"]
            st.data["left"] = {"on": ["old-bar", "old-memory"]}
        self.login()
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual(self.parts_off(), ["awake", "tweaks", "memory"])

    def test_told_once_that_there_is_a_choice(self):
        self.had(on=("bar", "memory"), off=("tweaks",))
        self.login(yes=False)
        sent = []
        self.assertFalse(succession.notify(self.mgr, send=lambda *a: False))
        self.assertTrue(succession.notify(self.mgr, send=lambda *a: sent.append(a) or True))
        self.assertFalse(succession.notify(self.mgr, send=lambda *a: sent.append(a) or True))
        self.assertEqual([s[:2] for s in sent], [
            ("Meet Test Panel", "It can take over from Old Bar and Old Memory, with your settings. Click to choose.")])
        self.mgr.enable("panel")                                      # they chose it: no news
        self.assertFalse(succession.notify(self.mgr, send=lambda *a: sent.append(a) or True))

    def test_told_once(self):
        with State.locked() as st:                                    # taken away by the upgrade: nothing to choose
            for part in ("bar", "memory"):
                st.set_up[f"old-{part}"] = {**SET_UP, "elite_version": "0.1.6"}
                self.keys.enable(OLD[part])
        self.login()
        sent = []
        self.assertFalse(succession.notify(self.mgr, send=lambda *a: False))       # no desktop to show it: again later
        self.assertTrue(succession.notify(self.mgr, send=lambda *a: sent.append(a) or True))
        self.assertFalse(succession.notify(self.mgr, send=lambda *a: sent.append(a) or True))
        self.assertFalse(takeover.notify(self.mgr.registry, send=lambda *a: sent.append(a) or True))
        self.assertEqual([s[0] for s in sent], ["Old Bar and Old Memory are now Test Panel"])

    def test_nothing_was_on_nothing_to_tell(self):
        self.had(off=OLD)
        self.login()
        self.assertFalse(succession.notify(self.mgr, send=lambda *a: True))

    def test_bring_an_old_one_back(self):
        self.had(on=("bar", "memory"), off=("tweaks",))
        self.login()
        with self.assertRaises(takeover.TakeoverError):
            takeover.restore("old-nothing", self.mgr.registry)
        self.assertIn("Old Bar is back", takeover.restore("old-bar", self.mgr.registry)[0])
        self.assertEqual(self.old_on(), ["bar"])
        takeover.restore("old-tweaks", self.mgr.registry)
        self.assertEqual(self.old_on(), ["bar"])                      # that one was off
        self.login()
        self.assertTrue((self.user / OLD["bar"]).is_dir())
        self.assertTrue(self.keys.is_enabled(NEW))
        takeover.use_elite("old-bar", self.mgr.registry)
        self.assertEqual(self.old_on(), [])
        self.login()
        self.assertFalse((self.user / OLD["bar"]).exists())

    def test_a_yes_removes_the_old_ones_for_good(self):
        self.had(on=("bar", "memory"), off=("tweaks",))
        self.login()
        self.assertEqual((self.copies(), self.saved()), ([], ["bar", "memory", "tweaks"]))
        self.assertEqual(self.ran(), ["Old Bar", "Old Tweaks", "Old Memory"])
        self.assertEqual((self.saved(), list(takeover.backup_root().iterdir())), ([], []))
        self.assertEqual(self.ran(), [])
        self.assertEqual(takeover.restorable(), [])
        self.assertEqual(len(takeover.unseen()), 3)                   # the app still says once where they went
        with self.assertRaisesRegex(takeover.TakeoverError, "Old Bar was removed when you switched to Test Panel"):
            takeover.restore("old-bar", self.mgr.registry)
        self.login()                                                  # and nothing comes back, or goes wrong, later
        self.assertEqual((self.keys.is_enabled(NEW), self.copies(), self.ran()), (True, [], []))

    def test_nothing_is_deleted_before_the_new_one_runs(self):
        self.had(on=("bar", "memory"), off=("tweaks",))
        self.login(yes=False)
        self.assertEqual((self.ran(), len(self.copies())), ([], 3))   # no answer
        succession.decline(self.mgr, self.mgr.module("panel"))
        self.login(yes=False)
        self.assertEqual((self.ran(), len(self.copies())), ([], 3))   # a no
        self.mgr.enable("panel")
        self.assertEqual((self.ran(), len(self.copies())), ([], 3))   # a yes: they go at the next login
        self.login()
        real = self.shell.info
        with mock.patch.object(self.shell, "info", lambda uuid: {**real(uuid), "state": 3.0}):      # it fails to start
            self.assertEqual((self.ran(), len(self.saved())), ([], 3))
        self.shell.running = False
        self.assertEqual((self.ran(), len(self.saved())), ([], 3))
        self.shell.running = True
        self.assertEqual((len(self.ran()), self.saved()), (3, []))

    def test_all_off_keeps_the_copies_until_they_use_the_new_one(self):
        self.had(off=OLD)
        self.login()
        self.assertEqual((self.ran(), len(self.saved())), ([], 3))
        self.mgr.enable("panel")
        self.assertEqual((len(self.ran()), self.saved()), (3, []))

    def test_only_what_the_switch_saved_is_deleted(self):
        self.had(on=("bar", "tweaks", "memory"))
        self.login()
        root = takeover.backup_root()
        mine = self.root / "mine"
        shutil.copytree(root, mine)
        ordinary = root / "20261210-120000" / OLD["bar"]              # taken over by an Elite that had it itself
        shutil.copytree(self.saved_at("bar"), ordinary)
        link = self.saved_at("tweaks")                                # a checkout they linked to
        shutil.rmtree(link)
        link.symlink_to(mine)
        with State.locked() as st:
            st.taken_over["old-bar"].insert(0, {"uuid": OLD["bar"], "backup": str(ordinary), "at": SET_UP["at"]})
            st.taken_over["old-memory"][0]["backup"] = str(mine)      # a state file that points elsewhere
        gone, errors = succession.remove_copies(self.mgr, wait=0)
        self.assertEqual((gone, [e["module_id"] for e in errors]), (["Old Bar", "Old Tweaks"], ["old-memory"]))
        self.assertTrue(ordinary.is_dir())
        self.assertFalse(os.path.lexists(link))
        self.assertEqual(len(list(mine.glob("*/*/metadata.json"))), 3)

    def saved_at(self, part):
        return Path(State().load().taken_over[f"old-{part}"][-1]["backup"])

    def test_one_that_cannot_be_deleted_is_tried_again(self):
        self.had(on=("bar", "tweaks", "memory"))
        self.login()
        with mock.patch.object(shutil, "rmtree", side_effect=OSError("busy")):
            gone, errors = succession.remove_copies(self.mgr, wait=0)
        self.assertEqual((gone, len(errors)), ([], 3))
        self.assertEqual(len(self.ran()), 3)

    def test_one_they_brought_back_stays_until_they_give_it_up(self):
        self.had(on=("bar", "tweaks", "memory"))
        self.login()
        takeover.restore("old-bar", self.mgr.registry)
        self.login()
        self.assertEqual(self.ran(), ["Old Tweaks", "Old Memory"])
        self.assertEqual(self.copies(), ["bar"])
        self.assertIn("removed at your next login", takeover.use_elite("old-bar", self.mgr.registry)[0])
        self.login()
        self.assertEqual((self.ran(), self.copies(), self.saved()), (["Old Bar"], [], []))

    def test_installed_again_by_themselves_it_stays(self):
        self.had(on=("bar",))
        self.login()
        self.ran()
        install_extension(self.root, OLD["bar"], "4", user=True)
        self.login()
        self.assertEqual((self.ran(), self.copies()), ([], ["bar"]))

    def test_a_system_package_is_named_and_left(self):
        self.had(on=("bar", "memory"))
        folder = install_extension(self.root, OLD["bar"])
        asked = []
        with mock.patch.object(succession, "removal_command", lambda p: asked.append(p) or "sudo dnf remove old-bar"):
            offer = succession.offer(self.mgr, self.mgr.module("panel"))
        self.assertEqual(offer["packages"], [{"name": "Old Bar", "command": "sudo dnf remove old-bar"}])
        self.assertEqual(asked, [folder / "metadata.json"])
        self.login()
        self.assertEqual(self.ran(), ["Old Bar", "Old Memory"])
        self.assertTrue(folder.is_dir())
        self.assertEqual(self.old_on(), [])

    def test_leaving_after_that_says_where_to_get_them(self):
        self.had(on=("bar", "tweaks"))
        with State.locked() as st:
            st.set_up["old-bar"]["from"] = "own"
        self.login()
        self.ran()
        report = setup.leave(self.mgr)
        said = [msg for r in report.modules for msg in r.messages]
        self.assertIn("Old Bar was removed when you switched to Test Panel. You can install it again from "
                      "extensions.gnome.org.", said)
        self.assertFalse(any("Old Tweaks" in msg for msg in said))    # that one was Elite's own
        self.assertEqual((report.ok, self.copies()), (True, []))

    def test_leaving_elite_brings_back_what_you_had_before_it(self):
        self.had(on=("bar", "tweaks"), off=("memory",))
        with State.locked() as st:
            st.set_up["old-bar"]["from"] = "own"
        self.login()
        report = setup.leave(self.mgr)
        self.assertTrue(report.ok, report.to_dict())
        self.assertEqual((self.copies(), self.old_on()), (["bar"], ["bar"]))
        self.assertFalse(self.keys.is_enabled(NEW))
        self.login()                                                  # Elite still there: nothing moves
        self.assertEqual(self.old_on(), ["bar"])
        stamp = self.root / "installed"
        stamp.touch()
        later = stamp.stat().st_mtime + 3600
        os.utime(stamp, (later, later))
        with mock.patch.object(setup, "INSTALLED", stamp):            # and installed again
            self.login()
            self.login()
        self.assertTrue(self.keys.is_enabled(NEW))
        self.assertEqual((self.old_on(), self.copies()), ([], []))

    def test_the_old_name_says_where_it_went(self):
        with self.assertRaisesRegex(ModuleError, "Old Bar is part of Test Panel now"):
            self.mgr.enable("old-bar")


class Manifest(unittest.TestCase):
    def problems(self, succeeds):
        data = copy.deepcopy(load_registry().get("panel").raw)
        data["succeeds"] = succeeds
        return registry.validate_manifest(data, allow_registry_keys=True, supported_shells=())

    def test_succeeds(self):
        self.assertEqual(self.problems(SUCCEEDS), [])
        for bad in ([], "x", [{"id": "a"}], [{**SUCCEEDS[0], "uuid": NEW}], [{**SUCCEEDS[0], "part": "../x"}],
                    [SUCCEEDS[0], SUCCEEDS[0]], [{**SUCCEEDS[0], "id": 3}]):
            self.assertTrue(self.problems(bad), bad)

    def test_a_module_that_is_still_there_has_no_successor(self):
        data = successor_registry().to_dict()
        panel = next(m for m in data["modules"] if m["id"] == "panel")
        panel["succeeds"][0]["id"] = "tray"
        with self.assertRaisesRegex(registry.RegistryError, "still a module"):
            registry.from_dict(data)


class TrayOrder(unittest.TestCase):
    """Tray Icons names each button by its extension: the new one takes the old one's place, in lists you changed."""

    def run_with(self, order):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(next((root / "vendor/trayicons").rglob("*.gschema.xml")), tmp)
            subprocess.run(["glib-compile-schemas", tmp], check=True)
            code = f"""
import sys
sys.path.insert(0, {str(root / "core")!r})
from gi.repository import Gio
from elite import succession
s = Gio.Settings.new(succession.TRAY)
if {order!r} is not None:
    s.set_strv("icon-order", {order!r})
from types import SimpleNamespace as N
old = N(uuid="extension-list@tu.berry", tray_item="everbar-extensions")
succession._rename_in_tray([old, N(uuid="other@x", tray_item="")])
now = s.get_user_value("icon-order")
print(now and now.unpack())
"""
            env = {**os.environ, "GSETTINGS_BACKEND": "memory", "GSETTINGS_SCHEMA_DIR": tmp}
            return subprocess.run([sys.executable, "-c", code], env=env, check=True, capture_output=True,
                                  text=True).stdout.strip()

    def test_your_order_keeps_its_place(self):
        self.assertEqual(self.run_with(["app:a", "ext:extension-list@tu.berry", "ext:other@x"]),
                         str(["app:a", "ext:everbar-extensions", "ext:other@x"]))

    def test_never_twice(self):
        self.assertEqual(self.run_with(["ext:everbar-extensions", "ext:extension-list@tu.berry"]),
                         str(["ext:everbar-extensions"]))

    def test_an_order_you_never_changed_follows_the_default(self):
        self.assertEqual(self.run_with(None), "None")

if __name__ == "__main__":
    unittest.main()
