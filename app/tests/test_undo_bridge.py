"""Undoing a module's update, as QML sees it (bridge/undoing.py), on demo backends. test_undo_core.py has the same on the
real core."""

from __future__ import annotations

import errno
import threading
from datetime import UTC, datetime, timedelta

import pytest

from elite_app import demo
from elite_app.bridge import restorepoints, undoing

from ._bridge_fixtures import spin
from .test_bridge_store import env, make, schemas  # noqa: F401 - pytest fixtures

BUSY = "Your system is installing something else right now. Try again when it is done."


@pytest.fixture
def updated(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("ELITE_DEMO_COMMUNITY", "soundmix")
    monkeypatch.setenv("ELITE_DEMO_UNDO", "trayicons=updated:1.4:1.4.1;clipperino=skips:2.1.0:2.0.3;wheelguard=can:0.1.1;"
                                          "soundmix=updated:")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0")
    return env


def ready(b):
    b.start()
    assert spin(until=lambda: b.undo.get("wheelguard", {}).get("canGoBack"))          # the package manager has answered
    return b


def said(b):
    """What came as a line: with a check mark, and with a warning sign."""
    good, bad = [], []
    b.message.connect(good.append)
    b.problem.connect(bad.append)
    return good, bad


def press(b, mid, newest=False):
    """What the sheet's button does: with the versions that its question named."""
    u = b.undo[mid]
    b.undoUpdate(mid, newest, u["now"], u["target"])


class Slow(demo.DemoShell):
    """Goes on when the test says so. looks: what the bridge asked for."""

    def __init__(self):
        super().__init__()
        self.go_on, self.looks, self.told, self.asked = threading.Event(), [], [], []

    def undo_list(self, **how):
        self.looks.append(how)
        return super().undo_list(**how)

    def undo_apply(self, mid, newest, now, target):
        self.asked.append((mid, newest, now, target))
        self.go_on.wait(5)
        return super().undo_apply(mid, newest, now, target)

    def undo_tell(self, mid, title, text):
        self.told.append((mid, title, text))


# ---------------------------------------------------------------- what can be undone
def test_what_can_be_undone(updated):
    b = ready(make(updated))
    assert b.undo["trayicons"] == {
        "now": "1.4.1", "target": "1.4", "installed": "1.4.1", "backTo": "1.4", "canGoBack": True, "from": "1.4",
        "when": "yesterday", "recent": True, "skipping": False, "skips": "", "newer": "", "password": True, "waits": False}
    assert b.undo["clipperino"]["skipping"] is True and b.undo["clipperino"]["skips"] == "2.1.0"
    assert b.undo["wheelguard"]["canGoBack"] is True and b.undo["wheelguard"]["recent"] is False
    assert b.undoPhase == ""


def test_other_programs_are_asked_once_the_window_is_drawn(updated):
    """Before that they, and what their answers change, would hold its first frame up."""
    class Shell(Slow):
        def login_glass_pending(self):
            self.asked.append("the glass login screen")

    b, frames = make(updated, Shell()), []
    b.start(drawn=frames.append)
    assert not spin(until=lambda: b.shell.looks or b.shell.asked or b.updatePhase != "idle", timeout=0.3)
    frames[0]()
    assert b.updatePhase == "checking"
    assert spin(until=lambda: b.shell.looks == [{"quick": True}, {}] and b.shell.asked and b.undo)


def test_what_elite_wrote_down_itself_is_offered_before_the_package_manager_has_answered(updated):
    class Shell(Slow):
        def undo_list(self, *, quick=False, only=None):
            if not quick:
                self.go_on.wait(5)
            return super().undo_list(quick=quick, only=only)
    shell = Shell()
    b = make(updated, shell=shell)
    b.start()
    assert spin(until=lambda: b.undo) and b.undo["trayicons"]["recent"] and not b.undo["wheelguard"]["canGoBack"]
    shell.go_on.set()
    assert spin(until=lambda: b.undo["wheelguard"]["canGoBack"])


def test_an_update_from_outside_is_found_when_updates_opens(updated, monkeypatch):
    b = ready(make(updated))
    b.shell.undo_state["spawn"] = ("updated", "1.8.2", "", "")
    b.checkIfStale()                                       # looked a moment ago
    spin()
    assert "spawn" not in b.undo
    monkeypatch.setattr(undoing, "STALE_S", 0)
    b.checkIfStale()
    assert spin(until=lambda: "spawn" in b.undo)


def test_elites_own_update_is_looked_at_too(updated):
    b = ready(make(updated))
    b.shell.undo_state["spawn"] = ("updated", "1.8.2", "", "")
    b.checkUpdates()
    assert spin(until=lambda: b.updatePhase == "idle")
    b.installUpdate()
    assert spin(until=lambda: "spawn" in b.undo)


@pytest.mark.parametrize("quick", [True, False])
def test_a_look_that_fails_leaves_the_app_without_the_offer(updated, quick):
    class Shell(demo.DemoShell):
        def undo_list(self, **how):
            if how.get("quick", False) is quick:
                raise RuntimeError("the state file is on fire")
            return super().undo_list(**how)
    b = make(updated, shell=Shell())
    b.start()
    spin(until=lambda: "trayicons" in b.undo)
    assert b.undo["trayicons"]["recent"] and b.undo["wheelguard"]["canGoBack"] is quick


# ---------------------------------------------------------------- the change
def test_back_and_on_to_the_newest_again(updated):
    shell = Slow()
    b = ready(make(updated, shell=shell))
    phases = []
    b.undoChanged.connect(lambda: phases.append(b.undoPhase))
    press(b, "trayicons")
    press(b, "clipperino", True)                           # one at a time: nothing happens
    shell.looks.clear()
    assert b.undoPhase == "working" and b.undoResult == dict(undoing.NOTHING, id="trayicons")
    shell.go_on.set()
    assert spin(until=lambda: b.undoPhase == "done")
    assert shell.asked == [("trayicons", False, "1.4.1", "1.4")] and shell.looks[0] == {"quick": True, "only": "trayicons"}
    # The new state is there as soon as it says so, not a moment later, and the others are as they were.
    assert b.undo["trayicons"]["skipping"] is True and b.undo["trayicons"]["skips"] == "1.4.1"
    assert b.undo["clipperino"]["skipping"] and b.undo["wheelguard"]["canGoBack"] and b.statuses["trayicons"]["version"] == "1.4"
    assert b.undoResult == dict(undoing.NOTHING, id="trayicons", title="Tray Icons is back to 1.4",
                                text="Log out and back in to finish.", login=True)
    assert b.undo["trayicons"]["waits"] is True and b.statuses["trayicons"]["waits"] is True
    b.seeUndo(False)
    assert b.undoPhase == "" and b.undoResult == undoing.NOTHING and phases[0] == "working" and "done" in phases
    assert spin(until=lambda: {} in shell.looks)           # and the package manager is asked again, afterwards
    press(b, "trayicons", True)
    assert spin(until=lambda: b.undoPhase == "done") and b.statuses["trayicons"]["version"] == "1.4.1"
    # That one never stopped running.
    assert (b.undoResult["title"], b.undoResult["login"]) == ("Tray Icons 1.4.1 is installed again", False)
    assert b.undo["trayicons"]["waits"] is False and b.statuses["trayicons"]["waits"] is False


def test_what_the_core_says_is_what_is_shown(updated):
    """The next version was out already, or a module is off: the sheet has no words of its own for how it went."""
    class Shell(demo.DemoShell):
        def undo_apply(self, *_):
            return {"outcome": "done", "title": "Clipperino 2.2.0 is installed", "text": "Nothing else to do.", "login": False}
    b = ready(make(updated, shell=Shell()))
    press(b, "clipperino", True)
    assert spin(until=lambda: b.undoPhase == "done")
    assert (b.undoResult["title"], b.undoResult["text"]) == ("Clipperino 2.2.0 is installed", "Nothing else to do.")


def test_something_else_was_installed_in_between(updated, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", "changed")
    b = ready(make(updated))
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase != "working")
    # Nothing was done, and the question is asked anew, about what is there now.
    assert b.undoPhase == "" and b.undoResult["text"] == "Tray Icons 1.4.2 is installed by now, so nothing was changed."
    assert (b.undo["trayicons"]["now"], b.undo["trayicons"]["backTo"]) == ("1.4.2", "1.4.1") and b.restorePoints == []
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase == "done") and b.undoResult["title"] == "Tray Icons is back to 1.4.1"


def test_nothing_to_go_back_to_any_more(updated, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", "changed")
    b = ready(make(updated))
    real = b.shell.undo_list
    b.shell.undo_list = lambda **how: [u for u in real(**how) if u["id"] != "trayicons"]
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase == "failed")
    assert b.undoResult["title"] == "Tray Icons couldn’t go back" and b.undoResult["again"] is False
    assert "trayicons" not in b.undo


def test_only_the_change_says_whether_it_worked(updated):
    class Shell(demo.DemoShell):
        done = False

        def undo_apply(self, *args):
            self.done = True
            return super().undo_apply(*args)

        def undo_list(self, **how):
            if self.done:
                raise OSError(errno.ENOSPC, "No space left on device")
            return super().undo_list(**how)
    b = ready(make(updated, shell=Shell()))
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase == "done") and b.undoResult["title"] == "Tray Icons is back to 1.4"


def test_an_older_look_never_overwrites_what_was_done(updated):
    class Shell(demo.DemoShell):
        late, hold = threading.Event(), False

        def undo_list(self, **how):
            found = super().undo_list(**how)
            if self.hold and not how:
                self.hold = False
                self.late.wait(5)
            return found
    shell = Shell()
    b = ready(make(updated, shell=shell))
    shell.hold = True
    b._undoing.look()                                      # it saw 1.4.1, and takes its time
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase == "done" and b.undo["trayicons"]["skipping"])
    seen = []
    b.undoChanged.connect(lambda: seen.append(b.undo["trayicons"]["skipping"]))
    shell.late.set()
    spin()
    assert b.undo["trayicons"]["skipping"] is True and False not in seen


def test_only_the_last_look_counts(updated):
    """Each is on a thread of its own: one that waited for the package manager comes in after the next one."""
    class Shell(demo.DemoShell):
        late, hold = threading.Event(), False

        def undo_list(self, **how):
            found = super().undo_list(**how)
            if self.hold:
                self.hold = False
                self.late.wait(5)
            return found
    shell = Shell()
    b = ready(make(updated, shell=shell))
    shell.hold = True
    b._undoing.look()
    assert spin(until=lambda: not shell.hold)
    shell.undo_state["trayicons"] = ("updated", "1.3", "", "")
    b._undoing.look()
    assert spin(until=lambda: b.undo["trayicons"]["backTo"] == "1.3")
    shell.late.set()
    spin()
    assert b.undo["trayicons"]["backTo"] == "1.3"


def test_a_module_there_is_nothing_to_undo_for(updated):
    b = ready(make(updated))
    for mid in ("nope", ""):
        b.undoUpdate(mid, False, "1", "2")
    assert b.undoPhase == ""


# ---------------------------------------------------------------- no, and not now
@pytest.mark.parametrize("answer, phase, title, text", [
    ("cancel", "", "", ""), ("busy", "failed", "Tray Icons couldn’t go back", BUSY)])
def test_no_and_not_now(updated, monkeypatch, answer, phase, title, text):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", answer)
    b = ready(make(updated))
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase != "working")
    r = b.undoResult
    assert (b.undoPhase, r["title"], r["text"], bool(r["detail"]), r["again"]) == (phase, title, text, *[answer == "busy"] * 2)
    assert b.undo["trayicons"]["recent"] is True and b.statuses["trayicons"]["version"] == "1.4.1"
    assert b.restorePoints == []                           # nothing was changed: it wouldn't be worth one
    if answer == "busy":
        press(b, "clipperino", True)
        assert spin(until=lambda: b.undoPhase != "working") and b.undoResult["title"] == "Clipperino couldn’t be updated"


def test_a_failed_change_is_looked_at_again(updated, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", "busy")
    b = ready(make(updated))
    b.shell.undo_state["trayicons"] = ("skips", "1.4.1", "", "")           # it got half-way
    press(b, "trayicons")
    assert spin(until=lambda: b.undo["trayicons"]["skipping"])


# ---------------------------------------------------------------- restore points
def test_going_back_keeps_a_restore_point_and_the_newest_again_does_not(updated):
    b = ready(make(updated))
    for mid, newest, titles in (("clipperino", True, []),
                                ("trayicons", False, ["Before undoing Tray Icons 1.4.1"]),
                                ("soundmix", False, ["Before undoing SoundMix 0.1.0", "Before undoing Tray Icons 1.4.1"])):
        press(b, mid, newest)
        assert spin(until=lambda: b.undoPhase == "done")
        assert [p["title"] for p in b.restorePoints] == titles
        b.seeUndo(False)


def test_a_restore_point_for_a_version_without_a_number(updated):
    b = ready(make(updated))
    b._undoing.facts["trayicons"]["installed"] = ""
    press(b, "trayicons")
    assert spin(until=lambda: b.restorePoints) and b.restorePoints[0]["title"] == "Before undoing the update of Tray Icons"


def test_no_restore_point_is_said_beside_the_change(updated, monkeypatch):
    def full(*_a, **_k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(restorepoints, "save", full)
    b = ready(make(updated))
    good, bad = said(b)
    press(b, "trayicons")
    assert spin(until=lambda: b.undoPhase == "done")
    trouble = "Elite couldn’t keep a restore point: There’s no space left on your disk."
    assert b.undoResult["note"] == trouble and good == bad == []           # the sheet says it
    b.seeUndo(False)
    press(b, "soundmix")
    b.seeUndo(False)                                       # closed while it is at work: a line for each
    assert spin(until=lambda: bad) and bad == [trouble]
    assert good == ["SoundMix is back to the version before. It’s turned off, so there is nothing else to do."]


# ---------------------------------------------------------------- the sheet closed, or the window
@pytest.mark.parametrize("answer, right, wrong", [
    ("", ["Tray Icons is back to 1.4. Log out and back in to finish."], []),
    ("busy", [], [f"Tray Icons couldn’t go back. {BUSY}"]),
    ("cancel", [], ["You closed the password dialog, so nothing changed."]),
    ("changed", [], ["Tray Icons couldn’t go back. Tray Icons 1.4.2 is installed by now, so nothing was changed."])])
def test_closed_meanwhile_it_is_said_in_a_line(updated, monkeypatch, answer, right, wrong):
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", answer)
    shell = Slow()
    b = ready(make(updated, shell=shell))
    good, bad = said(b)
    press(b, "trayicons")
    b.seeUndo(False)
    assert b.undoPhase == "working"
    shell.go_on.set()
    assert spin(until=lambda: b.undoPhase == "") and (good, bad) == (right, wrong)
    assert b.undoResult == undoing.NOTHING and shell.told == []


def test_closed_and_opened_again_the_sheet_says_it(updated):
    shell = Slow()
    b = ready(make(updated, shell=shell))
    lines = said(b)
    press(b, "trayicons")
    b.seeUndo(False)
    b.seeUndo(True)
    shell.go_on.set()
    assert spin(until=lambda: b.undoPhase == "done") and lines == ([], [])


@pytest.mark.parametrize("answer, told", [
    ("", [("trayicons", "Tray Icons is back to 1.4", "Log out and back in to finish.")]),
    ("busy", [("trayicons", "Tray Icons couldn’t go back", BUSY)]),
    ("cancel", [])])                                       # you closed the dialog yourself
def test_the_window_closed_meanwhile(updated, monkeypatch, answer, told):
    """The change goes on, and a notification says how it went: there is no window any more to say it in."""
    monkeypatch.setenv("ELITE_DEMO_UNDO_ANSWER", answer)
    shell = Slow()
    b = ready(make(updated, shell=shell))
    lines = said(b)
    press(b, "trayicons")
    b.seeUndo(False)
    threading.Timer(0.5, shell.go_on.set).start()
    b.close()
    assert shell.told == told and lines == ([], [])
    assert shell.versions["trayicons"] == ("1.4.1" if answer else "1.4") and len(b.restorePoints) == (not answer)


# ---------------------------------------------------------------- next to other work
def test_update_now_waits_for_it(updated):
    shell = Slow()
    b = ready(make(updated, shell=shell))
    b.checkUpdates()
    assert spin(until=lambda: b.updatePhase == "idle")
    lines = said(b)
    press(b, "trayicons")
    b.installUpdate()
    assert b.updatePhase == "idle" and lines == ([], ["Tray Icons is still being changed. Try again when it’s done."])
    shell.go_on.set()
    assert spin(until=lambda: b.undoPhase == "done")
    b.installUpdate()
    assert b.updatePhase == "installing"


def test_the_day_in_words(updated):
    now = datetime.now(UTC)
    day = make(updated)._undoing.day
    assert day(now.isoformat()) == "today" and day((now - timedelta(days=1)).isoformat()) == "yesterday"
    assert day((now - timedelta(days=9)).isoformat()).startswith("on ")
    assert day("") == day("not a time") == ""
