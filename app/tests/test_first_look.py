"""How the modules are is asked beside the window's start (Bridge._look_at_modules): a slow system can't hold the window
back, nothing old is shown over something newer, and what must know the answer waits for it."""
import threading
import time

import pytest

from elite_app import demo
from elite_app.bridge import store
from elite_app.registry import load_modules, load_presentation

from ._bridge_fixtures import compile_schemas, spin
from .test_bridge_store import env, make  # noqa: F401 - a fixture


@pytest.fixture(scope="module")
def schemas(tmp_path_factory):
    return compile_schemas(tmp_path_factory.mktemp("first-look-schemas"))


class Slow(demo.DemoShell):
    """GNOME answers only when told to."""

    def __init__(self):
        super().__init__()
        self.answer, self.asked, self.threads = threading.Event(), 0, set()

    def module_statuses(self):
        self.asked += 1
        self.threads.add(threading.current_thread())
        found = {m.id: super(Slow, self).module_status(m) for m in load_modules([demo.FIXTURES / "modules"])[0]}
        self.answer.wait(10)
        return found


def test_a_slow_system_does_not_hold_the_window_back(env):  # noqa: F811
    shell, at = Slow(), time.monotonic()
    b = make(env, shell)
    assert time.monotonic() - at < store.FIRST_LOOK_S + 2
    assert {s["state"] for s in b.statuses.values()} == {"checking"}
    shell.answer.set()
    assert spin(lambda: b.statuses["spawn"]["state"] == "on") and b.statuses["extension-list"]["state"] == "off"
    assert threading.main_thread() not in shell.threads


def test_saving_a_setup_waits_until_it_knows_which_modules_are_on(env):  # noqa: F811
    shell = Slow()
    b = make(env, shell)
    threading.Timer(0.3, shell.answer.set).start()
    doc = b._setup_now()
    on = {mid: m["on"] for mid, m in doc["modules"].items()}
    assert on["spawn"] is True and on["extension-list"] is False, on


def test_a_look_from_before_a_switch_is_not_shown_over_it(env):  # noqa: F811
    shell = Slow()
    shell.answer.set()
    b = make(env, shell)
    assert spin(lambda: b.statuses["spawn"]["state"] == "on")
    shell.answer.clear()
    b._look_at_modules()                        # sees Spawn on
    assert spin(lambda: shell.asked == 2)
    seen = []
    b.statusesChanged.connect(lambda: seen.append(b.statuses["spawn"]["on"]))
    assert b.setEnabled("spawn", False) == ""
    shell.answer.set()
    assert spin(lambda: b.statuses["spawn"]["state"] == "off" and b._looking is None)
    assert True not in seen, seen


def test_a_burst_of_changes_is_one_look_more_not_one_each(env):  # noqa: F811
    shell = Slow()
    shell.answer.set()
    b = make(env, shell)
    assert spin(lambda: b._looking is None)
    shell.asked = 0
    shell.answer.clear()
    b._look_at_modules()
    for _ in range(20):
        b._look_at_modules()
    shell.answer.set()
    assert spin(lambda: b._looking is None) and shell.asked == 2


def test_dash_to_panels_settings_all_have_a_group_with_a_name(env):  # noqa: F811
    b = make(env)
    panel = next(m for m in b.modules if m["id"] == "dash-to-panel")
    rows = {s["title"]: [r["key"] for r in s["rows"]] for s in panel["sections"]}
    assert "Other settings" not in rows and len(rows) == len(panel["sections"]), list(rows)
    assert max(map(len, rows.values())) < 25
    # A typing mistake in presentation.json would put a setting back into "Other settings" without a word.
    for group in load_presentation()["dash-to-panel"]["moreGroups"]:
        for k in group["keys"]:
            there = rows[group["title"]]
            assert any(x.startswith(k[:-1]) for x in there) if k.endswith("*") else k in there, (group["title"], k)


def test_a_look_from_before_an_install_is_not_shown_after_it(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ELITE_DEMO_STATES", "deja-window=not-installed")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0.1")
    shell = Slow()
    shell.answer.set()
    b = make(env, shell)
    assert spin(lambda: b.statuses["deja-window"]["state"] == "not-installed" and b._looking is None)
    shell.answer.clear()
    asked = shell.asked
    b._look_at_modules()                        # sees it missing
    assert spin(lambda: shell.asked == asked + 1)
    assert b.installModule("deja-window") == ""
    assert spin(lambda: not b._installing)
    seen = []
    b.statusesChanged.connect(lambda: seen.append(b.statuses["deja-window"]["state"]))
    shell.answer.set()
    assert spin(lambda: b._looking is None) and set(seen) == {"on"}, seen
