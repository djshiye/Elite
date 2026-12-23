"""Talking to GNOME Shell: its extensions D-Bus service, the org.gnome.shell keys, and extension folders.

GNOME Shell exports org.gnome.Shell.Extensions twice:
  * inside the Shell, on the bus name org.gnome.Shell at /org/gnome/Shell. Elite reads and changes extension
    state there: it answers whenever the Shell runs, needs no extra process, and has no caller allowlist;
  * as a separate D-Bus-activated helper, org.gnome.Shell.Extensions at /org/gnome/Shell/Extensions (what
    `gnome-extensions` and the Extensions app use). It forwards to the Shell, and is where preferences windows
    open, out of the Shell process. Elite uses it only for OpenExtensionPrefs. It is a GTK program, so it needs
    the session's display.

When the Shell isn't running, or doesn't know an extension yet (one installed during this session is only
picked up at the next login), ExtensionKeys edits org.gnome.shell's enabled-extensions and
disabled-extensions the same way the Shell itself does.
"""

from __future__ import annotations

import json
import os
from enum import IntEnum
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

INTERFACE = "org.gnome.Shell.Extensions"
SHELL_BUS_NAME = "org.gnome.Shell"            # the Shell itself
SHELL_PATH = "/org/gnome/Shell"
PREFS_BUS_NAME = "org.gnome.Shell.Extensions"  # the out-of-process helper that shows preferences windows
PREFS_PATH = "/org/gnome/Shell/Extensions"

SHELL_SCHEMA = "org.gnome.shell"
ENABLED_KEY = "enabled-extensions"
DISABLED_KEY = "disabled-extensions"
DISABLE_USER_KEY = "disable-user-extensions"


class ExtensionState(IntEnum):
    """GNOME Shell's ExtensionState (js/misc/extensionUtils.js, GNOME 46+ names)."""
    ACTIVE = 1
    INACTIVE = 2
    ERROR = 3
    OUT_OF_DATE = 4
    DOWNLOADING = 5
    INITIALIZED = 6
    DEACTIVATING = 7
    ACTIVATING = 8
    UNINSTALLED = 99


class ExtensionType(IntEnum):
    SYSTEM = 1
    PER_USER = 2


class ShellError(Exception):
    """GNOME Shell could not do what was asked."""


def _unpack(v):
    return v.unpack() if isinstance(v, GLib.Variant) else v


class ShellExtensions:
    """org.gnome.Shell.Extensions over D-Bus. Every call is synchronous with a timeout."""

    def __init__(self, connection: Gio.DBusConnection | None = None, timeout_ms: int = 5000):
        self._conn = connection
        self._timeout = timeout_ms

    # -- plumbing -----------------------------------------------------------------------------------------
    @property
    def connection(self) -> Gio.DBusConnection:
        if self._conn is None:
            try:
                self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error as e:
                raise ShellError(f"no session bus: {e.message}") from e
        return self._conn

    def _call(self, method: str, params: GLib.Variant | None, reply: str | None, *,
              bus_name: str = SHELL_BUS_NAME, path: str = SHELL_PATH, timeout_ms: int | None = None):
        try:
            res = self.connection.call_sync(
                bus_name, path, INTERFACE, method, params,
                GLib.VariantType.new(reply) if reply else None,
                Gio.DBusCallFlags.NONE, self._timeout if timeout_ms is None else timeout_ms, None)
        except GLib.Error as e:
            raise ShellError(f"GNOME Shell {method} failed: {e.message}") from e
        return res.unpack() if res is not None else ()

    def _has_owner(self, name: str) -> bool:
        try:
            res = self.connection.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                GLib.Variant("(s)", (name,)), GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE,
                self._timeout, None)
            return bool(res.unpack()[0])
        except (GLib.Error, ShellError):
            return False

    def available(self) -> bool:
        """True when GNOME Shell is running in this session (its extensions service can then answer)."""
        return self._has_owner(SHELL_BUS_NAME)

    def _get_property(self, name: str):
        try:
            res = self.connection.call_sync(
                SHELL_BUS_NAME, SHELL_PATH, "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", (INTERFACE, name)), GLib.VariantType.new("(v)"),
                Gio.DBusCallFlags.NONE, self._timeout, None)
        except GLib.Error as e:
            raise ShellError(f"cannot read {name}: {e.message}") from e
        return _unpack(res.unpack()[0])

    # -- API ----------------------------------------------------------------------------------------------
    def shell_version(self) -> str:
        return str(self._get_property("ShellVersion"))

    def user_extensions_enabled(self) -> bool:
        return bool(self._get_property("UserExtensionsEnabled"))

    def set_user_extensions_enabled(self, enabled: bool) -> None:
        try:
            self.connection.call_sync(
                SHELL_BUS_NAME, SHELL_PATH, "org.freedesktop.DBus.Properties", "Set",
                GLib.Variant("(ssv)", (INTERFACE, "UserExtensionsEnabled", GLib.Variant("b", enabled))),
                None, Gio.DBusCallFlags.NONE, self._timeout, None)
        except GLib.Error as e:
            raise ShellError(f"cannot change UserExtensionsEnabled: {e.message}") from e

    def list(self) -> dict[str, dict]:
        (exts,) = self._call("ListExtensions", None, "(a{sa{sv}})")
        return {uuid: _normalise(info) for uuid, info in exts.items()}

    def info(self, uuid: str) -> dict:
        """The Shell's view of one extension, or {} when it doesn't know it."""
        (info,) = self._call("GetExtensionInfo", GLib.Variant("(s)", (uuid,)), "(a{sv})")
        return _normalise(info)

    def errors(self, uuid: str) -> list[str]:
        (errs,) = self._call("GetExtensionErrors", GLib.Variant("(s)", (uuid,)), "(as)")
        return list(errs)

    def enable(self, uuid: str) -> bool:
        """False when the Shell doesn't know the extension (not installed, or installed after login)."""
        (ok,) = self._call("EnableExtension", GLib.Variant("(s)", (uuid,)), "(b)")
        return bool(ok)

    def install_remote(self, uuid: str, timeout_ms: int = 600_000) -> str:
        """Install an extension from extensions.gnome.org exactly as its website's Install button does:
        GNOME Shell downloads the version for this GNOME, asks the person to confirm, installs it in
        their home folder and keeps it updated. Returns "successful" or "cancelled". Elite itself never
        downloads extension code. The wait covers the person reading the confirmation."""
        (result,) = self._call("InstallRemoteExtension", GLib.Variant("(s)", (uuid,)), "(s)",
                               timeout_ms=timeout_ms)
        return str(result)

    def uninstall(self, uuid: str) -> bool:
        """Remove an extension from the person's home folder, as GNOME's Extensions app does. False for one that
        isn't there, or that a package brought."""
        (ok,) = self._call("UninstallExtension", GLib.Variant("(s)", (uuid,)), "(b)")
        return bool(ok)

    def disable(self, uuid: str) -> bool:
        (ok,) = self._call("DisableExtension", GLib.Variant("(s)", (uuid,)), "(b)")
        return bool(ok)

    def open_prefs(self, uuid: str, parent_window: str = "", modal: bool = False) -> None:
        """Open the extension's own preferences window. parent_window: "wayland:<handle>", "x11:<xid>" or ""."""
        opts = {"modal": GLib.Variant("b", True)} if modal else {}
        self._call("OpenExtensionPrefs", GLib.Variant("(ssa{sv})", (uuid, parent_window, opts)), None,
                   bus_name=PREFS_BUS_NAME, path=PREFS_PATH)

    def subscribe(self, callback) -> int:
        """callback(uuid: str, info: dict) whenever an extension's state changes. Needs a GLib main loop."""
        def on_signal(_conn, _sender, _path, _iface, _signal, params):
            uuid, state = params.unpack()
            callback(uuid, _normalise(state))
        return self.connection.signal_subscribe(
            SHELL_BUS_NAME, INTERFACE, "ExtensionStateChanged", SHELL_PATH, None,
            Gio.DBusSignalFlags.NONE, on_signal)

    def unsubscribe(self, handle: int) -> None:
        self.connection.signal_unsubscribe(handle)


def _normalise(info: dict) -> dict:
    """Plain Python values; numbers the Shell sends as doubles become ints where they are enums."""
    out = {k: _unpack(v) for k, v in dict(info).items()}
    for key in ("state", "type"):
        if isinstance(out.get(key), float):
            out[key] = int(out[key])
    return out


class ExtensionKeys:
    """org.gnome.shell's extension keys, edited the way GNOME Shell's ExtensionManager edits them."""

    def __init__(self, settings: Gio.Settings | None = None):
        self._settings = settings

    @property
    def settings(self) -> Gio.Settings:
        if self._settings is None:
            source = Gio.SettingsSchemaSource.get_default()
            if source is None or source.lookup(SHELL_SCHEMA, True) is None:
                raise ShellError("GNOME Shell's settings (org.gnome.shell) are not installed")
            self._settings = Gio.Settings.new(SHELL_SCHEMA)
        return self._settings

    def enabled(self) -> list[str]:
        return list(self.settings.get_strv(ENABLED_KEY))

    def disabled(self) -> list[str]:
        return list(self.settings.get_strv(DISABLED_KEY))

    def is_enabled(self, uuid: str) -> bool:
        """Listed as enabled and not overruled by disabled-extensions (which wins)."""
        return uuid in self.enabled() and uuid not in self.disabled()

    def enable(self, uuid: str) -> None:
        dis = self.disabled()
        if uuid in dis:
            self.settings.set_strv(DISABLED_KEY, [u for u in dis if u != uuid])
        en = self.enabled()
        if uuid not in en:
            self.settings.set_strv(ENABLED_KEY, en + [uuid])
        Gio.Settings.sync()

    def disable(self, uuid: str) -> None:
        en = self.enabled()
        if uuid in en:
            self.settings.set_strv(ENABLED_KEY, [u for u in en if u != uuid])
        dis = self.disabled()
        if uuid not in dis:
            self.settings.set_strv(DISABLED_KEY, dis + [uuid])
        Gio.Settings.sync()

    def user_extensions_enabled(self) -> bool:
        return not self.settings.get_boolean(DISABLE_USER_KEY)

    def set_user_extensions_enabled(self, enabled: bool) -> None:
        self.settings.set_boolean(DISABLE_USER_KEY, not enabled)
        Gio.Settings.sync()

    def writable(self) -> bool:
        return self.settings.is_writable(ENABLED_KEY) and self.settings.is_writable(DISABLED_KEY)


# -------------------------------------------------------------------------------------------------------
# Extension folders on disk
# -------------------------------------------------------------------------------------------------------

def _data_home() -> Path:
    v = os.environ.get("XDG_DATA_HOME")
    return Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "share"


def _data_dirs() -> list[Path]:
    v = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [Path(d) for d in v.split(":") if d and os.path.isabs(d)]


def user_extension_dir(uuid: str) -> Path:
    return _data_home() / "gnome-shell" / "extensions" / uuid


def system_extension_dir(uuid: str) -> Path | None:
    """The system-wide folder GNOME Shell would load for this UUID (first match in XDG_DATA_DIRS)."""
    for base in _data_dirs():
        d = base / "gnome-shell" / "extensions" / uuid
        if (d / "metadata.json").is_file():
            return d
    return None


def read_metadata(ext_dir: Path | None) -> dict:
    if ext_dir is None:
        return {}
    try:
        with (ext_dir / "metadata.json").open(encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


_CODE = (".js", ".json", ".compiled")     # what an extension can't run without, and none of it is ever empty
_MAX_FILES = 4000


def _blank(path: Path) -> bool:
    """Whether a file holds nothing: no bytes, or only zero bytes. A forced power-off can leave either
    in place of files written shortly before it."""
    with path.open("rb") as fh:
        return not fh.read(4096).strip(b"\0")


def damaged_file(ext_dir: Path, uuid: str) -> str | None:
    """The first file that keeps the extension in this folder from running, as its path in there: missing,
    empty or (metadata.json) unreadable. None when all is well, and when a file is only unreadable to us."""
    try:
        meta = json.loads((ext_dir / "metadata.json").read_text(encoding="utf-8"))
        if not isinstance(meta, dict) or meta.get("uuid") != uuid:
            return "metadata.json"
    except PermissionError:
        return None
    except (OSError, ValueError):
        return "metadata.json"
    if not (ext_dir / "extension.js").is_file():
        return "extension.js"
    seen = 0
    for base, dirs, names in os.walk(ext_dir):
        dirs.sort()
        for name in sorted(names):
            seen += 1
            if seen > _MAX_FILES:
                return None
            f = Path(base) / name
            if not name.endswith(_CODE) or not f.is_file():
                continue
            try:
                if _blank(f):
                    return str(f.relative_to(ext_dir))
            except OSError:
                continue
    return None


# In the metadata of an earlier version Elite put back (undo.py), as GNOME hands it on: its own number, and the
# one it was put back from. "version" itself then holds the second, so GNOME brings only a newer one than that.
PUT_BACK, SKIPS = "elite-version", "elite-skips"


def site_version(meta: dict) -> int | None:
    """The number extensions.gnome.org gave this copy of an extension."""
    v = meta.get(PUT_BACK) or meta.get("version")
    if isinstance(v, str) and v.isascii() and v.isdigit():
        return int(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def version_label(meta: dict) -> str | None:
    """'version-name' if the extension has one, else its integer 'version'."""
    if meta.get("version-name"):
        return str(meta["version-name"])
    v = meta.get(PUT_BACK) or meta.get("version")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v) if v is not None else None
