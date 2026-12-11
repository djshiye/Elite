"""SystemLook: GNOME's settings and Fedora Glass's tokens, read only, handed to QML.

Nothing here writes anything, starts a process or opens a socket. Files outside the app (Fedora Glass's
JSON, the wallpaper) are only looked at after a stat shows an ordinary file of a sane size, so a named pipe
or a device can never make us hang.
"""

from __future__ import annotations

import json
import math
import os
import re
import stat
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal

from elite_app.backends.store import config_path

try:
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
except (ImportError, ValueError) as _e:  # no PyGObject: run with defaults
    Gio = GLib = None
    _GI_ERROR = str(_e)
else:
    _GI_ERROR = ""

GLASS_UUID = "liquid-glass@djshiye.github.io"
DEBOUNCE_MS = 150
MAX_SETTINGS_BYTES = 1024 * 1024
MAX_TOKENS_BYTES = 256 * 1024
MAX_WALLPAPER_BYTES = 100 * 1024 * 1024

COLOUR_KEYS = frozenset(
    "window chrome view card popover dialog osd floating tooltip hover active highlight edge divider shadow "
    "fg fg_dim fg_faint accent accent_fg accent_text selection destructive success warning window_chrome".split()
)
# number key -> (lowest, highest)
NUMBER_KEYS = {
    **dict.fromkeys(("radius", "radius_small", "panel_radius", "menu_radius", "window_radius"), (0, 64)),
    **dict.fromkeys(("panel_blur", "menu_blur", "window_blur", "blur_radius"), (0, 200)),
    "frost": (0, 1),
}
BOOL_KEYS = frozenset(("dark", "blur_app_windows"))
TOKEN_COLOUR = re.compile(r"#[0-9A-Fa-f]{8}")
WALLPAPER_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}")
WALLPAPER_OPTIONS = ("none", "wallpaper", "centered", "scaled", "stretched", "zoom", "spanned")
WALLPAPER_SHADING = ("solid", "vertical", "horizontal")

BACKGROUND = "org.gnome.desktop.background"
SHELL = "org.gnome.shell"
# (schema, key, property, converter); the converter gets the unpacked value, None means "ignore it".
LOOK = [
    ("org.gnome.desktop.wm.preferences", "button-layout", "buttonLayout", lambda v: v if isinstance(v, str) else None),
    ("org.gnome.desktop.interface", "color-scheme", "dark", lambda v: v == "prefer-dark"),
    ("org.gnome.desktop.interface", "accent-color", "accentName", lambda v: v if isinstance(v, str) and v else None),
    ("org.gnome.desktop.interface", "text-scaling-factor", "textScale", lambda v: _scale(v)),
    ("org.gnome.desktop.interface", "enable-animations", "reduceMotion", lambda v: not v),
    ("org.gnome.desktop.a11y.interface", "high-contrast", "highContrast", bool),
]


def _scale(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return min(3.0, max(0.5, float(v)))


def read_json_object(path: Path, limit: int) -> tuple[dict | None, str]:
    """Read a small JSON object from an ordinary file. Returns (object, problem); both empty when missing.

    The first stat refuses pipes, devices and links to them before anything is opened. The file is then
    opened non-blocking and checked again on the open descriptor, so swapping it for a pipe in between
    cannot hang us either.
    """
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None, ""
    except OSError as e:
        return None, f"{path} could not be read ({e.strerror})"
    if not stat.S_ISREG(st.st_mode):
        return None, f"{path} is not an ordinary file, so it was skipped"
    if st.st_size > limit:
        return None, f"{path} is larger than {limit // 1024} KiB, so it was skipped"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except OSError as e:
        return None, f"{path} could not be read ({e.strerror})"
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, f"{path} is not an ordinary file, so it was skipped"
        raw = os.read(fd, limit + 1)
    except OSError as e:
        return None, f"{path} could not be read ({e.strerror})"
    finally:
        os.close(fd)
    if len(raw) > limit:
        return None, f"{path} is larger than {limit // 1024} KiB, so it was skipped"
    try:
        data = json.loads(raw)
    except ValueError:
        return None, f"{path} is not valid JSON, so it was skipped"
    if not isinstance(data, dict):
        return None, f"{path} is not a JSON object, so it was skipped"
    return data, ""


def clean_tokens(data: dict) -> dict:
    """Keep only the known keys that have the right type; clamp numbers. Everything else is dropped."""
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key in COLOUR_KEYS:
            if isinstance(value, str) and TOKEN_COLOUR.fullmatch(value):
                out[key] = value
        elif key in NUMBER_KEYS:
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                lo, hi = NUMBER_KEYS[key]
                out[key] = min(hi, max(lo, value))
        elif key in BOOL_KEYS and isinstance(value, bool):
            out[key] = value
    return out


class SystemLook(QObject):
    """Read-only view of GNOME's look and Fedora Glass's tokens, kept live."""

    changed = Signal(str)

    darkChanged = Signal()
    accentNameChanged = Signal()
    buttonLayoutChanged = Signal()
    textScaleChanged = Signal()
    reduceMotionChanged = Signal()
    highContrastChanged = Signal()
    fedoraGlassChanged = Signal()
    glassChanged = Signal()
    glassTokensChanged = Signal()
    wallpaperChanged = Signal()
    wallpaperOptionsChanged = Signal()
    wallpaperColorChanged = Signal()
    wallpaperColor2Changed = Signal()
    wallpaperShadingChanged = Signal()

    dark = Property(bool, lambda s: s._v["dark"], notify=darkChanged)
    accentName = Property(str, lambda s: s._v["accentName"], notify=accentNameChanged)
    buttonLayout = Property(str, lambda s: s._v["buttonLayout"], notify=buttonLayoutChanged)
    textScale = Property(float, lambda s: s._v["textScale"], notify=textScaleChanged)
    reduceMotion = Property(bool, lambda s: s._v["reduceMotion"], notify=reduceMotionChanged)
    highContrast = Property(bool, lambda s: s._v["highContrast"], notify=highContrastChanged)
    fedoraGlass = Property(bool, lambda s: s._v["fedoraGlass"], notify=fedoraGlassChanged)
    glass = Property(bool, lambda s: s._v["glass"], notify=glassChanged)
    glassTokens = Property("QVariant", lambda s: s._v["glassTokens"], notify=glassTokensChanged)
    wallpaper = Property(QUrl, lambda s: s._v["wallpaper"], notify=wallpaperChanged)
    wallpaperOptions = Property(str, lambda s: s._v["wallpaperOptions"], notify=wallpaperOptionsChanged)
    wallpaperColor = Property(str, lambda s: s._v["wallpaperColor"], notify=wallpaperColorChanged)
    wallpaperColor2 = Property(str, lambda s: s._v["wallpaperColor2"], notify=wallpaperColor2Changed)
    wallpaperShading = Property(str, lambda s: s._v["wallpaperShading"], notify=wallpaperShadingChanged)

    def __init__(self, config_dir: str | os.PathLike | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.notes: list[str] = []
        self._v: dict[str, Any] = {
            "dark": False, "accentName": "blue", "buttonLayout": "appmenu:close", "textScale": 1.0,
            "reduceMotion": False, "highContrast": False, "fedoraGlass": False, "glass": False,
            "glassTokens": None, "wallpaper": QUrl(), "wallpaperOptions": "zoom",
            "wallpaperColor": "#023c88", "wallpaperColor2": "#5789ca", "wallpaperShading": "solid",
        }
        # config_dir stands for $XDG_CONFIG_HOME (~/.config); tests hand in a temp folder.
        self._config = Path(config_dir) if config_dir is not None else config_path("~/.config/liquid-glass").parent
        self._glass_dir = self._config / "liquid-glass"
        self._settings: dict[str, Any] = {}
        self._monitor = None
        self._monitored: Path | None = None
        self._timer = 0

        if Gio is None:
            self._note(f"GNOME settings not read (no PyGObject: {_GI_ERROR})")
        else:
            self._connect_settings()
        for schema_id, key, prop, conv in LOOK:
            self._apply(schema_id, key, prop, conv)
        self._apply_extensions()
        self._apply_background()
        self._reload_files()
        self._rewatch()

    # ---- small helpers -------------------------------------------------------------------------

    def _note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def _set(self, name: str, value: Any) -> None:
        """Store a value and tell QML and `changed`, but only when it really differs."""
        if self._v[name] == value:
            return
        self._v[name] = value
        getattr(self, name + "Changed").emit()
        self.changed.emit(name)

    def close(self) -> None:
        """Stop following the system (also drops the pending reload and the folder watch)."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None
        for s in self._settings.values():
            s.disconnect_by_func(self._on_settings_changed)
        self._settings.clear()

    # ---- GNOME settings ------------------------------------------------------------------------

    def _connect_settings(self) -> None:
        source = Gio.SettingsSchemaSource.get_default()
        for schema_id in sorted({k[0] for k in LOOK} | {BACKGROUND, SHELL}):
            schema = source.lookup(schema_id, True) if source else None
            if schema is None:
                self._note(f"{schema_id} is not installed, so its settings were skipped")
                continue
            s = Gio.Settings.new(schema_id)
            s.connect("changed", self._on_settings_changed)
            self._settings[schema_id] = s

    def _get(self, schema_id: str, key: str) -> Any:
        s = self._settings.get(schema_id)
        if s is None:
            return None
        if not s.props.settings_schema.has_key(key):
            self._note(f"{schema_id} has no key {key}, so it was skipped")
            return None
        return s.get_value(key).unpack()

    def _apply(self, schema_id: str, key: str, prop: str, conv) -> None:
        v = self._get(schema_id, key)
        if v is None:
            return
        v = conv(v)
        if v is not None:
            self._set(prop, v)
            if prop == "dark":
                self._apply_background()
                self._reload_files()

    def _on_settings_changed(self, settings, key: str) -> None:
        schema_id = settings.props.schema_id
        for sid, k, prop, conv in LOOK:
            if (sid, k) == (schema_id, key):
                self._apply(sid, k, prop, conv)
        if schema_id == BACKGROUND:
            self._apply_background()
        elif schema_id == SHELL and key == "enabled-extensions":
            self._apply_extensions()

    def _apply_extensions(self) -> None:
        names = self._get(SHELL, "enabled-extensions")
        on = isinstance(names, list) and GLASS_UUID in names
        self._set("fedoraGlass", on)
        self._reload_files()

    # ---- Fedora Glass files --------------------------------------------------------------------

    def _reload_files(self) -> None:
        """Re-read Fedora Glass's settings.json and token file; set glass and glassTokens."""
        on = self._v["fedoraGlass"]
        blur = True  # Fedora Glass's default when the file or key is missing or unusable
        if on:
            data, problem = read_json_object(self._glass_dir / "settings.json", MAX_SETTINGS_BYTES)
            if problem:
                self._note(problem)
            if data is not None and isinstance(data.get("blur_app_windows"), bool):
                blur = data["blur_app_windows"]
        self._set("glass", on and blur)
        self._set("glassTokens", self._load_tokens() if on else None)

    def _load_tokens(self) -> dict | None:
        dark = self._v["dark"]
        path = self._glass_dir / ("tokens-dark.json" if dark else "tokens-light.json")
        if not os.path.exists(path):  # only a missing file falls back; a bad one does not
            path = self._glass_dir / "tokens.json"
            data, problem = read_json_object(path, MAX_TOKENS_BYTES)
            if data is not None and data.get("dark") is not dark:
                return None
        else:
            data, problem = read_json_object(path, MAX_TOKENS_BYTES)
        if problem:
            self._note(problem)
        if data is None:
            return None
        version = data.get("version")
        if isinstance(version, bool) or version != 1:
            self._note(f"{path} has version {version!r}, not 1, so its tokens were skipped")
            return None
        return clean_tokens(data)

    def _rewatch(self) -> None:
        """Watch liquid-glass/; until it exists, watch the config folder for it to appear."""
        if Gio is None:
            return
        want = self._glass_dir if self._glass_dir.is_dir() else self._config
        if self._monitored == want:
            return
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None
        self._monitored = None
        if not want.is_dir():
            return
        try:
            mon = Gio.File.new_for_path(str(want)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
        except GLib.Error as e:
            self._note(f"{want} could not be watched ({e.message})")
            return
        mon.connect("changed", self._on_fs_event)
        self._monitor, self._monitored = mon, want

    def _on_fs_event(self, _monitor, file, other, _event) -> None:
        if self._monitored != self._glass_dir:  # the config folder is busy; only liquid-glass matters
            names = {f.get_basename() for f in (file, other) if f is not None}
            if self._glass_dir.name not in names:
                return
        self._rewatch()
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(DEBOUNCE_MS, self._debounced)

    def _debounced(self) -> bool:
        self._timer = 0
        self._rewatch()
        self._reload_files()
        return False  # run once

    # ---- wallpaper -----------------------------------------------------------------------------

    def _apply_background(self) -> None:
        get = lambda key: self._get(BACKGROUND, key)  # noqa: E731
        if BACKGROUND in self._settings:
            options = get("picture-options")
            uri = ""
            if isinstance(options, str) and options != "none":
                uri = get("picture-uri-dark" if self._v["dark"] else "picture-uri") or ""
                if not uri and self._v["dark"]:
                    uri = get("picture-uri") or ""
            self._set("wallpaper", self._wallpaper_url(uri))
            self._set("wallpaperOptions", options if options in WALLPAPER_OPTIONS else "zoom")
            self._set("wallpaperColor", self._colour(get("primary-color"), "#023c88"))
            self._set("wallpaperColor2", self._colour(get("secondary-color"), "#5789ca"))
            shading = get("color-shading-type")
            self._set("wallpaperShading", shading if shading in WALLPAPER_SHADING else "solid")

    @staticmethod
    def _colour(value: Any, default: str) -> str:
        return value if isinstance(value, str) and WALLPAPER_COLOUR.fullmatch(value) else default

    def _wallpaper_url(self, uri: Any) -> QUrl:
        """A file:/// jpg or png that stat shows to be an ordinary file of at most 100 MiB, else QUrl()."""
        if not uri or not isinstance(uri, str):
            return QUrl()
        if not uri.startswith("file:///") or not uri.lower().endswith((".jpg", ".jpeg", ".png")):
            self._note("the wallpaper is not a local jpg or png file, so it was skipped")
            return QUrl()
        path = Gio.File.new_for_uri(uri).get_path()
        try:
            st = os.stat(path) if path else None
        except OSError:
            st = None
        if st is None or not stat.S_ISREG(st.st_mode) or st.st_size > MAX_WALLPAPER_BYTES:
            self._note("the wallpaper file is missing, not an ordinary file or over 100 MiB, so it was skipped")
            return QUrl()
        return QUrl.fromLocalFile(path)
