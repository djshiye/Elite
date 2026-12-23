"""Undoing a module's update (elite.undo): what is offered, and the four that live in the home folder.

The root step for the packages has its own tests (test_moduleversion.py)."""

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from helpers import REPO, FakeServices, fresh_dirs, reset_keys

from elite import cli, modules, moduleversion, registry, undo, updates
from elite.shell import ShellError, read_metadata, version_label
from elite.state import State

REG = registry.from_dict(registry.build_registry(REPO / "modules", "51"), source="modules")
PANEL, LIST = "dash-to-panel@jderose9.github.com", "extension-list@tu.berry"


class Shell:
    """GNOME Shell isn't running: only the files count."""

    def available(self):
        return False

    def shell_version(self):
        raise ShellError("not running")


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
                ("elite.undo._on_offer", lambda fam, pk, modules: {m: self.offer.get(m, []) for m in modules}),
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

        self.assertEqual(str(undo.go_back(self.mgr, "dash-to-panel")),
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

        self.assertEqual(undo.use_newest(self.mgr, "dash-to-panel"), undo.Done(
            "Dash to Panel 73 is installed again", "Log out and back in to finish.", "73", True))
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
        self.assertEqual(str(undo.go_back(self.mgr, "extension-list")),
                         "Extension List is back to the version before. Log out and back in to finish.")
        self.assertNotIn("version-name", read_metadata(self.ext(LIST)))
        self.assertEqual((self.look("extension-list").skipping, self.look("extension-list").skips), (True, ""))
        self.assertEqual(version_label(read_metadata(self.ext(LIST))), "38")     # the files tell of a new login
        self.assertEqual(str(undo.use_newest(self.mgr, "extension-list")),
                         "Extension List is installed again. Log out and back in to finish.")

    def test_without_a_copy_of_the_newer_one_gnome_fetches_it(self):
        self.updated(72, 73)
        undo.go_back(self.mgr, "dash-to-panel")
        shutil.rmtree(undo.copies(PANEL) / "73")
        # GNOME asks with the number it read at login, and puts an update in place at the next one.
        self.assertEqual(str(undo.use_newest(self.mgr, "dash-to-panel")),
                         "Dash to Panel isn’t held back any more. GNOME fetches the newest version after your next "
                         "login, and starts it at the one after that.")
        meta = read_metadata(self.ext(PANEL))
        self.assertEqual((meta["version"], "elite-version" in meta, "elite-skips" in meta), (72, False, False))
        self.assertFalse(self.look("dash-to-panel").skipping)

    def test_what_is_not_offered(self):
        self.write(PANEL, 72, shells=("50",))
        self.log_in()
        self.waits(PANEL, 73)
        self.log_in()
        self.assertEqual(self.look("dash-to-panel").target, "")           # made for an older GNOME only
        with self.assertRaisesRegex(undo.UndoError, "can’t see an earlier version of Dash to Panel"):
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
        self.assertEqual(self.look("dash-to-panel").target, "")
        with self.assertRaisesRegex(undo.UndoError, "can’t see an earlier version"):
            undo.go_back(self.mgr, "dash-to-panel")
        with self.assertRaisesRegex(undo.UndoError, "damaged"):
            undo._swap(REG.get("dash-to-panel"), undo.copies(PANEL) / "72")
        self.assertEqual(self.tree(self.ext(PANEL)), before)
        # And a damaged extension is never kept as a copy.
        shutil.rmtree(undo.copies(PANEL))
        (self.ext(PANEL) / "extension.js").write_bytes(b"")
        undo.at_login(REG)
        self.assertEqual(undo._numbers(PANEL), [])

    def leftovers(self):
        return [p.name for d in (undo.copies(PANEL), self.ext(PANEL).parent) if d.is_dir()
                for p in d.iterdir() if p.name.startswith(".")]

    def test_whenever_it_fails_the_extension_is_as_it_was(self):
        """At each of the renames, by an error and by Ctrl-C: all of it or nothing, and nothing left lying around."""
        self.updated(72, 73)
        before = self.tree(self.ext(PANEL))
        real = os.rename
        for step in (0, 1):
            for error, raised in ((OSError(28, "No space left on device"), undo.UndoError),
                                  (KeyboardInterrupt(), KeyboardInterrupt)):
                renames = []

                def rename(src, dest, step=step, error=error, renames=renames):
                    if Path(dest).parent == self.ext(PANEL).parent:      # not that of a new copy
                        renames.append(dest)
                        if len(renames) == step + 1:
                            raise error
                    real(src, dest)
                with self.subTest(step=step, error=error), mock.patch("os.rename", rename):
                    self.assertRaises(raised, undo.go_back, self.mgr, "dash-to-panel")
                self.assertEqual(self.tree(self.ext(PANEL)), before)
                self.assertEqual(self.leftovers(), [])

    def test_a_full_disk_in_one_sentence(self):
        self.updated(72, 73)
        before = self.tree(self.ext(PANEL))
        many = shutil.Error([(f"/a/{n}", f"/b/{n}", "[Errno 28] No space left on device: '/b'") for n in range(400)])
        for error, message, code in ((many, moduleversion.FULL, "disk"),
                                     (OSError(122, "Disk quota exceeded"), moduleversion.FULL, "disk"),
                                     (OSError(13, "No"), "The files of Dash to Panel couldn’t be changed.", "")):
            with self.subTest(error=str(error)[:60]), mock.patch("shutil.copytree", side_effect=error), \
                    self.assertRaises(undo.UndoError) as cm:
                undo.go_back(self.mgr, "dash-to-panel")
            self.assertEqual((str(cm.exception), cm.exception.code), (message, code))
            self.assertLessEqual(len(cm.exception.detail), 1000)
            self.assertEqual(self.tree(self.ext(PANEL)), before)

    def test_one_cut_off_between_its_renames_is_mended_at_the_next_login(self):
        """A crash: neither the new folder nor the old one has the extension's name."""
        self.updated(72, 73)
        before = self.tree(self.ext(PANEL))
        new, old = undo._beside(self.ext(PANEL))
        shutil.copytree(undo.copies(PANEL) / "72", new)
        self.ext(PANEL).rename(old)
        (undo.copies(PANEL) / ".new-abc" / "copy").mkdir(parents=True)              # and a copy cut off
        undo.at_login(REG)
        self.assertEqual(self.tree(self.ext(PANEL)), before)
        self.assertEqual(self.leftovers(), [])
        # After its last rename: done, only the old one was still there.
        shutil.copytree(self.ext(PANEL), old)
        undo.at_login(REG)
        self.assertEqual((self.tree(self.ext(PANEL)), self.leftovers()), (before, []))

    def test_only_one_at_a_time_changes_the_files(self):
        self.updated(72, 73)
        with undo._alone(), mock.patch.object(undo, "time") as time:
            time.monotonic.side_effect = range(100)
            with self.assertRaisesRegex(undo.UndoError, "already") as cm:
                undo.go_back(self.mgr, "dash-to-panel")
        self.assertEqual((cm.exception.code, self.look("dash-to-panel").installed), ("busy", "73"))
        self.assertIn("back to 72", str(undo.go_back(self.mgr, "dash-to-panel")))

    def test_every_copy_is_on_the_disk_before_it_gets_its_name(self):
        """After a power cut a folder that was renamed just before is there, and its files are empty."""
        self.write(PANEL, 72)
        self.log_in()
        self.waits(PANEL, 73)
        self.log_in()
        events = []
        fsync, rename = os.fsync, os.rename

        def synced(fd):
            events.append(os.readlink(f"/proc/self/fd/{fd}"))
            fsync(fd)

        def renamed(src, dest):
            files = {str(p) for p in [Path(src), *Path(src).rglob("*")]}
            if "old" not in str(dest):
                self.assertLessEqual(files, set(events), f"{src} isn't on the disk yet")
            events.append(f"-> {dest}")
            rename(src, dest)
        with mock.patch("os.fsync", synced), mock.patch("os.rename", renamed):
            undo.go_back(self.mgr, "dash-to-panel")
            named = events.index(f"-> {self.ext(PANEL)}")
            self.assertEqual(events[named + 1], str(self.ext(PANEL).parent))     # and the new name itself
            shutil.rmtree(undo.copies(PANEL))
            self.write(LIST, 5)
            events.clear()
            undo.at_login(REG)
        self.assertIn(f"-> {undo.copies(LIST) / '5'}", events)

    def test_a_copy_that_is_damaged_is_made_again(self):
        self.updated(72, 73)
        self.log_in()
        (undo.copies(PANEL) / "73" / "extension.js").write_bytes(b"")
        self.log_in()
        self.assertEqual(self.tree(undo.copies(PANEL) / "73"), self.tree(self.ext(PANEL)))

    def test_a_put_back_version_is_never_kept_as_the_newer_one(self):
        self.updated(72, 73)
        undo.go_back(self.mgr, "dash-to-panel")
        shutil.rmtree(undo.copies(PANEL))
        self.log_in()
        self.assertEqual(undo._numbers(PANEL), [])
        self.assertNotIn("elite-version", str(self.tree(undo.copies(PANEL)) if undo.copies(PANEL).is_dir() else ""))

    def test_the_kept_copy_repairs_a_damaged_extension(self):
        self.updated(72, 73)
        self.log_in()
        panel, whole = REG.get("dash-to-panel"), self.tree(self.ext(PANEL))
        self.assertEqual(undo.kept(panel), "73")
        (self.ext(PANEL) / "extension.js").write_bytes(b"")
        undo.put_kept_back(panel)
        self.assertEqual(self.tree(self.ext(PANEL)), whole)
        undo.go_back(self.mgr, "dash-to-panel")                          # the one put back stays put back
        back = self.tree(self.ext(PANEL))
        (self.ext(PANEL) / "metadata.json").write_bytes(b"")
        with self.assertRaisesRegex(undo.UndoError, "damaged. `elite repair` puts them back"):
            undo.go_back(self.mgr, "dash-to-panel")
        undo.put_kept_back(panel)
        self.assertEqual(self.tree(self.ext(PANEL)), back)
        self.assertTrue(self.look("dash-to-panel").skipping)
        shutil.rmtree(undo.copies(PANEL))
        self.assertEqual((undo.kept(panel), undo.kept(REG.get("trayicons"))), ("", ""))
        self.assertRaises(undo.UndoError, undo.put_kept_back, panel)

    def test_exactly_what_the_person_agreed_to(self):
        self.updated(72, 73)
        self.waits(PANEL, 74)
        self.log_in()                                                    # the question was about 73
        with self.assertRaisesRegex(undo.Changed, "Dash to Panel 74 is installed by now, so nothing was changed"):
            undo.go_back(self.mgr, "dash-to-panel", now="73", target="72")
        with self.assertRaisesRegex(undo.Changed, "isn’t there any more"):
            undo.go_back(self.mgr, "dash-to-panel", now="74", target="71")
        self.assertEqual(self.look("dash-to-panel").installed, "74")
        self.assertEqual(undo.go_back(self.mgr, "dash-to-panel", now="74", target="73").version, "73")
        with self.assertRaises(undo.Changed):
            undo.use_newest(self.mgr, "dash-to-panel", now="74")
        self.assertEqual(undo.use_newest(self.mgr, "dash-to-panel", now="73").version, "74")

    def test_the_gnome_that_runs_counts(self):
        """Not the one this Elite was made for: Arch has a new GNOME before Elite has a build for it."""
        self.write(PANEL, 72, shells=("51",))
        self.log_in()
        self.waits(PANEL, 73, shells=("51", "52"))
        self.log_in()
        for gnome, target in (("51", "72"), ("52", ""), ("", "72")):
            u = undo.look(REG, family="fedora", gnome=gnome, only="dash-to-panel")[0]
            self.assertEqual((u.target, u.recent), (target, bool(target)), gnome)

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
        # (the numbers here are made up: an Elite that takes all of them)
        oldest = mock.patch.dict(moduleversion.MINIMUM, trayicons="1.0")
        oldest.start()
        self.addCleanup(oldest.stop)

        self.asked: list[tuple[str, ...]] = []

    def update(self, version, mid="trayicons"):
        self.packages[mid] = version + FC
        undo.note(REG)


class Packages(PackageBase):
    def test_nothing_older_than_elites_package_takes(self):
        self.update("1.4.1")
        with mock.patch.dict(moduleversion.MINIMUM, trayicons="1.4"):
            self.assertEqual(self.look("trayicons").back_to, "1.4")
        with mock.patch.dict(moduleversion.MINIMUM, trayicons="1.4.1"):
            u = self.look("trayicons")
            self.assertEqual((u.back_to, u.target, u.recent), ("", "", False))
            with self.assertRaises(undo.UndoError):
                self.back()
        self.assertEqual(self.asked, [])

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

    def as_root(self, *args):
        """What the root step does when all goes well."""
        self.asked.append(args)
        mid, what, *versions = args
        self.packages[mid] = versions[1] if what == "back" else max(self.offer[mid], key=moduleversion.order)
        self.skipped = {mid: [versions[0]]} if what == "back" else {}
        return {"ok": True}

    def back(self, **kw):
        return undo.go_back(self.mgr, "trayicons", as_root=self.as_root, family="fedora", **kw)

    def newest(self, **kw):
        return undo.use_newest(self.mgr, "trayicons", as_root=self.as_root, family="fedora", **kw)

    def test_back_and_again(self):
        self.update("1.4.1")
        self.assertEqual(str(self.back()), "Tray Icons is back to 1.4. Log out and back in to finish.")
        u = self.look("trayicons")
        self.assertEqual((u.installed, u.skipping, u.skips, u.back_to, u.recent), ("1.4", True, "1.4.1", "1.3", False))
        self.assertEqual(str(self.newest()), "Tray Icons 1.4.1 is installed again. Log out and back in to finish.")
        self.assertEqual(self.asked, [("trayicons", "back", "1.4.1" + FC, "1.4" + FC), ("trayicons", "newest")])
        self.assertFalse(self.look("trayicons").skipping)
        with self.assertRaisesRegex(undo.UndoError, "Wheelguard to go back to"):
            undo.go_back(self.mgr, "wheelguard", as_root=self.as_root, family="fedora")
        with self.assertRaisesRegex(undo.UndoError, "isn’t installed in a way"):
            undo.go_back(self.mgr, "clipperino", as_root=self.as_root, family="fedora")
        with self.assertRaisesRegex(undo.UndoError, "isn’t held back"):
            self.newest()

    def test_again_only_when_it_was_here_before(self):
        self.update("1.4.1")
        self.back()
        self.offer["trayicons"].append("1.4.2" + FC)
        self.assertEqual(self.newest().title, "Tray Icons 1.4.2 is installed")

    def test_nobody_is_asked_again_once_the_person_agreed(self):
        """The question named two versions. The package manager had its say then, and has it again in the root step."""
        self.update("1.4.1")
        with mock.patch("elite.undo._on_offer") as asked:
            done = self.back(now="1.4.1" + FC, target="1.4" + FC)
            self.assertEqual((done.title, done.version), ("Tray Icons is back to 1.4", "1.4"))
            self.newest(now="1.4" + FC)
        asked.assert_not_called()
        self.assertEqual(self.asked, [("trayicons", "back", "1.4.1" + FC, "1.4" + FC), ("trayicons", "newest")])

    def test_another_version_by_now(self):
        self.update("1.4.1")
        self.update("1.4.2")
        with self.assertRaisesRegex(undo.Changed, "Tray Icons 1.4.2 is installed by now, so nothing was changed"):
            self.back(now="1.4.1" + FC, target="1.4" + FC)
        with self.assertRaises(undo.Changed):
            self.newest(now="1.4" + FC)
        self.assertEqual(self.asked, [])

        def changed(*_args):                                             # in the middle of the password dialog
            raise undo.UndoError("1.4.3 is installed by now.", code="changed")
        with self.assertRaisesRegex(undo.Changed, "Tray Icons was updated in the meantime"):
            undo.go_back(self.mgr, "trayicons", as_root=changed, family="fedora")

    def test_done_stays_done_when_elite_can_not_write_it_down(self):
        self.update("1.4.1")
        for error in (OSError(28, "No space left on device"), PermissionError(13, "Permission denied")):
            with mock.patch.object(State, "locked", side_effect=error):
                self.assertEqual(self.back(now="1.4.1" + FC, target="1.4" + FC).version, "1.4")
                self.assertEqual(self.newest().title, "Tray Icons 1.4.1 is installed again")

    def test_what_is_left_to_do(self):
        def status(**kw):
            values = {"state": "active", "enabled": True, "loaded_version": "1.4.1", "disk_version": "1.4", **kw}
            return mock.patch.object(self.mgr, "status", return_value=mock.Mock(**values))
        self.update("1.4.1")
        log_out = "Log out and back in to finish."
        for values, text, waits in (
                ({}, log_out, True),
                ({"loaded_version": "1.4"}, "GNOME never stopped running that version, so there is nothing else to do.",
                 False),                                                 # undone before the first new login
                ({"loaded_version": None, "disk_version": None}, log_out, True),       # SoundMix: no numbers to tell by
                ({"loaded_version": "1.4", "state": "error"}, log_out, True),
                ({"enabled": False, "state": "inactive"}, "It’s turned off, so there is nothing else to do.", False),
                ({"enabled": False, "state": "unknown"}, log_out, True)):
            with self.subTest(values=values), status(**values):
                done = self.back(now=self.packages["trayicons"], target="1.4" + FC)
                self.assertEqual((done.text, done.needs_login), (text, waits))
            self.update("1.4.1")
        with status(loaded_version="1.15", disk_version="1.15"):          # its service may have been started anew
            self.packages["wheelguard"] = "1.15.1" + FC
            self.assertTrue(undo.go_back(self.mgr, "wheelguard", as_root=self.as_root, family="fedora",
                                         now="1.15.1" + FC, target="1.15" + FC).needs_login)
        with mock.patch.object(self.mgr, "status", side_effect=ShellError("x")):
            self.assertTrue(self.back(now="1.4.1" + FC, target="1.4" + FC).needs_login)

    def test_only_the_packages_own_number_differs(self):
        self.packages["trayicons"] = "1.4.1-1.fc45"
        undo.note(REG)
        self.packages["trayicons"] = "1.4.1-2.fc45"
        undo.note(REG)
        self.offer["trayicons"].append("1.4.1-2.fc45")
        u = self.look("trayicons")
        self.assertEqual((u.installed, u.back_to, u.updated_from), ("1.4.1-2", "1.4.1-1", "1.4.1-1"))
        self.assertEqual(self.back().title, "Tray Icons is back to 1.4.1-1")
        self.assertEqual(self.look("trayicons").skips, "1.4.1-2")

    def test_arch_says_when_a_newer_one_is_out(self):
        """pacman can only skip a name, so the newer one waits as well until pacman has something else to do."""
        self.update("1.4.1")
        self.back()
        for newest, newer in (("1.4.1-1", ""), ("1.4.2-1", "1.4.2"), ("", "")):
            with mock.patch.object(moduleversion.Pacman, "newest", return_value=newest):
                u = next(u for u in undo.look(REG, family="arch") if u.id == "trayicons")
            self.assertEqual((u.skipping, u.newer), (True, newer))

    def test_a_version_for_an_older_gnome_is_not_offered(self):
        with State.locked() as st:
            st.versions["trayicons"]["shells"] = ["49", "50"]
        self.offer["trayicons"].insert(2, "1.4.0.1" + FC)
        self.update("1.4.1")
        self.assertEqual(self.look("trayicons").back_to, "1.4.0.1")       # not 1.4, and 1.3 before it wasn't either
        self.offer["trayicons"].remove("1.4.0.1" + FC)
        self.assertEqual(self.look("trayicons").target, "")

    def test_a_separate_copy_in_the_home_folder(self):
        self.update("1.4.1")
        self.ext(REG.get("trayicons").extension.uuid).mkdir(parents=True)
        self.assertEqual(self.look("trayicons").target, "")

    def test_what_nobody_can_list_this_computers_history_tells(self):
        self.update("1.4.1")
        for fam, kw in (("arch", {}), ("fedora", {}), ("fedora", {"ask": False})):
            with mock.patch("elite.undo._on_offer", return_value={}) as asked, \
                    mock.patch("elite.undo._in_pacman_cache", return_value=["1.3-1"] if fam == "arch" else []):
                u = next(u for u in undo.look(REG, family=fam, **kw) if u.id == "trayicons")
            self.assertEqual((u.target, u.recent), ("1.4" + FC, True))
            self.assertIs(asked.called, not kw)
        with State.locked() as st:                                       # and pacman's cache, without a history
            del st.versions["trayicons"]["before"]
        with mock.patch("elite.undo._on_offer", return_value={}), \
                mock.patch("elite.undo._in_pacman_cache", return_value=["1.3-1", "1.4-1"]):
            u = next(u for u in undo.look(REG, family="arch") if u.id == "trayicons")
        self.assertEqual((u.target, u.recent), ("1.4-1", False))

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

    def test_a_change_that_outlives_the_window_is_told_under_the_same_name(self):
        """How it went replaces "Tray Icons stopped working", and a click opens the module's page too."""
        with mock.patch("elite.takeover._send_notification", return_value=True) as send:
            self.assertTrue(undo.tell("trayicons", "Tray Icons is back to 1.4", "Log out and back in to finish."))
        send.assert_called_once_with("Tray Icons is back to 1.4", "Log out and back in to finish.", "undo-trayicons",
                                     "trayicons")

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
    ALL = list(updates.MODULE_PACKAGES)

    def test_fedora_asks_packagekit_and_dnf_for_the_rest(self):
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
        kit = {"trayicons": ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"]}
        rest = [m for m in self.ALL if m != "trayicons"]
        with mock.patch.object(undo, "_ask_dnf", return_value={"spawn": ["1.8.2-1.fc45"]}) as dnf:
            self.assertEqual(undo._on_offer("fedora", Kit(), self.ALL), kit | {"spawn": ["1.8.2-1.fc45"]})
            dnf.assert_called_once_with(rest)
            for broken in (mock.patch.object(Kit, "available", return_value=False),
                           mock.patch.object(Kit, "versions", side_effect=updates.UpdateError("x"))):
                with broken:
                    self.assertEqual(undo._on_offer("fedora", Kit(), self.ALL), {"spawn": ["1.8.2-1.fc45"]})
            dnf.reset_mock()
            self.assertEqual(undo._on_offer("fedora", Kit(), ["trayicons"]), kit)
            dnf.assert_not_called()                                      # it takes a second or two

    def test_dnf_as_the_person(self):
        out = ("trayicons trayicons 1.4-1.fc45\ntrayicons trayicons 1.4.1-1.fc45\nspawn fedora 7.0-1.fc45\n"
               "bash fedora 5.3-1\nodd\n")
        with mock.patch.object(undo.os.path, "exists", lambda p: "wheelguard" not in p), \
                mock.patch.object(undo.os, "access", return_value=True), \
                mock.patch.object(undo.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], 0, out, "")) as run:
            self.assertEqual(undo._ask_dnf(["trayicons", "spawn", "wheelguard"]),
                             {"trayicons": ["1.4-1.fc45", "1.4.1-1.fc45"]})
            argv = run.call_args.args[0]
            self.assertEqual(argv[:5], ["/usr/bin/dnf5", "-y", "-q", "--repo=trayicons", "--repo=spawn"])
            self.assertEqual(argv[-2:], ["trayicons", "spawn"])
            run.side_effect = subprocess.TimeoutExpired("dnf5", 60)
            self.assertEqual(undo._ask_dnf(["trayicons"]), {})
            run.reset_mock()
            self.assertEqual(undo._ask_dnf(["wheelguard"]), {})          # no repository of its own: dnf would complain
            run.assert_not_called()

    def test_an_update_packagekit_has_not_noticed_yet(self):
        """It goes on for a while with the version before as the installed one, and names that one only as such."""
        for origin in ("trayicons", "elite-setup-trayicons", "@commandline"):
            class Kit(updates.PackageKit):
                def _transaction(self, *_args, origin=origin):
                    return {"packages": [(1, f"trayicons;1.4-1.fc45;noarch;installed:{origin}"),
                                         (2, "trayicons;1.3-1.fc45;noarch;trayicons"),
                                         (2, "trayicons;1.4.1-1.fc45;noarch;trayicons"),
                                         # The one installed and nothing else: it hasn't read that repository yet.
                                         (1, "spawn;1.8.3-1.fc45;x86_64;installed:spawn")]}
            self.assertEqual(Kit().versions(["trayicons", "spawn"]),
                             {"trayicons": ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"]})

    def test_ubuntu_asks_apt(self):
        with mock.patch.object(undo._root.Apt, "listed", lambda _pm, modules: {"trayicons": ["1.4-1"]}):
            self.assertEqual(undo._on_offer("debian", None, self.ALL), {"trayicons": ["1.4-1"]})

    def test_arch_looks_in_pacmans_cache(self):
        self.assertEqual(undo._on_offer("arch", None, self.ALL), {})      # its index names only the newest
        d = fresh_dirs()
        for name in ("trayicons-1.4-1-any.pkg.tar.xz", "trayicons-1.4-1-any.pkg.tar.xz.sig", "download-x",
                     "trayicons-1.4.1-1-any.pkg.tar.zst", "soundmix-0.1.1-1-x86_64.pkg.tar.xz",
                     "bash-5.3-1-x86_64.pkg.tar.zst"):
            (d / name).touch()
        with mock.patch.object(undo, "PACMAN_CACHE", d):
            self.assertEqual([sorted(undo._in_pacman_cache(m)) for m in ("trayicons", "soundmix", "spawn")],
                             [["1.4-1", "1.4.1-1"], ["0.1.1-1"], []])
        with mock.patch.object(undo, "PACMAN_CACHE", Path("/nowhere")):
            self.assertEqual(undo._in_pacman_cache("trayicons"), [])


class AsRoot(unittest.TestCase):
    def ask(self, code, out="", err="", uid=1000):
        with mock.patch("elite.setup.check_command"), mock.patch.object(undo.os, "geteuid", return_value=uid), \
                mock.patch.object(undo.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], code, out, err)) as run:
            try:
                return undo._as_root("trayicons", "back", "1.4.1-1", "1.4-1")
            finally:
                self.argv = run.call_args.args[0]

    def test_the_answers(self):
        self.assertEqual(self.ask(0, '{"ok": true, "installed": "1.4-1"}\n')["installed"], "1.4-1")
        self.assertEqual(self.argv, ["/usr/bin/pkexec", "/usr/libexec/elite-module-version",
                                     "trayicons", "back", "1.4.1-1", "1.4-1"])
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
            undo._as_root("trayicons", "newest")
        run.assert_not_called()

    def test_ctrl_c_does_not_lose_sight_of_a_change_that_is_under_way(self):
        def ask(script):
            with tempfile.TemporaryDirectory() as d, mock.patch("elite.setup.check_command"), \
                    mock.patch.object(undo.os, "geteuid", return_value=1000):
                pkexec = Path(d) / "pkexec"
                pkexec.write_text(f"#!/bin/sh\n{script}\n")
                pkexec.chmod(0o755)
                with mock.patch.object(undo, "PKEXEC", str(pkexec)):
                    return undo._as_root("trayicons", "newest")
        before = signal.getsignal(signal.SIGINT)
        # The terminal sends it to both. The root step doesn't stop for it, so Elite waits for its answer as well.
        answer = ask("kill -INT $PPID; sleep 0.2; echo '{\"ok\": true, \"installed\": \"1.4-1\"}'")
        self.assertEqual(answer["installed"], "1.4-1")
        with self.assertRaises(undo.Declined):                           # it still ends the password dialog
            ask("kill -INT $$; sleep 5")
        self.assertIs(signal.getsignal(signal.SIGINT), before)


class WayOut(PackageBase):
    """What `elite status` and Check and repair say about a module that doesn't run."""

    def way(self, mid="trayicons"):
        with mock.patch("elite.undo._family", return_value="fedora"), mock.patch("elite.undo._on_offer") as asked:
            said = undo.way_out(self.mgr, mid)
        asked.assert_not_called()                                        # it is asked at every look
        return said

    def test_it(self):
        self.assertEqual(self.way(), ("", ""))                           # no update: another version wouldn't help
        self.update("1.4.1")
        self.assertEqual(self.way(), ("It was updated from 1.4 to 1.4.1. You can go back to the version before.",
                                      "elite undo trayicons"))
        self.packages["trayicons"], self.skipped = "1.4" + FC, {"trayicons": ["1.4.1" + FC]}
        undo.note(REG)
        self.assertEqual(self.way(), ("You went back from 1.4.1, so that one is skipped. You can use it again.",
                                      "elite undo --newest trayicons"))
        self.assertEqual(self.way("wheelguard"), ("", ""))
        self.assertEqual(self.way("clipperino"), ("", ""))
        for n in (38, 39):                                               # without a number people know
            self.waits(LIST, n)
            self.log_in()
        self.assertEqual(self.way("extension-list")[0],
                         "It was updated a short while ago. You can go back to the version before.")

    def test_status_says_it(self):
        self.update("1.4.1")
        broken = modules.ModuleStatus(id="trayicons", name="Tray Icons", category="", origin="own", version="1",
                                      parts=("extension",), installed=True, enabled=True, state=modules.ERROR,
                                      error="TypeError: x is null")
        with mock.patch("elite.undo._family", return_value="fedora"):
            said = [i.message for i in self.mgr.health([broken]) if i.module_id == "trayicons"]
            broken.state = modules.OUT_OF_DATE
            said += [i.message for i in self.mgr.health([broken]) if i.module_id == "trayicons"]
        how = "It was updated from 1.4 to 1.4.1. You can go back to the version before. Run `elite undo trayicons`."
        self.assertEqual(said, [f"Tray Icons failed to start: TypeError: x is null. {how}",
                                f"Tray Icons doesn't support this GNOME version yet. {how}"])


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
        self.assertEqual(self.run_cli(), (0, "Elite can’t see an earlier version of any module to go back to.\n", ""))
        self.waits(PANEL, 73)
        self.log_in()
        self.assertEqual(self.run_cli()[1], "Dash to Panel 73, updated from 72\n"
                                            "  elite undo dash-to-panel: go back to 72\n")
        self.assertEqual(self.run_cli("dash-to-panel"),
                         (0, "Dash to Panel is back to 72. Log out and back in to finish.\n", ""))
        self.assertEqual(self.run_cli()[1], "Dash to Panel 72, 73 is skipped\n"
                                            "  elite undo --newest dash-to-panel: use 73\n")
        code, out, _ = self.run_cli("--json")
        self.assertEqual((code, [(u["id"], u["skips"]) for u in json.loads(out)]), (0, [("dash-to-panel", "73")]))
        code, _, err = self.run_cli("dash-to-panel")
        self.assertEqual((code, err.strip()), (1, "Elite can’t see an earlier version of Dash to Panel to go back to."))
        code, out, _ = self.run_cli("--newest", "dash-to-panel", "--json")
        self.assertEqual((code, json.loads(out)), (0, {
            "ok": True, "message": "Dash to Panel 73 is installed again. Log out and back in to finish.",
            "version": "73", "needs_login": True}))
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
