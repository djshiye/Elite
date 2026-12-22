"""Undoing a module's update (elite.undo): what is offered, and the four that live in the home folder.

The root step for the packages has its own tests (test_moduleversion.py)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from helpers import REPO, FakeServices, fresh_dirs, reset_keys

from elite import cli, modules, moduleversion, registry, undo, updates
from elite.shell import read_metadata, version_label
from elite.state import State

REG = registry.from_dict(registry.build_registry(REPO / "modules", "51"), source="modules")
PANEL, LIST = "dash-to-panel@jderose9.github.com", "extension-list@tu.berry"


class Shell:
    """GNOME Shell isn't running: only the files count."""

    def available(self):
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()
        self.data = self.root / "data"
        self.mgr = modules.Manager(REG, shell=Shell(), keys=reset_keys(), services=FakeServices())
        self.packages: dict[str, str] = {}
        self.offer: dict[str, list[str]] = {}
        self.skipped: dict[str, list[str]] = {}
        self.dconf: list[tuple[str, str]] = []
        self.withdrawn: list[str] = []
        for target, new in (
                ("elite.modules.package_versions", lambda names, whole=False: {
                    n: v if whole or v is None else moduleversion.upstream(v)
                    for n, v in ((n, self.packages.get(n)) for n in names)}),
                ("elite.undo._can_change_packages", lambda: True),
                ("elite.undo._on_offer", lambda fam, pk: (self.offer, set(updates.MODULE_PACKAGES))),
                ("elite.undo.Dconf.load", lambda path, body: self.dconf.append((path, body))),
                ("elite.undo._withdraw_notification", self.withdrawn.append),
                ("elite.moduleversion.skipped", lambda fam=None: self.skipped)):
            p = mock.patch(target, new)
            p.start()
            self.addCleanup(p.stop)

    def ext(self, uuid):
        return self.data / "gnome-shell" / "extensions" / uuid

    def write(self, uuid, number, *, at=None, shells=("50", "51"), **more):
        """An extension as extensions.gnome.org hands it out."""
        d = (at or self.data / "gnome-shell" / "extensions") / uuid
        (d / "schemas").mkdir(parents=True, exist_ok=True)
        (d / "metadata.json").write_text(json.dumps(
            {"uuid": uuid, "name": "Dash to Panel", "version": number, "shell-version": list(shells), **more}))
        (d / "extension.js").write_text(f"// {number}\nexport default class {{}}\n")
        (d / "schemas" / "gschemas.compiled").write_bytes(b"GVariant" + bytes([number % 250]))
        return d

    def waits(self, uuid, number, **kw):
        """GNOME downloaded an update."""
        return self.write(uuid, number, at=self.data / "gnome-shell" / "extension-updates", **kw)

    def log_in(self):
        """Elite's step, then GNOME Shell's: a downloaded update takes the extension's place; then `elite setup`."""
        undo.at_login(REG)
        waiting = self.data / "gnome-shell" / "extension-updates"
        for d in list(waiting.iterdir()) if waiting.is_dir() else ():
            shutil.rmtree(self.ext(d.name), ignore_errors=True)
            shutil.move(d, self.ext(d.name))
        undo.note(REG)

    def look(self, mid):
        return next(u for u in undo.look(REG, family="fedora") if u.id == mid)

    def tree(self, d):
        return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


class HomeFolder(Base):
    def updated(self, *numbers, uuid=PANEL):
        self.write(uuid, numbers[0])
        self.log_in()
        for n in numbers[1:]:
            self.waits(uuid, n)
            self.log_in()

    def test_an_update_and_back_and_again(self):
        self.write(PANEL, 72)
        self.log_in()
        before = self.tree(self.ext(PANEL))
        u = self.look("dash-to-panel")
        self.assertEqual((u.installed, u.target, u.updated_at, u.recent, u.skipping), ("72", "", "", False, False))

        self.waits(PANEL, 73)
        self.log_in()
        after = self.tree(self.ext(PANEL))
        u = self.look("dash-to-panel")
        self.assertEqual((u.installed, u.back_to, u.updated_from, u.recent, u.skipping, u.password),
                         ("73", "72", "72", True, False, False))

        self.assertEqual(undo.go_back(self.mgr, "dash-to-panel"),
                         "Dash to Panel is back to 72. Log out and back in to finish.")
        now = self.tree(self.ext(PANEL))
        self.assertEqual({k: v for k, v in now.items() if k != "metadata.json"},
                         {k: v for k, v in before.items() if k != "metadata.json"})
        meta = read_metadata(self.ext(PANEL))
        # GNOME asks the site with "version": it is up to date until there is a 74. It passes only text on.
        self.assertEqual((meta["version"], meta["version-name"], meta["elite-version"], meta["elite-skips"]),
                         (73, "72", "72", "73"))
        self.assertEqual(self.mgr.status("dash-to-panel").release, "72")
        # Else it would say "You are now running version 73" at the next login.
        self.assertEqual(self.dconf, [("/org/gnome/shell/extensions/dash-to-panel/", "[/]\nextension-version=73\n")])
        u = self.look("dash-to-panel")
        self.assertEqual((u.installed, u.skipping, u.skips, u.recent, u.target), ("72", True, "73", False, ""))
        self.log_in()
        self.assertEqual(self.tree(self.ext(PANEL)), now)

        self.assertEqual(undo.use_newest(self.mgr, "dash-to-panel"),
                         "Dash to Panel 73 is installed again. Log out and back in to finish.")
        self.assertEqual(self.tree(self.ext(PANEL)), after)              # byte for byte as it came
        u = self.look("dash-to-panel")
        self.assertEqual((u.installed, u.skipping, u.back_to), ("73", False, "72"))

    def test_the_next_version_ends_it(self):
        self.updated(72, 73)
        undo.go_back(self.mgr, "dash-to-panel")
        self.waits(PANEL, 74)
        self.log_in()
        u = self.look("dash-to-panel")
        # Undoing 74 leads to the one that was used before it, not to 73, which was turned down.
        self.assertEqual((u.installed, u.skipping, u.back_to, u.updated_from, u.recent),
                         ("74", False, "72", "72", True))
        undo.go_back(self.mgr, "dash-to-panel")
        self.assertEqual(read_metadata(self.ext(PANEL))["version"], 74)
        self.log_in()
        self.assertEqual(undo._numbers(PANEL), [72, 74])                 # 73 is of no more use

    def test_an_update_that_waits_does_not_undo_the_undo(self):
        self.updated(72, 73)
        waiting = self.waits(PANEL, 74)
        undo.go_back(self.mgr, "dash-to-panel")
        self.assertFalse(waiting.exists())
        self.log_in()
        self.assertEqual(self.look("dash-to-panel").installed, "72")

    def test_twice_back(self):
        self.updated(71, 72)
        undo.go_back(self.mgr, "dash-to-panel")
        shutil.copytree(undo.copies(PANEL) / "71", undo.copies(PANEL) / "70")
        meta = read_metadata(undo.copies(PANEL) / "70")
        (undo.copies(PANEL) / "70" / "metadata.json").write_text(json.dumps(meta | {"version": 70}))
        undo.go_back(self.mgr, "dash-to-panel")
        meta = read_metadata(self.ext(PANEL))
        self.assertEqual((meta["version"], meta["elite-version"], meta["elite-skips"]), (72, "70", "72"))
        undo.use_newest(self.mgr, "dash-to-panel")
        self.assertEqual(self.look("dash-to-panel").installed, "72")

    def test_one_without_a_number_people_know(self):
        self.updated(38, 39, uuid=LIST)
        u = self.look("extension-list")
        self.assertEqual((u.installed, u.back_to, u.updated_from, u.recent), ("", "", "", True))
        self.assertTrue(u.target and u.updated_at)
        self.assertEqual(undo.go_back(self.mgr, "extension-list"),
                         "The version of Extension List from before is back. Log out and back in to finish.")
        self.assertNotIn("version-name", read_metadata(self.ext(LIST)))
        self.assertEqual((self.look("extension-list").skipping, self.look("extension-list").skips), (True, ""))
        self.assertEqual(version_label(read_metadata(self.ext(LIST))), "38")     # the files tell of a new login
        self.assertEqual(undo.use_newest(self.mgr, "extension-list"),
                         "Extension List is installed again. Log out and back in to finish.")

    def test_without_a_copy_of_the_newer_one_gnome_fetches_it(self):
        self.updated(72, 73)
        undo.go_back(self.mgr, "dash-to-panel")
        shutil.rmtree(undo.copies(PANEL) / "73")
        self.assertEqual(undo.use_newest(self.mgr, "dash-to-panel"),
                         "GNOME brings the newest Dash to Panel the next time it looks for updates.")
        meta = read_metadata(self.ext(PANEL))
        self.assertEqual((meta["version"], "elite-version" in meta, "elite-skips" in meta), (72, False, False))
        self.assertFalse(self.look("dash-to-panel").skipping)

    def test_what_is_not_offered(self):
        self.write(PANEL, 72, shells=("50",))
        self.log_in()
        self.waits(PANEL, 73)
        self.log_in()
        self.assertEqual(self.look("dash-to-panel").target, "")           # made for an older GNOME only
        with self.assertRaisesRegex(undo.UndoError, "no earlier version of Dash to Panel"):
            undo.go_back(self.mgr, "dash-to-panel")
        with self.assertRaisesRegex(undo.UndoError, "isn’t held back"):
            undo.use_newest(self.mgr, "dash-to-panel")
        # A link to a folder somebody works in is never replaced.
        work = self.write(LIST, 38, at=self.root / "work")
        self.ext(LIST).symlink_to(work)
        self.log_in()
        self.assertEqual((self.look("extension-list").target, undo._numbers(LIST)), ("", []))

    def test_a_damaged_copy_changes_nothing(self):
        self.updated(72, 73)
        (undo.copies(PANEL) / "72" / "extension.js").write_bytes(b"\0" * 100)
        before = self.tree(self.ext(PANEL))
        with self.assertRaisesRegex(undo.UndoError, "damaged"):
            undo.go_back(self.mgr, "dash-to-panel")
        self.assertEqual(self.tree(self.ext(PANEL)), before)
        # And a damaged extension is never kept as a copy.
        shutil.rmtree(undo.copies(PANEL))
        (self.ext(PANEL) / "extension.js").write_bytes(b"")
        undo.at_login(REG)
        self.assertEqual(undo._numbers(PANEL), [])

    def test_when_it_fails_half_way_the_extension_is_back(self):
        self.updated(72, 73)
        before = self.tree(self.ext(PANEL))
        real = os.rename

        def rename(src, dest):
            if str(src).endswith("/new"):
                raise OSError(28, "No space left on device")
            real(src, dest)
        with mock.patch("os.rename", rename), self.assertRaisesRegex(undo.UndoError, "couldn’t be put back") as cm:
            undo.go_back(self.mgr, "dash-to-panel")
        self.assertIn("No space left", cm.exception.detail)
        self.assertEqual(self.tree(self.ext(PANEL)), before)
        self.assertEqual([p.name for p in undo.copies(PANEL).iterdir() if p.name.startswith(".")], [])

    def test_copies_stay_few_and_private(self):
        self.updated(70, 71, 72, 73, 74)
        self.log_in()
        self.assertEqual(undo._numbers(PANEL), [73, 74])
        self.assertEqual(undo.copies(PANEL).stat().st_mode & 0o777, 0o700)
        with mock.patch.object(undo, "MAX_BYTES", 10):
            self.waits(PANEL, 75)
            self.log_in()
            undo.at_login(REG)
        self.assertEqual(undo._numbers(PANEL), [73, 74])                  # too big to keep


FC = "-1.fc45"


class PackageBase(Base):
    def setUp(self):
        super().setUp()
        self.offer = {"trayicons": ["1.3" + FC, "1.4" + FC, "1.4.1" + FC], "wheelguard": ["1.15.1" + FC]}
        self.packages = {"trayicons": "1.4" + FC, "wheelguard": "1.15.1" + FC}
        undo.note(REG)

    def update(self, version, mid="trayicons"):
        self.packages[mid] = version + FC
        undo.note(REG)


class Packages(PackageBase):
    def test_what_is_known_before_any_update(self):
        u = self.look("trayicons")
        self.assertEqual((u.installed, u.back_to, u.target, u.updated_from, u.updated_at, u.recent, u.password),
                         ("1.4", "1.3", "1.3" + FC, "", "", False, True))
        self.assertEqual(self.look("wheelguard").target, "")
        self.assertEqual({u.id for u in undo.look(REG, family="fedora")}, {"trayicons", "wheelguard"})

    def test_an_update_leads_back_to_what_this_computer_had(self):
        self.packages["trayicons"] = "1.3" + FC
        undo.note(REG)
        self.update("1.4.1")
        u = self.look("trayicons")
        self.assertEqual((u.back_to, u.updated_from, u.recent), ("1.3", "1.3", True))      # not to 1.4
        self.offer["trayicons"].remove("1.3" + FC)
        u = self.look("trayicons")
        self.assertEqual((u.back_to, u.updated_from, u.recent), ("1.4", "1.3", False))     # its repository let go of it

    def test_two_weeks(self):
        self.update("1.4.1")
        at = State().load().versions["trayicons"]["at"]
        self.assertLess(abs(datetime.now(UTC) - datetime.fromisoformat(at)), timedelta(minutes=1))
        for days, recent in ((13, True), (15, False)):
            with State.locked() as st:
                st.versions["trayicons"]["at"] = (datetime.now(UTC) - timedelta(days=days)).isoformat()
            self.assertIs(self.look("trayicons").recent, recent)
        self.assertEqual(self.look("trayicons").back_to, "1.4")

    def test_the_same_release_for_the_next_fedora_is_no_update(self):
        self.packages["trayicons"] = "1.4-1.fc46"
        undo.note(REG)
        u = self.look("trayicons")
        self.assertEqual((u.updated_from, u.updated_at, u.recent), ("", "", False))

    def test_back_and_again(self):
        self.update("1.4.1")
        asked = []

        def as_root(*args):
            asked.append(args)
            self.packages["trayicons"] = (args[2:] or ("1.4.1" + FC,))[0]
            self.skipped = {"trayicons": ["1.4.1" + FC]} if args[0] == "back" else {}
            return {"ok": True}
        self.assertEqual(undo.go_back(self.mgr, "trayicons", as_root=as_root, family="fedora"),
                         "Tray Icons is back to 1.4. Log out and back in to finish.")
        u = self.look("trayicons")
        self.assertEqual((u.installed, u.skipping, u.skips, u.back_to, u.recent), ("1.4", True, "1.4.1", "1.3", False))
        self.assertEqual(undo.use_newest(self.mgr, "trayicons", as_root=as_root, family="fedora"),
                         "Tray Icons 1.4.1 is installed again. Log out and back in to finish.")
        self.assertEqual(asked, [("back", "trayicons", "1.4" + FC), ("newest", "trayicons")])
        self.assertFalse(self.look("trayicons").skipping)
        with self.assertRaisesRegex(undo.UndoError, "Wheelguard to go back to"):
            undo.go_back(self.mgr, "wheelguard", as_root=as_root, family="fedora")
        with self.assertRaisesRegex(undo.UndoError, "isn’t installed in a way"):
            undo.go_back(self.mgr, "clipperino", as_root=as_root, family="fedora")

    def test_a_version_for_an_older_gnome_is_not_offered(self):
        with State.locked() as st:
            st.versions["trayicons"]["shells"] = ["49", "50"]
        self.update("1.4.1")
        self.assertEqual(self.look("trayicons").back_to, "1.3")

    def test_a_separate_copy_in_the_home_folder(self):
        self.update("1.4.1")
        self.ext(REG.get("trayicons").extension.uuid).mkdir(parents=True)
        self.assertEqual(self.look("trayicons").target, "")

    def test_what_the_computer_can_not_list_its_own_history_tells(self):
        self.update("1.4.1")
        for fam in ("arch", "fedora"):
            with mock.patch("elite.undo._on_offer", lambda fam, pk: ({}, set())):
                u = next(u for u in undo.look(REG, family=fam) if u.id == "trayicons")
            self.assertEqual((u.target, u.recent), ("1.4" + FC, True))

    def test_without_the_root_step_nothing_is_offered(self):
        self.update("1.4.1")
        with mock.patch("elite.undo._can_change_packages", lambda: False):
            u = self.look("trayicons")
        self.assertEqual((u.target, u.updated_from, u.recent), ("", "1.4", False))

    def test_odd_notes_are_no_reason_to_fail(self):
        for odd in ("x", [], {"version": 3}, {"version": "1.4" + FC, "before": "x"},
                    {"version": "1.4" + FC, "before": {"version": ["1"], "shells": 3}, "at": 5}):
            with State.locked() as st:
                st.versions["trayicons"] = odd
            with self.subTest(odd=odd):
                self.look("trayicons")
                undo.note(REG)


class ABadUpdate(PackageBase):
    """At login: a module that stopped working since its update."""

    def tell(self, *states, answer=True, waits=False, on=True):
        """What `elite setup` says at a login where GNOME gives these states, one after the other."""
        self.said, states = [], list(states or ["error"])

        def send(*note):
            self.said.append(note)
            return answer
        def status(_mid):
            return mock.Mock(state=states.pop(0) if len(states) > 1 else states[0], needs_relogin=waits, enabled=on)

        def sleep(seconds):
            self.clock += seconds
        with mock.patch.object(self.mgr, "status", status), mock.patch("elite.undo.time") as time:
            time.monotonic, time.sleep = lambda: self.clock, sleep
            return undo.notify(self.mgr, send=send, family="fedora")

    clock = 1000.0

    def test_it_waits_until_gnome_has_started_the_module(self):
        self.update("1.4.1")
        self.assertEqual(self.tell("waiting-for-login", "inactive", "starting", "active"), [])
        self.assertEqual(self.tell("inactive"), [])                       # GNOME never came to it: at the next login
        self.assertEqual(self.clock, 1000 + 1.5 + 60.5)
        self.assertEqual(self.tell("inactive", on=False), [])             # turned off: nothing to wait for
        self.assertEqual(self.tell("unknown"), [])                        # no GNOME here
        self.assertEqual(self.clock, 1000 + 1.5 + 60.5)
        self.assertEqual(self.tell("waiting-for-login", "inactive", "starting", "error"), ["trayicons"])

    def test_it_is_said_once_for_each_update(self):
        self.assertEqual(self.tell(), [])                                 # no update: nothing to undo
        self.update("1.4.1")
        self.assertEqual(self.tell("active"), [])                         # it works
        self.assertEqual(self.tell(waits=True), [])                       # another version starts at the next login
        self.assertEqual(self.tell(answer=False), [])                     # nobody there to show it: again next time
        self.assertEqual(self.tell(), ["trayicons"])
        self.assertEqual(self.said, [("Tray Icons stopped working", "It was updated from 1.4 to 1.4.1. Click to go "
                                      "back to the version you had.", "undo-trayicons", "trayicons")])
        self.assertEqual((self.tell(), self.said, self.withdrawn), ([], [], []))
        self.offer["trayicons"].append("1.4.2" + FC)
        self.update("1.4.2")
        self.assertEqual(self.withdrawn, ["undo-trayicons"])              # GNOME keeps a note over logins
        self.assertEqual(self.tell("out-of-date"), ["trayicons"])

    def test_the_note_goes_away_once_you_went_back(self):
        self.update("1.4.1")
        self.tell()

        def as_root(*_args):
            self.packages["trayicons"] = "1.4" + FC
        undo.go_back(self.mgr, "trayicons", as_root=as_root, family="fedora")
        self.assertEqual(self.withdrawn, ["undo-trayicons"])

    def test_not_when_the_version_before_is_gone_or_long_ago(self):
        self.update("1.4.1")
        self.offer["trayicons"].remove("1.4" + FC)
        self.assertEqual(self.tell(), [])
        self.offer["trayicons"].append("1.4" + FC)
        with State.locked() as st:
            st.versions["trayicons"]["at"] = (datetime.now(UTC) - timedelta(days=15)).isoformat()
        self.assertEqual(self.tell(), [])

    def test_nothing_is_asked_of_the_package_manager_while_all_is_well(self):
        self.update("1.4.1")
        with mock.patch("elite.undo.look") as look:
            self.tell("active")
        look.assert_not_called()


class OnOffer(unittest.TestCase):
    def test_fedora_asks_packagekit(self):
        class Kit(updates.PackageKit):
            def available(self):
                return True

            def _transaction(self, method, params, timeout, interactive):
                assert (method, interactive) == ("Resolve", False)
                return {"packages": [(1, "trayicons;1.4.1-1.fc45;noarch;installed:trayicons"),
                                     (1, "clipperino;2.0-1.fc45;noarch;installed:@commandline"),
                                     (2, "trayicons;1.4.1-1.fc45;noarch;trayicons"),
                                     (2, "trayicons;1.4-1.fc45;noarch;trayicons"),
                                     (2 | 7 << 16, "trayicons;0:1.3-1.fc45;noarch;trayicons"),
                                     (2, "spawn;7.0-1.fc45;x86_64;fedora")]}      # another program of that name
        self.assertEqual(undo._on_offer("fedora", Kit()),
                         ({"trayicons": ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"]}, {"trayicons"}))
        with mock.patch.object(Kit, "available", return_value=False):
            self.assertEqual(undo._on_offer("fedora", Kit()), ({}, set()))
        with mock.patch.object(Kit, "versions", side_effect=updates.UpdateError("x")):
            self.assertEqual(undo._on_offer("fedora", Kit()), ({}, set()))

    def test_an_update_packagekit_has_not_noticed_yet(self):
        """It goes on for a while with the version before as the installed one, and names that one only as such."""
        class Kit(updates.PackageKit):
            def _transaction(self, *_args):
                return {"packages": [(1, "trayicons;1.4-1.fc45;noarch;installed:trayicons"),
                                     (2, "trayicons;1.3-1.fc45;noarch;trayicons"),
                                     (2, "trayicons;1.4.1-1.fc45;noarch;trayicons"),
                                     # The one installed and nothing else: it hasn't read that repository yet.
                                     (1, "spawn;1.8.3-1.fc45;x86_64;installed:spawn")]}
        self.assertEqual(Kit().versions(["trayicons", "spawn"]),
                         {"trayicons": ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"]})

    def test_ubuntu_asks_apt(self):
        with mock.patch.object(undo._root.Apt, "available", lambda _pm, mid: ["1.4-1"] if mid == "trayicons" else []):
            self.assertEqual(undo._on_offer("debian", None), ({"trayicons": ["1.4-1"]}, {"trayicons"}))

    def test_arch_looks_in_pacmans_cache(self):
        d = fresh_dirs()
        for name in ("trayicons-1.4-1-any.pkg.tar.xz", "trayicons-1.4-1-any.pkg.tar.xz.sig", "download-x",
                     "trayicons-1.4.1-1-any.pkg.tar.zst", "soundmix-0.1.1-1-x86_64.pkg.tar.xz",
                     "bash-5.3-1-x86_64.pkg.tar.zst"):
            (d / name).touch()
        with mock.patch.object(undo, "PACMAN_CACHE", d):
            offer, complete = undo._on_offer("arch", None)
        self.assertEqual((sorted(offer.pop("trayicons")), offer, complete),
                         (["1.4-1", "1.4.1-1"], {"soundmix": ["0.1.1-1"]}, set()))
        with mock.patch.object(undo, "PACMAN_CACHE", Path("/nowhere")):
            self.assertEqual(undo._on_offer("arch", None), ({}, set()))


class AsRoot(unittest.TestCase):
    def ask(self, code, out="", err="", uid=1000):
        with mock.patch("elite.setup.check_command"), mock.patch.object(undo.os, "geteuid", return_value=uid), \
                mock.patch.object(undo.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], code, out, err)) as run:
            try:
                return undo._as_root("back", "trayicons", "1.4-1")
            finally:
                self.argv = run.call_args.args[0]

    def test_the_answers(self):
        self.assertEqual(self.ask(0, '{"ok": true, "installed": "1.4-1"}\n')["installed"], "1.4-1")
        self.assertEqual(self.argv, ["/usr/bin/pkexec", "/usr/libexec/elite-module-version",
                                     "back", "trayicons", "1.4-1"])
        self.ask(0, '{"ok": true}\n', uid=0)
        self.assertEqual(self.argv[0], "/usr/libexec/elite-module-version")
        with self.assertRaises(undo.Declined):
            self.ask(126, "", "Error executing command as another user: Request dismissed\n")
        with self.assertRaisesRegex(undo.UndoError, "didn’t allow it") as cm:
            self.ask(127, "", "Error executing command as another user: Not authorized\n")
        self.assertIn("Not authorized", cm.exception.detail)
        with self.assertRaisesRegex(undo.UndoError, "Try again when it is done") as cm:
            self.ask(1, '{"ok": false, "code": "busy", "message": "Try again when it is done.", "detail": "lock"}\n')
        self.assertEqual((cm.exception.code, cm.exception.detail), ("busy", "lock"))
        for out in ("", "Traceback\n", "[1]\n", '"x"\n'):
            with self.subTest(out=out), self.assertRaisesRegex(undo.UndoError, "Something went wrong"):
                self.ask(1, out, "Traceback")

    def test_only_a_program_that_only_root_can_change(self):
        with mock.patch.object(undo.subprocess, "run") as run, \
                mock.patch.object(moduleversion, "HELPER", "/tmp/elite-module-version"), \
                self.assertRaisesRegex(undo.UndoError, "Install it again"):
            undo._as_root("newest", "trayicons")
        run.assert_not_called()


class Command(Base):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(cli, "_manager", return_value=self.mgr):
            code = cli.main(["undo", *args])
        return code, out.getvalue(), err.getvalue()

    def test_undo(self):
        self.write(PANEL, 72)
        self.log_in()
        self.assertEqual(self.run_cli(), (0, "There is no earlier version of any module to go back to.\n", ""))
        self.waits(PANEL, 73)
        self.log_in()
        self.assertEqual(self.run_cli()[1],
                         "Dash to Panel 73; updated from 72; go back to 72: elite undo dash-to-panel\n")
        self.assertEqual(self.run_cli("dash-to-panel"),
                         (0, "Dash to Panel is back to 72. Log out and back in to finish.\n", ""))
        self.assertEqual(self.run_cli()[1],
                         "Dash to Panel 72; you went back from 73: elite undo --newest dash-to-panel\n")
        code, out, _ = self.run_cli("--json")
        self.assertEqual((code, [(u["id"], u["skips"]) for u in json.loads(out)]), (0, [("dash-to-panel", "73")]))
        code, _, err = self.run_cli("dash-to-panel")
        self.assertEqual((code, err.strip()), (1, "There is no earlier version of Dash to Panel to go back to."))
        self.assertEqual(self.run_cli("--newest", "dash-to-panel")[0], 0)
        self.assertEqual(self.run_cli("no-such-module")[0], 1)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_cli("trayicons", "--newest", "spawn")

    def test_the_login_goes_on_whatever_happens(self):
        with mock.patch("elite.undo.at_login", side_effect=RuntimeError("x")), \
                mock.patch.object(cli, "_manager", return_value=self.mgr), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.main(["takeover", "--login"]), 0)
        self.assertIn("couldn't note the modules' versions", err.getvalue())

    def test_the_login_step_keeps_the_copies(self):
        self.write(PANEL, 72)
        with mock.patch.object(cli, "_manager", return_value=self.mgr), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["takeover", "--login"]), 0)
        self.assertEqual(undo._numbers(PANEL), [72])


if __name__ == "__main__":
    unittest.main()
