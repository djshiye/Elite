"""Undoing a module's update, as QML sees it (bridge/store.py), on demo backends."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest

from elite_app import demo
from elite_app.bridge import store as bridge_store

from ._bridge_fixtures import spin
from .test_bridge_store import env, make, schemas  # noqa: F401 - pytest fixtures


@pytest.fixture
def updated(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("ELITE_DEMO_UNDO", "trayicons=updated:1.4:1.4.1;clipperino=skips:2.1.0:2.0.3;soundmix=can:0.1.1")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0")
    return env


def ready(b):
    b.start()
    assert spin(until=lambda: b.undo)
    return b


def said(b):
    out = []
    b.message.connect(out.append)
    return out


def test_what_can_be_undone(updated):
    b = ready(make(updated))
    assert b.undo["trayicons"] == {"backTo": "1.4", "canGoBack": True, "from": "1.4", "when": "yesterday", "recent": True,
                                   "skipping": False, "skips": "", "password": True}
    assert b.undo["clipperino"]["skipping"] is True and b.undo["clipperino"]["skips"] == "2.1.0"
    assert b.undo["soundmix"]["canGoBack"] is True and b.undo["soundmix"]["recent"] is False
    assert b.undoPhase == ""


def test_back_and_on_to_the_newest_again(updated):
    b = ready(make(updated))
    phases = []
    b.undoChanged.connect(lambda: phases.append(b.undoPhase))
    b.undoUpdate("trayicons", False)
    b.undoUpdate("clipperino", True)                       # one at a time: nothing happens
    assert b.undoPhase == "working" and b.undoResult == {"id": "trayicons", "newest": False, "message": "", "detail": ""}
    assert spin(until=lambda: b.undoPhase == "done")
    # The new state is there as soon as it says so, not a moment later.
    assert b.undo["trayicons"]["skipping"] is True and b.undo["trayicons"]["skips"] == "1.4.1"
    assert b.undo["clipperino"]["skipping"] is True and b.statuses["trayicons"]["version"] == "1.4"
    assert b.undoResult["message"] == "Tray Icons is back to 1.4. Log out and back in to finish."
    b.seeUndo(False)
    assert b.undoPhase == "" and phases[0] == "working" and "done" in phases
    b.undoUpdate("trayicons", True)
    assert spin(until=lambda: b.undoPhase == "done") and b.statuses["trayicons"]["version"] == "1.4.1"


def test_going_back_keeps_a_restore_point_and_the_newest_again_does_not(updated):
    b = ready(make(updated))
    b.undoUpdate("clipperino", True)
    assert spin(until=lambda: b.undoPhase == "done") and b.restorePoints == []
    b.seeUndo(False)
    b.undoUpdate("trayicons", False)
    assert spin(until=lambda: b.undoPhase == "done")
    assert [p["title"] for p in b.restorePoints] == ["Before going back to Tray Icons 1.4"]


@pytest.mark.parametrize("answer, phase, message", [
    ("cancel", "", "You closed the password dialog, so nothing changed."),
    ("busy", "failed", "Your system is installing something else right now. Try again when it is done.")])
def test_no_and_not_now(updated, monkeypatch, answer, phase, message):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", answer)
    b = ready(make(updated))
    b.undoUpdate("trayicons", False)
    assert spin(until=lambda: b.undoPhase != "working")
    assert (b.undoPhase, b.undoResult["message"], bool(b.undoResult["detail"])) == (phase, message, answer == "busy")
    assert b.undo["trayicons"]["recent"] is True and b.statuses["trayicons"]["version"] == "1.4.1"


class Slow(demo.DemoShell):
    """Goes on when the test says so."""

    def __init__(self):
        super().__init__()
        self.go_on = threading.Event()

    def undo_apply(self, mid, newest):
        self.go_on.wait(5)
        return super().undo_apply(mid, newest)


@pytest.mark.parametrize("answer, line", [("", "Tray Icons is back to 1.4. Log out and back in to finish."),
                                          ("busy", "Tray Icons couldn’t go back. Your system is installing something else right "
                                                   "now. Try again when it is done.")])
def test_closed_meanwhile_it_is_said_in_a_line(updated, monkeypatch, answer, line):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", answer)
    shell = Slow()
    b = ready(make(updated, shell=shell))
    lines = said(b)
    b.undoUpdate("trayicons", False)
    b.seeUndo(False)
    assert b.undoPhase == "working"
    shell.go_on.set()
    assert spin(until=lambda: b.undoPhase == "") and lines == [line]


def test_closed_and_opened_again_the_sheet_says_it(updated):
    shell = Slow()
    b = ready(make(updated, shell=shell))
    lines = said(b)
    b.undoUpdate("trayicons", False)
    b.seeUndo(False)
    b.seeUndo(True)
    shell.go_on.set()
    assert spin(until=lambda: b.undoPhase == "done") and lines == []


def test_a_module_there_is_nothing_to_undo_for(updated):
    b = ready(make(updated))
    for mid in ("spawn", "nope", ""):
        b.undoUpdate(mid, False)
    assert b.undoPhase == ""


def test_an_update_from_outside_is_found_when_updates_opens(updated, monkeypatch):
    b = ready(make(updated))
    b.shell.undo_state["spawn"] = ("updated", "1.8.2")
    b.checkIfStale()                                       # looked a moment ago
    spin()
    assert "spawn" not in b.undo
    monkeypatch.setattr(bridge_store, "UNDO_STALE_S", 0)
    b.checkIfStale()
    assert spin(until=lambda: "spawn" in b.undo)


def test_a_look_that_fails_leaves_the_app_without_the_offer(env):  # noqa: F811 - env is a fixture
    class Shell(demo.DemoShell):
        def undo_list(self):
            raise RuntimeError("the state file is on fire")
    b = make(env, shell=Shell())
    b.start()
    spin()
    assert b.undo == {}


def test_the_day_in_words():
    now = datetime.now(UTC)
    day = bridge_store.Bridge._day
    assert day(now.isoformat()) == "today" and day((now - timedelta(days=1)).isoformat()) == "yesterday"
    assert day((now - timedelta(days=9)).isoformat()).startswith("on ")
    assert day("") == day("not a time") == ""
