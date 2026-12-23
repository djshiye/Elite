"""Elite and Fedora Glass's own command, which turns Fedora Glass on and writes its colours and shapes into Dash to
Panel and Spawn: changes, the switch, setups, Undo, restore points and closing (bridge/store.py, applier.py)."""

from __future__ import annotations

import dataclasses
import json
import os
import threading
import time

import pytest
from gi.repository import Gio

from elite_app.backends.applier import Applier
from elite_app.backends.store import UnavailableStore
from elite_app.bridge import setupfile

from ._bridge_fixtures import spin
from .test_bridge_store import SlowServiceShell, env, make, schemas  # noqa: F401 - pytest fixtures

GLASS, DOTS, CORNERS = "fedora-glass", ("dash-to-panel", "dot-size"), ("spawn", "menu-border-radius")


class Desktop:
    """Elite on a desktop where Fedora Glass's command takes a moment. It works its look out from its settings as they
    are when it starts, and at its end Dash to Panel and Spawn have that look, and Fedora Glass is on."""
    def __init__(self, folder, monkeypatch, on=True, takes=0.3, service=True):
        monkeypatch.setattr(Applier, "PAUSE_MS", 100)
        program = folder / "bin/fedora-glass"
        program.parent.mkdir()
        program.write_text(f"#!/bin/sh\nexec sleep {takes}\n")
        program.chmod(0o755)
        monkeypatch.setenv("PATH", f"{program.parent}:{os.environ['PATH']}")
        monkeypatch.setenv("ELITE_DEMO", "0")                   # a demo never runs it
        self.folder, self.service = folder, service
        self.shell = SlowServiceShell(takes=0.1)
        if not on:
            self.shell.on.discard(GLASS)
        self.b = None
        self.open()

    def gone(self):
        """This Elite has ended: nothing in it may go on."""
        self.b.close()
        self.applier.command, self.applier.may_run, self.applier._note = (), lambda: False, None

    def open(self):
        """Elite starts (again)."""
        if self.b:
            self.gone()
        b = self.b = make(self.folder, self.shell, demo_mode=False)
        if self.service:                    # as on a real desktop: turning it on or off takes a moment too
            glass = b._by_id[GLASS]
            b._by_id[GLASS] = dataclasses.replace(glass, toggles=(*glass.toggles, *b._by_id["wheelguard"].toggles))
        a = self.applier = b._stores[GLASS].applier
        self.runs, start, ended = 0, a._start, a._ended

        def starts():
            was = a.running
            start()
            if a.running and not was:
                self.corners = b.values[GLASS]["radius"]

        def ends():
            self.runs += 1
            b._stores[DOTS[0]].set(DOTS[1], 3)
            b._stores[CORNERS[0]].set(CORNERS[1], self.corners)
            if (b._stores[GLASS].stored("targets") or {}).get("glass") is not False:
                self.shell.on.add(GLASS)
            b.refresh_statuses()
            ended()
        a._start, a._ended = starts, ends

    # ---- what a person does
    def own_look(self, dots=5, corners=4):
        assert self.b.setValue(*DOTS, dots) == self.b.setValue(*CORNERS, corners) == ""

    def file(self, **modules) -> str:
        """A setup from another computer: this one's, with these modules as given."""
        doc = self.b._setup_now()
        for mid, m in modules.items():
            doc["modules"][mid.replace("_", "-")] = m
        path = self.folder / "config/other.elite"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return str(path)

    def load(self, **modules) -> dict:
        assert self.b.readSetup(self.file(**modules)) == ""
        plan = self.b.setupPending
        assert self.b.loadSetup() == ""
        return plan

    # ---- what there is
    @property
    def on(self) -> bool:
        return self.b.statuses[GLASS]["on"]

    @property
    def look(self) -> tuple:
        return tuple(self.b._models[mid].value(key) for mid, key in (DOTS, CORNERS))

    def quiet(self) -> int:
        """How often the command ran, once everything has been at rest for a moment."""
        since = [0.0]

        def still():
            if self.applier.busy or self.b._switching or self.b._late_look:
                since[0] = 0.0
            else:
                since[0] = since[0] or time.monotonic()
            return bool(since[0]) and time.monotonic() - since[0] > 0.25
        assert spin(still, 10)
        assert (GLASS in self.shell.on) == self.on           # and the page shows it as it is
        return self.runs


@pytest.fixture
def desktop(env, monkeypatch):  # noqa: F811 - env is a fixture
    made = []
    yield lambda **how: made.append(Desktop(env, monkeypatch, **how)) or made[-1]
    for d in made:
        d.gone()


# ---------------------------------------------------------------- changes and the switch
def test_it_stays_off_while_its_settings_change_and_takes_them_on_once(desktop):
    d = desktop(on=False)
    assert d.b.setValue(GLASS, "frost", 0.9) == d.b.setValue(GLASS, "radius", 12) == d.b.reset(GLASS, "radius") == ""
    assert d.quiet() == 0 and d.on is False
    assert d.b.setEnabled(GLASS, True) == "" and d.quiet() == 1 and d.on is True
    assert d.b.setEnabled(GLASS, False) == d.b.setEnabled(GLASS, True) == "" and d.quiet() == 1        # nothing waits
    # Turned on in GNOME's Extensions app, or after Elite was closed: the same.
    for closed in (False, True):
        assert d.b.setEnabled(GLASS, False) == "" and d.b.setValue(GLASS, "frost", 0.2 + closed / 10) == ""
        before = d.quiet()
        d.shell.on.add(GLASS)
        if closed:
            d.open()
            before = 0
        else:
            d.b.refresh_statuses()
        assert d.quiet() == before + 1 and d.on is True


def test_your_own_look_stays_when_it_is_turned_on_with_nothing_changed(desktop):
    d = desktop(on=False)
    d.own_look()
    assert d.b.setValue(GLASS, "frost", 0.9) == d.b.setValue(GLASS, "frost", 0.4) == ""       # and back
    assert d.b.setEnabled(GLASS, True) == "" and d.quiet() == 0 and d.look == (5, 4)


@pytest.mark.parametrize("fails", [False, True], ids=["starts", "fails"])
def test_the_command_waits_until_the_service_has_started(desktop, fails):
    d = desktop(on=False)
    d.shell.takes, d.shell.fail = 0.5, fails
    assert d.b.setValue(GLASS, "frost", 0.9) == d.b.setEnabled(GLASS, True) == ""
    assert not spin(lambda: d.applier.running, 0.4) and d.on is True                   # as asked, meanwhile
    assert d.quiet() == (0 if fails else 1) and d.on is not fails
    assert d.b.toasts == (["Couldn’t turn Fedora Glass on: The service failed to start."] if fails else [])


@pytest.mark.parametrize("service", [True, False])
def test_switched_off_while_the_command_runs_it_stays_off(desktop, service):
    d = desktop(service=service)
    assert d.b.setValue(GLASS, "frost", 0.9) == "" and spin(lambda: d.applier.running)
    assert d.b.setEnabled(GLASS, False) == "" and d.on is False
    assert d.quiet() == 1 and d.on is False and d.b.toasts == []


@pytest.mark.parametrize("clicks", [(False, True), (False, True, False), (False, True, False, True)])
def test_the_last_of_quick_clicks_counts(desktop, clicks):
    d = desktop()
    at, most, did = [], [], []
    set_module = d.shell.set_module

    def watched(module, on):
        at.append(module.id)
        most.append(len(at))
        set_module(module, on)
        did.append(on)
        at.remove(module.id)
    d.shell.set_module = watched
    for on in clicks:
        assert d.b.setEnabled("wheelguard", on) == "" and d.b.statuses["wheelguard"]["on"] is on
    d.quiet()
    assert d.b.statuses["wheelguard"]["on"] is clicks[-1] is ("wheelguard" in d.shell.on)
    assert max(most) == 1 and did[-1] is clicks[-1] and d.b.toasts == []


# ---------------------------------------------------------------- setups
def test_a_setup_from_another_computer_leaves_fedora_glasss_own_colours_to_it(desktop):
    d = desktop()
    d.own_look()
    assert d.b.setValue("dash-to-panel", "panel-sizes", 40) == ""
    doc = d.b._setup_now()["modules"]                         # a saved file has them, for one without Fedora Glass
    assert doc["dash-to-panel"]["settings"] == {"dot-size": 5, "panel-sizes": 40}
    assert doc["spawn"]["settings"]["menu-border-radius"] == 4
    theirs = {"dash_to_panel": {"on": True, "settings": {"panel-sizes": 44, "dot-size": 4}},
              "spawn": {"on": True, "settings": {k: v for k, v in doc["spawn"]["settings"].items() if k != CORNERS[1]}}}
    plan = d.load(**theirs)
    assert {m["id"]: m["changes"] for m in plan["modules"] if m["changes"]} == {"dash-to-panel": 1}
    assert (plan["stay"], plan["stayIn"], plan["glass"]) == (2, ["Dash to Panel", "Spawn"], ["Dash to Panel", "Spawn"])
    assert d.quiet() == 0 and d.look == (5, 4) and d.b.values["dash-to-panel"]["panel-sizes"] == 44
    # Nothing else is different: it says so, and never that the file matches.
    assert d.b.readSetup(d.file(**theirs)) == "" and (d.b.setupPending["changes"], d.b.setupPending["stay"]) == (0, 2)
    d.b.cancelSetup()

    # Off in that setup, those are the person's own: they come along, also while the command still runs here.
    assert d.b.setValue(GLASS, "frost", 0.9) == "" and spin(lambda: d.applier.running)
    plan = d.load(fedora_glass={"on": False, "settings": {"frost": 0.4}}, **theirs)
    assert (plan["stay"], plan["glass"]) == (0, [])
    assert d.quiet() == 1 and d.on is False and d.look[0] == 4 and d.look[1] not in (4, 20)


def test_a_setup_that_only_turns_it_on_has_its_look_worked_out_here(desktop):
    d = desktop(on=False)
    d.own_look()
    plan = d.load(fedora_glass=dict(d.b._setup_now()["modules"][GLASS], on=True))
    assert (plan["changes"], plan["turns"], plan["glass"]) == (0, 1, ["Dash to Panel", "Spawn"])
    assert d.quiet() == 1 and d.on is True and d.look == (3, 20)


def test_the_sheet_names_only_what_is_installed(desktop, monkeypatch):
    d = desktop()
    path = d.file(fedora_glass={"on": True, "settings": {"radius": 9}})
    monkeypatch.setitem(d.b._stores, "spawn", UnavailableStore("Its settings aren't installed yet."))
    assert d.b.readSetup(path) == "" and d.b.setupPending["glass"] == ["Dash to Panel"]


def test_a_part_fedora_glass_leaves_alone_is_loaded_whole(desktop, env):  # noqa: F811
    f = env / "config/liquid-glass/settings.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "targets": {"dash-to-panel": False}}))
    d = desktop()
    plan = d.load(dash_to_panel={"on": True, "settings": {"dot-size": 5}}, spawn={"on": True, "settings": {CORNERS[1]: 4}})
    assert (plan["stay"], plan["stayIn"]) == (1, ["Spawn"]) and d.look[0] == 5 and d.look[1] != 4


def test_where_fedora_glass_isnt_installed_the_setup_brings_its_colours(desktop):
    d = desktop(on=False)
    d.shell.states[GLASS], d.shell.fail = ("not-installed", "Not installed. Reinstall Elite to get it back."), True
    d.b.refresh_statuses()
    assert spin(lambda: d.b.statuses[GLASS]["state"] == "not-installed")
    plan = d.load(fedora_glass={"on": True, "settings": {}}, dash_to_panel={"on": True, "settings": {"dot-size": 5}})
    assert (plan["stay"], plan["glass"]) == (0, []) and d.quiet() == 0 and d.look[0] == 5


# ---------------------------------------------------------------- Undo
SETUPS = {"on in both": (True, True), "turns it on": (False, True), "turns it off": (True, False)}


@pytest.mark.parametrize("pressed", ["at once", "while the command runs", "later"])
@pytest.mark.parametrize("setup", list(SETUPS))
def test_undo_brings_back_everything_as_it_was(desktop, setup, pressed):
    was_on, on = SETUPS[setup]
    d = desktop(on=was_on)
    d.own_look()
    assert d.b.setValue("dash-to-panel", "panel-sizes", 40) == ""
    before = d.b._setup_now()
    d.load(fedora_glass={"on": on, "settings": {"radius": 9, "frost": 0.9}}, spawn={"on": True, "settings": {}},
           dash_to_panel={"on": True, "settings": {"dot-size": 2}}, wheelguard={"on": False, "settings": {"scroll_speed": 150}})
    if pressed == "while the command runs" and on:
        assert spin(lambda: d.applier.running)
    elif pressed != "at once":
        d.quiet()
        assert d.look == ((3, 9) if on else (2, d.b._models["spawn"].row(CORNERS[1])["default"])) and d.on is on
    assert d.b.undoLoadSetup() == ""
    assert d.b.values["dash-to-panel"]["panel-sizes"] == 40 and d.b.values["wheelguard"]["scroll_speed"] == 120
    assert d.b._setup_now()["modules"] == before["modules"]       # already now, for a restore point or the next setup
    d.quiet()
    assert d.look == (5, 4) and d.on is was_on and d.b._setup_now()["modules"] == before["modules"]
    assert d.b.toasts == [] and d.b.undoLoadSetup() == "There’s nothing to undo."
    # A later day it is turned on by hand. Only if the setup's look had been put on is there something to put on.
    d.open()
    assert d.b.setEnabled(GLASS, False) == d.b.setEnabled(GLASS, True) == ""
    left = setup == "turns it on" and pressed != "at once"
    assert d.quiet() == left and d.look == ((3, 20) if left else (5, 4))


@pytest.mark.parametrize("running", [False, True], ids=["at once", "while the command runs"])
def test_undo_brings_back_what_was_still_on_its_way_before_the_load(desktop, running):
    d = desktop()
    d.own_look()
    assert d.b.setValue(GLASS, "radius", 12) == "" and (not running or spin(lambda: d.applier.running))
    assert d.b.setValue(*DOTS, 4) == ""
    before = d.b._setup_now()["modules"][GLASS]
    d.load(fedora_glass={"on": False, "settings": {}}, dash_to_panel={"on": True, "settings": {"dot-size": 2}})
    assert d.b.undoLoadSetup() == ""
    assert d.quiet() >= 1 and d.on is True and d.look == (4, 12) and d.b._setup_now()["modules"][GLASS] == before


def test_undo_brings_back_what_waited_for_fedora_glass_to_be_turned_on(desktop):
    d = desktop(on=False)
    d.own_look()
    assert d.b.setValue(GLASS, "radius", 12) == ""
    d.load(fedora_glass=dict(d.b._setup_now()["modules"][GLASS], on=True))
    assert d.quiet() == 1 and d.look == (3, 12)
    assert d.b.undoLoadSetup() == "" and d.quiet() == 1 and d.on is False and d.look == (5, 4)
    assert d.b.setEnabled(GLASS, True) == "" and d.quiet() == 2 and d.look == (3, 12)


def test_undo_turns_a_module_back_on_whose_settings_cant_be_read(desktop):
    d = desktop()
    path, config = d.file(wheelguard={"on": False, "settings": {}}), d.folder / "config/wheelguard/config.json"
    config.write_text('{"scroll_speed": 12')
    assert spin(lambda: not d.b._stores["wheelguard"].available) and d.b.readSetup(path) == d.b.loadSetup() == ""
    d.quiet()
    assert "wheelguard" not in d.shell.on and d.b.undoLoadSetup() == ""
    d.quiet()
    assert "wheelguard" in d.shell.on and config.read_text() == '{"scroll_speed": 12'


@pytest.mark.parametrize("running", [False, True], ids=["at once", "while the command runs"])
def test_what_you_change_right_after_undo_stays(desktop, running):
    d = desktop()
    d.own_look()
    d.load(fedora_glass={"on": True, "settings": {"radius": 9}}, wheelguard={"on": False, "settings": {}})
    assert not running or spin(lambda: d.applier.running)
    assert d.b.undoLoadSetup() == ""
    assert d.b.setValue(*CORNERS, 6) == d.b.setValue("dash-to-panel", "panel-sizes", 64) == ""
    assert d.quiet() == 2 * running and d.look == (5, 6) and d.b.values["dash-to-panel"]["panel-sizes"] == 64


@pytest.mark.parametrize("radius, look", [([12], (3, 12)), ([12, 20], (3, 20)), ([20], (5, 4))],
                         ids=["changed", "and back", "written as it was"])
def test_a_change_of_fedora_glass_right_after_undo_counts_after_it(desktop, radius, look):
    d = desktop()
    d.own_look()
    d.load(fedora_glass={"on": True, "settings": {"radius": 9}})
    assert spin(lambda: d.applier.running) and d.b.undoLoadSetup() == ""
    assert [d.b.setValue(GLASS, "radius", r) for r in radius] == [""] * len(radius)
    d.quiet()
    assert d.look == look


def test_a_change_of_fedora_glass_that_is_taken_back_takes_nothing_else_away(desktop):
    """What waits for its command is only its own to work out again when the command does run."""
    d = desktop()
    d.own_look()
    same = d.b._setup_now()["modules"][GLASS]["settings"]
    theirs = {"dash_to_panel": {"on": True, "settings": {"dot-size": 2}}}
    d.load(fedora_glass={"on": False, "settings": same}, **theirs)
    assert d.quiet() == 0 and d.look[0] == 2 and d.b.undoLoadSetup() == ""
    assert d.b.setValue(GLASS, "radius", 12) == d.b.setValue(GLASS, "radius", 20) == ""
    assert d.quiet() == 0 and d.on is True and d.look == (5, 4)
    d.load(fedora_glass={"on": False, "settings": {**same, "radius": 9}}, **theirs)
    assert d.b.setEnabled(GLASS, True) == d.b.setEnabled(GLASS, False) == ""
    assert d.quiet() == 0 and d.on is False and d.look[0] == 2


def test_with_its_glass_switched_off_in_its_own_app_its_look_still_counts(desktop, env):  # noqa: F811
    """Its command leaves it off then, and does the rest."""
    f = env / "config/liquid-glass/settings.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "targets": {"glass": False}}))
    d = desktop(on=False)
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    assert d.b.setValue(*DOTS, 5) == d.b.setValue(GLASS, "radius", 12) == ""
    assert d.quiet() == 2 and d.on is False and d.look == (3, 12)
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running) and d.b.setValue(*DOTS, 5) == ""
    assert d.quiet() == 3 and d.look == (5, 9)


def test_a_change_of_fedora_glass_leaves_the_parts_that_arent_its_own_as_you_want_them(desktop, env):  # noqa: F811
    f = env / "config/liquid-glass/settings.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "targets": {"dash-to-panel": False}}))
    d = desktop()
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    d.own_look()
    assert d.b.setValue(GLASS, "radius", 12) == ""
    d.quiet()
    assert d.look == (5, 12)


def test_back_to_elites_defaults_right_after_undo_counts_after_it(desktop):
    d = desktop()
    default = d.look[0]
    d.own_look()
    d.load(fedora_glass={"on": True, "settings": {"radius": 9}})
    assert spin(lambda: d.applier.running) and d.b.undoLoadSetup() == ""
    d.b._stores[DOTS[0]].set(DOTS[1], default)                    # as the panel is once that command has ended
    did = d.b.resetModule(DOTS[0])
    assert did["error"] == "" and did["saved"][DOTS[1]] == 5
    d.quiet()
    assert d.look[0] == default and d.b.restore(DOTS[0], did["saved"]) == "" and d.look[0] == 5


@pytest.mark.parametrize("changes", [True, False], ids=["another look", "the same look"])
def test_a_setup_loaded_right_after_undo_counts_after_it(desktop, changes):
    d = desktop()
    d.own_look()
    d.load(fedora_glass={"on": True, "settings": {"radius": 9}})
    assert spin(lambda: d.applier.running) and d.b.undoLoadSetup() == ""
    now = d.b._setup_now()["modules"][GLASS]["settings"]
    d.load(fedora_glass={"on": True, "settings": {**now, "radius": 12} if changes else now},
           dash_to_panel={"on": True, "settings": {"panel-sizes": 44}})
    d.quiet()
    assert d.look == ((3, 12) if changes else (5, 4)) and d.b.values["dash-to-panel"]["panel-sizes"] == 44


@pytest.mark.parametrize("on", [True, False])
def test_a_setup_loaded_while_the_last_one_still_turns_fedora_glass_on(desktop, on):
    d = desktop(on=False)
    d.own_look()
    glass = d.b._setup_now()["modules"][GLASS]
    d.load(fedora_glass=dict(glass, on=True))
    d.load(fedora_glass=dict(glass, on=on), dash_to_panel={"on": True, "settings": {"panel-sizes": 44, "dot-size": 5}})
    assert d.quiet() == on and d.on is on and d.look == ((3, 20) if on else (5, 4))
    assert on or (d.b.setEnabled(GLASS, True) == "" and d.quiet() == 0 and d.look == (5, 4))        # not on another day


def test_turned_on_by_hand_while_a_setup_still_turns_it_off_it_has_its_look(desktop):
    d = desktop()
    assert d.b.setValue(GLASS, "radius", 12) == "" and spin(lambda: d.applier.running)
    d.load(fedora_glass={"on": False, "settings": {"radius": 9}}, dash_to_panel={"on": True, "settings": {"dot-size": 2}})
    assert d.b.setEnabled(GLASS, True) == ""
    d.quiet()
    assert d.on is True and d.look == (3, 9)


def test_what_you_change_while_the_command_runs_stays(desktop):
    """It writes the panel's colours and shapes too, and it ends after you."""
    d = desktop()
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    assert d.b.setValue(*DOTS, 5) == ""
    assert d.quiet() == 1 and d.look == (5, 9)
    assert d.b.setValue(*DOTS, 4) == d.b.setValue(GLASS, "radius", 20) == "" and d.quiet() == 2 and d.look == (3, 20)


def test_what_you_change_while_it_is_turned_on_stays(desktop):
    d = desktop(on=False)
    assert d.b.setValue(GLASS, "radius", 9) == d.b.setEnabled(GLASS, True) == d.b.setValue(*DOTS, 5) == ""
    assert d.b.setEnabled(GLASS, True) == ""                                         # it is on already: nothing new
    assert d.quiet() == 1 and d.on is True and d.look == (5, 9)


def test_what_you_change_while_it_is_turned_off_stays(desktop):
    d = desktop()
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    assert d.b.setEnabled(GLASS, False) == d.b.setValue(*DOTS, 5) == d.b.setValue(GLASS, "radius", 12) == ""
    assert d.quiet() == 1 and d.on is False and d.look == (5, 9)                     # that change waits
    assert d.b.setEnabled(GLASS, True) == "" and d.quiet() == 2 and d.look == (3, 12)
    # On again at once, and nothing of Fedora Glass itself changed meanwhile: they stay too.
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    assert d.b.setEnabled(GLASS, False) == d.b.setValue(*DOTS, 4) == d.b.setEnabled(GLASS, True) == ""
    assert d.quiet() == 3 and d.on is True and d.look == (4, 9)


@pytest.mark.parametrize("service", [True, False])
def test_when_it_couldnt_be_turned_on_nothing_waits_for_a_later_day(desktop, service):
    d = desktop(on=False, service=service)
    d.shell.fail, said = True, "Couldn’t turn Fedora Glass on: The service failed to start."
    assert d.b.readSetup(d.file(fedora_glass=dict(d.b._setup_now()["modules"][GLASS], on=True))) == ""
    assert d.b.loadSetup() == ("" if service else said)
    assert d.quiet() == 0 and d.b.toasts == ([said] if service else [])
    d.shell.fail = False
    d.own_look()
    assert d.b.setEnabled(GLASS, True) == "" and d.quiet() == 0 and d.look == (5, 4)


def test_a_load_that_went_wrong_half_way_can_be_undone(desktop, monkeypatch):
    d = desktop()
    speed = d.b.values["wheelguard"]["scroll_speed"]
    path = d.file(wheelguard={"on": True, "settings": {"scroll_speed": 150}},
                  dash_to_panel={"on": True, "settings": {"panel-sizes": 44}})
    assert d.b.readSetup(path) == "" and d.b.loadCanBeUndone() is False
    monkeypatch.setattr(d.b._models["dash-to-panel"], "set", lambda *_a: (_ for _ in ()).throw(OSError("the disk is full")))
    assert d.b.loadSetup() == "Dash to Panel: The disk is full." and d.b.values["wheelguard"]["scroll_speed"] == 150
    assert d.b.loadCanBeUndone() is True
    monkeypatch.undo()
    assert d.b.undoLoadSetup() == "" and d.b.values["wheelguard"]["scroll_speed"] == speed
    assert d.b.loadSetup() == "Pick a setup file first." and d.b.loadCanBeUndone() is False
    # One that wasn't loaded at all leaves nothing to undo: not the one before it either.
    d.load(wheelguard={"on": True, "settings": {"scroll_speed": 150}})
    assert d.b.loadCanBeUndone() is True and d.b.readSetup(d.file()) == ""

    def cant(*_a):
        raise setupfile.SetupError("That can’t be loaded.")
    monkeypatch.setattr(d.b, "_plan_setup", cant)
    assert d.b.loadSetup() == "That can’t be loaded." and d.b.loadCanBeUndone() is False


# ---------------------------------------------------------------- restore points
def test_a_restore_point_lets_fedora_glass_work_out_its_colours_again(desktop):
    """The ones in it may be another style's: light, and the desktop is dark now."""
    d = desktop()
    d.own_look(1, 9)                                             # what it had worked out that day
    assert d.b.setValue("dash-to-panel", "panel-sizes", 40) == d.b.saveRestorePoint() == ""
    d.own_look()
    assert d.b.setValue("dash-to-panel", "panel-sizes", 48) == ""
    point = d.b.restorePoints[0]["name"]
    assert d.b.useRestorePoint(point) == ""
    plan = d.b.setupPending
    assert [(m["id"], m["set"]) for m in plan["modules"] if m["changes"]] == [("dash-to-panel", ["Size"])]
    assert (plan["stay"], plan["glass"]) == (2, ["Dash to Panel", "Spawn"])
    assert d.b.loadSetup() == "" and d.quiet() == 1
    assert d.look == (3, 20) and d.b.values["dash-to-panel"]["panel-sizes"] == 40
    assert d.b.undoLoadSetup() == "" and d.quiet() == 1 and d.look == (5, 4)
    # Only those differ: going back still makes it work them out again.
    assert d.b.setValue("dash-to-panel", "panel-sizes", 40) == d.b.useRestorePoint(point) == ""
    assert (d.b.setupPending["changes"], d.b.setupPending["stay"]) == (0, 2)
    assert d.b.loadSetup() == "" and d.quiet() == 2 and d.look == (3, 20)


def test_a_restore_point_right_after_undo_counts_after_it(desktop):
    d = desktop()
    assert d.b.setValue(GLASS, "radius", 12) == "" and d.quiet() == 1 and d.b.saveRestorePoint() == ""
    d.own_look()
    d.load(fedora_glass={"on": True, "settings": {"radius": 12, "frost": 0.9}})
    assert d.quiet() == 2 and d.look == (3, 12) and d.b.undoLoadSetup() == ""
    assert d.b.useRestorePoint(d.b.restorePoints[0]["name"]) == "" and d.b.setupPending["stay"] == 2
    assert d.b.loadSetup() == "" and d.quiet() == 3 and d.look == (3, 12)


def test_a_restore_points_look_is_put_on_though_turning_fedora_glass_off_then_failed(desktop):
    d = desktop()
    d.own_look(1, 9)
    assert d.b.saveRestorePoint() == ""
    d.own_look()
    assert d.b.useRestorePoint(d.b.restorePoints[0]["name"]) == d.b.loadSetup() == ""
    d.shell.fail = True
    assert d.b.setEnabled(GLASS, False) == "" and d.quiet() == 1 and d.on is True and d.look == (3, 20)
    assert d.b.toasts[-1] == "Couldn’t turn Fedora Glass off: The service failed to start."


def test_a_restore_point_from_when_it_was_off_brings_back_your_own_colours(desktop):
    d = desktop(on=False)
    d.own_look()
    assert d.b.saveRestorePoint() == ""
    assert d.b.setValue(GLASS, "radius", 9) == d.b.setEnabled(GLASS, True) == ""
    assert d.quiet() == 1 and d.look == (3, 9)
    assert d.b.useRestorePoint(d.b.restorePoints[0]["name"]) == ""
    assert (d.b.setupPending["stay"], d.b.setupPending["glass"]) == (0, [])
    assert d.b.loadSetup() == "" and d.quiet() == 1 and d.on is False and d.look == (5, 4)


# ---------------------------------------------------------------- closing
@pytest.mark.parametrize("moment", ["at once", "while the command runs"])
@pytest.mark.parametrize("setup", list(SETUPS))
def test_closing_right_after_undo_leaves_everything_undone(desktop, setup, moment):
    was_on, on = SETUPS[setup]
    d = desktop(on=was_on)
    d.own_look()
    d.load(fedora_glass={"on": on, "settings": {"radius": 9}}, dash_to_panel={"on": True, "settings": {"dot-size": 2}},
           wheelguard={"on": False, "settings": {"scroll_speed": 150}})
    if moment != "at once" and on:
        assert spin(lambda: d.applier.running)
    assert d.b.undoLoadSetup() == ""
    d.b.close()                                                  # from here on nothing of this Elite goes on
    assert not (d.applier.busy or d.b._switching or d.b._late_look)
    assert (GLASS in d.shell.on, "wheelguard" in d.shell.on, d.look) == (was_on, True, (5, 4))
    saved = json.loads((d.folder / "config/wheelguard/config.json").read_text())
    assert saved["scroll_speed"] == 120 and json.loads((d.folder / "config/liquid-glass/settings.json").read_text())["radius"] == 20


def test_closing_right_after_a_load_or_a_click_still_does_it(desktop, monkeypatch):
    d = desktop(on=False)
    monkeypatch.setattr(Applier, "PAUSE_MS", 60_000)             # nothing waits for a next change any more
    d.load(fedora_glass={"on": True, "settings": {"radius": 9}})
    d.b.close()
    assert GLASS in d.shell.on and d.look == (3, 9) and d.runs == 1
    d.open()
    assert d.b.setValue(GLASS, "radius", 12) == ""
    d.b.close()
    assert d.look == (3, 12) and d.runs == 1
    d.open()
    assert d.b.setEnabled("wheelguard", False) == d.b.setEnabled(GLASS, False) == ""
    d.b.close()
    assert not {GLASS, "wheelguard"} & d.shell.on
    d.open()
    d.b.close()                                                  # with nothing to do it is closed at once
    assert d.quiet() == 0


def test_closing_writes_every_colour_down_even_when_the_command_never_ends(desktop, monkeypatch):
    monkeypatch.setattr("elite_app.bridge.store.CLOSE_LIMIT_S", 1)
    written = []
    monkeypatch.setattr(Gio.Settings, "sync", staticmethod(lambda: written.append(d.look)))
    d = desktop(takes=2)
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    d.load(fedora_glass={"on": False, "settings": {}}, dash_to_panel={"on": True, "settings": {"dot-size": 2}})
    assert d.look[0] != 2
    d.b.close()
    assert [dots for dots, _corners in written] == [2]            # only then waited for, so that it is on disk
    assert spin(lambda: not d.applier.running) and d.quiet() == 1


def test_closing_doesnt_wait_for_ever(desktop, monkeypatch):
    monkeypatch.setattr("elite_app.bridge.store.CLOSE_LIMIT_S", 1)
    d = desktop(takes=2)
    d.shell.takes = 1.8
    assert d.b.setValue(GLASS, "radius", 9) == "" and spin(lambda: d.applier.running)
    assert d.b.setValue(GLASS, "radius", 12) == d.b.setEnabled("wheelguard", False) == ""
    started = time.monotonic()
    d.gone()
    assert 0.9 < time.monotonic() - started < 1.7 and d.runs == 0
    # Both go on by themselves. What had to come after them comes when Elite starts again.
    assert spin(lambda: "wheelguard" not in d.shell.on and not d.applier.running)
    d.open()
    assert d.quiet() == 1 and d.look == (3, 12)


def test_the_settings_fedora_glass_writes_are_the_ones_elite_leaves_to_it():
    assert {DOTS[1]} <= setupfile.GLASS_KEYS[DOTS[0]] and {CORNERS[1]} <= setupfile.GLASS_KEYS[CORNERS[0]]


def test_a_colour_set_before_the_next_look_is_back_is_the_one_that_stays(desktop):
    d = desktop()
    b = d.b
    d.quiet()
    gate, ask = threading.Event(), b._ask_modules
    b.setValue(GLASS, "frost", 0.9)
    assert spin(lambda: d.applier.running)
    b.setEnabled(GLASS, False)
    b.setValue(*DOTS, 5)                        # waits for the command
    b._ask_modules = lambda: (gate.wait(8), ask())[1]
    assert spin(lambda: GLASS not in b._switching and not d.applier.busy)
    b.setValue(*DOTS, 4)
    gate.set()
    d.quiet()
    assert b._models[DOTS[0]].value(DOTS[1]) == 4
