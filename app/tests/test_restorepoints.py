"""Restore points: when one is made, what it holds, and going back to it (bridge/restorepoints.py)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from elite_app import demo
from elite_app.bridge import restorepoints as rp
from elite_app.bridge import setupfile

from ._bridge_fixtures import Home, spin
from .test_bridge_store import env, make, schemas  # noqa: F401 - pytest fixtures

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
NAMES = {"spawn": "Spawn", "elite": "Elite"}


def mods(size=20, screens=None):
    return {"trayicons": {"on": True, "settings": {"icon-size": size}, "screens": screens or {}}}


def login(state, versions, n=0, m=None):
    return rp.at_login(state, m or mods(), versions, NAMES, "0.3.0", now=T0 + timedelta(days=n))


def test_login_makes_a_point_only_when_a_version_moved(tmp_path):
    v1, v2 = {"elite": "0.3.0", "spawn": "1.8.3"}, {"elite": "0.3.0", "spawn": "1.9.0"}
    assert login(tmp_path, v1)
    assert login(tmp_path, v1, 1) == ""
    assert login(tmp_path, v2, 2)
    assert login(tmp_path, v2, 3) == ""
    (_, new), (_, first) = rp.points(tmp_path)
    assert first["reason"] == "first" and new["reason"] == "update" and new["updates"] == ["Spawn 1.9.0"]
    assert new["modules"]["trayicons"]["settings"] == {"icon-size": 20}


def test_a_module_that_came_is_remembered_not_an_update(tmp_path):
    login(tmp_path, {"elite": "1"})
    assert login(tmp_path, {"elite": "1", "spawn": "1.8"}, 1) == ""
    assert login(tmp_path, {"elite": "1", "spawn": "1.9"}, 2)


def test_going_back_a_version_is_no_update(tmp_path):
    login(tmp_path, {"spawn": "1.10.0", "trayicons": "1.4.1"})
    assert login(tmp_path, {"spawn": "1.9.0", "trayicons": "1.4.1"}, 1) == ""       # the person went back (elite.undo)
    assert login(tmp_path, {"spawn": "1.10.0", "trayicons": "1.4.1"}, 2)            # the next update is one again
    assert login(tmp_path, {"elite": "0.5.0", "spawn": "1.9.0", "trayicons": "1.4.1"}, 3, mods(24)) == ""
    assert login(tmp_path, {"elite": "0.5.1", "spawn": "1.8.3", "trayicons": "1.4.1"}, 4, mods(24))
    assert [d["updates"] for _, d in rp.points(tmp_path)] == [["Elite 0.5.1"], ["Spawn 1.10.0"], []]


def test_a_put_back_version_names_itself(tmp_path):
    meta = tmp_path / "metadata.json"
    for text, version in (({"version": 73}, "73"), ({"version": 73, "elite-version": "72", "elite-skips": "73"}, "72"),
                          ({"version": 73, "elite-version": "72", "version-name": "68.2"}, "68.2"), ([], "")):
        meta.write_text(json.dumps(text))
        assert rp._meta_version(tmp_path) == version


def test_update_nows_own_point_is_enough(tmp_path):
    old, new = {"spawn": "1.8"}, {"spawn": "1.9"}
    rp.save(tmp_path, rp.build(mods(), reason="update", versions=old, updates=["Spawn 1.9"], elite="1", now=T0), now=T0)
    assert login(tmp_path, new, 1) == "" and len(rp.points(tmp_path)) == 1
    # Settings changed between Update now and the login: that later state gets a point of its own.
    rp.save(tmp_path, rp.build(mods(), reason="update", versions=new, updates=[], elite="1", now=T0), now=T0 + timedelta(days=2))
    assert login(tmp_path, {"spawn": "2.0"}, 3, mods(24))


def test_the_ten_newest_are_kept_private(tmp_path):
    for i in range(13):
        rp.save(tmp_path, rp.build(mods(i), reason="asked", versions={}, updates=[], elite="1"), now=T0 + timedelta(seconds=i // 2))
    have = rp.points(tmp_path)
    assert [d["modules"]["trayicons"]["settings"]["icon-size"] for _, d in have] == list(range(12, 2, -1))
    d = tmp_path / rp.FOLDER
    assert d.stat().st_mode & 0o777 == 0o700 and all(p.stat().st_mode & 0o777 == 0o600 for p in d.iterdir())
    assert len(list(d.iterdir())) == rp.KEEP


def test_points_made_for_other_computers_changes_never_push_out_the_others(tmp_path):
    def keep(reason, day):
        now = T0 + timedelta(days=day)
        rp.save(tmp_path, rp.build(mods(day), reason=reason, versions={}, updates=[], elite="1", now=now), now=now)
    for day in range(4):
        keep("update", day)
    for day in range(4, 24):
        assert rp.due_same(tmp_path, T0 + timedelta(days=day))
        keep("same", day)
        assert not rp.due_same(tmp_path, T0 + timedelta(days=day, hours=23))
    have = [(d["reason"], d["modules"]["trayicons"]["settings"]["icon-size"]) for _, d in rp.points(tmp_path)]
    assert have == [("same", 23), ("same", 22), ("same", 21), ("update", 3), ("update", 2), ("update", 1), ("update", 0)]
    assert rp.due_same(tmp_path, T0)                  # a clock that was put back never stops them for long


def test_damaged_and_foreign_files_are_left_out(tmp_path):
    good = login(tmp_path, {"elite": "1"})
    d = tmp_path / rp.FOLDER
    (d / "point-20270101T000000Z.elite").write_text("{")
    (d / "notes.txt").write_text("mine")
    os.symlink(d / good, d / "point-20270102T000000Z.elite")
    os.mkfifo(d / "point-20270103T000000Z.elite")
    assert [n for n, _ in rp.points(tmp_path)] == [good]


@pytest.mark.parametrize("screens", [{"Bad Key": {"a": "b"}}, {"panel-sizes": "x"}, {"panel-sizes": {"a": [1]}},
                                     {"panel-sizes": {"a": "x" * (rp.MAX_SCREENS_TEXT + 1)}}])
def test_damaged_screens_are_refused(screens):
    doc = rp.build(mods(), reason="asked", versions={}, updates=[], elite="1")
    doc["modules"]["trayicons"]["screens"] = screens
    with pytest.raises(setupfile.SetupError):
        rp.parse(json.dumps(doc).encode())
    with pytest.raises(setupfile.SetupError):       # a plain setup file isn't a restore point
        rp.parse(json.dumps(setupfile.build({}, elite="1")).encode())


# ---------------------------------------------------------------- in the app
def test_save_go_back_and_undo(env):  # noqa: F811 - env is a fixture
    b = make(env)
    assert b.restorePoints == [] and b.saveRestorePoint() == ""
    (point,) = b.restorePoints
    assert point["title"] == "Saved by you" and " at " in point["when"] and point["off"] == ["Extension List"]
    assert b.setValue("fedora-glass", "frost", 0.9) == "" and b.setValue("dash-to-panel", "panel-sizes", 30) == ""
    assert b.useRestorePoint(point["name"]) == ""
    plan = b.setupPending
    assert plan["restore"] == "Saved by you"
    assert {m["id"] for m in plan["modules"] if m["changes"]} == {"fedora-glass", "dash-to-panel"}
    assert b.values["fedora-glass"]["frost"] == 0.9                 # nothing yet
    assert b.loadSetup() == ""
    assert b.values["fedora-glass"]["frost"] == 0.4 and b.values["dash-to-panel"]["panel-sizes"] == 48
    assert b.undoLoadSetup() == ""
    assert b.values["fedora-glass"]["frost"] == 0.9 and b.values["dash-to-panel"]["panel-sizes"] == 30
    assert "isn’t there" in b.useRestorePoint("../../etc/passwd")


def test_each_screen_gets_its_own_value_back(env):  # noqa: F811 - env is a fixture
    b = make(env)
    ad = b._models["dash-to-panel"].adapters["panel-sizes"]
    ad.set_raw({**ad.raw(), "panel-sizes": json.dumps({"left": 40, "right": 64})})
    before = ad.raw()
    b.saveRestorePoint()
    ad.set_raw({**before, "panel-sizes": json.dumps({"left": 20, "right": 20})})
    assert b.useRestorePoint(b.restorePoints[0]["name"]) == "" and b.loadSetup() == ""
    assert ad.raw() == before


def test_update_now_keeps_a_point_first(env):  # noqa: F811 - env is a fixture
    seen = []

    class Updater(demo.DemoUpdater):
        def install(self, *a, **k):
            seen.append(len(rp.points(env / "state")))
            return super().install(*a, **k)
    b = make(env, updater=Updater())
    spin(until=lambda: b.update.get("update_available") is True)
    b.installUpdate()
    spin(until=lambda: bool(seen))
    assert seen == [1] and b.restorePoints[0]["title"].startswith("Before ")


# ---------------------------------------------------------------- the login step
def _login(home):
    r = home.run("--restore-point")
    assert r.stdout.splitlines()[-1:] == ["no qt 0"] and "no restore point" not in r.stderr, r.stdout + r.stderr
    return rp.points(home.state)


def test_the_login_step_without_qt_or_gnome_shell(tmp_path):
    """As the unit runs it: no window, no GNOME Shell yet. What is on, and each setting, is still known."""
    home = Home(tmp_path)
    home.set(home.JP, "panel-size", 40)
    home.write_json("liquid-glass/settings.json", frost=0.33)
    ((_, doc),) = _login(home)
    jp = doc["modules"]["just-perfection"]
    assert jp["on"] is True and jp["settings"]["panel-size"] == 40
    assert doc["modules"]["fedora-glass"]["settings"] == {"frost": 0.33}
    assert "dash-to-panel" not in doc["modules"]              # not installed: nothing is said about it
    assert len(_login(home)) == 1                             # nothing was updated since
    waiting = home.path / "data/gnome-shell/extension-updates" / home.UUID
    waiting.mkdir(parents=True)
    (waiting / "metadata.json").write_text(json.dumps({"uuid": home.UUID, "version": 35}))
    (_, new), _first = _login(home)                           # GNOME puts version 35 in place as it starts
    assert new["reason"] == "update" and new["updates"] == ["Just Perfection 35"]
