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
- No shell and no network: links open through GIO with an allow list, and only https.
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import os
import re
import stat
import threading
from pathlib import Path

from gi.repository import Gio, GLib
from PySide6.QtCore import Property, QObject, Signal, Slot

try:
    from PySide6.QtQml import QJSValue as _QJSValue
except ImportError:  # the bridge without Qt Quick (tests of the data alone)
    _QJSValue = None

from .. import __version__ as APP_VERSION
from ..backends.store import JsonStore, UnavailableStore, open_store
from ..registry import DATA_DIR, load_presentation
from . import notices, setupfile, variants
from .modules import ModuleModel, Screens, load_generated, normalize_version, screen_ids

log = logging.getLogger("elite.bridge")

ICON_NAME = re.compile(r"^[A-Za-z0-9_.+-]+$")
MAX_KNOWN_ICONS = 200
SHELL_BUS = ("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions")
# Mutter's screens, read only: Dash to Panel keys its per-screen settings by them.
DISPLAY_BUS = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
DISPLAY_STATE = "(ua((ssss)a(siiddada{sv})a{sv})a(iiduba(ssss)a{sv})a{sv})"
RELEASES = "https://github.com/djshiye/Elite/releases"
WEBSITE = "https://github.com/djshiye/Elite"
ISSUES = "https://github.com/djshiye/Elite/issues"
LICENCE_NAME = "Apache License 2.0"
# Elite's licence text, for About: install.py puts it beside the app's data; a source tree has its own.
LICENCE_FILES = (DATA_DIR / "LICENSE", Path(__file__).resolve().parents[3] / "LICENSE")
MAX_LICENCE = 64 * 1024
LOG_OUT_FAILED = "Elite couldn’t log you out. Use Log Out in the system menu."


STALE_CHECK_US = 3600 * 1_000_000     # an update check older than an hour is made again when Updates opens


def _sentence(err) -> str:
    """An exception as a sentence: GLib errors keep their message, others their text, with a full stop."""
    text = getattr(err, "message", None) or str(err) or "It stopped with an error."
    text = text.strip()
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?", "…")) else text + "."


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


def _state_dir() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return (Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "state") / "elite"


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
    valueChanged = Signal(str, str)       # module id, key
    setupChanged = Signal()               # a setup file was picked, loaded or put away

    def __init__(self, modules, shell, updater, problems=(), *, demo: bool = False, gnome_major: str = "",
                 state_dir: Path | None = None, icons=None, bus=None, parent=None):
        super().__init__(parent)
        # The app's own session bus connection (Gio.Application's), or None (tests, demo, no bus).
        self._bus = bus if not demo else None
        self._screens = Screens(self._read_screens_now())
        self._screens_sub = 0
        self._icons = icons               # bridge.icons.IconTheme, or None: no theme icons (tests)
        if icons is not None:
            icons.changed.connect(self.iconsChanged)
        self._mods = list(modules)
        self._by_id = {m.id: m for m in self._mods}
        self.shell, self.updater, self._demo = shell, updater, bool(demo)
        self._problems = [str(p) for p in problems][:10]
        self._revision = 0
        self._gnome = gnome_major
        self._distro = os_family()
        self._state_dir = state_dir or _state_dir()
        self._statuses: dict[str, dict] = {}
        self._status_objs: dict = {}
        self._stores: dict = {}
        self._models: dict[str, ModuleModel] = {}
        self._values: dict[str, dict] = {}
        self._qml_modules: list[dict] = []
        self._update = {"method": "", "installed": self._installed_version(), "update_available": None,
                        "available": "", "command": "", "message": "", "what": "", "have": "", "many": False,
                        "modules": []}
        self._update_phase, self._update_error, self._checked_dt = "idle", "", None
        self._takeover_entries: list[dict] = []
        self._takeover_busy: set[str] = set()
        self._installing: set[str] = set()     # modules being installed from extensions.gnome.org now
        self._switching: dict[str, bool] = {}  # modules whose service is being turned on (True) or off now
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
        self._shell_conn = None
        self._quiet = None                # native.a11y.QuietPages (set by the app), or None
        self._chooser = None              # native.portal.FileChooser, made on first use
        self._setup_pending: dict | None = None     # a checked setup file, waiting for Load
        self._setup_before: dict | None = None      # the setup as it was before the last load (Undo)
        self._setup_busy = False

        self._refresh_statuses_now()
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

    # ------------------------------------------------------------------ start-up
    def start(self) -> None:
        """After the window is up: the update check, GNOME Shell's version and extensions, the reminder."""
        if self._problems:
            for p in self._problems[:3]:
                self.message.emit(f"Skipped a module: {p}")
        self._fetch_shell_info()
        self._check_login_glass()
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
        if hasattr(store, "connect"):
            store.connect("changed", lambda _s, key, mid=mid: self._on_store_changed(mid, key))
            store.connect("problem", lambda _s, msg: self.message.emit(str(msg)))
            with contextlib.suppress(TypeError):
                store.connect("availability", lambda s, ok, mid=mid: self._relayout(mid, s, ok))

    def _relayout(self, mid: str, store, available: bool) -> None:
        """A settings file became readable, or stopped being so, while the app is open."""
        if self._stores.get(mid) is not store:
            return
        if not available:
            self.message.emit(store.problem_text)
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
        self._revision += 1
        self.revisionChanged.emit()

    # ------------------------------------------------------------------ screens
    # Dash to Panel's per-screen rows show the primary screen's value, so the bridge knows the
    # screens before the first page shows (one short call to Mutter), and again when they change.
    def _read_screens_now(self) -> list:
        if self._bus is None:
            return []
        name, path, iface = DISPLAY_BUS
        try:
            reply = self._bus.call_sync(name, path, iface, "GetCurrentState", None, GLib.VariantType.new(DISPLAY_STATE),
                                        Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        except GLib.Error as err:
            log.info("no screens from GNOME: %s", err.message)
            return []
        return screen_ids(reply.get_child_value(2).unpack())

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
        row = model.row_for_source(key) if model else None
        if row is None:
            return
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
        self.valueChanged.emit(mid, key)
        self.valuesChanged.emit()
        self._bump()

    def _model(self, mid: str) -> ModuleModel | None:
        return self._models.get(mid)

    # ------------------------------------------------------------------ statuses
    def refresh_statuses(self) -> None:
        """Soon, once: GNOME Shell sends a burst of changes when it loads extensions."""
        if not self._refresh_source:
            self._refresh_source = GLib.timeout_add(60, self._refresh_statuses_idle)

    def _refresh_statuses_idle(self):
        self._refresh_source = 0
        self._refresh_statuses_now()
        return GLib.SOURCE_REMOVE

    def _refresh_statuses_now(self) -> None:
        from ..backends.shell import Status
        out, objs = {}, {}
        for m in self._mods:
            try:
                st = self.shell.module_status(m)
            except Exception as err:  # noqa: BLE001 - a broken module must not take the window down
                st = Status(installed=False, state="unknown", detail=_sentence(err))
            objs[m.id] = st
            if m.id in self._switching:        # as asked, until systemctl answers
                want = self._switching[m.id]
                st = Status(on=want, installed=True, state="on" if want else "off", version=st.version,
                            detail="")
            out[m.id] = {"state": st.state, "on": bool(st.on), "detail": st.detail or "",
                         "version": normalize_version(st.version or "", m.version_variants, self._gnome),
                         "ownCopy": bool(getattr(st, "own_copy", False)), "installed": bool(st.installed),
                         "canInstall": bool(getattr(st, "can_install", False)), "installing": m.id in self._installing}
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

    takeover = Property("QVariantList", lambda self: [[e["module_id"], str(e.get("version") or "")]
                                                       for e in self._takeover_entries], notify=takeoverChanged)
    takeoverEntries = Property("QVariantList", lambda self: self._takeover_rows(), notify=takeoverChanged)
    takeoverSeen = Property(bool, lambda self: self._takeover_seen, notify=takeoverChanged)
    takeoverSummary = Property(str, lambda self: notices.summary(self._takeover_entries), notify=takeoverChanged)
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
        self._sync_value(mid, key)
        return ""

    @Slot(str, "QVariant", result=str)
    def setMany(self, mid, pairs):  # noqa: N802
        """Several keys of a module in one change set, [[key, value], ...]: a menu's two lists, which
        Dash to Panel shows only while they have the same length, so a reader never sees one alone."""
        model = self._model(mid)
        if model is None:
            return "That module isn’t installed."
        try:
            pairs = from_qml(pairs)
            if not isinstance(pairs, list) or not pairs or not all(
                    isinstance(p, list) and len(p) == 2 and isinstance(p[0], str) for p in pairs):
                return "Nothing to save."
            model.set_many([(k, v) for k, v in pairs])
        except variants.ValueMismatch as err:
            return str(err)
        except (ValueError, OSError, GLib.Error, TypeError, OverflowError) as err:
            return _sentence(err)
        except Exception as err:  # noqa: BLE001 - a sentence for the page, never an exception into Qt
            log.exception("setting %s failed", mid)
            return _sentence(err)
        for k, _v in pairs:
            self._sync_value(mid, k)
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
            model.reset_many(keys)
        except variants.ValueMismatch as err:
            return str(err)
        except (ValueError, OSError, GLib.Error, KeyError) as err:
            return _sentence(err)
        except Exception as err:  # noqa: BLE001
            log.exception("resetting %s failed", mid)
            return _sentence(err)
        for k in keys:
            self._sync_value(mid, k)
        return ""

    @Slot(str, result=bool)
    def hasProgram(self, word):  # noqa: N802
        """Whether a menu command's program is installed, looked up on the PATH as Dash to Panel looks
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
        self._sync_value(mid, key)
        return ""

    def _changed_keys(self, mid: str) -> list[str]:
        model = self._models.get(mid)
        if model is None:
            return []
        vals = self._values.get(mid, {})
        out = []
        for r in model.rows:
            v, d = vals.get(r["key"]), r.get("default")
            same = (abs(v - d) < 1e-9) if (isinstance(v, float) or isinstance(d, float)) and \
                isinstance(v, (int, float)) and isinstance(d, (int, float)) else v == d
            if not same:
                out.append(r["key"])
        return out

    @Slot(str, result="QVariantMap")
    def resetModule(self, mid):  # noqa: N802
        """Every changed setting of a module back to Elite's default. Returns {"saved": what they were,
        for Undo, "error": "" or the first setting that couldn't go back, and why}."""
        model = self._model(mid)
        if model is None:
            return {"saved": {}, "error": "That module isn’t installed."}
        saved, failed = {}, []
        titles = {r["key"]: r.get("title") or r["key"] for r in model.rows}
        keys = self._changed_keys(mid)
        for key in keys:
            saved[key] = self._values.get(mid, {}).get(key)
        if isinstance(model.store, JsonStore):
            # One write: the module's program checks some keys against each other (Wheelguard's hold
            # must stay under its lock), and only the whole set of defaults is sure to pass.
            try:
                model.reset_many(keys)
            except Exception as err:  # noqa: BLE001 - said on the page, never raised into Qt
                failed.append(_sentence(err))
            for key in keys:
                self._sync_value(mid, key)
            return {"saved": saved, "error": failed[0] if failed else ""}
        for key in keys:
            try:
                model.reset(key)
            except Exception as err:  # noqa: BLE001 - the others still reset; the first problem is said
                failed.append(f"{titles.get(key, key)}: {_sentence(err)}")
            self._sync_value(mid, key)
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
        self._sync_value(mid, key)
        return ""

    # ------------------------------------------------------------------ on and off, full settings
    @Slot(str, bool, result=str)
    def setEnabled(self, mid, on):  # noqa: N802
        m = self._by_id.get(mid)
        if m is None:
            return "That module isn’t installed."
        if any(t.type == "systemd-user" for t in getattr(m, "toggles", ())) and not self._demo:
            # A background service starts and stops through systemctl, which can take seconds: off the UI
            # thread. Meanwhile the module shows as asked, and a failure says so and shows it as it is.
            if mid in self._switching:
                return f"{m.name} is still turning {'on' if self._switching[mid] else 'off'}. Try again in a moment."
            self._switching[mid] = bool(on)
            self._refresh_statuses_now()

            def done(result):
                self._switching.pop(mid, None)
                if isinstance(result, BaseException):
                    self.message.emit(f"Couldn’t turn {m.name} {'on' if on else 'off'}: {_sentence(result)}")
                self._refresh_statuses_now()
            self._in_background(lambda: self.shell.set_module(m, bool(on)), done)
            return ""
        try:
            self.shell.set_module(m, bool(on))
        except Exception as err:  # noqa: BLE001 - said on the page
            self._refresh_statuses_now()
            return f"Couldn’t turn {m.name} {'on' if on else 'off'}: {_sentence(err)}"
        self._refresh_statuses_now()
        return ""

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
        self._refresh_statuses_now()

        def done(result):
            self._installing.discard(mid)
            if isinstance(result, BaseException):
                self.message.emit(f"{m.name} wasn’t installed. {_sentence(result)}")
            elif result:
                self.message.emit(list(result)[-1])
            # Nothing at all after Cancel in GNOME's dialog: the person chose that, and the page still offers Install.
            self._refresh_statuses_now()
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
        if self._update_phase in ("checking", "installing"):
            return
        at = self._checked_dt
        if at is not None and GLib.DateTime.new_now_local().difference(at) < STALE_CHECK_US:
            return
        self.checkUpdates()

    def _checked_when(self) -> str:
        """When the last check was, in words: "today at 9:41", "yesterday at 21:05", "on 9 December at 9:41"."""
        at = self._checked_dt
        if at is None:
            return ""
        now, clock = GLib.DateTime.new_now_local(), self._clock(at)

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
        self._update_phase, self._update_error = "installing", ""
        self.updateChanged.emit()
        self._bump()
        self.updater.install()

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
                "message": message, "what": f"{items[0][0]} {items[0][1]}" if one else "",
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
            if error:
                self._update_phase, self._update_error = "failed", str(error)
            else:
                self._update_phase, self._update_error = "installed", ""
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
        self._takeover_entries = [e for e in notices.merge_entries(unseen, restorable) if e["module_id"] in self._by_id]
        self._takeover_seen = not any(e["module_id"] in self._by_id for e in unseen if isinstance(e, dict))
        self.takeoverChanged.emit()

    def _takeover_rows(self) -> list[dict]:
        out = []
        for e in self._takeover_entries:
            mid = e["module_id"]
            out.append({"id": mid, "name": self._module_name(mid), "yours": str(e.get("version") or ""),
                        "elite": str(e.get("elite_version") or ""), "versions": notices.versions_text(e),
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
                self.message.emit(_sentence(result))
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
        m = self._by_id.get(mid)
        if m is None or not hasattr(self.shell, "put_back_own_copy"):
            return "That can’t be put back here."

        def text(msgs):
            self._put_back[mid] = True
            return (list(msgs or []) or [None])[0] or f"Your own copy of {m.name} is back from your next login"
        return self._takeover_action(mid, lambda: self.shell.put_back_own_copy(m), text)

    @Slot(str, result=str)
    def useEliteCopy(self, mid):  # noqa: N802
        """Elite's copy again instead of the person's own (their copy goes to the backup folder)."""
        m = self._by_id.get(mid)
        if m is None or not hasattr(self.shell, "use_elite_copy"):
            return "That can’t be changed here."

        def text(_msgs):
            self._put_back.pop(mid, None)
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
            GLib.idle_add(lambda: done(result) and False)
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
            self._bump()                        # the card says how it went: "Turned back on" stays until Done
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

    # ------------------------------------------------------------------ your setup in a file
    # Save your setup on one computer, load it on another: every setting you changed in Elite and
    # which modules are on (bridge/setupfile.py). GNOME's own file chooser picks the file (through
    # the desktop portal); a file is checked whole before any of it is written, the sheet says what
    # it will change, and the setup as it was is kept for Undo (and on disk, in case).
    def _setup_now(self) -> dict:
        mods = {}
        for m in self._mods:
            if m.id not in self._models:
                continue
            vals = self._values.get(m.id, {})
            settings = {k: vals.get(k) for k in self._changed_keys(m.id) if not setupfile.is_state(m.id, k)}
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
        """Written whole or not at all; never through a link the file name points at."""
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(setupfile.dumps(doc))
                f.flush()
                os.fsync(f.fileno())
            if path.is_symlink():
                raise OSError("That name is a link to another file. Pick another name.")
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @Slot()
    def saveSetup(self):  # noqa: N802
        """Ask where to save (GNOME's file chooser), then save the setup there."""
        name = setupfile.file_name(self._setup_now()["computer"])

        def done(path, error):
            if error and error != "no-portal":
                self.message.emit(error)
                return
            if path is None and not error:
                return                                      # the person cancelled
            target = Path(path) if path else self._unique(self._setup_folder() / name)
            if target.suffix != setupfile.SUFFIX and not target.exists():
                target = target.with_name(target.name + setupfile.SUFFIX)
            try:
                self._write_setup(target, self._setup_now())     # as it is now, not when the chooser opened
            except OSError as err:
                self.message.emit(f"Couldn’t save your setup: {_sentence(err)}")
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
                self.message.emit(error)
                return
            if path is None and not error:
                return
            if path is None:
                path = self._newest_setup()
                if path is None:
                    self.message.emit("Elite couldn’t open the file chooser. Put the setup file in your "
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
            self.message.emit(str(err))
            return str(err)
        except OSError as err:
            text = f"Couldn’t read that file: {_sentence(err)}"
            self.message.emit(text)
            return text
        plan["file"] = p.name
        plan["path"] = str(p.resolve(strict=False))
        self._setup_pending = plan
        self.setupChanged.emit()
        self._bump()
        return ""

    def _plan_setup(self, doc: dict) -> dict:
        """What loading doc would do, module by module, after checking every value. Raises SetupError."""
        plan_mods, skipped, unknown, cmds = [], 0, [], []
        for mid, m in doc["modules"].items():
            model = self._models.get(mid)
            if model is None:
                unknown.append(mid)
                continue
            name = self._module_name(mid)
            vals = self._values.get(mid, {})
            wanted = {}
            for key, value in m["settings"].items():
                r = model.row(key)
                if r is None:
                    skipped += 1
                    continue
                try:
                    model.check(key, value)
                except variants.ValueMismatch as err:
                    raise setupfile.SetupError(
                        f"That setup can’t be loaded: {name}’s “{r.get('title') or key}” has a value Elite can’t use. {err}") from None
                wanted[key] = value
                cmds += setupfile.new_commands(mid, key, value, vals.get(key))
            resets = [k for k in self._changed_keys(mid) if k not in wanted and not setupfile.is_state(mid, k)]
            writes = {k: v for k, v in wanted.items() if not self._same(vals.get(k), v)}
            if isinstance(model.store, JsonStore) and (writes or resets):
                # Rules between keys (Wheelguard's hold under its lock) are checked on the whole result, so a
                # file the program would refuse changes nothing.
                try:
                    model.store.check_change(list(writes.items()), resets)
                except ValueError as err:
                    raise setupfile.SetupError(f"That setup can’t be loaded: {name}’s settings don’t fit "
                                               f"together. {_sentence(err)}") from None
            on = m["on"]
            now_on = bool(self._statuses.get(mid, {}).get("on"))
            turn = "" if on is None or on == now_on else ("on" if on else "off")
            plan_mods.append({"id": mid, "name": name, "writes": writes, "resets": resets, "turn": turn,
                              "changes": len(writes) + len(resets), "settings": len(wanted)})
        return {"doc": doc, "computer": doc["computer"], "saved": doc["saved"], "elite": doc["elite"], "modules": plan_mods,
                "skipped": skipped, "unknown": unknown, "commands": list(dict.fromkeys(cmds))[:12]}

    @staticmethod
    def _same(a, b) -> bool:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            return abs(a - b) < 1e-9
        return a == b

    def _setup_summary(self):
        plan = self._setup_pending
        if plan is None:
            return _null()
        when = ""
        dt = setupfile.saved_at(plan["saved"])
        if dt is not None:
            local = GLib.DateTime.new_from_unix_local(int(dt.timestamp()))
            when = f"{local.format('%-d %B %Y')} at {self._clock(local)}"
        mods = []
        for m in plan["modules"]:
            model = self._models.get(m["id"])

            def title(key, model=model):
                r = model.row(key) if model else None
                return str((r or {}).get("title") or key)
            mods.append({"id": m["id"], "name": m["name"], "changes": m["changes"], "turn": m["turn"],
                         "set": [title(k) for k in m["writes"]], "reset": [title(k) for k in m["resets"]]})
        changes = sum(m["changes"] for m in plan["modules"])
        return {"file": plan["file"], "path": plan.get("path", ""), "computer": plan["computer"], "when": when, "elite": plan["elite"],
                "modules": mods, "changes": changes, "turns": sum(1 for m in mods if m["turn"]),
                "skipped": plan["skipped"], "unknown": len(plan["unknown"]), "commands": plan["commands"]}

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
        try:
            # Planned again: a setting may have changed since the file was read.
            plan = dict(self._plan_setup(plan["doc"]), file=plan.get("file"), path=plan.get("path"))
        except setupfile.SetupError as err:
            return str(err)
        before = self._setup_now()
        self._keep_before(before)
        errors = self._apply_plan(plan)
        self._setup_before = setupfile.parse(setupfile.dumps(before).encode())
        self._setup_pending = None
        self.setupChanged.emit()
        self._bump()
        return errors[0] if errors else ""

    @Slot(result=str)
    def undoLoadSetup(self):  # noqa: N802
        """Undo for loadSetup: everything back as it was before."""
        doc = self._setup_before
        if doc is None:
            return "There’s nothing to undo."
        try:
            plan = self._plan_setup(doc)
        except setupfile.SetupError as err:
            return str(err)
        self._setup_before = None
        errors = self._apply_plan(plan)
        self._bump()
        return errors[0] if errors else ""

    def _apply_plan(self, plan: dict) -> list[str]:
        errors = []
        for m in plan["modules"]:
            mid, model = m["id"], self._models.get(m["id"])
            if model is None:
                continue
            if isinstance(model.store, JsonStore) and (m["resets"] or m["writes"]):
                # One write: each key on its own could break a rule between keys half-way through.
                try:
                    model.store.change([(k, model._coerce(model.row(k), v)) for k, v in m["writes"].items()],
                                       m["resets"])
                except Exception as err:  # noqa: BLE001
                    errors.append(f"{m['name']}: {_sentence(err)}")
                for key in [*m["resets"], *m["writes"]]:
                    self._sync_value(mid, key)
                m = dict(m, resets=[], writes={})
            for key in m["resets"]:
                try:
                    model.reset(key)
                except Exception as err:  # noqa: BLE001 - the rest still loads; the first problem is said
                    errors.append(f"{m['name']}: {_sentence(err)}")
                self._sync_value(mid, key)
            for key, value in m["writes"].items():
                try:
                    model.set(key, value)
                except Exception as err:  # noqa: BLE001
                    errors.append(f"{m['name']}: {_sentence(err)}")
                self._sync_value(mid, key)
            if m["turn"]:
                err = self.setEnabled(mid, m["turn"] == "on")
                if err:
                    errors.append(err)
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
        return {RELEASES, WEBSITE, ISSUES} | {m.homepage for m in self._mods if m.homepage}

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
            self.message.emit(LOG_OUT_FAILED)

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
