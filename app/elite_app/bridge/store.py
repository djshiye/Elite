"""The bridge between QML and Elite's backends: one QObject the QML ``Store`` singleton reads.

It holds what the pages show (modules and their rows, every setting's value, each module's state,
the update report, the takeover note and the Arch login-glass reminder) and the actions they take.
Values change from here or from anywhere else (a module's own settings window, gsettings, the module's
app): the stores' change signals keep ``values`` current, and every change bumps ``revision``.

Rules:
- Every action returns "" or a plain sentence to show; nothing raises into Qt.
- Calls that wait on other programs (password prompts, the package manager) run off the UI thread,
  as the core library says, and report back on the GLib main loop (Qt's own on Linux).
- Read-only questions to GNOME Shell (its version, the extensions it lists) are asynchronous.
- No shell. Links open through GIO with an allow list, and only https. The one thing read from the network
  is release notes, when the person opens What's new (whatsnew.py).
"""

from __future__ import annotations

import contextlib
import copy
import functools
import json
import logging
import os
import re
import stat
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from gi.repository import Gio, GLib
from PySide6.QtCore import Property, QObject, Signal, Slot

try:
    from PySide6.QtQml import QJSValue as _QJSValue
except ImportError:  # the bridge without Qt Quick (tests of the data alone)
    _QJSValue = None

from .. import __version__ as APP_VERSION
from ..backends.store import JsonStore, UnavailableStore, open_store
from ..registry import DATA_DIR, load_presentation
from . import notices, restorepoints, setupfile, variants, whatsnew
from .following import Following
from .modules import DISPLAY_BUS, DISPLAY_STATE, ModuleModel, Screens, connected_screens, load_generated, normalize_version
from .modules import screen_ids
from .modules import sentence as _sentence
from .undoing import Undoing

log = logging.getLogger("elite.bridge")

ICON_NAME = re.compile(r"^[A-Za-z0-9_.+-]+$")
MAX_KNOWN_ICONS = 200
SHELL_BUS = ("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions")
RELEASES = "https://github.com/djshiye/Elite/releases"
WEBSITE = "https://github.com/djshiye/Elite"
ISSUES = "https://github.com/djshiye/Elite/issues"
LICENCE_NAME = "Apache License 2.0"
# Elite's licence text, for About: install.py puts it beside the app's data; a source tree has its own.
LICENCE_FILES = (DATA_DIR / "LICENSE", Path(__file__).resolve().parents[3] / "LICENSE")
MAX_LICENCE = 64 * 1024
LOG_OUT_FAILED = "Elite couldn’t log you out. Use Log Out in the system menu."


FIRST_LOOK_S = 0.4                     # how long the window waits for how the modules are: a slow system's comes later
HEALTH_AFTER_START_MS = 1200           # once the window and its first pages are up
HEALTH_AFTER_CHANGE_MS = 1500          # GNOME Shell sends a burst of changes: look once it is quiet
CLOSE_LIMIT_S = 10                     # how long closing waits for what was asked right before it
STALE_CHECK_US = 3600 * 1_000_000     # an update check older than an hour is made again when Updates opens


class _Look:
    """One look at how the modules are (Bridge._look_at_modules)."""

    def __init__(self, then: list):
        self.ready, self.found, self.overtaken, self.then = threading.Event(), {}, False, then


@functools.cache
def licence_text() -> str:
    """Elite's licence in full, for About; its name and where to read it if the file isn't there."""
    for path in LICENCE_FILES:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read(MAX_LICENCE + 1)
        except OSError:
            continue
        if text.strip():
            return text[:MAX_LICENCE]
    return f"{LICENCE_NAME}: https://www.apache.org/licenses/LICENSE-2.0"


def from_qml(value, depth: int = 0):
    """A value QML passed, as plain Python. Qt 6 hands JavaScript arrays and objects to a QVariant
    parameter as QJSValue; lists and dictionaries are converted all the way down."""
    if depth > 32:
        raise variants.ValueMismatch("That value is nested too deeply.")
    if _QJSValue is not None and isinstance(value, _QJSValue):
        value = value.toVariant()
    if isinstance(value, dict):
        return {str(k): from_qml(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [from_qml(v, depth + 1) for v in value]
    return value


def _null():
    """JavaScript's null for QML (Python's None reaches QML as undefined)."""
    return _QJSValue(_QJSValue.SpecialValue.NullValue) if _QJSValue is not None else None


def os_family(paths=("/etc/os-release", "/usr/lib/os-release")) -> str:
    """fedora, ubuntu (or any Debian), arch, or other: decides how updates are offered."""
    info: dict[str, str] = {}
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    if "=" in line and not line.startswith("#"):
                        k, v = line.rstrip("\n").split("=", 1)
                        info[k] = v.strip().strip('"')
            break
        except OSError:
            continue
    ids = {info.get("ID", "")} | set(info.get("ID_LIKE", "").split())
    if "arch" in ids:
        return "arch"
    if ids & {"fedora", "rhel", "centos"}:
        return "fedora"
    if ids & {"debian", "ubuntu"}:
        return "ubuntu"
    return "other"


class Bridge(QObject):
    revisionChanged = Signal()
    modulesChanged = Signal()
    valuesChanged = Signal()
    statusesChanged = Signal()
    updateChanged = Signal()
    takeoverChanged = Signal()
    loginGlassChanged = Signal()
    itemsChanged = Signal()
    systemChanged = Signal()
    welcomeChanged = Signal()
    iconsChanged = Signal()               # the person picked another icon theme
    message = Signal(str)                 # a sentence to show as a toast
    problem = Signal(str)                 # the same for something that was refused or failed: with a warning sign
    valueChanged = Signal(str, str)       # module id, key
    setupChanged = Signal()               # a setup file was picked, loaded or put away
    repairChanged = Signal()              # Check and repair: what was found, or how fixing it goes
    restoreChanged = Signal()             # the list of restore points
    newsChanged = Signal()                # a module's release notes arrived, or didn't
    undoChanged = Signal()                # which modules' updates can be undone, or how undoing one goes
    sameChanged = Signal()                # the same setup on every computer: what the sheet and the Overview say of it
    sameArrived = Signal(str, bool)       # changes from another computer are here now: a toast; true: with Undo
    sameStarted = Signal(str, bool)       # this computer follows the folder now; true: with Undo

    def __init__(self, modules, shell, updater, problems=(), *, demo: bool = False, gnome_major: str = "",
                 state_dir: Path | None = None, icons=None, bus=None, parent=None):
        super().__init__(parent)
        # The app's own session bus connection (Gio.Application's), or None (tests, demo, no bus).
        self._bus = bus if not demo else None
        self._screens = Screens(connected_screens(self._bus))
        self._screens_sub = 0
        self._icons = icons               # bridge.icons.IconTheme, or None: no theme icons (tests)
        if icons is not None:
            icons.changed.connect(self.iconsChanged)
        self._mods = list(modules)
        self._by_id = {m.id: m for m in self._mods}
        self.shell, self.updater, self._demo = shell, updater, bool(demo)
        self._problems = [str(p) for p in problems][:10]
        self._revision = 0
        self._later: set[str] | None = None      # what to tell the screens at the end (at_once)
        self._gnome = gnome_major
        self._distro = os_family()
        self._state_dir = state_dir or restorepoints.default_state_dir()
        self._statuses: dict[str, dict] = {}
        self._status_objs: dict = {}
        self._stores: dict = {}
        self._models: dict[str, ModuleModel] = {}
        self._values: dict[str, dict] = {}
        self._qml_modules: list[dict] = []
        self._update = {"method": "", "installed": self._installed_version(), "update_available": None,
                        "available": "", "command": "", "message": "", "warning": "", "what": "", "have": "", "many": False,
                        "modules": []}
        self._update_phase, self._update_error, self._checked_dt = "idle", "", None
        self._takeover_entries: list[dict] = []
        self._takeover_busy: set[str] = set()
        self._installing: set[str] = set()     # modules being installed from extensions.gnome.org now
        self._switching: dict[str, bool] = {}  # modules being turned on (True) or off now, as asked last
        self._at_work: set[str] = set()        # those of them a worker thread is at
        self._theirs: set[str] = set()         # those of them another computer asked for (following.py), not you
        self._takeover_seen = True
        self._put_back: dict[str, bool] = {}
        self._login_glass = None
        self._login_glass_phase, self._login_glass_note, self._login_glass_message = "", "", ""
        self._login_glass_warn = False
        self._known_icons: list[str] = []
        self._other_extensions: list[dict] = []
        self._installed_apps: list[dict] | None = None
        self._app_monitor = None
        self._first_run = self._read_first_run()
        self._refresh_source = 0
        self._looking: _Look | None = None      # the look at the modules that runs now
        self._look_again, self._known = False, False        # known: the first look is back
        self._after_next: list = []             # what waits for the look after that one
        self._once_known: list = []             # and what waits for the first (_when_known)
        self._shell_conn = None
        self._quiet = None                # native.a11y.QuietPages (set by the app), or None
        self._chooser = None              # native.portal.FileChooser, made on first use
        self._setup_pending: dict | None = None     # a checked setup file, waiting for Load
        self._setup_before: dict | None = None      # the setup as it was before the last load (Undo)
        self._late_look: dict[tuple[str, str], object] = {}      # settings that wait for Everglass's command (_settle)
        self._overtaken: set[tuple[str, str]] = set()            # those of them that it works out itself, if it runs again
        self._setup_busy = False
        self._findings: list[dict] = []             # what Check and repair found, as elite.repair says it
        self._repair_phase, self._repair_step = "", ""        # "", checking, fixing, done
        self._repair_results: list[dict] = []
        self._repair_relogin, self._repair_error, self._checked_health = False, "", False
        self._health_again = False
        self._health_source = 0
        self._restore_points: list[dict] = []
        self._news: dict[str, dict] = {}            # {id: {"state", "error", "releases", "page"}}
        self._undoing = Undoing(self)
        # The demo has a home folder of its own for this, and never looks in yours.
        self._same = (Following(self, self._setup_folder() / "state", self._setup_folder() / "home") if self._demo else
                      Following(self, self._state_dir, Path.home()))

        self._look_at_modules()                 # beside what follows
        self._open_stores()
        self._build_modules()
        self._watch_screens()
        if hasattr(shell, "connect"):
            shell.connect("changed", lambda *_: self.refresh_statuses())
            try:
                shell.connect("message", lambda _s, msg: self.message.emit(str(msg)))
            except TypeError:
                pass                     # the app's own shell backend has no messages
        if hasattr(updater, "connect"):
            updater.connect("finished", self._on_update_finished)
        self._refresh_takeover()
        self._refresh_known_icons()
        if self._looking.ready.wait(FIRST_LOOK_S):
            self._looked(self._looking)
        else:
            self._show_statuses()               # "checking"

    def close(self) -> None:
        """The app ends, its window gone already: what was asked a moment ago is still done. If Everglass's command
        has to run, or a service to start or stop, that takes a second."""
        until = time.monotonic() + CLOSE_LIMIT_S
        self._finish_work(until)
        self._same.close()                      # and your other computers hear of it
        self._finish_work(until)                # what you had just asked for from them
        for store in self._stores.values():
            if isinstance(store, JsonStore):
                store.applier.finish()
        self._put_late_look()
        Gio.Settings.sync()                 # these are written behind our back, and not at all once Elite is gone
        self._undoing.finish()              # the package manager, or you at the password dialog, may take minutes

    def _finish_work(self, until: float) -> None:
        appliers, late = [s.applier for s in self._stores.values() if isinstance(s, JsonStore)], []
        limit = GLib.timeout_add(max(0, round((until - time.monotonic()) * 1000)), lambda: late.append(True))
        while not late:
            for a in appliers:
                a.hurry()
            if not self._switching and not any(a.busy for a in appliers):
                GLib.source_remove(limit)
                break
            GLib.MainContext.default().iteration(True)

    # ------------------------------------------------------------------ start-up
    def start(self, drawn=lambda then: then()) -> None:
        """After the window is up: GNOME Shell's version and extensions, the reminder, the update check. drawn(then)
        calls then once the window's first frame is there: whatever asks other programs would hold that up."""
        if self._problems:
            for p in self._problems[:3]:
                self.problem.emit(f"Skipped a module: {p}")
        self._fetch_shell_info()
        self._check_health_soon(HEALTH_AFTER_START_MS)
        self._same.begin()
        drawn(self._ask_others)

    def _ask_others(self) -> None:
        self._check_login_glass()
        self._undoing.begin()
        if getattr(self.updater, "available", False):
            self.checkUpdates()

    def _installed_version(self) -> str:
        core = getattr(self.shell, "core", None)
        v = getattr(core, "__version__", "") if core is not None else ""
        return str(v or APP_VERSION)

    # ------------------------------------------------------------------ modules, stores, values
    def _open_stores(self) -> None:
        for m in self._mods:
            st = self._status_objs.get(m.id)
            try:
                store = open_store(m, getattr(st, "path", None))
            except Exception as err:  # noqa: BLE001 - one broken module must not stop the app
                log.warning("settings of %s unavailable: %s", m.id, err)
                store = UnavailableStore(_sentence(err))
            self._stores[m.id] = store
            self._connect_store(m.id, store)

    def _connect_store(self, mid: str, store) -> None:
        if isinstance(store, JsonStore):
            store.follow(lambda: bool(self._statuses.get(mid, {}).get("on")) and mid not in self._switching,
                         self._drop_overtaken, lambda: self._at_rest(mid), self._state_dir / f"{mid}-waits.json")
            store.applier.catch_up()
        if hasattr(store, "connect"):
            store.connect("changed", lambda _s, key, mid=mid: self._on_store_changed(mid, key))
            store.connect("problem", lambda _s, msg: self.problem.emit(str(msg)))
            with contextlib.suppress(TypeError):
                store.connect("availability", lambda s, ok, mid=mid: self._relayout(mid, s, ok))

    def _relayout(self, mid: str, store, available: bool) -> None:
        """A settings file became readable, or stopped being so, while the app is open."""
        if self._stores.get(mid) is not store:
            return
        if not available:
            self.problem.emit(store.problem_text)
        self._layout_module(mid, store)

    def _reopen_module(self, mid: str) -> None:
        """Open a module's settings again and lay out its rows, once they can be read."""
        m = self._by_id.get(mid)
        if m is None or mid not in self._models:
            return
        st = self._status_objs.get(mid)
        try:
            store = open_store(m, getattr(st, "path", None))
        except Exception as err:  # noqa: BLE001
            log.info("settings of %s still unavailable: %s", mid, err)
            return
        if not getattr(store, "available", False):
            return
        self._stores[mid] = store
        self._connect_store(mid, store)
        self._layout_module(mid, store)

    def _layout_module(self, mid: str, store) -> None:
        m = self._by_id[mid]
        pres_all, generated = load_presentation(), load_generated()
        pres = pres_all.get(mid) if isinstance(pres_all.get(mid), dict) else {}
        try:
            model = ModuleModel(m, store, pres, generated, self._gnome, self._screens)
            values = model.values()
        except Exception as err:  # noqa: BLE001
            log.warning("couldn't lay out %s: %s", mid, err)
            return
        self._models[mid] = model
        qml = model.to_qml()
        self._qml_modules = [qml if d.get("id") == mid else d for d in self._qml_modules]
        self._values[mid] = values
        self.modulesChanged.emit()
        self.valuesChanged.emit()
        self._bump()

    def _build_modules(self) -> None:
        pres_all, generated = load_presentation(), load_generated()
        models, out = {}, []
        for m in self._mods:
            pres = pres_all.get(m.id) if isinstance(pres_all.get(m.id), dict) else {}
            try:
                model = ModuleModel(m, self._stores[m.id], pres, generated, self._gnome, self._screens)
            except Exception as err:  # noqa: BLE001
                log.warning("couldn't lay out %s: %s", m.id, err)
                model = ModuleModel(m, UnavailableStore(_sentence(err)), pres, {}, self._gnome)
            models[m.id] = model
            out.append((pres.get("order") if isinstance(pres.get("order"), int) else 100 + m.order, model.to_qml()))
        out.sort(key=lambda x: x[0])
        self._models = models
        self._qml_modules = [d for _, d in out]
        self._values = {}
        for mid, model in models.items():
            try:
                self._values[mid] = model.values()
            except Exception as err:  # noqa: BLE001
                log.warning("couldn't read %s: %s", mid, err)
                self._values[mid] = {}

    def _bump(self) -> None:
        if self._later is not None:
            self._later.add("revision")
            return
        self._revision += 1
        self.revisionChanged.emit()

    @contextlib.contextmanager
    def at_once(self):
        """Many settings change together: the screens follow once, at the end. After every single one, a setup with 40
        settings in it held the window still for seconds."""
        if self._later is not None:              # inside another one
            yield
            return
        self._later = set()
        try:
            yield
        finally:
            later, self._later = self._later, None
            if "values" in later:
                self.valuesChanged.emit()
            if later:
                self._bump()

    # ------------------------------------------------------------------ screens
    # Everbar's per-screen rows show the primary screen's value, so the bridge knows the
    # screens before the first page shows (one short call to Mutter), and again when they change.
    def _watch_screens(self) -> None:
        if self._bus is None:
            return
        name, path, iface = DISPLAY_BUS
        self._screens_sub = self._bus.signal_subscribe(name, iface, "MonitorsChanged", path, None,
                                                       Gio.DBusSignalFlags.NONE, self._on_monitors_changed)

    def _on_monitors_changed(self, conn, *_args) -> None:
        name, path, iface = DISPLAY_BUS
        conn.call(name, path, iface, "GetCurrentState", None, GLib.VariantType.new(DISPLAY_STATE),
                  Gio.DBusCallFlags.NO_AUTO_START, 3000, None, self._on_screens)

    def _on_screens(self, conn, res) -> None:
        try:
            screens = screen_ids(conn.call_finish(res).get_child_value(2).unpack())
        except GLib.Error as err:
            log.info("no screens from GNOME: %s", err.message)
            return
        self.set_screens(screens)

    def set_screens(self, screens: list) -> None:
        """The screens changed: the per-screen rows show the new primary screen's value and default."""
        if list(screens) == self._screens.connected:
            return
        self._screens.connected = list(screens)
        touched = False
        for mid, model in self._models.items():
            for key in model.refresh_screen_defaults():
                touched = True
                self._sync_value(mid, key)
        if touched:
            self.modulesChanged.emit()      # the rows' defaults are part of the modules
            self._bump()

    def _on_store_changed(self, mid: str, key: str) -> None:
        if mid == "trayicons" and key == "known-icons":
            self._refresh_known_icons()
        model = self._models.get(mid)
        for row in model.rows_for_source(key) if model else ():
            self._sync_value(mid, row)

    def _sync_value(self, mid: str, key: str) -> None:
        try:
            new = self._models[mid].value(key)
        except Exception as err:  # noqa: BLE001
            log.warning("couldn't read %s %s: %s", mid, key, err)
            return
        vals = self._values.setdefault(mid, {})
        if key in vals and vals[key] == new:
            return
        vals[key] = new
        self._same.changed()
        self.valueChanged.emit(mid, key)
        if self._later is not None:
            self._later.add("values")
            return
        self.valuesChanged.emit()
        self._bump()

    def _written(self, mid: str, key: str) -> None:
        """The person changed a setting here. What was done last counts: a colour of Everbar or Spawn stays so,
        whatever Everglass's command still puts there; after a change of Everglass itself, its look does."""
        self._sync_value(mid, key)
        self._same.meant(mid, key)
        if mid == setupfile.GLASS:
            if self._stores[mid].moved:
                self._overtake()
        elif key in setupfile.GLASS_KEYS.get(mid, ()) and self._glass_at_work():
            self._wait_for_glass({(mid, key): self._values[mid][key]})

    def _model(self, mid: str) -> ModuleModel | None:
        return self._models.get(mid)

    # ------------------------------------------------------------------ statuses
    # How the modules are is asked of GNOME Shell, systemd and the package manager, any of which can take its time.
    # So a look runs on a worker thread, one at a time, and the window shows what it found once it is back.
    def refresh_statuses(self) -> None:
        """Soon, once: GNOME Shell sends a burst of changes when it loads extensions."""
        if not self._refresh_source:
            self._refresh_source = GLib.timeout_add(60, self._refresh_statuses_idle)

    def _refresh_statuses_idle(self):
        self._refresh_source = 0
        self._look_at_modules()
        return GLib.SOURCE_REMOVE

    def _look_at_modules(self, then=None, changed=False) -> None:
        """Looks again, off the UI thread. then(): called once what is seen from now on is shown. changed: Elite just
        changed something, so what a look that runs now has seen is old, and never shown."""
        if self._looking is not None:           # it may have passed what changed just now
            self._look_again = True
            self._looking.overtaken |= changed
            if then is not None:
                self._after_next.append(then)
            return
        look = self._looking = _Look([then] if then is not None else [])

        def work():
            look.found = self._ask_modules()
            look.ready.set()
            GLib.idle_add(lambda: self._looked(look) and False, priority=GLib.PRIORITY_DEFAULT)
        threading.Thread(target=work, daemon=True, name="elite-statuses").start()

    def _looked(self, look) -> None:
        if look is not self._looking:           # _know() was here first
            return
        self._looking, after = None, look.then
        if look.overtaken:                      # a module was turned on or off meanwhile: what this saw is old
            self._look_again, self._after_next = True, after + self._after_next
        else:
            self._known = True
            self._take_statuses(look.found)
            waiting, self._once_known = self._once_known, []
            for then in after + waiting:
                try:
                    then()
                except Exception:  # noqa: BLE001 - one that fails must not hold up the others, nor the next look
                    log.exception("after a look at the modules")
        if self._look_again and self._looking is None:
            nexts, self._after_next, self._look_again = self._after_next, [], False
            self._look_at_modules()
            self._looking.then += nexts

    def _know(self, wait_s: float | None = None) -> None:
        """Before something that must know which modules are on (saving a setup, say): waits for the first look, which
        a slow system may still be at. wait_s: no longer than that."""
        until = None if wait_s is None else time.monotonic() + wait_s
        while not self._known and self._looking is not None:        # one look can be overtaken by what was changed
            if not self._looking.ready.wait(None if until is None else max(0.0, until - time.monotonic())):
                return
            self._looked(self._looking)

    def _when_known(self, fn) -> None:
        """fn() once it is known how the modules are: at once, but on a slow start."""
        if self._known:
            fn()
        else:
            self._once_known.append(fn)

    def _ask_modules(self) -> dict:
        """Every module's Status. Waits on other programs, and is called off the UI thread."""
        found = {}
        if hasattr(self.shell, "module_statuses"):
            try:
                found = self.shell.module_statuses()
            except Exception as err:  # noqa: BLE001 - then each on its own, so one can't hide the others
                log.warning("couldn't ask for all modules at once: %s", err)
        return {m.id: found.get(m.id) or self._ask_module(m) for m in self._mods}

    def _ask_module(self, m):
        from ..backends.shell import Status
        try:
            return self.shell.module_status(m)
        except Exception as err:  # noqa: BLE001 - a broken module must not take the window down
            return Status(installed=False, state="unknown", detail=_sentence(err))

    def _show_statuses(self) -> None:
        """What is known, with what is being changed now (_switching, _installing) on top."""
        self._take_statuses(self._status_objs)

    def _take_statuses(self, objs: dict) -> None:
        from ..backends.shell import Status
        out = {}
        for m in self._mods:
            st = objs.get(m.id) or Status(installed=False, state="checking")
            if m.id in self._switching:        # as asked, until it is so
                want = self._switching[m.id]
                st = Status(on=want, installed=True, state="on" if want else "off", version=st.version,
                            detail="")
            out[m.id] = {"state": st.state, "on": bool(st.on), "detail": st.detail or "",
                         "version": normalize_version(st.version or "", m.version_variants, self._gnome),
                         "ownCopy": bool(getattr(st, "own_copy", False)), "installed": bool(st.installed),
                         "canInstall": bool(getattr(st, "can_install", False)), "installing": m.id in self._installing,
                         "waits": bool(getattr(st, "waits", False)), "offer": getattr(st, "offer", None)}
        self._status_objs = objs
        # A module installed since its page was made (Install, `elite setup`, GNOME's own installer): its
        # settings weren't there then, so open them now instead of leaving the page empty until a restart.
        for mid, st in out.items():
            if st["installed"] and not getattr(self._stores.get(mid), "available", True):
                self._reopen_module(mid)
        if out != self._statuses:
            self._statuses = out
            for mid, st in out.items():
                if st["ownCopy"]:
                    self._put_back[mid] = True
            self.statusesChanged.emit()
            self.takeoverChanged.emit()
            self._bump()
            if self._checked_health:
                self._check_health_soon(HEALTH_AFTER_CHANGE_MS)
        for store in self._stores.values():
            if isinstance(store, JsonStore):
                store.applier.catch_up()

    # ------------------------------------------------------------------ properties
    def _get_revision(self):
        return self._revision

    revision = Property(int, _get_revision, notify=revisionChanged)
    modules = Property("QVariantList", lambda self: self._qml_modules, notify=modulesChanged)
    values = Property("QVariantMap", lambda self: self._values, notify=valuesChanged)
    statuses = Property("QVariantMap", lambda self: self._statuses, notify=statusesChanged)
    gnomeVersion = Property(str, lambda self: self._gnome, notify=systemChanged)
    distro = Property(str, lambda self: self._distro, notify=systemChanged)
    appVersion = Property(str, lambda self: APP_VERSION, constant=True)
    releasesUrl = Property(str, lambda self: RELEASES, constant=True)        # what's new in each Elite release
    websiteUrl = Property(str, lambda self: WEBSITE, constant=True)
    issuesUrl = Property(str, lambda self: ISSUES, constant=True)
    licenceName = Property(str, lambda self: LICENCE_NAME, constant=True)
    licenceText = Property(str, lambda self: licence_text(), constant=True)
    demo = Property(bool, lambda self: self._demo, constant=True)
    problems = Property("QVariantList", lambda self: self._problems, constant=True)
    firstRun = Property(bool, lambda self: self._first_run, notify=welcomeChanged)

    update = Property("QVariantMap", lambda self: self._update, notify=updateChanged)
    updatePhase = Property(str, lambda self: self._update_phase, notify=updateChanged)
    updateError = Property(str, lambda self: self._update_error, notify=updateChanged)
    checkedAt = Property(str, lambda self: self._checked_when(), notify=updateChanged)
    updatesAvailable = Property(bool, lambda self: bool(getattr(self.updater, "available", False)), constant=True)

    takeover = Property("QVariantList", lambda self: [[e.get("succeeded_by") or e["module_id"], str(e.get("version") or "")]
                                                       for e in self._takeover_entries], notify=takeoverChanged)
    takeoverEntries = Property("QVariantList", lambda self: self._takeover_rows(), notify=takeoverChanged)
    takeoverSeen = Property(bool, lambda self: self._takeover_seen, notify=takeoverChanged)
    takeoverSummary = Property(str, lambda self: notices.summary(self._takeover_entries, self._takeover_into()),
                               notify=takeoverChanged)
    takeoverInto = Property(str, lambda self: self._takeover_into(), notify=takeoverChanged)
    putBack = Property("QVariantMap", lambda self: dict(self._put_back), notify=takeoverChanged)
    takeoverBusy = Property("QVariantList", lambda self: sorted(self._takeover_busy), notify=takeoverChanged)
    backupFolder = Property(str, lambda self: self._backup_folder(), notify=takeoverChanged)

    loginGlass = Property("QVariant", lambda self: self._login_glass if self._login_glass is not None else _null(),
                          notify=loginGlassChanged)
    loginGlassPhase = Property(str, lambda self: self._login_glass_phase, notify=loginGlassChanged)
    loginGlassNote = Property(str, lambda self: self._login_glass_note, notify=loginGlassChanged)
    loginGlassWarn = Property(bool, lambda self: self._login_glass_warn, notify=loginGlassChanged)
    loginGlassMessage = Property(str, lambda self: self._login_glass_message, notify=loginGlassChanged)

    knownIconsRaw = Property("QVariantList", lambda self: self._known_icons, notify=itemsChanged)
    otherExtensions = Property("QVariantList", lambda self: self._other_extensions, notify=itemsChanged)
    installedApps = Property("QVariantList", lambda self: self._apps(), notify=itemsChanged)
    setupPending = Property("QVariant", lambda self: self._setup_summary(), notify=setupChanged)
    setupBusy = Property(bool, lambda self: self._setup_busy, notify=setupChanged)
    findings = Property("QVariantList", lambda self: self._findings, notify=repairChanged)
    repairAvailable = Property(bool, lambda self: hasattr(self.shell, "diagnose"), constant=True)
    repairPhase = Property(str, lambda self: self._repair_phase, notify=repairChanged)
    repairStep = Property(str, lambda self: self._repair_step, notify=repairChanged)
    repairResults = Property("QVariantList", lambda self: self._repair_results, notify=repairChanged)
    repairRelogin = Property(bool, lambda self: self._repair_relogin, notify=repairChanged)
    repairError = Property(str, lambda self: self._repair_error, notify=repairChanged)
    undo = Property("QVariantMap", lambda self: self._undoing.facts, notify=undoChanged)
    undoPhase = Property(str, lambda self: self._undoing.phase, notify=undoChanged)
    undoResult = Property("QVariantMap", lambda self: self._undoing.result, notify=undoChanged)
    restorePoints = Property("QVariantList", lambda self: self._restore_points, notify=restoreChanged)
    news = Property("QVariantMap", lambda self: self._news, notify=newsChanged)
    same = Property("QVariantMap", lambda self: self._same.info, notify=sameChanged)
    iconRevision = Property(int, lambda self: self._icons.revision if self._icons is not None else 0,
                            notify=iconsChanged)

    @Slot(str, result=bool)
    def hasIcon(self, name):  # noqa: N802
        """Whether the icon theme has this icon (plain names only); else the page draws a stand-in."""
        return self._icons is not None and self._icons.has(name)

    # ------------------------------------------------------------------ settings
    def _module_name(self, mid: str) -> str:
        m = self._by_id.get(mid)
        return m.name if m else mid

    @Slot(str, str, "QVariant", result=str)
    def setValue(self, mid, key, value):  # noqa: N802 - QML's name
        model = self._model(mid)
        if model is None:
            return "That module isn’t installed."
        try:
            model.set(key, from_qml(value))
        except variants.ValueMismatch as err:
            return str(err)
        except (ValueError, OSError, GLib.Error, TypeError, OverflowError) as err:
            return _sentence(err)
        except Exception as err:  # noqa: BLE001 - a sentence for the page, never an exception into Qt
            log.exception("setting %s %s failed", mid, key)
            return _sentence(err)
        self._written(mid, key)
        return ""

    @Slot(str, "QVariant", result=str)
    def setMany(self, mid, pairs):  # noqa: N802
        """Several keys of a module in one change set, [[key, value], ...]: a menu's two lists, which
        Everbar shows only while they have the same length, so a reader never sees one alone."""
        model = self._model(mid)
        if model is None:
            return "That module isn’t installed."
        try:
            pairs = from_qml(pairs)
            if not isinstance(pairs, list) or not pairs or not all(
                    isinstance(p, list) and len(p) == 2 and isinstance(p[0], str) for p in pairs):
                return "Nothing to save."
            with self.at_once():
                model.set_many([(k, v) for k, v in pairs])
                for k, _v in pairs:
                    self._written(mid, k)
        except variants.ValueMismatch as err:
            return str(err)
        except (ValueError, OSError, GLib.Error, TypeError, OverflowError) as err:
            return _sentence(err)
        except Exception as err:  # noqa: BLE001 - a sentence for the page, never an exception into Qt
            log.exception("setting %s failed", mid)
            return _sentence(err)
        return ""

    @Slot(str, "QVariant", result=str)
    def resetMany(self, mid, keys):  # noqa: N802
        """Several keys back to Elite's defaults in one change set (a menu's keys)."""
        model = self._model(mid)
        if model is None:
            return "That module isn’t installed."
        try:
            keys = from_qml(keys)
            if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
                return "Nothing to reset."
            with self.at_once():
                model.reset_many(keys)
                for k in keys:
                    self._written(mid, k)
        except variants.ValueMismatch as err:
            return str(err)
        except (ValueError, OSError, GLib.Error, KeyError) as err:
            return _sentence(err)
        except Exception as err:  # noqa: BLE001
            log.exception("resetting %s failed", mid)
            return _sentence(err)
        return ""

    @Slot(str, result=bool)
    def hasProgram(self, word):  # noqa: N802
        """Whether a menu command's program is installed, looked up on the PATH as Everbar looks
        it up (GLib.find_program_in_path). Nothing is run."""
        if not isinstance(word, str) or not word or len(word) > 255 or "\x00" in word:
            return False
        return GLib.find_program_in_path(word) is not None

    @Slot(str, str, result=str)
    def reset(self, mid, key):
        model = self._model(mid)
        if model is None:
            return "That module isn’t installed."
        try:
            model.reset(key)
        except variants.ValueMismatch as err:
            return str(err)
        except (ValueError, OSError, GLib.Error, KeyError) as err:
            return _sentence(err)
        except Exception as err:  # noqa: BLE001
            log.exception("resetting %s %s failed", mid, key)
            return _sentence(err)
        self._written(mid, key)
        return ""

    def _changed_keys(self, mid: str) -> list[str]:
        model = self._models.get(mid)
        if model is None:
            return []
        return restorepoints.changed_keys(model, self._values_soon().get(mid, {}))

    @Slot(str, result="QVariantMap")
    def resetModule(self, mid):  # noqa: N802
        """Every changed setting of a module back to Elite's default. Returns {"saved": what they were,
        for Undo, "error": "" or the first setting that couldn't go back, and why}."""
        model = self._model(mid)
        if model is None:
            return {"saved": {}, "error": "That module isn’t installed."}
        self._same.meant()
        titles = {r["key"]: r.get("title") or r["key"] for r in model.rows}
        now, keys, failed = self._values_soon().get(mid, {}), self._changed_keys(mid), []
        saved = {key: now.get(key) for key in keys}
        if isinstance(model.store, JsonStore):
            # One write: the module's program checks some keys against each other (Wheelguard's hold
            # must stay under its lock), and only the whole set of defaults is sure to pass.
            with self.at_once():
                try:
                    model.reset_many(keys)
                except Exception as err:  # noqa: BLE001 - said on the page, never raised into Qt
                    failed.append(_sentence(err))
                for key in keys:
                    self._written(mid, key)
            return {"saved": saved, "error": failed[0] if failed else ""}
        with self.at_once():
            for key in keys:
                try:
                    model.reset(key)
                except Exception as err:  # noqa: BLE001 - the others still reset; the first problem is said
                    failed.append(f"{titles.get(key, key)}: {_sentence(err)}")
                else:
                    self._written(mid, key)
        return {"saved": saved, "error": failed[0] if failed else ""}

    @Slot(str, "QVariantMap", result=str)
    def restore(self, mid, saved):
        """Undo for resetModule: put the saved values back."""
        try:
            saved = from_qml(saved) or {}
        except variants.ValueMismatch as err:
            return str(err)
        if not isinstance(saved, dict):
            return "Nothing to put back."
        model = self._model(mid)
        if model is not None and isinstance(model.store, JsonStore) and saved:
            return self.setMany(mid, [[k, v] for k, v in saved.items()])
        with self.at_once():
            errors = [e for e in (self.setValue(mid, k, v) for k, v in saved.items()) if e]
        return errors[0] if errors else ""

    @Slot(str, str, result=str)
    def variantText(self, mid, key):  # noqa: N802
        model = self._model(mid)
        return model.variant_text(key) if model else ""

    @Slot(str, str, str, result=str)
    def setVariantText(self, mid, key, text):  # noqa: N802
        model = self._model(mid)
        if model is None:
            return "That module isn’t installed."
        try:
            model.set_variant_text(key, text)
        except variants.ValueMismatch as err:
            return str(err)
        except Exception as err:  # noqa: BLE001
            return _sentence(err)
        self._written(mid, key)
        return ""

    # ------------------------------------------------------------------ on and off, full settings
    @Slot(str, bool, result=str)
    def setEnabled(self, mid, on):  # noqa: N802
        m = self._by_id.get(mid)
        if m is None:
            return "That module isn’t installed."
        self._know()
        if mid == setupfile.GLASS and on and not self._statuses[mid]["on"]:
            self._overtake()                # its command puts on what waited for that
        service = any(t.type == "systemd-user" for t in getattr(m, "toggles", ())) and not self._demo
        if service or mid in self._switching or self._command_runs(mid):
            (self._theirs.add if self._same.own else self._theirs.discard)(mid)
            # A background service starts and stops through systemctl, which can take seconds: off the UI
            # thread. Meanwhile the module shows as asked, and a failure says so and shows it as it is.
            self._switching[mid] = bool(on)
            self._show_statuses()
            self._switch(mid)
            return ""
        try:
            self.shell.set_module(m, bool(on))
        except Exception as err:  # noqa: BLE001 - said on the page
            self._changed(m)
            return f"Couldn’t turn {m.name} {'on' if on else 'off'}: {_sentence(err)}"
        self._changed(m)
        if not self._same.own:                  # not another computer's change coming in
            self._same.turned(mid, bool(on))
        return ""

    @Slot(str, result=str)
    def keepOld(self, mid):  # noqa: N802
        """The answer to "Switch to Everbar?" is no: the extensions it would replace stay as they are."""
        m = self._by_id.get(mid)
        if m is None or not hasattr(self.shell, "keep_old"):
            return "That can’t be changed here."
        try:
            self.shell.keep_old(m)
        except Exception as err:  # noqa: BLE001
            return _sentence(err)
        self._changed(m)
        return ""

    def _changed(self, m) -> None:
        """One module was turned on or off just now: how it is shows at once, the others soon."""
        if self._looking is not None:
            self._looking.overtaken = True
        self._take_statuses({**self._status_objs, m.id: self._ask_module(m)})
        self.refresh_statuses()

    def _command_runs(self, mid: str) -> bool:
        store = self._stores.get(mid)
        return isinstance(store, JsonStore) and store.applier.running

    @property
    def _glass(self):
        """Runs Everglass's own command (backends/applier.py). None: its settings have no file here."""
        store = self._stores.get(setupfile.GLASS)
        return store.applier if isinstance(store, JsonStore) else None

    def _glass_at_work(self) -> bool:
        """Everglass's command runs, or is about to, or may be once it is turned on or off."""
        glass = self._glass
        return setupfile.GLASS in self._switching or (glass is not None and glass.busy)

    def _switch(self, mid: str) -> None:
        """Turns a module on or off on a worker thread, one step at a time: it ends up as it was asked for last.
        Its own command turns it on as it goes, so that is waited for (_at_rest)."""
        if mid in self._at_work or self._command_runs(mid):
            return
        m, on = self._by_id[mid], self._switching[mid]
        self._at_work.add(mid)

        def done(result):
            self._at_work.discard(mid)
            if not isinstance(result, BaseException):           # so it is, though the next look is still to come
                st = copy.copy(self._status_objs[mid])
                st.on, st.state, st.detail = on, "on" if on else "off", ""
                self._status_objs = {**self._status_objs, mid: st}
            if self._switching[mid] != on:                      # asked for the other meanwhile
                self._switch(mid)
                return
            del self._switching[mid]
            if isinstance(result, BaseException):
                if on and isinstance(store := self._stores.get(mid), JsonStore):
                    store.applier.forget_whole()
                self.problem.emit(f"Couldn’t turn {m.name} {'on' if on else 'off'}: {_sentence(result)}")
            elif mid not in self._theirs:
                self._same.turned(mid, on)
            self._look_at_modules(changed=True)
            self._show_statuses()
            self._say_first(self._settle())
        self._in_background(lambda: self.shell.set_module(m, on), done)

    def _at_rest(self, mid: str) -> None:
        """The module's own command isn't running any more, nor about to: what had to come after it goes on."""
        if mid in self._switching:
            self._switch(mid)
        self._say_first(self._settle())

    def _say_first(self, errors: list[str]) -> None:
        if errors:
            self.problem.emit(errors[0])

    @Slot(str, result=str)
    def installModule(self, mid):  # noqa: N802
        """Install a module Elite brings from extensions.gnome.org. GNOME asks the person to confirm, so this
        runs off the UI thread; the status says "installing" meanwhile, and the outcome comes as a message."""
        m = self._by_id.get(mid)
        if m is None or not hasattr(self.shell, "install_module"):
            return "That can’t be installed here."
        if mid in self._installing:
            return ""
        self._installing.add(mid)
        self._show_statuses()

        def done(result):
            if isinstance(result, BaseException):
                self.problem.emit(f"{m.name} wasn’t installed. {_sentence(result)}")
            elif result:
                self.message.emit(list(result)[-1])

            def seen():                 # until then the button would offer it again
                self._installing.discard(mid)
                self._show_statuses()
            # Nothing at all after Cancel in GNOME's dialog: the person chose that, and the page still offers Install.
            self._look_at_modules(seen, changed=True)
        self._in_background(lambda: self.shell.install_module(m), done)
        return ""

    @Slot(str, result=str)
    def openSettings(self, mid):  # noqa: N802
        m = self._by_id.get(mid)
        if m is None:
            return "That module isn’t installed."
        try:
            if hasattr(self.shell, "open_module_settings"):
                self.shell.open_module_settings(m)
            elif m.has_extension_prefs and hasattr(self.shell, "open_prefs"):
                self.shell.open_prefs(m.uuid)
            elif m.desktop_id:
                info = Gio.DesktopAppInfo.new(m.desktop_id)
                if info is None:
                    return f"{m.name} isn’t installed yet."
                info.launch([], None)
            else:
                return f"{m.name} has no settings window of its own."
        except Exception as err:  # noqa: BLE001
            return _sentence(err)
        return ""

    # ------------------------------------------------------------------ updates
    @Slot()
    def checkUpdates(self):  # noqa: N802
        if not getattr(self.updater, "available", False) or getattr(self.updater, "busy", False):
            return
        self._update_phase, self._update_error = "checking", ""
        self.updateChanged.emit()
        self._bump()
        self.updater.check()

    @Slot()
    def checkIfStale(self):  # noqa: N802
        """Updates was opened: check again when the last check is over an hour old (the app may have been
        open for days), as GNOME Software does. A check that is running, or none possible, is left alone."""
        self._undoing.look_if_stale()
        if self._update_phase in ("checking", "installing"):
            return
        at = self._checked_dt
        if at is not None and GLib.DateTime.new_now_local().difference(at) < STALE_CHECK_US:
            return
        self.checkUpdates()

    def _checked_when(self) -> str:
        """When the last check was, in words."""
        return self.when(self._checked_dt.to_unix()) if self._checked_dt is not None else ""

    @staticmethod
    def when(unix: int) -> str:
        """A moment in words: "today at 9:41", "yesterday at 21:05", "on 9 December at 9:41"."""
        try:
            at, now = GLib.DateTime.new_from_unix_local(int(unix)), GLib.DateTime.new_now_local()
        except (TypeError, ValueError, OverflowError):      # past the last year there is a date for
            return ""
        clock = Bridge._clock(at)

        def day(dt):
            return dt.get_year(), dt.get_day_of_year()
        if day(at) == day(now):
            return f"today at {clock}"
        if day(at) == day(now.add_days(-1)):
            return f"yesterday at {clock}"
        return f"on {at.format('%-d %B')} at {clock}"

    @Slot()
    def installUpdate(self):  # noqa: N802
        # Note: the core's apply() reports no progress, so the page shows an indeterminate bar while it runs.
        if not getattr(self.updater, "available", False) or getattr(self.updater, "busy", False):
            return
        if self._undoing.phase == "working":          # both need the package manager
            self.problem.emit(f"{self._module_name(self._undoing.result['id'])} is still being changed. "
                              "Try again when it’s done.")
            return
        self._update_phase, self._update_error = "installing", ""
        self.updateChanged.emit()
        self._bump()
        self._keep_point("update", self._update_names())
        self.updater.install()

    def _update_names(self) -> list[str]:
        """What a waiting update brings: ["Elite 0.3.0", "Clipperino 2.1.0"]."""
        u = self._update
        own = [f"Elite {u['available']}"] if u.get("available") and u["available"] != "?" else []
        return own + [f"{m['name']} {m['available']}" for m in u.get("modules", [])]

    def _module_name(self, mid: str) -> str:
        return next((d.get("name") for d in self._qml_modules if d.get("id") == mid and d.get("name")),
                    mid.replace("-", " ").title())

    def _report_dict(self, report) -> dict:
        method = getattr(report, "method", "") or ("pacman" if report.command else "")
        available = report.bundle.available or ""
        upd = None if report.unknown else bool(report.has_update)
        message = report.message or (f"Elite {available} is available." if upd and available else
                                     "Elite is up to date." if upd is False else "")
        # What is new: Elite itself, and each module, which is a package of its own and updates by
        # itself when it has a new release. One thing is named ("Clipperino 2.0.4"); more are
        # "updates", and the message lists them.
        installed = report.bundle.installed or self._update["installed"]
        items = ([("Elite", available, installed)] if available and available != "?" else []) + \
                sorted(((m.name or self._module_name(m.id), m.available, m.installed) for m in report.pending),
                       key=lambda it: it[0].lower())
        one = len(items) == 1
        if items and upd and not report.message:
            named = [f"{n} {v}" for n, v, _ in items]
            message = (f"{named[0]} is available." if one else
                       ", ".join(named[:-1]) + " and " + named[-1] + " are available.")
        return {"method": method, "installed": installed,
                "update_available": upd, "available": available, "command": report.command or "",
                "message": message, "warning": getattr(report, "warning", ""), "what": f"{items[0][0]} {items[0][1]}" if one else "",
                "have": (items[0][2] or "") if one else "", "many": not one,
                "modules": [{"id": m.id, "name": m.name or self._module_name(m.id), "installed": m.installed,
                             "available": m.available}
                            for m in sorted(report.pending, key=lambda m: (m.name or self._module_name(m.id)).lower())]}

    def _on_update_finished(self, _updater, action, error):
        report = getattr(self.updater, "report", None)
        if report is not None:
            self._update = self._report_dict(report)
        at = getattr(self.updater, "checked_at", None)
        if at is not None:
            self._checked_dt = at
        # Demo mode's stand-in updater answers an install with a check: it still ends the install.
        if action == "install" or self._update_phase == "installing":
            if getattr(self.updater, "cancelled", False):       # not a failure: the update still waits
                self._update_phase, self._update_error = "idle", ""
                self.message.emit("Update cancelled. Nothing was changed.")
            elif error:
                self._update_phase, self._update_error = "failed", str(error)
            else:
                self._update_phase, self._update_error = "installed", ""
                self._undoing.look()
                self.message.emit(self._update.get("message") or
                                  "Elite is updated. Log out and back in to load the new versions.")
        else:
            self._update_phase = "idle"
            if error:
                self._update = dict(self._update, update_available=None, message=str(error))
        self.updateChanged.emit()
        self._bump()

    @staticmethod
    def _clock(dt) -> str:
        """The time of day as GNOME shows it (12- or 24-hour clock)."""
        fmt = "%H:%M"
        try:
            src = Gio.SettingsSchemaSource.get_default()
            schema = src.lookup("org.gnome.desktop.interface", True) if src else None
            if schema is not None and schema.has_key("clock-format") and \
                    Gio.Settings.new("org.gnome.desktop.interface").get_string("clock-format") == "12h":
                fmt = "%l:%M %p"
        except GLib.Error:
            pass
        return dt.format(fmt).strip() if hasattr(dt, "format") else str(dt)

    # ------------------------------------------------------------------ takeover
    def _shell_call(self, name, *args, default=None):
        fn = getattr(self.shell, name, None)
        if fn is None:
            return default
        try:
            return fn(*args)
        except Exception as err:  # noqa: BLE001 - a note, never a reason to fail
            log.warning("%s failed: %s", name, err)
            return default

    def _refresh_takeover(self) -> None:
        unseen = list(self._shell_call("takeover_unseen", default=[]) or [])
        restorable = list(self._shell_call("takeover_restorable", default=[]) or [])
        self._takeover_entries = [e for e in notices.merge_entries(unseen, restorable) if self._known_copy(e)]
        self._takeover_seen = not any(self._known_copy(e) for e in unseen if isinstance(e, dict))
        self.takeoverChanged.emit()

    def _known_copy(self, e: dict) -> bool:
        """Whether Elite has the module a copy belongs to, or the one that does its work now."""
        return e.get("module_id") in self._by_id or e.get("succeeded_by") in self._by_id

    def _copied(self, mid: str):
        """The module a copy belongs to: one Elite has, or had before another took over from it. None for neither."""
        old = next((e for e in self._takeover_entries if e["module_id"] == mid and e.get("succeeded_by")), None)
        return self._by_id.get(mid) or (SimpleNamespace(id=mid, name=str(old.get("name") or mid)) if old else None)

    def _takeover_into(self) -> str:
        """The name of the one module that does the work of every extension in the list, or ""."""
        into = {e.get("succeeded_by") for e in self._takeover_entries}
        return self._module_name(into.pop()) if len(into) == 1 and None not in into else ""

    def _takeover_rows(self) -> list[dict]:
        out = []
        for e in self._takeover_entries:
            mid, into = e["module_id"], e.get("succeeded_by") or ""
            name = self._module_name(into) if into else ""
            out.append({"id": mid, "name": str(e.get("name") or mid) if into else self._module_name(mid), "into": into,
                        "intoName": name, "yours": str(e.get("version") or ""),
                        "elite": str(e.get("elite_version") or ""), "versions": notices.versions_text(e, name),
                        "canRestore": bool(e.get("can_restore")), "back": bool(self._put_back.get(mid))})
        return out

    def _backup_folder(self) -> str:
        p = self._shell_call("takeover_backup_folder")
        return str(p) if p else ""

    @Slot()
    def markTakeoverSeen(self):  # noqa: N802
        self._shell_call("takeover_mark_seen")
        self._takeover_seen = True
        self.takeoverChanged.emit()
        self._bump()

    def _takeover_action(self, mid: str, call, done_text) -> str:
        """Run a takeover change (it moves extension folders) off the UI thread; the outcome comes as a
        message, and takeoverBusy says which module is being changed meanwhile."""
        if mid in self._takeover_busy:
            return ""
        self._takeover_busy.add(mid)
        self.takeoverChanged.emit()
        self._bump()

        def done(result):
            self._takeover_busy.discard(mid)
            if isinstance(result, BaseException):
                self.problem.emit(_sentence(result))
            else:
                self.message.emit(done_text(result))
            self._refresh_takeover()
            self.refresh_statuses()
            self._bump()
        self._in_background(call, done)
        return ""

    @Slot(str, result=str)
    def putBackOwnCopy(self, mid):  # noqa: N802
        """The person's own copy back in place of Elite's, from their next login."""
        m = self._copied(mid)
        if m is None or not hasattr(self.shell, "put_back_own_copy"):
            return "That can’t be put back here."

        def text(msgs):
            self._put_back[mid] = True
            return (list(msgs or []) or [None])[0] or f"Your own copy of {m.name} is back from your next login"
        return self._takeover_action(mid, lambda: self.shell.put_back_own_copy(m), text)

    @Slot(str, result=str)
    def useEliteCopy(self, mid):  # noqa: N802
        """Elite's copy again instead of the person's own (their copy goes to the backup folder)."""
        m = self._copied(mid)
        if m is None or not hasattr(self.shell, "use_elite_copy"):
            return "That can’t be changed here."

        def text(msgs):
            self._put_back.pop(mid, None)
            if mid not in self._by_id:
                return (list(msgs or []) or [f"{m.name} makes room again from your next login"])[0]
            return f"{m.name} uses Elite’s copy from your next login"
        return self._takeover_action(mid, lambda: self.shell.use_elite_copy(m), text)

    @Slot(result=str)
    def openBackupFolder(self):  # noqa: N802
        folder = self._backup_folder()
        if not folder:
            return "There are no saved copies."
        if not os.path.isdir(folder):
            return "The folder with your saved copies isn’t there any more."
        try:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(folder, None), None)
        except GLib.Error as err:
            return _sentence(err)
        return ""

    # ------------------------------------------------------------------ the glass login screen (Arch)
    def _in_background(self, fn, done) -> None:
        """fn() on a worker thread (it waits on other programs), then done(result) on the main loop."""
        def work():
            try:
                result = fn()
            except Exception as err:  # noqa: BLE001 - said in the card, never a crash
                result = err
            # Not when idle: on a slow computer the spinner that waits for this leaves no idle moment for seconds.
            GLib.idle_add(lambda: done(result) and False, priority=GLib.PRIORITY_DEFAULT)
        threading.Thread(target=work, daemon=True, name="elite-bridge").start()

    def _check_login_glass(self) -> None:
        fn = getattr(self.shell, "login_glass_pending", None)
        if fn is None:
            return

        def done(pending):
            card = notices.login_glass_card(pending if isinstance(pending, dict) else None)
            if card != self._login_glass:
                self._login_glass = card
                self._login_glass_phase = ""
                self.loginGlassChanged.emit()
                self._bump()
        self._in_background(fn, done)

    @Slot()
    def loginGlassTurnOn(self):  # noqa: N802
        fn = getattr(self.shell, "login_glass_turn_on", None)
        if fn is None or self._login_glass_phase == "working":
            return
        self._login_glass_phase, self._login_glass_note, self._login_glass_warn = "working", notices.LOGIN_GLASS_WAITING, False
        self.loginGlassChanged.emit()
        self._bump()

        def done(result):
            out = notices.login_glass_outcome(result)
            if out["fallback"]:
                try:
                    self.shell.login_glass_open_fedora_glass()
                except Exception:  # noqa: BLE001
                    out["note"] = str((result or {}).get("message") or out["note"]) if isinstance(result, dict) else out["note"]
            self._login_glass_phase, self._login_glass_note = out["phase"], out["note"]
            self._login_glass_warn, self._login_glass_message = out["warn"], out["message"]
            self.loginGlassChanged.emit()
            self._bump()                        # the card says how it went: that it is on stays until Done
        self._in_background(fn, done)

    @Slot(result=str)
    def loginGlassDismiss(self):  # noqa: N802
        try:
            if hasattr(self.shell, "login_glass_dismiss"):
                self.shell.login_glass_dismiss()
        except Exception as err:  # noqa: BLE001
            return _sentence(err)
        self._login_glass, self._login_glass_phase, self._login_glass_note = None, "", ""
        self.loginGlassChanged.emit()
        self._bump()
        self.message.emit(notices.LOGIN_GLASS_LATER)
        return ""

    @Slot()
    def loginGlassDone(self):  # noqa: N802
        """The card's Done after turning it on: the card goes."""
        self._login_glass, self._login_glass_phase = None, ""
        self.loginGlassChanged.emit()
        self._bump()

    # ------------------------------------------------------------------ welcome
    def _welcome_file(self) -> Path:
        return self._state_dir / "app.json"

    def _read_first_run(self) -> bool:
        if self._demo:
            return os.environ.get("ELITE_DEMO_FIRST_RUN") == "1"
        try:
            p = self._welcome_file()
            if p.is_symlink() or p.stat().st_size > 64 * 1024:
                return False
            data = json.loads(p.read_text(encoding="utf-8"))
            return not (isinstance(data, dict) and data.get("welcomed") is True)
        except FileNotFoundError:
            return True
        except (OSError, ValueError):
            return False

    @Slot()
    def dismissWelcome(self):  # noqa: N802
        self._first_run = False
        self.welcomeChanged.emit()
        self._bump()
        if self._demo:
            return
        try:
            self._state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            p = self._welcome_file()
            tmp = p.with_name(f".{p.name}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"welcomed": True}, f)
            os.replace(tmp, p)
        except OSError as err:
            log.warning("couldn't remember the welcome: %s", err)

    # ------------------------------------------------------------------ what ids stand for
    def _refresh_known_icons(self) -> None:
        if self._demo:
            from ..demo import DEMO_KNOWN_ICONS
            raw = list(DEMO_KNOWN_ICONS)
        else:
            store = self._stores.get("trayicons")
            settings = getattr(store, "settings", None)
            raw = []
            try:
                if settings is not None and settings.props.settings_schema.has_key("known-icons"):
                    raw = list(settings.get_strv("known-icons"))
            except (GLib.Error, TypeError):
                raw = []
        raw = [s for s in raw if isinstance(s, str) and len(s) <= 4096][:MAX_KNOWN_ICONS]
        if raw != self._known_icons:
            self._known_icons = raw
            self.itemsChanged.emit()
            self._bump()

    def _apps(self) -> list[dict]:
        if self._installed_apps is None:
            self._installed_apps = self._read_apps()
            if not self._demo and self._app_monitor is None:
                self._app_monitor = Gio.AppInfoMonitor.get()
                self._app_monitor.connect("changed", self._on_apps_changed)
        return self._installed_apps

    def _on_apps_changed(self, *_):
        self._installed_apps = self._read_apps()
        self.itemsChanged.emit()
        self._bump()

    def _read_apps(self) -> list[dict]:
        if self._demo:
            from ..demo import DEMO_INSTALLED_APPS
            return [dict(a) for a in DEMO_INSTALLED_APPS]
        out = []
        for info in Gio.AppInfo.get_all():
            try:
                if not info.should_show():
                    continue
                app_id = info.get_id() or ""
                icon = info.get_icon()
                name = ""
                if isinstance(icon, Gio.ThemedIcon):
                    name = next((n for n in icon.get_names() if ICON_NAME.match(n)), "")
                out.append({"id": app_id, "name": info.get_display_name() or info.get_name() or app_id, "icon": name})
            except (GLib.Error, TypeError):
                continue
        out.sort(key=lambda a: a["name"].lower())
        return out[:2000]

    def _fetch_shell_info(self) -> None:
        """GNOME Shell's version and the extensions it lists, asked without waiting."""
        if self._demo:
            from ..demo import DEMO_OTHER_EXTENSIONS
            self._gnome = self._gnome or "51"
            self._other_extensions = [dict(e) for e in DEMO_OTHER_EXTENSIONS]
            self.systemChanged.emit()
            self.itemsChanged.emit()
            self._bump()
            return
        Gio.bus_get(Gio.BusType.SESSION, None, self._on_bus)

    def _on_bus(self, _src, res):
        try:
            self._shell_conn = Gio.bus_get_finish(res)
        except GLib.Error as err:
            log.info("no session bus: %s", err.message)
            return
        name, path, iface = SHELL_BUS
        self._shell_conn.call(name, path, "org.freedesktop.DBus.Properties", "Get",
                              GLib.Variant("(ss)", (iface, "ShellVersion")), GLib.VariantType.new("(v)"),
                              Gio.DBusCallFlags.NO_AUTO_START, 3000, None, self._on_version)
        self._shell_conn.call(name, path, iface, "ListExtensions", None, GLib.VariantType.new("(a{sa{sv}})"),
                              Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self._on_extensions)

    def _on_version(self, conn, res):
        try:
            (v,) = conn.call_finish(res).unpack()
        except GLib.Error:
            return
        major = str(v).split(".")[0] if isinstance(v, str) else ""
        if major.isdigit() and major != self._gnome:
            self._gnome = major
            self.systemChanged.emit()
            self._bump()

    def _on_extensions(self, conn, res):
        try:
            (exts,) = conn.call_finish(res).unpack()
        except GLib.Error:
            return
        ours = {m.uuid for m in self._mods if m.uuid}
        out = []
        for uuid, info in (exts or {}).items():
            if not isinstance(uuid, str) or uuid in ours or len(uuid) > 256:
                continue
            name = info.get("name") if isinstance(info, dict) else None
            out.append({"uuid": uuid, "name": str(name or uuid)[:200]})
        out.sort(key=lambda e: e["name"].lower())
        self._other_extensions = out[:500]
        self.itemsChanged.emit()
        self._bump()

    # ------------------------------------------------------------------ check and repair
    # What is broken and what fixing it does (elite.repair). Looking and fixing both wait on GNOME and
    # systemd, so both run off the UI thread. The app looks once after it starts and again after GNOME
    # reports a change, so the Overview can say so; nothing is fixed until the person asks.
    def _check_health_soon(self, ms: int) -> None:
        if not hasattr(self.shell, "diagnose"):
            return
        if self._health_source:
            GLib.source_remove(self._health_source)

        def look():
            self._health_source = 0
            self._look(quiet=True)
            return GLib.SOURCE_REMOVE
        self._health_source = GLib.timeout_add(ms, look)

    def _repair_note(self) -> None:
        self.repairChanged.emit()
        self._bump()

    def _look(self, quiet: bool) -> None:
        if self._repair_phase in ("checking", "fixing"):
            self._health_again = True
            return
        if self._repair_phase == "done" and quiet:
            return                               # the sheet is showing how it went; closing it looks again
        if not quiet:
            self._repair_phase, self._repair_error, self._repair_results = "checking", "", []
            self._repair_note()

        def done(result):
            self._checked_health = True
            if self._repair_phase == "fixing":
                return                           # Fix was pressed meanwhile: it looks again when it ends
            if isinstance(result, BaseException):
                log.warning("couldn't check: %s", result)
                if not quiet:
                    self._repair_phase, self._repair_error = "", f"Elite couldn’t check everything. {_sentence(result)}"
                    self._repair_note()
                return
            again, self._health_again = self._health_again, False
            if self._repair_phase == "checking" or result != self._findings:
                if self._repair_phase == "checking":
                    self._repair_phase = ""
                self._findings = result
                self._repair_note()
            if again:
                self._check_health_soon(HEALTH_AFTER_CHANGE_MS)
        self._in_background(lambda: list(self.shell.diagnose()), done)

    @Slot()
    def checkHealth(self):  # noqa: N802
        """Check and repair was opened, or Check again pressed."""
        if hasattr(self.shell, "diagnose"):
            self._look(quiet=False)

    @Slot()
    def repairAll(self):  # noqa: N802
        """Fix everything on the list Elite can fix. GNOME asks before it installs an extension."""
        keys = [f["key"] for f in self._findings if f["action"] == "fix"]
        if not keys or self._repair_phase in ("checking", "fixing") or not hasattr(self.shell, "repair"):
            return
        self._repair_phase, self._repair_step, self._repair_error, self._repair_results = "fixing", "", "", []
        self._repair_note()

        def step(title):
            def show():
                if self._repair_phase == "fixing":
                    self._repair_step = title
                    self._repair_note()
                return False
            GLib.idle_add(show, priority=GLib.PRIORITY_DEFAULT)      # as _in_background does

        def done(result):
            self._repair_step, self._health_again = "", False
            if isinstance(result, BaseException):
                self._repair_phase, self._repair_error = "", _sentence(result)
            else:
                self._repair_phase, self._repair_results = "done", result["results"]
                self._findings, self._repair_relogin = result["remaining"], bool(result["needs_relogin"])
            self._look_at_modules(changed=True)
            self._repair_note()
        self._in_background(lambda: self.shell.repair(keys, step), done)

    @Slot()
    def closeRepair(self):  # noqa: N802
        """The sheet closed: its result is put away. A repair that is running goes on."""
        if self._repair_phase == "done":
            self._repair_phase, self._repair_results = "", []
            self._repair_note()
            self._check_health_soon(HEALTH_AFTER_CHANGE_MS)

    @Slot()
    def copyRepairReport(self):  # noqa: N802
        """Versions, states and errors as text on the clipboard, for a bug report."""
        def done(result):
            if isinstance(result, BaseException):
                self.problem.emit(f"Couldn’t make the report: {_sentence(result)}")
                return
            self.copyText(result)
            self.message.emit("Copied the report. It has versions and errors, not your settings.")
        self._in_background(lambda: self.shell.repair_report(), done)

    # ------------------------------------------------------------------ undoing a module's update (undoing.py)
    def _undo_note(self) -> None:
        self.undoChanged.emit()
        self._bump()

    @Slot(str, bool, str, str)
    def undoUpdate(self, mid, newest, now, target):  # noqa: N802
        """The version before the module's last update, or (newest) the newest one again. now and target: the versions
        the question named, as "undo" gives them. The system asks for the password where the module is a package."""
        self._undoing.start(mid, newest, now, target)

    @Slot(bool)
    def seeUndo(self, seen):  # noqa: N802
        self._undoing.see(seen)

    # ------------------------------------------------------------------ restore points
    # Your settings as they were before each update (bridge/restorepoints.py). Going back to one is
    # loading a setup: the same sheet says what changes first, and Undo puts it back.
    def _values_soon(self) -> dict[str, dict]:
        """Every module's settings, those that still wait (_settle) as they will be in a moment."""
        out = {mid: dict(vals) for mid, vals in self._values.items()}
        for (mid, key), value in self._late_look.items():
            out[mid][key] = value
        return out

    def _snapshot(self) -> dict:
        self._know()
        here = {mid: m for mid, m in self._models.items() if not self._statuses.get(mid, {}).get("offer")}
        return restorepoints.capture(here, self._values_soon(), {mid: s["on"] for mid, s in self._statuses.items()})

    def _point(self, reason: str, updates: list[str]):
        """Everything as it is now: a function that keeps it as a restore point and returns "" or why it couldn't."""
        unusable = (OSError, ValueError, TypeError, GLib.Error)

        def failed(err) -> str:
            log.warning("no restore point: %s", err)
            return f"Elite couldn’t keep a restore point: {_sentence(err)}"
        try:
            elite = self._installed_version()
            doc = restorepoints.build(self._snapshot(), reason=reason, updates=updates, elite=elite,
                                      versions=restorepoints.versions_now(self._mods, self._status_objs, elite, pending=False))
        except unusable as err:
            why = failed(err)
            return lambda: why

        def keep() -> str:
            try:
                restorepoints.save(self._state_dir, doc)
            except unusable as err:
                return failed(err)
            self.refreshRestorePoints()
            return ""
        return keep

    def _keep_point(self, reason: str, updates: list[str]) -> bool:
        """False when none could be kept (an update goes on without one, and says so)."""
        why = self._point(reason, updates)()
        if why:
            self.problem.emit(why)
        return not why

    @staticmethod
    def _when(text: str) -> str:
        dt = setupfile.saved_at(text)
        if dt is None:
            return ""
        try:
            local = GLib.DateTime.new_from_unix_local(int(dt.timestamp()))
        except (TypeError, ValueError, OverflowError):      # past the last year there is a date for
            return ""
        return f"{local.format('%-d %B %Y')} at {Bridge._clock(local)}"

    @staticmethod
    def _point_title(doc: dict) -> str:
        ups = doc["updates"]
        if doc["reason"] == "update" and ups:
            rest = len(ups) - 2
            return "Before " + (ups[0] if len(ups) == 1 else f"{ups[0]} and {ups[1]}" if rest == 0 else
                                f"{ups[0]}, {ups[1]} and {rest} more")
        if doc["reason"] == "back" and ups:
            return f"Before undoing {ups[0]}"
        return {"update": "Before an update", "first": "First restore point", "back": "Before undoing an update",
                "same": "Before your other computers’ changes"}.get(doc["reason"], "Saved by you")

    @Slot()
    def refreshRestorePoints(self):  # noqa: N802
        out = []
        for name, doc in restorepoints.points(self._state_dir):
            n = sum(len(m["settings"]) for m in doc["modules"].values())
            off = [self._module_name(mid) for mid, m in doc["modules"].items() if m["on"] is False]
            out.append({"name": name, "title": self._point_title(doc), "when": self._when(doc["saved"]),
                        "changed": n, "off": off})
        if out != self._restore_points:
            self._restore_points = out
            self.restoreChanged.emit()
            self._bump()

    @Slot(result=str)
    def saveRestorePoint(self):  # noqa: N802
        if self._keep_point("asked", []):
            self.message.emit("Restore point saved")
        return ""

    @Slot(str, result=str)
    def useRestorePoint(self, name):  # noqa: N802
        """Check a restore point and show what going back to it changes; nothing is written yet."""
        doc = next((d for n, d in restorepoints.points(self._state_dir) if n == name), None)
        if doc is None:
            self.refreshRestorePoints()
            return "That restore point isn’t there any more."
        try:
            plan = self._plan_setup(doc, "point")
        except setupfile.SetupError as err:
            return str(err)
        plan["file"], plan["path"], plan["restore"] = name, "", self._point_title(doc)
        self._setup_pending = plan
        self.setupChanged.emit()
        self._bump()
        return ""

    # ------------------------------------------------------------------ the same setup on every computer
    # Through a folder you already sync (bridge/following.py). Each of these answers through `same`.
    @Slot()
    def sameSuggest(self):  # noqa: N802
        self._same.suggest()

    @Slot()
    def samePick(self):  # noqa: N802
        self._same.pick()

    @Slot(str)
    def sameUse(self, path):  # noqa: N802
        """One of the folders the sheet offers."""
        if any(s["path"] == path for s in self._same.info["suggestions"]):
            self._same.picked(path)

    @Slot(str)
    def sameStart(self, keep):  # noqa: N802
        self._same.start("mine" if keep == "mine" else "theirs")

    @Slot()
    def sameCancel(self):  # noqa: N802
        self._same.cancel()

    @Slot()
    def sameUndoStart(self):  # noqa: N802
        self._same.undo_start()

    @Slot("QVariant", bool)
    def sameAnswer(self, ask, yes):  # noqa: N802
        """ask: what the card that was answered has under that name, so that nothing else gets the answer."""
        self._same.answer(from_qml(ask), yes)

    @Slot()
    def sameUndo(self):  # noqa: N802
        self._same.undo()

    @Slot(str, bool)
    def sameModule(self, mid, same):  # noqa: N802
        self._same.module(mid, same)

    @Slot(str)
    def sameForget(self, other):  # noqa: N802
        self._same.forget(other)

    @Slot()
    def sameStop(self):  # noqa: N802
        self._same.stop()

    # ------------------------------------------------------------------ what's new
    # Release notes from each project's own page (bridge/whatsnew.py), only when the person opens them.
    # Kept until the app closes; one that failed is asked for again next time.
    def _homepage(self, mid: str) -> str:
        if mid == "elite":
            return WEBSITE
        m = self._by_id.get(mid)
        return m.homepage if m else ""

    @Slot("QVariantList")
    def fetchNews(self, ids):  # noqa: N802
        waiting = {m["id"]: m for m in self._update.get("modules", [])}
        waiting["elite"] = {"installed": self._update.get("installed", ""), "available": self._update.get("available", "")}
        todo = []
        for mid in ids if isinstance(ids, (list, tuple)) else ():
            page = self._homepage(mid) if isinstance(mid, str) else ""
            if not page or self._news.get(mid, {}).get("state") == "loading":
                continue
            w = waiting.get(mid, {})
            available = str(w.get("available") or "")
            available = "" if available == "?" else available
            st = self._statuses.get(mid, {})
            args = (page, str(st.get("version") or w.get("installed") or ""), available)
            have = self._news.get(mid)
            if have and have["state"] == "ready" and have["asked"] == list(args):
                continue
            self._news = {**self._news, mid: {"state": "loading", "error": "", "releases": [], "asked": list(args),
                                              "page": whatsnew.releases_page(page)}}
            todo.append((mid, args))
        if not todo:
            return
        self.newsChanged.emit()
        self._bump()
        fetch = getattr(self.updater, "notes", None) or whatsnew.notes      # demo mode has notes of its own

        def one(mid, args):
            def done(result):
                bad = isinstance(result, BaseException)
                if bad and not isinstance(result, whatsnew.NotesError):
                    log.warning("notes of %s: %s", mid, result)
                self._news = {**self._news, mid: {**self._news[mid], "state": "error" if bad else "ready",
                                                  "error": _sentence(result) if bad else "",
                                                  "releases": [] if bad else result}}
                self.newsChanged.emit()
                self._bump()
            self._in_background(lambda: fetch(args[0], installed=args[1], available=args[2]), done)
        for mid, args in todo:
            one(mid, args)

    # ------------------------------------------------------------------ your setup in a file
    # Save your setup on one computer, load it on another: every setting you changed in Elite and
    # which modules are on (bridge/setupfile.py). GNOME's own file chooser picks the file (through
    # the desktop portal); a file is checked whole before any of it is written, the sheet says what
    # it will change, and the setup as it was is kept for Undo (and on disk, in case).
    def _setup_now(self) -> dict:
        self._know()
        mods, now = {}, self._values_soon()
        for m in self._mods:
            # One that isn't installed is left out: "no changed settings" would reset it where the file is loaded.
            # Nor one that waits to take over from older extensions: off isn't what the person chose for it.
            if m.id not in self._models or not getattr(self._stores.get(m.id), "available", True) \
                    or self._statuses.get(m.id, {}).get("offer"):
                continue
            vals = now.get(m.id, {})
            settings = {k: vals.get(k) for k in restorepoints.changed_keys(self._models[m.id], vals)
                        if not setupfile.is_state(m.id, k)}
            mods[m.id] = {"on": bool(self._statuses.get(m.id, {}).get("on")), "settings": settings}
        return setupfile.build(mods, computer=GLib.get_host_name() or "", elite=self._installed_version())

    def _setup_folder(self) -> Path:
        """Where a setup is saved when there's no file chooser: Documents (the demo's own folder)."""
        if self._demo:
            return Path(os.environ.get("XDG_CONFIG_HOME") or "/tmp")
        docs = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS)
        return Path(docs) if docs and os.path.isdir(docs) else Path.home()

    def _file_chooser(self):
        if self._chooser is None:
            from ..native.portal import FileChooser
            self._chooser = FileChooser(self._bus)
        return self._chooser

    @staticmethod
    def _write_setup(path: Path, doc: dict) -> None:
        restorepoints.write(path, doc)

    @Slot()
    def saveSetup(self):  # noqa: N802
        """Ask where to save (GNOME's file chooser), then save the setup there."""
        name = setupfile.file_name(self._setup_now()["computer"])

        def done(path, error):
            if error and error != "no-portal":
                self.problem.emit(error)
                return
            if path is None and not error:
                return                                      # the person cancelled
            target = Path(path) if path else self._unique(self._setup_folder() / name)
            if target.suffix != setupfile.SUFFIX and not target.exists():
                target = target.with_name(target.name + setupfile.SUFFIX)
            try:
                self._write_setup(target, self._setup_now())     # as it is now, not when the chooser opened
            except OSError as err:
                self.problem.emit(f"Couldn’t save your setup: {_sentence(err)}")
                return
            where = "" if path else f" in {target.parent.name or target.parent}"
            self.message.emit(f"Your setup is saved as “{target.name}”{where}")
        self._file_chooser().save("Save your setup", name, done, str(self._setup_folder()))

    @staticmethod
    def _unique(path: Path) -> Path:
        n, out = 2, path
        while out.exists() or out.is_symlink():
            out = path.with_name(f"{path.stem} ({n}){path.suffix}")
            n += 1
        return out

    @Slot()
    def chooseSetup(self):  # noqa: N802
        """Ask which setup file to load (GNOME's file chooser); the sheet then says what it changes."""
        def done(path, error):
            if error and error != "no-portal":
                self.problem.emit(error)
                return
            if path is None and not error:
                return
            if path is None:
                path = self._newest_setup()
                if path is None:
                    self.problem.emit("Elite couldn’t open the file chooser. Put the setup file in your "
                                      "Documents folder, then try again.")
                    return
            self.readSetup(str(path))
        self._file_chooser().open("Load a setup", done)

    def _newest_setup(self) -> Path | None:
        """Without a file chooser: the newest setup file in Documents, where Save puts one without it.
        Only there: Downloads and the home folder get files you never chose to keep. The sheet names the
        file in full before anything is loaded."""
        if self._demo and os.environ.get("ELITE_DEMO_SETUP"):
            return Path(os.environ["ELITE_DEMO_SETUP"])
        try:
            found = [p for p in self._setup_folder().glob("*" + setupfile.SUFFIX) if p.is_file() and not p.is_symlink()]
        except OSError:
            return None
        return max(found, key=lambda p: p.stat().st_mtime, default=None)

    @Slot(str, result=str)
    def readSetup(self, path):  # noqa: N802
        """Read and check a setup file; on success the sheet shows what it will change."""
        try:
            p = Path(path)
            fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(fd, "rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    raise setupfile.SetupError("That isn’t a file Elite can read.")
                data = f.read(setupfile.MAX_BYTES + 1)
            doc = setupfile.parse(data)
            plan = self._plan_setup(doc)
        except setupfile.SetupError as err:
            self.problem.emit(str(err))
            return str(err)
        except OSError as err:
            text = f"Couldn’t read that file: {_sentence(err)}"
            self.problem.emit(text)
            return text
        plan["file"] = p.name
        plan["path"] = str(p.resolve(strict=False))
        self._setup_pending = plan
        self.setupChanged.emit()
        self._bump()
        return ""

    def _plan_setup(self, doc: dict, kind: str = "file") -> dict:
        """What loading doc would do, module by module, after checking every value. Raises SetupError. kind: a
        "file" (from anywhere), a restore "point" of this computer, or "undo" (this computer a moment ago)."""
        self._know()
        plan_mods, skipped, unknown, cmds, stay, look = [], 0, [], [], {}, {}
        due = kind == "undo" and doc["due"]         # Everglass's look wasn't on the desktop yet: still its own to do
        kept = self._glass_after(doc) if kind != "undo" or due else {}
        now = self._values_soon()
        for mid, m in doc["modules"].items():
            model = self._models.get(mid)
            # (One that waits to take over from older extensions has its own question, and brings their settings.)
            if model is None or self._statuses.get(mid, {}).get("offer"):
                unknown.append(mid)
                continue
            name, vals, settings = self._module_name(mid), now.get(mid, {}), m["settings"]
            keeps = kept.get(mid, frozenset())
            wanted, stays = {}, 0
            for key, value in (settings or {}).items():
                r = model.row(key)
                if r is None:
                    skipped += 1
                    continue
                if key in keeps:
                    stays += not restorepoints.same(vals.get(key), value)
                    continue
                try:
                    if not restorepoints.same(vals.get(key), value):        # the same as here changes nothing
                        model.check(key, value, own=kind != "file")
                except variants.ValueMismatch as err:
                    raise setupfile.SetupError(
                        f"That setup can’t be loaded: {name}’s “{r.get('title') or key}” has a value Elite can’t use. {err}") from None
                wanted[key] = value
                cmds += setupfile.new_commands(mid, key, value, vals.get(key))
            screens = {}
            for key, raw in (m.get("screens") or {}).items():       # restore points only: every screen's own value
                ad = model.adapters.get(key)
                if ad is None:
                    skipped += 1
                    continue
                try:
                    ad.check_raw(raw)
                except variants.ValueMismatch as err:
                    raise setupfile.SetupError(f"That restore point can’t be used: {name}’s “"
                                               f"{(model.row(key) or {}).get('title') or key}” has a value Elite can’t "
                                               f"use. {err}") from None
                screens[key] = raw
            # None (undo only): they couldn't be read, so they are left as they are.
            back = [] if settings is None else [k for k in self._changed_keys(mid) if k not in settings
                                                and k not in screens and not setupfile.is_state(mid, k)]
            resets = [k for k in back if k not in keeps]
            if stays := stays + len(back) - len(resets):
                stay[name] = stays
            for key in setupfile.GLASS_KEYS.get(mid, frozenset()) - keeps:
                if settings is not None and (r := model.row(key)):
                    look[mid, key] = wanted.get(key, r.get("default"))
            screens = {k: raw for k, raw in screens.items() if raw != model.adapters[k].raw()}
            writes = {k: v for k, v in wanted.items() if not restorepoints.same(vals.get(k), v)}
            try:
                # Rules between keys are checked on the whole result, so a file the module's own program would
                # refuse changes nothing.
                model.check_change(writes, resets)
            except ValueError as err:
                raise setupfile.SetupError(f"That setup can’t be loaded: {name}’s settings don’t fit "
                                           f"together. {_sentence(err)}") from None
            on = m["on"]
            now_on = bool(self._statuses.get(mid, {}).get("on"))
            turn = "" if on is None or on == now_on else ("on" if on else "off")
            plan_mods.append({"id": mid, "name": name, "writes": writes, "resets": resets, "screens": screens,
                              "turn": turn, "changes": len(writes) + len(resets) + len(screens), "settings": len(wanted)})
        lines = setupfile.lines_to_read(cmds) if kind == "file" else setupfile.command_lines(cmds)
        if lines is None:
            raise setupfile.SetupError("That setup can’t be loaded: it adds more commands than Elite can show you first.")
        glass = next((m for m in plan_mods if m["id"] == setupfile.GLASS and (m["changes"] or m["turn"])), None)
        named = [self._module_name(mid) for mid in kept
                 if mid in doc["modules"] and getattr(self._stores.get(mid), "available", False)]
        if due:
            look.update(doc["own"])
        return {"doc": doc, "kind": kind, "computer": doc["computer"], "saved": doc["saved"], "elite": doc["elite"],
                "modules": plan_mods, "skipped": skipped, "unknown": unknown, "commands": lines,
                # Settings that Everglass writes too. look: what goes there once it is at rest. stay: how many are its
                # own to work out, and not as in doc now. glass: the modules this is about, when it works them out anew
                # or they differ. again: its command has to run, though none of its own settings changes. due: also
                # when it is off now, once it is on. off: it works nothing out after this.
                "look": look, "stay": stay, "glass": named if stay or glass else [], "due": due, "off": not kept,
                "again": bool(kept) and (bool(glass and glass["turn"] == "on") or (kind == "point" and bool(stay)))}

    def _glass_after(self, doc: dict) -> dict[str, frozenset[str]]:
        """The settings of other modules that Everglass works out by itself on this computer, if it is on after
        loading doc: another computer's, or another day's, aren't to be put there."""
        here, wants = self._statuses.get(setupfile.GLASS, {}), doc["modules"].get(setupfile.GLASS) or {}
        store = self._stores.get(setupfile.GLASS)
        if not here.get("installed") or not isinstance(store, JsonStore):
            return {}
        on = here["on"] if wants.get("on") is None else wants["on"]
        return setupfile.glass_keeps(on, store.stored("targets"))

    def _setup_summary(self):
        plan = self._setup_pending
        if plan is None:
            return _null()
        when = self._when(plan["saved"])
        mods = []
        for m in plan["modules"]:
            model = self._models.get(m["id"])

            def title(key, model=model):
                r = model.row(key) if model else None
                return str((r or {}).get("title") or key)
            mods.append({"id": m["id"], "name": m["name"], "changes": m["changes"], "turn": m["turn"],
                         "set": [title(k) for k in [*m["writes"], *m["screens"]]], "reset": [title(k) for k in m["resets"]]})
        changes = sum(m["changes"] for m in plan["modules"])
        return {"file": plan["file"], "path": plan.get("path", ""), "restore": plan.get("restore", ""),
                "computer": plan["computer"], "when": when, "elite": plan["elite"],
                "modules": mods, "changes": changes, "turns": sum(1 for m in mods if m["turn"]),
                "skipped": plan["skipped"], "unknown": len(plan["unknown"]), "commands": plan["commands"],
                "glass": plan["glass"], "stay": sum(plan["stay"].values()), "stayIn": list(plan["stay"])}

    @Slot()
    def cancelSetup(self):  # noqa: N802
        if self._setup_pending is not None:
            self._setup_pending = None
            self.setupChanged.emit()
            self._bump()

    @Slot(result=str)
    def loadSetup(self):  # noqa: N802
        """Load the checked setup: the setup as it is now is kept first, for Undo. Returns "" or why not."""
        plan = self._setup_pending
        if plan is None:
            return "Pick a setup file first."
        self._setup_before = None
        try:
            # Planned again: a setting may have changed since the file was read.
            plan = dict(self._plan_setup(plan["doc"], plan["kind"]), file=plan.get("file"), path=plan.get("path"),
                        restore=plan.get("restore", ""))
        except setupfile.SetupError as err:
            return str(err)
        self._remember_setup(plan["modules"])
        errors = self._apply_plan(plan)
        self._setup_pending = None
        self.setupChanged.emit()
        self._bump()
        return errors[0] if errors else ""

    def _remember_setup(self, modules=()) -> None:
        """This computer as it is now, for undoLoadSetup, and in a file in case: with every screen's own value, which a
        plain setup file leaves out, and with what is still on its way (due, own: see _plan_setup). modules: what is
        about to be loaded, as in a plan."""
        self._keep_before(self._setup_now())
        doc = restorepoints.build(self._snapshot(), reason="asked", versions={}, updates=[], elite="")
        doc = restorepoints.parse(setupfile.dumps(doc).encode())
        for m in modules:
            if m["turn"]:       # one whose settings can't be read isn't in there, but it is turned on or off all the same
                doc["modules"].setdefault(m["id"], {"on": m["turn"] == "off", "settings": None})
        glass = self._glass
        self._setup_before = dict(doc, due=glass is not None and (glass.running or glass.waiting),
                                  own={of: v for of, v in self._late_look.items() if of not in self._overtaken})

    @Slot(result=str)
    def undoLoadSetup(self):  # noqa: N802
        """Undo for loadSetup: everything back as it was before."""
        doc = self._setup_before
        if doc is None:
            return "There’s nothing to undo."
        try:
            plan = self._plan_setup(doc, "undo")
        except setupfile.SetupError as err:
            return str(err)
        self._setup_before = None
        errors = self._apply_plan(plan)
        self._bump()
        return errors[0] if errors else ""

    @Slot(result=bool)
    def loadCanBeUndone(self):  # noqa: N802
        return self._setup_before is not None

    def _apply_plan(self, plan: dict) -> list[str]:
        errors, glass = [], self._glass
        if glass is not None and plan["off"]:
            glass.forget_whole()                    # what an earlier setup asked for
        self._same.meant()
        with self.at_once():
            for m in plan["modules"]:
                mid, model = m["id"], self._models.get(m["id"])
                if model is None:
                    continue
                late = {key for of, key in plan["look"] if of == mid}
                writes, resets = {k: v for k, v in m["writes"].items() if k not in late}, [k for k in m["resets"] if k not in late]
                errors += [f"{m['name']}: {err}" for err in model.change(writes, resets)]
                for key in [*resets, *writes]:
                    self._sync_value(mid, key)
                for key, raw in m["screens"].items():
                    try:
                        model.adapters[key].set_raw(raw)
                    except Exception as err:  # noqa: BLE001
                        errors.append(f"{m['name']}: {_sentence(err)}")
                    self._sync_value(mid, key)
                if m["turn"]:
                    err = self.setEnabled(mid, m["turn"] == "on")
                    if err:
                        errors.append(err)
        if glass is not None:
            if plan["due"] or (plan["again"] and self._statuses[setupfile.GLASS]["on"]):
                glass.put_on()
            if plan["due"] or plan["again"] or any(m["id"] == setupfile.GLASS and m["changes"] for m in plan["modules"]):
                self._overtake()
        self._wait_for_glass(plan["look"])
        return errors + self._settle()

    # ---- what was done last counts, though Everglass's command ends a moment later
    def _wait_for_glass(self, look: dict) -> None:
        """Colours and shapes of Everbar and Spawn, asked for while the command may still write its own."""
        self._late_look.update(look)
        self._overtaken -= look.keys()

    def _overtake(self) -> None:
        """Everglass has something new to put on. What was asked for before that is its own to work out again, but
        only if its command does run: it doesn't when it is turned off first, or its settings go back to what they were."""
        store = self._stores[setupfile.GLASS]
        keeps = setupfile.glass_keeps(True, store.stored("targets") if isinstance(store, JsonStore) else None)
        self._overtaken = {of for of in self._late_look if of[1] in keeps.get(of[0], ())}

    def whole_glass_look(self) -> None:
        """Everglass was turned on as it is on another computer: its look is worked out for this desktop."""
        if self._glass is not None:
            self._glass.put_on()
            self._overtake()

    def _drop_overtaken(self) -> None:
        self._late_look = {of: value for of, value in self._late_look.items() if of not in self._overtaken}
        self._overtaken = set()

    def _settle(self) -> list[str]:
        """The colours and shapes a person or a setup gave Everbar and Spawn while Everglass's command was at
        work, once it is at rest: before that, it would write its own over them. Returns what went wrong."""
        return [] if self._glass_at_work() else self._put_late_look()

    def _put_late_look(self) -> list[str]:
        look, self._late_look, self._overtaken, errors = self._late_look, {}, set(), []
        for (mid, key), value in look.items():
            model = self._models[mid]
            try:
                if restorepoints.same(model.value(key), value):
                    continue
                if restorepoints.same(value, model.row(key).get("default")):
                    model.reset(key)
                else:
                    model.set(key, value)
            except Exception as err:  # noqa: BLE001 - the rest still goes back; the first problem is said
                errors.append(f"{self._module_name(mid)}: {_sentence(err)}")
            self._sync_value(mid, key)
        return errors

    def _keep_before(self, doc: dict) -> None:
        """A copy of the setup as it was, in Elite's state folder (the newest five are kept)."""
        if self._demo:
            return
        try:
            folder = self._state_dir / "setups"
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            stamp = GLib.DateTime.new_now_utc().format("%Y%m%dT%H%M%SZ")
            self._write_setup(self._unique(folder / f"before-load-{stamp}{setupfile.SUFFIX}"), doc)
            old = sorted(p for p in folder.glob("before-load-*" + setupfile.SUFFIX) if not p.is_symlink())
            for p in old[:-5]:
                p.unlink(missing_ok=True)
        except OSError as err:
            log.warning("couldn't keep the setup before loading: %s", err)

    # ------------------------------------------------------------------ links, log out, clipboard
    def _allowed_links(self) -> set[str]:
        pages = {m.homepage for m in self._mods if m.homepage}
        return {RELEASES, WEBSITE, ISSUES} | pages | {whatsnew.releases_page(p) for p in pages}

    @Slot(str, result=str)
    def openLink(self, url):  # noqa: N802
        """Open a link in the browser: only https, and only the project and module pages Elite knows."""
        if not isinstance(url, str) or not url.startswith("https://") or url not in self._allowed_links():
            return "Elite only opens its own project pages."
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
        except GLib.Error as err:
            return _sentence(err)
        return ""

    @Slot()
    def logOut(self):  # noqa: N802
        """GNOME's own log out dialog (it asks before anything closes). When GNOME can't be asked, a
        sentence says where to log out instead: the button never just does nothing."""
        if self._demo:
            return

        def failed(err):
            log.warning("log out: %s", err.message)
            self.problem.emit(LOG_OUT_FAILED)

        def on_reply(conn, res):
            try:
                conn.call_finish(res)
            except GLib.Error as err:
                failed(err)

        def on_bus(_src, res):
            try:
                conn = Gio.bus_get_finish(res)
            except GLib.Error as err:
                failed(err)
                return
            conn.call("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager", "Logout",
                      GLib.Variant("(u)", (0,)), None, Gio.DBusCallFlags.NONE, -1, None, on_reply)
        Gio.bus_get(Gio.BusType.SESSION, None, on_bus)

    @Slot(str)
    def copyText(self, text):  # noqa: N802
        from PySide6.QtGui import QGuiApplication
        if isinstance(text, str) and QGuiApplication.instance() is not None:
            QGuiApplication.clipboard().setText(text[:64 * 1024])

    # ------------------------------------------------------------------ pages and screen readers
    def set_quiet_pages(self, quiet) -> None:
        """native.a11y.QuietPages, which keeps a screen reader's queue clear of pages made out of sight."""
        self._quiet = quiet

    @Slot()
    def giveBackMemory(self):  # noqa: N802
        """App.qml, while idle after start-up and after a long page is let go: freed memory goes back to
        the system instead of staying with the app."""
        from ..native.memory import give_back
        give_back()

    @Slot(result=bool)
    def preparePages(self):  # noqa: N802
        """App.qml, before it makes or shows a page. True while a screen reader (or another assistive
        tool) is on: App.qml then makes pages ahead of time more slowly, so the app never keeps it waiting."""
        if self._quiet is not None:
            self._quiet.prepare()
        from PySide6.QtGui import QAccessible
        return bool(QAccessible.isActive())
