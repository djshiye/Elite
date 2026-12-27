"""How the modules are is asked beside the window's start (Bridge._look_at_modules): a slow system can't hold the window
back, nothing old is shown over something newer, and what must know the answer waits for it."""
import threading
import time

import pytest

from elite_app import demo
from elite_app.bridge import samefolder, samesetup, store
from elite_app.registry import load_modules, load_presentation

from ._bridge_fixtures import Laptop, compile_schemas, spin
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
    assert spin(lambda: b.statuses["spawn"]["state"] == "on") and b.statuses["soundmix"]["state"] == "off"
    assert threading.main_thread() not in shell.threads


def test_saving_a_setup_waits_until_it_knows_which_modules_are_on(env):  # noqa: F811
    shell = Slow()
    b = make(env, shell)
    threading.Timer(0.3, shell.answer.set).start()
    doc = b._setup_now()
    on = {mid: m["on"] for mid, m in doc["modules"].items()}
    assert on["spawn"] is True and on["soundmix"] is False, on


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
    panel = next(m for m in b.modules if m["id"] == "everbar")
    rows = {s["title"]: [r["key"] for r in s["rows"]] for s in panel["sections"]}
    assert "Other settings" not in rows and len(rows) == len(panel["sections"]), list(rows)
    assert max(map(len, rows.values())) < 25
    # A typing mistake in presentation.json would put a setting back into "Other settings" without a word.
    for group in load_presentation()["everbar"]["moreGroups"]:
        for k in group["keys"]:
            there = rows[group["title"]]
            assert any(x.startswith(k[:-1]) for x in there) if k.endswith("*") else k in there, (group["title"], k)


def test_a_look_from_before_an_install_is_not_shown_after_it(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ELITE_DEMO_STATES", "clipperino=not-installed")
    monkeypatch.setenv("ELITE_DEMO_COMMUNITY", "clipperino")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0.1")
    shell = Slow()
    shell.answer.set()
    b = make(env, shell)
    assert spin(lambda: b.statuses["clipperino"]["state"] == "not-installed" and b._looking is None)
    shell.answer.clear()
    asked = shell.asked
    b._look_at_modules()                        # sees it missing
    assert spin(lambda: shell.asked == asked + 1)
    assert b.installModule("clipperino") == ""
    assert spin(lambda: b.toasts)
    assert b.statuses["clipperino"]["installing"] is True          # until it is seen, not Install again
    seen = []
    b.statusesChanged.connect(lambda: seen.append(b.statuses["clipperino"]["state"]))
    shell.answer.set()
    assert spin(lambda: b._looking is None) and set(seen) == {"on"}, seen
    assert b.statuses["clipperino"]["installing"] is False


# ---------------------------------------------------------------- what must never be guessed, saved or shown meanwhile
class SlowService(Slow):
    """And systemctl takes a moment for Wheelguard's service."""

    def __init__(self, fail=False, only_on=False):
        super().__init__()
        self.fail, self.only_on = fail, only_on

    def set_module(self, module, on):
        time.sleep(0.05)
        if self.fail and module.id == "wheelguard" and (on or not self.only_on):
            raise RuntimeError("the service failed to start")
        super().set_module(module, on)


@pytest.mark.parametrize("fail", [False, True])
def test_a_service_shows_and_is_saved_as_it_ended_up_before_the_next_look_is_back(env, fail):  # noqa: F811
    shell = SlowService(fail)
    shell.answer.set()
    b = make(env, shell, demo_mode=False)
    assert spin(lambda: b._known and b._looking is None)
    shell.answer.clear()
    seen = []
    b.statusesChanged.connect(lambda: seen.append(b.statuses["wheelguard"]["on"]))
    b.setEnabled("wheelguard", False)
    assert spin(lambda: "wheelguard" not in b._switching)
    b.setEnabled("spawn", False)                # another module, before that look is back
    assert b.statuses["wheelguard"]["on"] is fail
    assert b._setup_now()["modules"]["wheelguard"]["on"] is fail
    shell.answer.set()
    assert spin(lambda: b._looking is None and not b._refresh_source)
    assert seen[0] is False and set(seen[1:]) <= {fail}, seen           # as asked, then as it is: never back and forth


def test_a_first_look_that_was_overtaken_is_waited_for_again(env):  # noqa: F811
    shell = Slow()
    b = make(env, shell)
    b._look_at_modules(changed=True)            # a repair that finished, say
    threading.Timer(0.2, shell.answer.set).start()
    assert b._setup_now()["modules"]["spawn"]["on"] is True and b._known


def test_closing_does_not_wait_for_a_slow_first_look(env):  # noqa: F811
    b = make(env, Slow())
    b.start()
    at = time.monotonic()
    b.close()
    assert time.monotonic() - at < 2


@pytest.mark.parametrize("keep, frost, on", [("mine", 0.4, True), ("theirs", 0.9, False)])
def test_your_choice_for_a_shared_setup_waits_until_the_modules_are_known(env, tmp_path, keep, frost, on):  # noqa: F811
    cloud = tmp_path / "Nextcloud"
    cloud.mkdir()
    laptop = Laptop(samefolder.choose(str(cloud)))
    laptop.says("fedora-glass", "frost", 0.9)
    laptop.says("spawn", samesetup.ON, False)
    shell = Slow()
    b = make(env, shell)
    b.start()
    b._same.picked(str(cloud))
    assert not spin(lambda: b.same["mode"] != "off", timeout=0.5) and b.same["busy"]     # it can't say yet what would change
    shell.answer.set()
    assert spin(lambda: b.same["mode"] == "asking" and not b.same["busy"])
    assert {m["id"] for m in b.same["plan"]["modules"]} == {"fedora-glass", "spawn"}
    b.sameStart(keep)
    assert spin(lambda: b.same["mode"] == "on" and not b._same._work and not b._same._jobs)
    assert (b.values["fedora-glass"]["frost"], b.statuses["spawn"]["on"]) == (frost, on)
    b.close()


def test_a_computer_that_follows_says_so_from_the_start(env, tmp_path):  # noqa: F811
    cloud = tmp_path / "Nextcloud"
    cloud.mkdir()
    b = make(env)
    b.start()
    b._same.picked(str(cloud))
    assert spin(lambda: b.same["mode"] == "on" and not b._same._work and not b._same._jobs)
    b.close()
    shell = Slow()
    b = make(env, shell)
    b.start()
    assert b.same["mode"] == "on" and b._same._work is None         # shown at once, and nothing shared before it is known
    shell.answer.set()
    assert spin(lambda: b._known and not b._same._work and not b._same._jobs) and b.same["mode"] == "on"
    b.close()


def test_a_service_turned_off_and_at_once_on_again_shows_as_off_when_it_does_not_start(env):  # noqa: F811
    shell = SlowService(fail=True, only_on=True)
    shell.answer.set()
    b = make(env, shell, demo_mode=False)
    assert spin(lambda: b._known and b._looking is None)
    shell.answer.clear()
    b.setEnabled("wheelguard", False)
    b.setEnabled("wheelguard", True)
    assert spin(lambda: "wheelguard" not in b._switching)
    assert b.statuses["wheelguard"]["on"] is False and b._setup_now()["modules"]["wheelguard"]["on"] is False
    shell.answer.set()
    assert spin(lambda: b._looking is None and not b._refresh_source) and b.statuses["wheelguard"]["on"] is False


@pytest.mark.parametrize("what", ["stop", "module"])
def test_what_you_decide_on_a_slow_start_is_done_though_elite_closes(env, tmp_path, what):  # noqa: F811
    cloud = tmp_path / "Nextcloud"
    cloud.mkdir()
    b = make(env)
    b.start()
    b._same.picked(str(cloud))
    assert spin(lambda: b.same["mode"] == "on" and not b._same._work and not b._same._jobs)
    b.close()
    shell = Slow()
    b = make(env, shell)
    b.start()
    if what == "stop":
        b.sameStop()                            # needs no look at the modules, which never comes back here
    else:
        b._same.module("spawn", False)
        threading.Timer(0.3, shell.answer.set).start()
    b.close()
    state = samefolder.load_state(b._same.state_dir)
    assert state is None if what == "stop" else "spawn" in str(state["apart"])


def test_one_step_after_a_look_that_fails_does_not_hold_up_the_others(env):  # noqa: F811
    shell, done = Slow(), []
    b = make(env, shell)
    b._when_known(lambda: 1 / 0)
    b._when_known(lambda: done.append("known"))
    b._look_at_modules(lambda: done.append("seen"))
    shell.answer.set()
    assert spin(lambda: len(done) == 2 and b._looking is None)
