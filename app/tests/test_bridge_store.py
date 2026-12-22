"""The Bridge QML's Store reads: modules, values, statuses, updates, the two notices, and its actions.

Runs on demo backends and small stand-ins: settings in memory (conftest), JSON settings and the app's
own state in temp folders, extension schemas compiled from vendor/. Nothing opens, logs out or installs.
"""

from __future__ import annotations

import dataclasses
import json
import os
from types import SimpleNamespace

import pytest
from gi.repository import Gio, GLib, GObject

from elite_app import demo
from elite_app.backends.updates import Report, UpdateInfo
from elite_app.bridge import notices
from elite_app.backends.store import JsonStore, find_schema
from elite_app.bridge.store import DISPLAY_STATE, ISSUES, LOG_OUT_FAILED, RELEASES, WEBSITE, Bridge, licence_text
from elite_app.registry import load_modules

from ._bridge_fixtures import compile_schemas, reset_schemas, spin

ORDER = ["fedora-glass", "just-perfection", "dash-to-panel", "spawn", "trayicons", "clipperino", "deja-window",
         "wheelguard", "extension-list", "soundmix"]
DEMO_ENV = ("ELITE_DEMO_TAKEOVER", "ELITE_DEMO_LOGIN_GLASS", "ELITE_DEMO_UPDATES", "ELITE_DEMO_OWN_COPY",
            "ELITE_DEMO_FIRST_RUN")


@pytest.fixture(scope="module")
def schemas(tmp_path_factory):
    return compile_schemas(tmp_path_factory.mktemp("bridge-store-schemas"))


@pytest.fixture
def env(tmp_path, monkeypatch, schemas):
    cfg = tmp_path / "config"
    (cfg / "liquid-glass").mkdir(parents=True)
    (cfg / "liquid-glass/settings.json").write_text(json.dumps({"frost": 0.4, "radius": 20, "tint": "#8fa8c8"}))
    (cfg / "wheelguard").mkdir()
    (cfg / "wheelguard/config.json").write_text(json.dumps({"enabled": True, "lock_ms": 300, "scroll_speed": 120}))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("ELITE_SCHEMA_DIR", str(schemas))
    monkeypatch.setenv("ELITE_DEMO", "1")            # app modules never run their apply command here
    monkeypatch.setenv("ELITE_DEMO_LOGIN_GLASS_WAIT", "0")
    for name in DEMO_ENV:
        monkeypatch.delenv(name, raising=False)
    yield tmp_path
    spin()
    reset_schemas(schemas)


def make(tmp_path, shell=None, updater=None, *, demo_mode=True, problems=()):
    mods, found = load_modules([demo.FIXTURES / "modules"])
    assert not found
    b = Bridge(mods, shell if shell is not None else demo.DemoShell(),
               updater if updater is not None else demo.DemoUpdater(), problems,
               demo=demo_mode, gnome_major="50", state_dir=tmp_path / "state")
    b.toasts = []
    b.message.connect(b.toasts.append)
    return b


# ---------------------------------------------------------------- what QML reads
def test_shape(env):
    b = make(env)
    assert [m["id"] for m in b.modules] == ORDER
    assert set(b.statuses) == set(ORDER) == set(b.values)
    assert set(b.statuses["spawn"]) == {"state", "on", "detail", "version", "ownCopy", "installed", "canInstall",
                                        "installing"}
    assert b.statuses["extension-list"]["state"] == "off" and b.statuses["spawn"]["on"] is True
    assert b.values["wheelguard"]["lock_ms"] == 300 and b.values["fedora-glass"]["frost"] == 0.4
    assert b.values["dash-to-panel"]["panel-sizes"] == 48 and b.values["dash-to-panel"]["panel-positions"] == "BOTTOM"
    assert b.demo is True and b.gnomeVersion == "50" and b.distro in {"fedora", "ubuntu", "arch", "other"}
    assert b.firstRun is False and b.updatePhase == "idle" and b.takeover == []
    assert b.loginGlass.isNull()                              # JavaScript's null, as Store.qml compares
    assert all(m["available"] for m in b.modules)


def test_settings_unavailable_are_sentences(env, monkeypatch):
    monkeypatch.delenv("ELITE_SCHEMA_DIR")
    b = make(env)
    spawn = next(m for m in b.modules if m["id"] == "spawn")
    assert spawn["available"] is False and spawn["problem"].endswith("to edit them here.")
    assert spawn["sections"] == [] and b.values["spawn"] == {}
    assert b.setValue("spawn", "pinned-apps", []) == "That setting isn’t here."
    assert b.setValue("nope", "x", 1) == "That module isn’t installed."


# ---------------------------------------------------------------- settings
def test_set_reset_and_undo(env):
    b = make(env)
    seen = []
    b.valueChanged.connect(lambda mid, key: seen.append((mid, key)))
    rev = b.revision
    assert b.setValue("dash-to-panel", "panel-sizes", 36.0) == ""
    assert b.values["dash-to-panel"]["panel-sizes"] == 36 and ("dash-to-panel", "panel-sizes") in seen
    assert b.revision > rev
    assert b.setValue("dash-to-panel", "panel-sizes", 500) == "That value is out of range."
    assert b.setValue("dash-to-panel", "panel-positions", "MIDDLE") == "Not one of the choices."
    assert b.setValue("wheelguard", "lock_ms", "soon") == "Expected a number."
    assert b.reset("dash-to-panel", "panel-sizes") == "" and b.values["dash-to-panel"]["panel-sizes"] == 48

    assert b.setValue("wheelguard", "lock_ms", 450) == ""
    before = dict(b.values["wheelguard"])
    changed = b._changed_keys("wheelguard")
    assert "lock_ms" in changed
    r = b.resetModule("wheelguard")
    saved = r["saved"]
    assert r["error"] == "" and saved == {k: before[k] for k in changed} and b._changed_keys("wheelguard") == []
    assert b.restore("wheelguard", saved) == "" and b.values["wheelguard"] == before
    on_disk = json.loads((env / "config/wheelguard/config.json").read_text())
    assert on_disk["lock_ms"] == 450


def test_reset_that_fails_says_why(env, monkeypatch):
    # A JSON module's reset is one write (its program checks keys against each other): it fails whole.
    b = make(env)
    assert b.setValue("wheelguard", "lock_ms", 450) == ""
    model = b._models["wheelguard"]

    def reset_many(keys):
        raise OSError("Permission denied")
    monkeypatch.setattr(model, "reset_many", reset_many)
    r = b.resetModule("wheelguard")
    assert r["error"] == "Permission denied." and "lock_ms" in r["saved"]
    assert "lock_ms" in b._changed_keys("wheelguard")         # it really is still changed
    assert b.resetModule("no-such-module") == {"saved": {}, "error": "That module isn’t installed."}


def test_reset_that_partly_fails_says_which(env, monkeypatch):
    # A GSettings module resets key by key: the others still go back, the first failure is named.
    b = make(env)
    mid = next(m for m, model in b._models.items() if not isinstance(model.store, JsonStore)
               and any(r.get("kind") == "bool" for r in model.rows))
    model = b._models[mid]
    key = next(r["key"] for r in model.rows if r.get("kind") == "bool")
    assert b.setValue(mid, key, not b.values[mid][key]) == ""
    real = model.reset

    def reset(k):
        if k == key:
            raise OSError("Permission denied")
        real(k)
    monkeypatch.setattr(model, "reset", reset)
    r = b.resetModule(mid)
    title = next(row["title"] for row in model.rows if row["key"] == key)
    assert r["error"] == f"{title}: Permission denied." and key in r["saved"]
    assert key in b._changed_keys(mid)


def test_changes_from_elsewhere_show(env, schemas):
    b = make(env)
    s = Gio.Settings.new_full(find_schema("org.gnome.shell.extensions.dash-to-panel", [schemas]), None, None)
    s.set_int("panel-size", 64)                       # Dash to Panel's own window, or gsettings
    assert spin(lambda: b.values["dash-to-panel"]["panel-sizes"] == 64)
    cfg = env / "config/wheelguard/config.json"
    data = json.loads(cfg.read_text())
    data["lock_ms"] = 999
    tmp = cfg.with_name("config.json.new")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, cfg)                               # the module's own app saving its file
    assert spin(lambda: b.values["wheelguard"]["lock_ms"] == 999, timeout=6)


# ---------------------------------------------------------------- screens
class ScreensBus:
    """The app's bus as the bridge uses it for screens: Mutter's GetCurrentState, MonitorsChanged."""

    def __init__(self, logical):
        self.logical, self.calls, self.subscribed = logical, [], []

    def call_sync(self, name, path, iface, method, params, reply_type, flags, timeout, cancellable):
        self.calls.append((name, path, iface, method, reply_type.dup_string(), flags, timeout))
        return GLib.Variant(DISPLAY_STATE, (7, [], self.logical, {}))

    def signal_subscribe(self, sender, iface, member, path, arg0, flags, callback):
        self.subscribed.append((sender, iface, member, path))
        return 1


def _screen(connector, vendor, serial, primary=False):
    return (0, 0, 1.0, 0, primary, [(connector, vendor, "Model", serial)], {})


def test_per_screen_rows_follow_the_screens(env, schemas):
    s = Gio.Settings.new_full(find_schema("org.gnome.shell.extensions.dash-to-panel", [schemas]), None, None)
    s.set_string("panel-sizes", '{"GSM-111": 40, "SAM-222": 52}')
    bus = ScreensBus([_screen("DP-1", "GSM", "111"), _screen("HDMI-1", "SAM", "222", True)])
    mods, _ = load_modules([demo.FIXTURES / "modules"])
    b = Bridge(mods, demo.DemoShell(), demo.DemoUpdater(), (), demo=False, gnome_major="50",
               state_dir=env / "state", bus=bus)
    # Read only, never starting anything: one call before the first page, then GNOME's own signal.
    assert bus.calls == [("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
                          "org.gnome.Mutter.DisplayConfig", "GetCurrentState", DISPLAY_STATE,
                          Gio.DBusCallFlags.NO_AUTO_START, 1000)]
    assert bus.subscribed == [("org.gnome.Mutter.DisplayConfig", "org.gnome.Mutter.DisplayConfig",
                               "MonitorsChanged", "/org/gnome/Mutter/DisplayConfig")]
    assert b.values["dash-to-panel"]["panel-sizes"] == 52             # the primary screen's
    rows = {r["key"]: r for sec in next(m for m in b.modules if m["id"] == "dash-to-panel")["sections"]
            for r in sec["rows"]}
    assert rows["panel-sizes"]["default"] == 48
    seen = []
    b.modulesChanged.connect(lambda: seen.append("modules"))
    b.set_screens([("GSM-111", 0, True)])                              # the other screen unplugged
    assert b.values["dash-to-panel"]["panel-sizes"] == 40 and seen == ["modules"]
    b.set_screens([("GSM-111", 0, True)])
    assert seen == ["modules"]                                         # nothing changed: nothing said
    # Without a bus (tests, the demo), screen 0's entry or the first one shows, as before.
    assert make(env).values["dash-to-panel"]["panel-sizes"] == 40


# ---------------------------------------------------------------- on and off
class FailingShell(demo.DemoShell):
    def set_module(self, module, on):
        raise RuntimeError("the extension isn't installed yet")


def test_on_and_off(env):
    b = make(env)
    assert b.setEnabled("extension-list", True) == ""
    assert b.statuses["extension-list"] == {"state": "on", "on": True, "detail": "", "version": "51",
                                            "ownCopy": False, "installed": True, "canInstall": False,
                                            "installing": False}
    assert b.setEnabled("nope", True) == "That module isn’t installed."
    b = make(env, FailingShell())
    assert b.setEnabled("spawn", False) == "Couldn’t turn Spawn off: The extension isn't installed yet."


class SlowServiceShell(demo.DemoShell):
    """systemctl taking its time, then failing to start Wheelguard's service."""
    def __init__(self, fail=False, takes=0.2):
        super().__init__()
        self.fail, self.takes, self.threads = fail, takes, []

    def set_module(self, module, on):
        import threading
        import time
        self.threads.append(threading.current_thread().name)
        time.sleep(self.takes)
        if self.fail:
            raise RuntimeError("the service failed to start")
        super().set_module(module, on)


def test_a_service_starts_off_the_ui_thread_and_shows_as_asked_meanwhile(env):
    shell = SlowServiceShell()
    b = make(env, shell, demo_mode=False)
    assert b.statuses["wheelguard"]["on"] is True
    assert b.setEnabled("wheelguard", False) == ""                   # back at once
    assert b.statuses["wheelguard"]["state"] == "off"                # as asked, while systemctl runs
    assert spin(lambda: shell.threads and "wheelguard" not in b._switching, timeout=3)
    assert shell.threads == ["elite-bridge"] and b.statuses["wheelguard"]["state"] == "off"
    # A failure says so and shows the module as it really is.
    shell = SlowServiceShell(fail=True)
    b = make(env, shell, demo_mode=False)
    b.setEnabled("wheelguard", False)
    assert b.statuses["wheelguard"]["state"] == "off"
    assert spin(lambda: "wheelguard" not in b._switching, timeout=3)
    assert b.statuses["wheelguard"]["state"] == "on"
    assert b.toasts == ["Couldn’t turn Wheelguard off: The service failed to start."]


def counted(b, env):
    """Stands in for Fedora Glass's own command, which turns Fedora Glass on; says how often it ran."""
    ran = env / "ran"
    b._stores["fedora-glass"].apply = ("sh", "-c", f"echo ran >> '{ran}'")          # the demo runs none at all
    return lambda: len(ran.read_text().splitlines()) if ran.exists() else 0


def test_fedora_glass_stays_off_while_its_settings_change(env):
    """No setting changed or reset while it is off may turn it on. What changed is put on once it is on, once."""
    b = make(env)
    runs, note = counted(b, env), env / "state/fedora-glass-waits.json"
    assert b.setEnabled("fedora-glass", False) == "" and b.statuses["fedora-glass"]["on"] is False
    assert b.setValue("fedora-glass", "frost", 0.9) == ""
    assert b.setValue("fedora-glass", "radius", 12) == "" and b.reset("fedora-glass", "radius") == ""
    assert not spin(runs, 1.0) and note.stat().st_mode & 0o777 == 0o600
    assert b.setEnabled("fedora-glass", True) == "" and spin(runs)
    assert not spin(lambda: runs() > 1, 1.0) and not note.exists()
    # Changed while it's on, then turned off before the command ran: the same.
    assert b.setValue("fedora-glass", "frost", 0.2) == "" and b.setEnabled("fedora-glass", False) == ""
    assert not spin(lambda: runs() > 1, 1.0)
    assert b.setEnabled("fedora-glass", True) == "" and spin(lambda: runs() == 2)


def test_turning_fedora_glass_on_runs_nothing_when_nothing_waits(env):
    """Its command also writes over the colours and margins you gave Dash to Panel or Spawn yourself."""
    b = make(env)
    runs = counted(b, env)
    for change in (None, 0.9):
        assert b.setEnabled("fedora-glass", False) == ""
        if change:                                     # and back to what it was
            assert b.setValue("fedora-glass", "frost", change) == b.setValue("fedora-glass", "frost", 0.4) == ""
        assert b.setEnabled("fedora-glass", True) == ""
        assert not spin(runs, 1.0)
    assert not (env / "state/fedora-glass-waits.json").exists()


def test_what_waits_is_put_on_however_fedora_glass_is_turned_on(env):
    shell = demo.DemoShell()
    b = make(env, shell)
    runs, glass = counted(b, env), b._by_id["fedora-glass"]
    assert b.setEnabled("fedora-glass", False) == "" and b.setValue("fedora-glass", "frost", 0.9) == ""
    assert not spin(runs, 1.0)
    shell.set_module(glass, True)                      # in GNOME's Extensions app, say
    b.refresh_statuses()
    assert spin(runs) and not spin(lambda: runs() > 1, 1.0)
    # Turned on after Elite was closed: the next Elite puts it on.
    assert b.setEnabled("fedora-glass", False) == "" and b.setValue("fedora-glass", "frost", 0.3) == ""
    b.close()
    b = make(env)
    assert b.statuses["fedora-glass"]["on"] is True and counted(b, env)
    b._refresh_statuses_now()
    assert spin(lambda: runs() == 2)


@pytest.mark.parametrize("fails", [False, True], ids=["starts", "fails"])
def test_a_look_is_put_on_once_the_service_has_started(env, fails):
    """Starting takes longer than a change waits for the next one: neither twice, nor before it is on."""
    shell = SlowServiceShell()
    b = make(env, shell, demo_mode=False)
    runs, glass = counted(b, env), b._by_id["fedora-glass"]
    b._by_id["fedora-glass"] = dataclasses.replace(glass, toggles=(*glass.toggles, *b._by_id["wheelguard"].toggles))
    assert b.setEnabled("fedora-glass", False) == "" and spin(lambda: not b._switching)
    shell.takes, shell.fail = 1.0, fails
    assert b.setValue("fedora-glass", "frost", 0.9) == b.setEnabled("fedora-glass", True) == ""
    assert not spin(lambda: runs() or not b._switching, 0.9)
    assert spin(lambda: not b._switching)
    if fails:
        assert not spin(runs, 1.0) and b.toasts == ["Couldn’t turn Fedora Glass on: The service failed to start."]
    else:
        assert spin(runs) and not spin(lambda: runs() > 1, 1.0)


def test_a_change_made_right_before_closing_still_reaches_the_desktop(env):
    b = make(env)
    runs = counted(b, env)
    assert b.setValue("fedora-glass", "frost", 0.9) == "" and runs() == 0
    b.close()
    assert spin(runs)


def test_install_runs_off_the_ui_thread_and_says_how_it_went(env, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_STATES", "deja-window=not-installed")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0.1")
    b = make(env)
    st = b.statuses["deja-window"]
    assert (st["state"], st["canInstall"], st["installing"]) == ("not-installed", True, False)
    assert b.installModule("deja-window") == ""
    assert b.statuses["deja-window"]["installing"] is True
    assert b.installModule("deja-window") == ""                      # a second press while it runs: nothing
    assert spin(lambda: not b.statuses["deja-window"]["installing"], timeout=3)
    assert b.statuses["deja-window"]["state"] == "on"
    assert b.toasts == ["Deja Window is installed from extensions.gnome.org."]
    assert b.installModule("nope") == "That can’t be installed here."


@pytest.mark.parametrize("answer, toasts", [
    ("cancel", []),                    # they said no: nothing more to say, Install is still there
    ("offline", ["Deja Window wasn’t installed. Couldn’t reach extensions.gnome.org. Check your connection "
                 "and press Install again."]),
])
def test_install_cancelled_or_offline_says_it_plainly(env, monkeypatch, answer, toasts):
    monkeypatch.setenv("ELITE_DEMO_STATES", "deja-window=not-installed")
    monkeypatch.setenv("ELITE_DEMO_INSTALL_S", "0.05")
    monkeypatch.setenv("ELITE_DEMO_INSTALL", answer)
    b = make(env)
    b.installModule("deja-window")
    assert spin(lambda: not b.statuses["deja-window"]["installing"], timeout=3)
    assert b.toasts == toasts
    assert b.statuses["deja-window"]["canInstall"] is True


# ---------------------------------------------------------------- updates
class FakeUpdater(GObject.Object):
    __gsignals__ = {"finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str))}
    available, busy = True, False

    def __init__(self, error=""):
        super().__init__()
        self.report, self.checked_at, self.error = None, None, error

    def check(self):
        self.report = Report(bundle=UpdateInfo("elite", "1.0.0", "1.1.0"), method="packagekit")
        GLib.idle_add(lambda: self.emit("finished", "check", "") and False)

    def install(self):
        GLib.idle_add(lambda: self.emit("finished", "install", self.error) and False)


def test_demo_update_check_and_install(env):
    b = make(env)
    b.checkUpdates()
    assert b.updatePhase == "checking"
    assert spin(lambda: b.updatePhase == "idle")
    # Module updates: Elite stays at its version, each module package brings its own.
    assert b.update == {"method": "", "installed": "1.0.0", "update_available": True, "available": "",
                        "command": "", "message": "Clipperino 2.1.0 and Spawn 1.9.0 are available.",
                        "what": "", "have": "", "many": True,
                        "modules": [{"id": "clipperino", "name": "Clipperino", "installed": "2.0.2",
                                     "available": "2.1.0"},
                                    {"id": "spawn", "name": "Spawn", "installed": "1.8.0", "available": "1.9.0"}]}
    assert b.checkedAt.startswith("today at ") and b.updatesAvailable is True
    b.installUpdate()
    assert b.updatePhase == "installing"
    assert spin(lambda: b.updatePhase == "installed")
    assert b.toasts and b.updateError == ""


@pytest.mark.parametrize("how,method,available,command", [("file", "file", None, ""),
                                                          ("arch", "pacman", None, "sudo pacman -Syu")])
def test_demo_update_methods(env, monkeypatch, how, method, available, command):
    monkeypatch.setenv("ELITE_DEMO_UPDATES", how)
    b = make(env)
    b.checkUpdates()
    assert spin(lambda: b.updatePhase == "idle" and b.update["method"])
    u = b.update
    assert (u["method"], u["update_available"], u["command"]) == (method, available, command) and u["message"]


def test_one_module_update_is_named(env, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_UPDATES", "one")
    b = make(env)
    b.checkUpdates()
    assert spin(lambda: b.updatePhase == "idle")
    u = b.update
    assert (u["what"], u["have"], u["many"]) == ("Clipperino 2.1.0", "2.0.2", False)


def test_failed_install_says_why(env):
    b = make(env, updater=FakeUpdater("PackageKit UpdatePackages failed: Cannot download packages whilst offline"))
    b.installUpdate()
    assert spin(lambda: b.updatePhase == "failed")
    assert b.updateError == "PackageKit UpdatePackages failed: Cannot download packages whilst offline"


def test_core_updater(env):
    core_updates = pytest.importorskip("elite.updates") if _core_on_path() else pytest.skip("no core library")
    from elite_app.backends.core import CoreUpdater
    calls = []

    def check():
        calls.append("check")
        return core_updates.UpdateInfo("packagekit", "1.0.0", True, "1.1.0", message="Elite 1.1.0 is available.")

    def apply():
        calls.append("apply")
        raise RuntimeError("PackageKit UpdatePackages failed: offline")

    b = make(env, updater=CoreUpdater(SimpleNamespace(updates=SimpleNamespace(check=check, apply=apply))))
    b.checkUpdates()
    assert spin(lambda: b.updatePhase == "idle" and b.update["method"] == "packagekit")
    assert b.update["update_available"] is True and b.update["message"] == "Elite 1.1.0 is available."
    b.installUpdate()
    assert spin(lambda: b.updatePhase == "failed")
    assert b.updateError == "PackageKit UpdatePackages failed: offline" and calls == ["check", "apply"]


def _core_on_path() -> bool:
    import sys
    from pathlib import Path
    core = Path(os.environ.get("ELITE_CORE_DIR") or Path(__file__).resolve().parents[2] / "core")
    if not (core / "elite/updates.py").is_file():
        return False
    if str(core) not in sys.path:
        sys.path.insert(0, str(core))
    return True


# ---------------------------------------------------------------- takeover
def test_takeover_note_and_putting_back(env, monkeypatch, tmp_path):
    monkeypatch.setenv("ELITE_DEMO_TAKEOVER", "1")
    b = make(env)
    assert [t[0] for t in b.takeover] == ["dash-to-panel", "just-perfection", "extension-list", "deja-window", "spawn"]
    assert b.takeover[0] == ["dash-to-panel", "72"] and b.takeoverSeen is False
    assert b.takeoverSummary == "Elite took over 5 extensions you already had. Your settings were kept."
    row = b.takeoverEntries[0]
    assert row == {"id": "dash-to-panel", "name": "Dash to Panel", "yours": "72", "elite": "68",
                   "versions": "Your copy 72  →  Elite’s 68", "canRestore": True, "back": False}
    b.markTakeoverSeen()
    assert b.takeoverSeen is True
    assert b.putBackOwnCopy("spawn") == "" and b.takeoverBusy == ["spawn"]   # moving folders: off the UI thread
    assert spin(lambda: b.putBack.get("spawn") is True and not b.takeoverBusy)
    assert "Your own copy of Spawn is back" in b.toasts[-1]
    assert spin(lambda: b.statuses["spawn"]["ownCopy"] is True)
    assert b.useEliteCopy("spawn") == ""
    assert spin(lambda: "spawn" not in b.putBack and b.statuses["spawn"]["ownCopy"] is False)
    assert b.toasts[-1] == "Spawn uses Elite’s copy from your next login"
    assert b.putBackOwnCopy("nope") == "That can’t be put back here."


def test_takeover_failure_is_a_sentence(env, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_TAKEOVER", "1")

    class Broken(demo.DemoShell):
        def put_back_own_copy(self, module):
            raise RuntimeError("the saved copy is gone")

    b = make(env, Broken())
    assert b.putBackOwnCopy("spawn") == ""
    assert spin(lambda: not b.takeoverBusy and b.toasts)
    assert b.toasts[-1] == "The saved copy is gone." and "spawn" not in b.putBack


def test_backup_folder(env, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(Gio.AppInfo, "launch_default_for_uri", lambda uri, ctx: opened.append(uri) or True)
    shell = demo.DemoShell()
    shell.takeover_backup_folder = lambda: tmp_path / "missing"
    b = make(env, shell)
    assert b.openBackupFolder() == "The folder with your saved copies isn’t there any more." and not opened
    (tmp_path / "backup").mkdir()
    shell.takeover_backup_folder = lambda: tmp_path / "backup"
    assert b.openBackupFolder() == "" and opened == [GLib.filename_to_uri(str(tmp_path / "backup"), None)]


# ---------------------------------------------------------------- the glass login screen (Arch)
@pytest.mark.parametrize("how,phase,note,warn", [
    ("1", "on", "", False),
    ("cancel", "", "Not changed: the password wasn't given.", False),
    ("fail", "failed", "Nothing was changed: it could not be set up, so the normal login screen stays", True),
    ("fallback", "failed", notices.LOGIN_GLASS_FALLBACK, True),
])
def test_login_glass(env, monkeypatch, how, phase, note, warn):
    monkeypatch.setenv("ELITE_DEMO_LOGIN_GLASS", how)
    b = make(env)
    b.start()
    assert spin(lambda: isinstance(b.loginGlass, dict))
    assert b.loginGlass == {"title": notices.LOGIN_GLASS_TITLE, "why": notices.LOGIN_GLASS_WHY,
                            "how": notices.LOGIN_GLASS_HOW, "tip": notices.LOGIN_GLASS_TIP}
    b.loginGlassTurnOn()
    assert b.loginGlassPhase == "working" and b.loginGlassNote == notices.LOGIN_GLASS_WAITING
    assert spin(lambda: b.loginGlassPhase != "working")
    assert (b.loginGlassPhase, b.loginGlassNote, b.loginGlassWarn) == (phase, note, warn)
    if phase == "on":       # the card says so, until Done: no toast repeats it
        assert b.loginGlassMessage.startswith("The glass login screen is on trial") and b.loginGlassMessage not in b.toasts
    # Fedora Glass couldn't do it from here: it is opened, so its own Lock page button can.
    assert getattr(b.shell, "opened_fedora_glass", False) is (how == "fallback")


def test_login_glass_errors_and_dismiss(env, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_LOGIN_GLASS", "1")

    class Broken(demo.DemoShell):
        def login_glass_turn_on(self):
            raise RuntimeError("the helper is missing")

    b = make(env, Broken())
    b.start()
    assert spin(lambda: isinstance(b.loginGlass, dict))
    b.loginGlassTurnOn()
    assert spin(lambda: b.loginGlassPhase == "failed")
    assert b.loginGlassNote == "Nothing was changed: the helper is missing" and b.loginGlassWarn is True
    assert b.loginGlassDismiss() == "" and b.loginGlass.isNull() and b.toasts[-1] == notices.LOGIN_GLASS_LATER


# ---------------------------------------------------------------- welcome
def test_welcome_is_remembered(env):
    b = make(env, demo_mode=False)
    assert b.firstRun is True
    b.dismissWelcome()
    f = env / "state/app.json"
    assert b.firstRun is False and json.loads(f.read_text()) == {"welcomed": True}
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert make(env, demo_mode=False).firstRun is False


def test_welcome_in_demo_writes_nothing(env, monkeypatch):
    monkeypatch.setenv("ELITE_DEMO_FIRST_RUN", "1")
    b = make(env)
    assert b.firstRun is True
    b.dismissWelcome()
    assert b.firstRun is False and not (env / "state").exists()


def test_welcome_file_that_is_a_link(env, tmp_path):
    (env / "state").mkdir()
    (tmp_path / "elsewhere.json").write_text('{"welcomed": false}')
    (env / "state/app.json").symlink_to(tmp_path / "elsewhere.json")
    assert make(env, demo_mode=False).firstRun is False      # unreadable: no welcome, nothing followed


# ---------------------------------------------------------------- what list items stand for
def test_known_icons(env, schemas):
    b = make(env, demo_mode=False)
    s = Gio.Settings.new_full(find_schema("org.gnome.shell.extensions.trayicons", [schemas]), None, None)
    icons = [json.dumps({"key": f"app{i}", "title": f"App {i}", "iconName": "x", "active": True}) for i in range(250)]
    s.set_strv("known-icons", ["x" * 5000] + icons)
    assert spin(lambda: len(b.knownIconsRaw) == 200)
    assert b.knownIconsRaw[0] == icons[0]                     # the over-long entry is dropped


def test_demo_lists(env):
    b = make(env)
    b.start()
    assert spin(lambda: len(b.otherExtensions) == len(demo.DEMO_OTHER_EXTENSIONS))
    assert b.knownIconsRaw == list(demo.DEMO_KNOWN_ICONS) and b.installedApps == [dict(a) for a in demo.DEMO_INSTALLED_APPS]
    b.logOut()                                                # demo: nothing happens


def test_problems_become_messages(env):
    b = make(env, problems=["modules/x/module.json: bad id"])
    b.start()
    assert "Skipped a module: modules/x/module.json: bad id" in b.toasts


def test_links_are_checked(env, monkeypatch):
    opened = []
    monkeypatch.setattr(Gio.AppInfo, "launch_default_for_uri", lambda uri, ctx: opened.append(uri) or True)
    b = make(env)
    for url in ("http://github.com/djshiye/Elite", "https://evil.example/", "file:///etc/passwd", "javascript:x", 5):
        assert b.openLink(url) == "Elite only opens its own project pages."
    assert opened == []
    assert b.openLink(RELEASES) == "" and b.openLink("https://github.com/home-sweet-gnome/dash-to-panel") == ""
    assert b.openLink(WEBSITE) == "" and b.openLink(ISSUES) == ""          # About's two links
    assert opened == [RELEASES, "https://github.com/home-sweet-gnome/dash-to-panel", WEBSITE, ISSUES]


def test_log_out_that_fails_says_where_to_log_out(env, monkeypatch):
    """Log out asks GNOME's session manager (stood in for here: nothing logs out). When there is no bus
    or GNOME refuses, a sentence says where to log out instead of the button doing nothing."""
    class Refused:
        calls = []

        def call(self, *args):
            self.calls.append(args[3])
            args[-1](self, None)

        def call_finish(self, _res):
            raise GLib.Error("The name org.gnome.SessionManager was not provided by any .service files")

    def no_bus(_res):
        raise GLib.Error("Cannot autolaunch D-Bus without X11 $DISPLAY")

    b = make(env, demo_mode=False)
    monkeypatch.setattr(Gio, "bus_get", lambda _kind, _cancel, done: done(None, None))
    for finish in (no_bus, lambda _res: Refused()):
        b.toasts.clear()
        monkeypatch.setattr(Gio, "bus_get_finish", finish)
        b.logOut()
        assert b.toasts == [LOG_OUT_FAILED]
    assert Refused.calls == ["Logout"]


def test_about_has_the_licence(env):
    b = make(env)
    assert b.licenceName == "Apache License 2.0"
    assert "Apache License" in b.licenceText and "Version 2.0, January 2004" in licence_text()
    assert b.websiteUrl == WEBSITE and b.issuesUrl == ISSUES


def test_a_menus_two_lists_change_together(env, schemas):
    """Dash to Panel shows a pair of lists only while they have the same length: they are written,
    and reset, in one change, so anything watching sees both or neither."""
    b = make(env)
    s = Gio.Settings.new_full(find_schema("org.gnome.shell.extensions.dash-to-panel", [schemas]), None, None)
    events = []
    s.connect("change-event", lambda _s, keys, _n: events.append(sorted(GLib.quark_to_string(k) for k in keys)) or False)
    cmds, names = "panel-context-menu-commands", "panel-context-menu-titles"
    assert b.setMany("dash-to-panel", [[cmds, ["nautilus", "TERMINALSETTINGS"]], [names, ["Files", "Terminal"]]]) == ""
    assert b.values["dash-to-panel"][cmds] == ["nautilus", "TERMINALSETTINGS"]
    assert b.values["dash-to-panel"][names] == ["Files", "Terminal"]
    assert spin(lambda: [cmds, names] in events) and [cmds] not in events and [names] not in events, events
    events.clear()
    assert b.resetMany("dash-to-panel", [cmds, names]) == ""
    assert spin(lambda: [cmds, names] in events) and [cmds] not in events and [names] not in events, events
    assert b.values["dash-to-panel"][cmds] == list(s.get_default_value(cmds).unpack())
    # Refused, each with a sentence: a key that isn't there, the wrong shape, nothing to write, a
    # setting with its own way of being written (per screen), another module.
    assert b.setMany("dash-to-panel", [["no-such-key", []]]) == "That setting isn’t here."
    assert b.setMany("dash-to-panel", [[cmds, "not a list"]]) == "Expected a list of text."
    assert b.setMany("dash-to-panel", []) == "Nothing to save."
    assert b.setMany("dash-to-panel", [[cmds]]) == "Nothing to save."
    assert b.setMany("dash-to-panel", [[cmds, []], ["panel-sizes", 40]]) == "These settings can’t be saved together."
    assert b.resetMany("dash-to-panel", ["panel-sizes"]) == "These settings can’t be saved together."
    assert b.resetMany("dash-to-panel", []) == "Nothing to reset."
    assert b.setMany("no-such-module", [[cmds, []]]) == "That module isn’t installed."
    assert b.values["dash-to-panel"][cmds] == list(s.get_default_value(cmds).unpack())   # nothing half-written


def test_has_program_looks_on_the_path_and_runs_nothing(env, monkeypatch, tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    tool = folder / "elite-test-tool"
    tool.write_text(f"#!/bin/sh\ntouch {tmp_path / 'ran'}\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))
    b = make(env)
    assert b.hasProgram("elite-test-tool") is True
    assert not (tmp_path / "ran").exists()
    for word in ("no-such-program", "", "a\x00b", "x" * 300, 5, None):
        assert b.hasProgram(word) is False


# ---------------------------------------------------------------- from QML itself
PAGE = """
import QtQuick
Item {
    property var out: ({})
    // Values read from the bridge's properties are live views in Qt 6: copy what is kept.
    function snap(x) { return JSON.parse(JSON.stringify(x)) }
    Component.onCompleted: {
        var r = {}
        r.count = Bridge.modules.length
        r.firstRow = Bridge.modules[2].sections[0].rows[0].key
        r.size = Bridge.setValue("dash-to-panel", "panel-sizes", 36)
        r.sizeNow = snap(Bridge.values["dash-to-panel"]["panel-sizes"])
        r.radius = Bridge.setValue("spawn", "search-entry-border-radius", [false, 12])
        r.radiusNow = snap(Bridge.values["spawn"]["search-entry-border-radius"])
        r.zoom = Bridge.setValue("dash-to-panel", "animate-appicon-hover-animation-zoom", {SIMPLE: 1.5, RIPPLE: 1, PLANK: 2})
        r.power = Bridge.setValue("spawn", "power-options", [[0, false], [1, true]])
        r.grid = Bridge.setValue("spawn", "icon-size-grid", {width: 64.0, height: 64, size: -1})
        r.bad = Bridge.setValue("spawn", "search-entry-border-radius", [false])
        var saved = Bridge.resetModule("spawn").saved
        r.savedKeys = Object.keys(saved).sort()
        r.afterReset = snap(Bridge.values["spawn"]["search-entry-border-radius"])
        r.restore = Bridge.restore("spawn", saved)
        r.afterRestore = snap(Bridge.values["spawn"]["search-entry-border-radius"])
        r.loginGlassNull = Bridge.loginGlass === null
        r.loginGlassFalsy = !Bridge.loginGlass
        r.unknown = Bridge.update.update_available === true || Bridge.update.update_available === false
        r.status = Bridge.statuses["spawn"].state
        out = r
    }
}
"""


def test_called_from_qml(env, tmp_path):
    pytest.importorskip("PySide6.QtQml")
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine

    from ._bridge_fixtures import gui_app
    gui_app()
    b = make(env)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("Bridge", b)
    page = tmp_path / "Page.qml"
    page.write_text(PAGE)
    engine.load(QUrl.fromLocalFile(str(page)))
    r = engine.rootObjects()[0].property("out").toVariant()
    assert r["count"] == 10 and r["firstRow"] == "panel-positions"
    assert r["size"] == "" and r["sizeNow"] == 36
    assert r["radius"] == "" and r["radiusNow"] == [False, 12]
    assert r["zoom"] == "" and r["power"] == "" and r["grid"] == ""
    assert r["bad"] == "Expected 2 values together."
    assert r["savedKeys"] == ["icon-size-grid", "power-options", "search-entry-border-radius"]
    assert r["afterReset"] == [True, 25] and r["restore"] == "" and r["afterRestore"] == [False, 12]
    assert r["loginGlassNull"] is True and r["loginGlassFalsy"] is True
    assert r["unknown"] is False and r["status"] == "on"
    assert b.values["dash-to-panel"]["animate-appicon-hover-animation-zoom"] == {"SIMPLE": 1.5, "RIPPLE": 1.0, "PLANK": 2.0}
    assert b.values["spawn"]["power-options"] == [[0, False], [1, True]]
    assert b.values["spawn"]["icon-size-grid"] == {"width": 64, "height": 64, "size": -1}


def test_fallback_backends(env):
    """The app's own backends (no core library): GNOME Shell over D-Bus, the elite command. Read only:
    nothing here turns anything on or runs an update."""
    from elite_app.backends.shell import ShellBackend
    from elite_app.backends.updates import Updater
    b = make(env, ShellBackend(), Updater(), demo_mode=False)
    assert set(b.statuses) == set(ORDER)
    assert {s["state"] for s in b.statuses.values()} <= {"on", "off", "error", "outdated", "not-installed",
                                                         "needs-relogin", "unknown"}
    assert b.takeover == [] and b.takeoverSeen is True and b.loginGlass.isNull()
    assert isinstance(b.updatesAvailable, bool) and b.backupFolder == ""


def test_update_check_time_in_words_and_made_again_when_old(env):
    b = make(env)
    assert b.checkedAt == ""
    b.checkIfStale()                       # Updates opened with no check yet: one is made
    assert b.updatePhase == "checking"
    assert spin(lambda: b.updatePhase == "idle")
    first = b._checked_dt
    b.checkIfStale()                       # just checked: nothing
    assert b.updatePhase == "idle" and b._checked_dt is first
    now = GLib.DateTime.new_now_local()
    b._checked_dt = now.add_days(-1)
    assert b.checkedAt.startswith("yesterday at ")
    b._checked_dt = now.add_days(-9)
    assert b.checkedAt.startswith("on ") and b._checked_dt.format("%B") in b.checkedAt
    b._checked_dt = now.add_minutes(-61)   # over an hour old: Updates opened checks again
    b.checkIfStale()
    assert b.updatePhase == "checking"
    assert spin(lambda: b.updatePhase == "idle") and b.checkedAt.startswith("today at ")



def test_a_settings_file_damaged_and_repaired_while_open_shows_on_its_page(env):
    b = make(env)
    cfg = env / "config/wheelguard/config.json"

    def wheelguard():
        return next(m for m in b.modules if m["id"] == "wheelguard")
    assert wheelguard()["available"] is True
    cfg.write_text("{ not json")
    assert spin(lambda: wheelguard()["available"] is False, timeout=5)
    assert any("Elite can't read config.json" in t for t in b.toasts)
    cfg.write_text(json.dumps({"enabled": True, "lock_ms": 250}))
    assert spin(lambda: wheelguard()["available"] is True, timeout=5)
    assert b.values["wheelguard"]["lock_ms"] == 250
