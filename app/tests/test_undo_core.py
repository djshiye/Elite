"""Undoing a module's update from the bridge down to elite.undo, on the app's real backend (backends/core.py). Only GNOME
Shell, the package database, what the repositories offer and the root step are stand-ins; the home folder is the test's."""

from __future__ import annotations

import atexit
import json
import shutil
import tempfile
import threading
import time
from pathlib import Path

import pytest

from elite_app import demo
from elite_app.backends.core import CoreShell, import_core
from elite_app.bridge.store import Bridge
from elite_app.registry import load_presentation, parse_manifest

from ._bridge_fixtures import spin
from .test_bridge_store import schemas  # noqa: F401 - a pytest fixture
from .test_undo_bridge import press

TESTS = Path(__file__).resolve().parents[2] / "tests/core"
MODULES = TESTS.parents[1] / "modules"
core = import_core()
if core is None or not MODULES.is_dir():
    pytest.skip("the core library and Elite's modules aren't here", allow_module_level=True)
_both = Path(tempfile.mkdtemp(prefix="elite-modules-"))      # and two from extensions.gnome.org beside them, as in tests/core
atexit.register(shutil.rmtree, _both, True)
for _d in (*MODULES.iterdir(), *(TESTS / "fixtures/community").iterdir()):
    if (_d / "module.json").is_file():
        (_both / _d.name).symlink_to(_d)
REG = core.registry.from_dict(core.registry.build_registry(_both, "51"))
PANEL = "side-notes@example.org"
TRAY = REG.get("trayicons").extension.uuid


class Desktop:
    """GNOME Shell with these extensions running, in the words of elite.shell.ShellExtensions."""

    def __init__(self):
        self.runs = {}

    def run(self, uuid, version, state=1, error=""):
        self.runs[uuid] = {"uuid": uuid, "state": state, "type": 2 if uuid == PANEL else 1, "enabled": True, "error": error,
                           "canChange": True, **({"version": float(version)} if version.isdigit() else {"version-name": version})}

    def available(self):
        return True

    def shell_version(self):
        return "51.1"

    def info(self, uuid):
        return self.runs.get(uuid, {})

    def list(self):
        return dict(self.runs)

    def errors(self, uuid):
        return [e] if (e := self.info(uuid).get("error")) else []

    def user_extensions_enabled(self):
        return True


class Keys:
    def is_enabled(self, _uuid):
        return False

    def disabled(self):
        return []

    def user_extensions_enabled(self):
        return True


class Services:
    def is_active(self, _unit):
        return False

    def enabled_state(self, _unit):
        return "not-found"


@pytest.fixture
def pc(tmp_path, monkeypatch, schemas):  # noqa: F811 - the fixture's value
    """A computer with Tray Icons 1.4.1 (a package; 1.3 and 1.4 are still on offer) and Side Notes 73."""
    for name, folder in (("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"), ("XDG_CONFIG_HOME", "config"),
                         ("XDG_DATA_DIRS", "sysdata"), ("HOME", "home")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("ELITE_SCHEMA_DIR", str(schemas))
    undo = core.undo
    monkeypatch.setitem(undo._root.MINIMUM, "trayicons", "1.3")     # an Elite that takes all of these

    class Pc:
        here, offer, skipped = {"trayicons": "1.4.1-1.fc45"}, ["1.3-1.fc45", "1.4-1.fc45", "1.4.1-1.fc45"], {}
        desktop, asked, as_root, hold = Desktop(), [], None, None
        bridge, questions = None, []            # how far the change was at each question to the package manager

        def ext(self, uuid, version):
            """The files of this version, as its package or extensions.gnome.org brings them."""
            d = tmp_path / ("data" if uuid == PANEL else "sysdata") / "gnome-shell/extensions" / uuid
            (d / "schemas").mkdir(parents=True, exist_ok=True)
            named = {"version": int(version)} if version.isdigit() else {"version": 1, "version-name": version}
            (d / "metadata.json").write_text(json.dumps({"uuid": uuid, "name": "x", "shell-version": ["51"], **named}))
            (d / "extension.js").write_text(f"// {version}\nexport default class {{}}\n")
            (d / "schemas/gschemas.compiled").write_bytes(b"GVariant" + version.encode())

        def updated(self):
            """1.4.1 replaced 1.4, and 73 replaced 72, in the last login. Both run."""
            for tray, panel in (("1.4", "72"), ("1.4.1", "73")):
                self.here["trayicons"] = f"{tray}-1.fc45"
                self.ext(TRAY, tray)
                self.ext(PANEL, panel)
                undo.at_login(REG)
                undo.note(REG)
            self.desktop.run(TRAY, "1.4.1")
            self.desktop.run(PANEL, "73")

        def app(self):
            shell = CoreShell(core, REG)
            shell.manager = core.modules.Manager(REG, shell=self.desktop, keys=Keys(), services=Services())
            mods = [parse_manifest(m.to_dict(), m.id, load_presentation(), m.dir) for m in REG.modules]
            b = self.bridge = Bridge(mods, shell, demo.DemoUpdater(), demo=True, gnome_major="51", state_dir=tmp_path / "app-state")
            b.start()
            assert spin(until=lambda: b.undo)
            return b
    pc = Pc()

    def as_root(module, step, *versions):
        """What /usr/libexec/elite-module-version does, once the password is given."""
        pc.asked.append((module, step, *versions))
        if pc.hold:
            pc.hold.wait(5)
        if pc.as_root:
            raise pc.as_root
        if step == "back" and versions[0] != pc.here[module]:
            raise undo.UndoError("Another version is installed.", code="changed")
        to = versions[1] if step == "back" else pc.offer[-1]
        pc.skipped = {module: [versions[0]]} if step == "back" else {}
        pc.here[module] = to
        pc.ext(TRAY, to.split("-")[0])
        return {"ok": True}

    def on_offer(_fam, _pk, modules):
        pc.questions.append(pc.bridge.undoPhase if pc.bridge else "")
        return {"trayicons": pc.offer} if "trayicons" in modules else {}
    for name, new in (("_as_root", as_root), ("_on_offer", on_offer), ("_can_change_packages", lambda: True),
                      ("_withdraw_notification", lambda _id: None), ("_family", lambda: "fedora")):
        monkeypatch.setattr(undo, name, new)
    for fn in (undo.go_back, undo.use_newest):
        monkeypatch.setitem(fn.__kwdefaults__, "as_root", as_root)
    monkeypatch.setattr(core.moduleversion, "skipped", lambda _fam=None: dict(pc.skipped))
    monkeypatch.setattr(core.modules, "package_versions", lambda names, whole=False: {
        n: v if whole or v is None else core.moduleversion.upstream(v) for n, v in ((n, pc.here.get(n)) for n in names)})
    pc.updated()
    yield pc
    spin()


def settled(b, phase):
    assert spin(until=lambda: b.undoPhase == phase), (b.undoPhase, b.undoResult)
    return b.undoResult


def test_a_package_back_and_on_again(pc):
    b = pc.app()
    assert spin(until=lambda: b.undo["trayicons"]["canGoBack"] and pc.questions)
    u = b.undo["trayicons"]
    assert (u["installed"], u["backTo"], u["from"], u["recent"], u["when"], u["password"]) == \
        ("1.4.1", "1.4", "1.4", True, "today", True)
    press(b, "trayicons")
    r = settled(b, "done")
    assert (r["title"], r["text"], r["login"]) == ("Tray Icons is back to 1.4", "Log out and back in to finish.", True)
    assert pc.asked == [("trayicons", "back", "1.4.1-1.fc45", "1.4-1.fc45")]
    u = b.undo["trayicons"]
    assert (u["installed"], u["skipping"], u["skips"], u["waits"]) == ("1.4", True, "1.4.1", True)
    assert spin(until=lambda: b.statuses["trayicons"]["waits"] is True)
    assert [p["title"] for p in b.restorePoints] == ["Before undoing Tray Icons 1.4.1"]
    assert spin(until=lambda: b.undo["trayicons"]["backTo"] == "1.3") and set(pc.questions) == {"", "done"}    # none before it
    b.seeUndo(False)

    press(b, "trayicons", True)
    r = settled(b, "done")
    assert (r["title"], r["login"]) == ("Tray Icons 1.4.1 is installed again", False)       # it never stopped running
    assert pc.asked[1:] == [("trayicons", "newest")] and b.undo["trayicons"]["skipping"] is False


def test_an_update_from_outside_is_written_down_as_the_app_looks(pc):
    """dnf upgrade while the app is open: what it replaced is known only from the note of the look before it."""
    b = pc.app()
    for version in ("1.4.2", "1.4.3"):
        before, pc.here["trayicons"] = pc.here["trayicons"], f"{version}-1.fc45"
        pc.offer = [*pc.offer, pc.here["trayicons"]]
        pc.ext(TRAY, version)
        b._undoing.look()
        assert spin(until=lambda version=version: b.undo["trayicons"]["installed"] == version)
        assert b.undo["trayicons"]["from"] == core.moduleversion.upstream(before) and b.undo["trayicons"]["recent"] is True


def test_the_newest_is_newer_by_now(pc):
    b = pc.app()
    press(b, "trayicons")
    settled(b, "done")
    pc.offer = [*pc.offer, "1.4.2-1.fc45"]
    press(b, "trayicons", True)
    assert settled(b, "done")["title"] == "Tray Icons 1.4.2 is installed"


def test_an_update_while_the_question_was_open(pc):
    b = pc.app()
    asked = dict(b.undo["trayicons"])
    pc.offer = [*pc.offer, "1.4.2-1.fc45"]
    pc.here["trayicons"] = "1.4.2-1.fc45"
    pc.ext(TRAY, "1.4.2")
    b.undoUpdate("trayicons", False, asked["now"], asked["target"])
    r = settled(b, "")
    assert r["text"] == "Tray Icons 1.4.2 is installed by now, so nothing was changed." and pc.asked == []
    assert (b.undo["trayicons"]["installed"], b.undo["trayicons"]["backTo"]) == ("1.4.2", "1.4.1")


@pytest.mark.parametrize("raised, phase, text", [
    (lambda u: u.Declined("You closed the password dialog, so nothing changed."), "", ""),
    (lambda u: u.UndoError("It couldn’t be downloaded.", "error: no route", "download"), "failed", "It couldn’t be downloaded.")])
def test_no_and_not_now(pc, raised, phase, text):
    pc.as_root = raised(core.undo)
    b = pc.app()
    press(b, "trayicons")
    assert b.undoPhase == "working"
    r = settled(b, phase)
    assert (r["text"], r["detail"]) == (text, "error: no route" if phase else "")
    assert b.restorePoints == [] and b.undo["trayicons"]["installed"] == "1.4.1"


def test_one_from_the_home_folder(pc):
    """No password and no package manager: nothing of it waits for anybody."""
    b = pc.app()
    assert spin(until=lambda: pc.questions)
    at = time.monotonic()
    press(b, "side-notes")
    r = settled(b, "done")
    assert time.monotonic() - at < 3 and "working" not in pc.questions and pc.asked == []
    assert (r["title"], r["login"]) == ("Side Notes is back to 72", True)
    assert b.undo["side-notes"]["skips"] == "73" and spin(until=lambda: b.statuses["side-notes"]["waits"] is True)
    press(b, "side-notes", True)
    assert settled(b, "done")["title"] == "Side Notes 73 is installed again" and b.undoResult["login"] is False


def test_a_module_that_is_gone_by_now(pc):
    b = pc.app()
    asked = dict(b.undo["trayicons"])
    pc.here.pop("trayicons")
    b.undoUpdate("trayicons", False, asked["now"], asked["target"])
    r = settled(b, "failed")
    assert (r["title"], r["text"]) == ("Tray Icons couldn’t go back", "Tray Icons isn’t installed in a way Elite can change.")


def test_the_note_that_fails_does_not_make_it_a_failure(pc, monkeypatch):
    b = pc.app()

    def full(*_a, **_k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(core.undo, "note", full)
    press(b, "trayicons")
    assert settled(b, "done")["title"] == "Tray Icons is back to 1.4" and pc.here["trayicons"] == "1.4-1.fc45"


def test_a_window_closed_meanwhile_is_told_by_a_notification(pc, monkeypatch):
    b, told, pc.hold = pc.app(), [], threading.Event()
    monkeypatch.setattr(core.takeover, "_send_notification", lambda *a: told.append(a) or True)
    threading.Timer(0.3, pc.hold.set).start()
    press(b, "trayicons")
    b.close()
    assert told == [("Tray Icons is back to 1.4", "Log out and back in to finish.", "undo-trayicons", "trayicons")]
