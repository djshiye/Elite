"""Check and repair, and What's new, as QML sees them (bridge/store.py), on demo backends."""

from __future__ import annotations

import pytest

from elite_app import demo
from elite_app.bridge.whatsnew import NotesError

from ._bridge_fixtures import spin
from .test_bridge_store import env, make, schemas  # noqa: F401 - pytest fixtures


@pytest.fixture
def broken(env, monkeypatch):  # noqa: F811 - env is a fixture
    monkeypatch.setenv("ELITE_DEMO_STATES", "clipperino=not-installed")
    monkeypatch.setenv("ELITE_DEMO_COMMUNITY", "clipperino")
    monkeypatch.setenv("ELITE_DEMO_CLASH", "1")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0")
    return env


def test_look_fix_and_close(broken):
    b = make(broken)
    phases = []
    b.repairChanged.connect(lambda: phases.append(b.repairPhase))
    b.checkHealth()
    assert b.repairPhase == "checking"
    spin(until=lambda: b.repairPhase == "")
    assert {f["code"] for f in b.findings} == {"clash", "not-installed"} and b.repairAvailable is True
    b.repairAll()
    b.repairAll()                                         # a second press while it runs does nothing
    spin(until=lambda: b.repairPhase == "done")
    assert phases[0] == "checking" and "fixing" in phases and phases[-1] == "done"
    assert len(b.repairResults) == 2 and all(r["ok"] for r in b.repairResults) and b.findings == []
    b.closeRepair()
    assert b.repairPhase == "" and b.repairResults == []


def test_saying_no_to_gnome_is_not_a_failure(broken, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_INSTALL", "cancel")
    b = make(broken)
    b.checkHealth()
    spin(until=lambda: b.repairPhase == "")
    b.repairAll()
    spin(until=lambda: b.repairPhase == "done")
    assert [r["declined"] for r in b.repairResults if r["module_id"] == "clipperino"] == [True]
    assert [f["module_id"] for f in b.findings] == ["clipperino"]


def test_a_check_that_fails_says_so(env):  # noqa: F811 - env is a fixture
    class Shell(demo.DemoShell):
        def diagnose(self):
            raise RuntimeError("the bus went away")
    b = make(env, shell=Shell())
    b.checkHealth()
    spin(until=lambda: b.repairPhase == "")
    assert b.repairError == "Elite couldn’t check everything. The bus went away."


def test_notes_are_fetched_once_and_again_after_a_failure(env):  # noqa: F811 - env is a fixture
    asked = []

    class Updater(demo.DemoUpdater):
        def notes(self, homepage, installed="", available=""):
            asked.append(homepage)
            if len(asked) == 1:
                raise NotesError("Elite couldn’t reach the project’s page.")
            return [{"version": "1", "date": "", "isNew": False, "blocks": []}]
    b = make(env, updater=Updater())
    assert asked == []                                    # nothing until the person asks
    b.fetchNews(["spawn", "no-such", 5])
    assert set(b.news) == {"spawn"} and b.news["spawn"]["state"] == "loading"
    spin(until=lambda: b.news["spawn"]["state"] != "loading")
    assert b.news["spawn"]["error"] and b.news["spawn"]["page"].startswith("https://github.com/")
    b.fetchNews(["spawn"])
    spin(until=lambda: b.news["spawn"]["state"] == "ready")
    b.fetchNews(["spawn"])
    assert len(asked) == 2
