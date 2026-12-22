"""When Fedora Glass's own command runs after a change, and when it doesn't (elite_app/backends/applier.py)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from elite_app.backends import applier as applier_module
from elite_app.backends.store import JsonStore
from elite_app.registry import JsonKey

from ._bridge_fixtures import VENDOR, spin

KEYS = (JsonKey("frost", "double", "Frost", default=0.45, min=0, max=1),
        JsonKey("radius", "int", "Corner radius", default=18, min=0, max=32))
APP = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def short_pause(monkeypatch):
    monkeypatch.setattr(applier_module.Applier, "PAUSE_MS", 100)


class Desk:
    """Fedora Glass as Elite's applier sees it: a settings file, a command that logs its start and end, a switch."""
    def __init__(self, folder: Path, does: str = "", on: bool = True):
        self.settings, self.note, self.log = folder / "settings.json", folder / "state/waits.json", folder / "log"
        self.on, self.said, self.starts, self.rests = on, [], 0, 0
        self.command = ("sh", "-c", f"echo start >> '{self.log}'; {does or ':'}; r=$?; echo end >> '{self.log}'; exit $r")
        self.open()

    def open(self) -> JsonStore:
        """Elite starts (again)."""
        self.store = JsonStore(str(self.settings), KEYS, apply=self.command, turns_on=("targets", "glass"))
        self.store.connect("problem", lambda _s, text: self.said.append(text))
        self.store.follow(lambda: self.on, self.start, self.rest, self.note)
        self.store.applier.catch_up()
        return self.store

    def start(self):
        self.starts += 1

    def rest(self):
        self.rests += 1

    def switch(self, on: bool) -> None:
        self.on = on
        self.store.applier.catch_up()

    @property
    def lines(self) -> list[str]:
        return self.log.read_text().split() if self.log.exists() else []

    @property
    def runs(self) -> int:
        return self.lines.count("end")

    def quiet(self) -> int:
        """How often it ran, once nothing runs and nothing is about to."""
        assert spin(lambda: not self.store.applier.busy)
        assert not spin(lambda: self.store.applier.busy, 0.2)
        return self.runs


def test_a_change_made_while_it_is_off_waits_and_is_put_on_once(tmp_path):
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)
    assert d.quiet() == 0 and json.loads(d.settings.read_text())["frost"] == 0.3
    assert json.loads(d.note.read_text()) == {"waits": {"frost": 0.45}, "whole": False, "again": False}
    assert d.note.stat().st_mode & 0o777 == 0o600
    d.open()                                         # Elite closed and opened again, still off
    assert d.quiet() == 0 and d.note.exists()
    d.switch(True)
    assert d.quiet() == 1 and not d.note.exists()
    d.switch(False), d.switch(True)
    assert d.quiet() == 1                            # nothing waits any more


def test_what_is_back_to_what_it_was_isnt_put_on(tmp_path):
    d = Desk(tmp_path, on=False)
    d.settings.write_text(json.dumps({"frost": 0.4}))
    d.open()
    d.store.set("frost", 0.9)
    d.store.set("frost", 0.4)
    d.store.set("radius", 12)                        # not in the file before
    d.store.reset("radius")
    d.switch(True)
    assert d.quiet() == 0 and not d.note.exists()


def test_one_runs_at_a_time_and_a_change_meanwhile_is_put_on_after_it(tmp_path):
    d = Desk(tmp_path, "sleep 0.6")
    d.store.set("frost", 0.3)
    assert spin(lambda: d.lines == ["start"]) and d.store.applier.running
    d.store.set("frost", 0.4)
    assert spin(lambda: d.runs == 2, 5) and d.quiet() == 2
    assert d.lines == ["start", "end"] * 2 and (d.starts, d.rests) == (2, 1)      # at rest once, after both


def test_a_setting_written_as_it_was_is_no_change(tmp_path):
    d = Desk(tmp_path, "sleep 0.4")
    d.store.set("frost", 0.3)
    assert d.store.moved is True and spin(lambda: d.store.applier.running)
    d.store.set("frost", 0.3)
    assert d.store.moved is False and d.quiet() == 1
    # It makes the settings file newer than the note, though. What waits goes on waiting all the same.
    d.on = False
    d.store.set("frost", 0.4)
    assert d.quiet() == 1
    d.store.set("frost", 0.4)
    assert d.quiet() == 1
    d.on = True
    d.open()
    assert d.quiet() == 2


def test_a_slider_moved_and_moved_back_while_it_runs_is_put_on_as_it_is_now(tmp_path):
    """The command may have read the settings in between. An Undo forgets what a setup asked for, not that."""
    d = Desk(tmp_path, f"sleep 0.3; cp '{tmp_path}/settings.json' '{tmp_path}/desktop'; sleep 0.3")
    d.store.set("frost", 0.3)
    assert spin(lambda: d.lines == ["start"])
    d.store.set("frost", 0.9)
    assert spin(lambda: (tmp_path / "desktop").exists())
    d.store.set("frost", 0.3)
    d.store.applier.forget_whole()
    assert d.quiet() == 2 and json.loads((tmp_path / "desktop").read_text())["frost"] == 0.3


def test_turned_off_a_moment_after_a_change_nothing_runs(tmp_path):
    d = Desk(tmp_path)
    d.store.set("frost", 0.3)
    d.switch(False)
    assert not d.store.applier.busy and d.rests == 1              # at once, not when the pause is over
    assert d.quiet() == d.starts == 0 and json.loads(d.note.read_text()) == {"waits": {"frost": 0.45}, "whole": False, "again": False}


def test_off_by_its_own_settings_it_still_does_the_rest(tmp_path):
    d = Desk(tmp_path, on=False)
    d.settings.write_text(json.dumps({"targets": {"glass": False}}))
    d.open().set("frost", 0.5)
    assert d.quiet() == 1


def test_all_of_it_is_put_on_when_asked_though_nothing_changed(tmp_path):
    d = Desk(tmp_path)
    d.store.set("frost", 0.3)
    assert d.quiet() == 1
    d.store.applier.put_on()
    assert d.quiet() == 2 and not d.note.exists()
    d.on = False
    d.store.applier.put_on()
    assert d.quiet() == 2
    d.open()                                         # Elite closed and opened again, still off
    d.switch(True)
    assert d.quiet() == 3 and not d.note.exists()
    d.on = False
    d.store.applier.put_on()
    assert d.quiet() == 3
    d.store.applier.forget_whole()                   # not asked for any more: not on another day either
    d.open()
    d.switch(True)
    assert d.quiet() == 3


def test_a_command_that_fails_says_why_once(tmp_path):
    d = Desk(tmp_path, "echo first >&2; echo Your disk is full. >&2; false")
    d.store.set("frost", 0.3)
    assert d.quiet() == 1 and d.said == ["Couldn't apply the change: Your disk is full."] and d.rests == 1
    d.switch(True)
    assert d.quiet() == 1 and not d.note.exists()
    d.store.applier.command = ("/nowhere/fedora-glass", "apply")
    d.store.set("frost", 0.4)
    assert d.quiet() == 1 and len(d.said) == 2 and (d.starts, d.rests) == (1, 2)       # that one never started


def test_a_command_that_never_ends_holds_nothing_up(tmp_path, monkeypatch):
    monkeypatch.setattr(applier_module.Applier, "LIMIT_S", 1)
    d = Desk(tmp_path, "sleep 2.5")
    d.store.set("frost", 0.3)
    assert spin(lambda: d.rests == 1) and d.runs == 0
    assert spin(lambda: d.runs == 1) and d.quiet() == 1 and d.rests == 1


@pytest.mark.parametrize("how", ["damaged", "set aside", "missing", "deep"])
def test_nothing_runs_for_settings_that_cant_be_read(tmp_path, how):
    """The command would put its own defaults on, and save them."""
    d = Desk(tmp_path, on=False)
    d.settings.write_text(json.dumps({"frost": 0.4}))
    d.open().set("frost", 0.3)
    assert d.quiet() == 0
    if how == "damaged":
        d.settings.write_text('{"frost": 0.')
    elif how == "deep":
        d.settings.write_text("[" * 100_000)
    else:
        d.settings.rename(d.settings.with_name("settings.json.damaged" if how == "set aside" else "elsewhere"))
    os.utime(d.note)
    d.on = True
    d.open()
    assert d.quiet() == 0


def test_what_waits_goes_on_waiting_while_the_settings_cant_be_read(tmp_path):
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)
    assert d.quiet() == 0
    d.settings.rename(tmp_path / "elsewhere")
    d.settings.write_text("{")
    assert spin(lambda: not d.store.available)
    d.store.applier.finish()
    (tmp_path / "elsewhere").rename(d.settings)
    d.on = True
    d.open()
    assert d.quiet() == 1


@pytest.mark.parametrize("applied", [True, False], ids=["put on", "only saved"])
def test_saved_by_fedora_glass_itself_meanwhile(tmp_path, monkeypatch, applied):
    """It saves the settings each time it puts them on, and then nothing waits here any more. It also saves a few that
    it puts on another day (a look for the night), with a note beside them of when it last did."""
    monkeypatch.syspath_prepend(str(VENDOR / "fedora-glass"))
    from fedoraglass import settings as fedora_glass
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)
    assert d.quiet() == 0 and d.note.exists()
    now = fedora_glass.load(d.settings)
    fedora_glass.save(now, d.settings, applied_at=None if applied else fedora_glass.applied_at(d.settings))
    assert d.settings.stat().st_mtime_ns > d.note.stat().st_mtime_ns
    d.on = True
    d.open()
    assert d.quiet() == (0 if applied else 1) and not d.note.exists()


@pytest.mark.parametrize("beside", ['{"applied_at": "soon"}', '{"applied_at": NaN}', '{"applied_at": -5}', "[1]"])
def test_an_odd_time_beside_the_settings_counts_as_none(tmp_path, beside):
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)
    assert d.quiet() == 0
    os.utime(d.settings)
    at = d.settings.stat().st_mtime_ns
    (tmp_path / "settings.applied.json").write_text(beside.replace("{", f'{{"for_mtime_ns": {at}, '))
    d.on = True
    d.open()
    assert d.quiet() == 0


@pytest.mark.parametrize("text", ["", "{", "[1]", "null", '{"waits": [1], "whole": 7}', '{"waits": {"frost": NaN, "no": [1]}}',
                                  '{"frost": 0.45}', "[" * 100_000])
def test_a_damaged_note_stops_nothing(tmp_path, text):
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)
    assert d.quiet() == 0
    d.note.write_text(text)
    d.on = True
    d.open().set("frost", 0.6)
    assert d.quiet() == 1 and not d.note.exists()


def test_a_note_that_cant_be_written_stops_nothing(tmp_path):
    (tmp_path / "state").write_text("a file where the folder should be")
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)
    assert d.quiet() == 0 and json.loads(d.settings.read_text()) == {"frost": 0.3}
    d.switch(True)
    assert d.quiet() == 1


ELITE_THAT_ENDS = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tests._bridge_fixtures import spin
from tests.test_applier import Desk
d = Desk(Path(sys.argv[2]), "sleep 0.6")
d.store.set("frost", 0.3)
assert spin(lambda: d.store.applier.running)
d.store.set("frost", 0.4)
d.store.applier.finish()
"""


def test_what_isnt_put_on_when_elite_ends_is_put_on_when_it_starts_again(tmp_path):
    subprocess.run([sys.executable, "-c", ELITE_THAT_ENDS, str(APP), str(tmp_path)], check=True, timeout=30, cwd=APP)
    assert json.loads((tmp_path / "state/waits.json").read_text()) == {"waits": {"frost": 0.3}, "whole": False,
                                                                          "again": True}
    d = Desk(tmp_path, on=False)
    d.store.set("frost", 0.3)                        # back again. The command may still have seen the other
    d.store.applier.forget_whole()
    d.switch(True)
    assert spin(lambda: d.runs == 2) and d.quiet() == 2 and not d.note.exists()
