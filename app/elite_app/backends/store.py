"""Where a module's settings live, behind one small interface the pages use.

- ``GSettingsStore``: GNOME Shell extensions. Reads the extension's own schema, so every
  key the extension has is editable here with its real type, range and choices, and a
  change reaches the running extension at once (it is the same dconf key).
- ``JsonStore``: modules that are apps with a JSON config file (Everglass,
  Wheelguard). Writes are atomic, keep keys the app doesn't know, and optionally take the
  module's own lock file and run its "apply" command afterwards.

"Default" means the value Elite ships. For Dino's own modules Elite installs its defaults as
schema overrides, so the schema's default is Elite's. The extensions.gnome.org modules keep
their schema in their own folder, out of the override's reach: there the module's defaults.ini
says what Elite's default is, and resetting a key writes that value instead of upstream's.
"""

from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Gio, GLib, GObject

from .applier import Applier
from .files import read_json, write_json

COLOR_RE = re.compile(r"^(#[0-9A-Fa-f]{3,8}|rgba?\([^)]*\))$")
INT_TYPES = {"y": (0, 255), "n": (-2**15, 2**15 - 1), "q": (0, 2**16 - 1), "i": (-2**31, 2**31 - 1),
             "u": (0, 2**32 - 1), "x": (-2**53, 2**53), "t": (0, 2**53), "h": (-2**31, 2**31 - 1)}

# Words the auto layout writes in full (key prefixes in the big extension schemas).
PREFIX_TITLES = {
    "show": "Show and hide", "hide": "Show and hide", "trans": "Transparency", "dot": "Running indicators",
    "panel": "Panel", "appicon": "App icons", "intellihide": "Intellihide", "window": "Windows",
    "animate": "Animations", "animation": "Animations", "group": "Grouping", "hotkey": "Hotkeys",
    "hotkeys": "Hotkeys", "shortcut": "Shortcuts", "click": "Clicks", "scroll": "Scrolling",
    "preview": "Window previews", "focus": "Focus", "leftbox": "Left box", "status": "Status area",
    "tray": "Tray", "menu": "Menu", "search": "Search", "pinned": "Pinned apps", "button": "Button",
    "runner": "Runner", "power": "Power", "avatar": "Avatar", "recent": "Recent files",
    "multi": "Multiple monitors", "primary": "Primary monitor", "isolate": "Isolation",
    "stockgs": "GNOME Shell defaults", "global": "Global", "secondarymenu": "Secondary menu",
    "desktop": "Desktop", "overview": "Overview", "workspace": "Workspaces", "workspaces": "Workspaces",
    "lock": "Lock screen", "login": "Login screen", "clicklock": "Click-Lock", "glass": "Glass",
    "header": "Header bars", "terminal": "Terminal", "accessibility": "Accessibility",
}


def humanize(name: str) -> str:
    """``show-apps-icon_file`` -> ``Show apps icon file``."""
    words = re.split(r"[-_\s]+", name.strip())
    text = " ".join(w for w in words if w)
    if text.isupper():
        text = text.lower()
    return text[:1].upper() + text[1:]


@dataclass
class KeySpec:
    key: str
    kind: str              # bool int double choice string color strv variant
    title: str
    subtitle: str = ""
    type_string: str = ""
    min: float | None = None
    max: float | None = None
    step: float = 1
    digits: int = 0
    choices: tuple[tuple[str, str], ...] = ()
    group: str = ""


class Store(GObject.Object):
    """Common interface. ``changed`` fires with the key name when a value changes,
    from here or from anywhere else (the extension's own prefs, the command line)."""

    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "problem": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "availability": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),   # it became readable, or stopped being
    }

    available = True
    problem_text = ""

    def specs(self) -> list[KeySpec]:
        raise NotImplementedError

    def get(self, key: str):
        raise NotImplementedError

    def set(self, key: str, value) -> None:
        raise NotImplementedError

    def reset(self, key: str) -> None:
        raise NotImplementedError

    def is_default(self, key: str) -> bool:
        raise NotImplementedError

    def is_stored(self, key: str) -> bool:
        """Whether a value was ever written for the key; False where only the default says something."""
        return True

    def changed_keys(self) -> list[str]:
        return [s.key for s in self.specs() if not self.is_default(s.key)]


class UnavailableStore(Store):
    def __init__(self, reason: str):
        super().__init__()
        self.available = False
        self.problem_text = reason

    def specs(self):
        return []

    def changed_keys(self):
        return []


# ---------------------------------------------------------------- GSettings
def extension_schema_dirs(uuid: str, shell_path: str | None = None) -> list[Path]:
    dirs: list[Path] = []
    if shell_path:
        dirs.append(Path(shell_path) / "schemas")
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    dirs.append(Path(data_home) / "gnome-shell/extensions" / uuid / "schemas")
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(Path(d) / "gnome-shell/extensions" / uuid / "schemas")
    extra = os.environ.get("ELITE_SCHEMA_DIR")
    if extra:
        dirs.append(Path(extra))
    seen, out = set(), []
    for d in dirs:
        if d not in seen and (d / "gschemas.compiled").is_file():
            seen.add(d)
            out.append(d)
    return out


def find_schema(schema_id: str, dirs: list[Path]):
    default = Gio.SettingsSchemaSource.get_default()
    for d in dirs:
        try:
            src = Gio.SettingsSchemaSource.new_from_directory(str(d), default, False)
        except GLib.Error:
            continue
        schema = src.lookup(schema_id, False)
        if schema:
            return schema
    return default.lookup(schema_id, True) if default else None


class PartedSchema:
    """An extension's settings kept in several schemas, as one: its own keys, and those of each part under
    "part.key" (Everbar's "desktop-tweaks.panel-size"). Has what Elite uses of a Gio.SettingsSchema."""

    def __init__(self, schema, parts: dict):
        self.schema, self.parts = schema, parts

    def of(self, key: str):
        """(the schema that holds the key, its name there)."""
        part, dot, name = key.partition(".")
        return (self.parts[part], name) if dot and part in self.parts else (self.schema, key)

    def get_path(self):
        return self.schema.get_path()

    def has_key(self, key: str) -> bool:
        schema, name = self.of(key)
        return "." not in name and schema.has_key(name)

    def get_key(self, key: str):
        schema, name = self.of(key)
        return schema.get_key(name)

    def list_keys(self) -> list[str]:
        return self.schema.list_keys() + [f"{part}.{k}" for part, s in self.parts.items() for k in s.list_keys()]


class PartedSettings:
    """The Gio.Settings of each of a PartedSchema's schemas, as one."""

    def __init__(self, schema: PartedSchema):
        self._schema = schema
        self._main = Gio.Settings.new_full(schema.schema, None, None)
        self._parts = {name: Gio.Settings.new_full(s, None, None) for name, s in schema.parts.items()}

    def _of(self, key: str):
        part, dot, name = key.partition(".")
        return (self._parts[part], name) if dot and part in self._parts else (self._main, key)

    def _all(self):
        return (self._main, *self._parts.values())

    def connect(self, signal: str, callback) -> None:
        if signal != "changed":
            raise ValueError(signal)
        self._main.connect(signal, callback)
        for part, s in self._parts.items():
            s.connect(signal, lambda s, key, part=part: callback(s, f"{part}.{key}"))

    def delay(self) -> None:
        for s in self._all():
            s.delay()

    def apply(self) -> None:
        for s in self._all():
            s.apply()

    def get_value(self, key):
        s, name = self._of(key)
        return s.get_value(name)

    def get_user_value(self, key):
        s, name = self._of(key)
        return s.get_user_value(name)

    def get_default_value(self, key):
        s, name = self._of(key)
        return s.get_default_value(name)

    def get_string(self, key):
        s, name = self._of(key)
        return s.get_string(name)

    def set_value(self, key, value):
        s, name = self._of(key)
        return s.set_value(name, value)

    def set_string(self, key, value):
        s, name = self._of(key)
        return s.set_string(name, value)

    def set_int(self, key, value):
        s, name = self._of(key)
        return s.set_int(name, value)

    def reset(self, key) -> None:
        s, name = self._of(key)
        s.reset(name)


def new_settings(schema):
    return PartedSettings(schema) if isinstance(schema, PartedSchema) else Gio.Settings.new_full(schema, None, None)


def _first_sentence(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    dot = cut.rfind(". ")
    return cut[:dot + 1] if dot > 40 else cut.rsplit(" ", 1)[0] + "…"


def elite_defaults(ini: str, schema) -> dict[str, GLib.Variant]:
    """Elite's values for the schema's own keys from a module's defaults.ini (its root section, when the
    file's path is the schema's), only where they differ from the schema's default. A value that doesn't
    parse, or that the key's type or range refuses, is left out: the schema's default stands."""
    if not ini or schema is None or not schema.get_path():
        return {}
    try:
        text = Path(ini).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    base = next((ln[len("# path: "):].strip() for ln in text.splitlines() if ln.startswith("# path: ")), None)
    if base != schema.get_path():
        return {}
    out, section = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip("/")
            continue
        key, eq, value = line.partition("=")
        if section:
            key = f"{section}.{key}"        # a part's own key (PartedSchema); a schema by itself has none like it
        if section is None or not eq or not schema.has_key(key):
            continue
        k = schema.get_key(key)
        try:
            v = GLib.Variant.parse(k.get_value_type(), value, None, None)
        except GLib.Error:
            continue
        if k.range_check(v) and not v.equal(k.get_default_value()):
            out[key] = v
    return out


class GSettingsStore(Store):
    def __init__(self, schema, hidden=frozenset(), groups=(), defaults: dict | None = None, dirs=()):
        super().__init__()
        self.schema = schema
        self.dirs = dirs                         # where the module's schemas may be, besides GNOME's own folder
        self.settings = new_settings(schema)
        self.hidden = hidden
        self.groups = groups
        self.defaults = dict(defaults or {})     # key -> Elite's value, where the schema's default isn't it
        self._specs: list[KeySpec] | None = None
        self.settings.connect("changed", lambda _s, key: self.emit("changed", key))

    @classmethod
    def open(cls, schema_id: str, uuid: str = "", shell_path: str | None = None, hidden=frozenset(), groups=(),
             defaults_ini: str = "", parts=()):
        dirs = extension_schema_dirs(uuid, shell_path) if uuid else []
        schema = find_schema(schema_id, dirs)
        if schema is not None and parts:
            found = {p.removeprefix(schema_id + "."): find_schema(p, dirs) for p in parts}
            schema = PartedSchema(schema, {name: s for name, s in found.items() if s is not None})
        if schema is None:
            return UnavailableStore("Its settings aren't installed yet. Install or update the module to edit them here.")
        return cls(schema, hidden, groups, elite_defaults(defaults_ini, schema), dirs)

    def has_values(self, schema_id: str) -> bool:
        """Whether anything is set in another schema that the module brings (one it takes settings over from)."""
        other = find_schema(schema_id, self.dirs)
        if other is None:
            return False
        s = Gio.Settings.new_full(other, None, None)
        return any(s.get_user_value(key) is not None for key in other.list_keys())

    def default_value(self, key) -> GLib.Variant:
        """Elite's default for the key."""
        # Not `get(key) or ...`: a GLib.Variant of false, 0 or "" is falsy.
        return self.defaults[key] if key in self.defaults else self.settings.get_default_value(key)

    def reset_on(self, settings, key) -> None:
        """Puts the key back to Elite's default on `settings` (this store's, or a delayed writer on the same schema)."""
        if key in self.defaults:
            settings.set_value(key, self.defaults[key])
        else:
            settings.reset(key)

    def _deprecated(self, key: str) -> bool:
        k = self.schema.get_key(key)
        return "deprecated" in (k.get_summary() or "").lower()

    def _spec(self, key: str) -> KeySpec:
        k = self.schema.get_key(key)
        t = k.get_value_type().dup_string()
        summary = (k.get_summary() or "").strip().rstrip(".")
        description = (k.get_description() or "").strip()
        if summary and len(summary) <= 64:
            title, subtitle = summary[:1].upper() + summary[1:], _first_sentence(description)
        else:
            title, subtitle = humanize(key.rpartition(".")[2]), _first_sentence(summary or description)
        if subtitle.lower().rstrip(".") == title.lower():
            subtitle = ""
        rng = k.get_range().unpack()
        rtype, rval = rng[0], rng[1]
        spec = KeySpec(key=key, kind="variant", title=title, subtitle=subtitle, type_string=t)
        if t == "b":
            spec.kind = "bool"
        elif t in INT_TYPES:
            spec.kind = "int"
            spec.min, spec.max = INT_TYPES[t]
            if rtype == "range":
                spec.min, spec.max = rval
        elif t == "d":
            spec.kind = "double"
            spec.min, spec.max, spec.digits, spec.step = -1e9, 1e9, 2, 0.05
            if rtype == "range":
                spec.min, spec.max = rval
                span = spec.max - spec.min
                spec.step = 0.01 if span <= 2 else (0.1 if span <= 20 else 1)
                spec.digits = 2 if span <= 2 else (1 if span <= 20 else 0)
        elif t == "s" and rtype == "enum":
            spec.kind = "choice"
            spec.choices = tuple((v, humanize(v)) for v in rval)
        elif t == "s":
            default = k.get_default_value().unpack()
            spec.kind = "color" if COLOR_RE.match(default or "") else "string"
        elif t == "as":
            spec.kind = "strv"
        return spec

    def specs(self) -> list[KeySpec]:
        if self._specs is None:
            keys = [k for k in self.schema.list_keys() if k not in self.hidden and not self._deprecated(k)]
            specs = {k: self._spec(k) for k in keys}
            placed = set()
            ordered: list[KeySpec] = []
            for title, gkeys in self.groups:
                for k in gkeys:
                    if k in specs and k not in placed:
                        specs[k].group = title
                        ordered.append(specs[k])
                        placed.add(k)
            rest = sorted(k for k in keys if k not in placed)
            ordered += auto_group([specs[k] for k in rest], general="More settings" if self.groups else "General")
            # One section per title, even when curated and automatic groups share a name.
            by_title: dict[str, list[KeySpec]] = {}
            for s in ordered:
                by_title.setdefault(s.group, []).append(s)
            self._specs = [s for items in by_title.values() for s in items]
        return self._specs

    def get(self, key):
        v = self.settings.get_value(key)
        spec = next((s for s in self.specs() if s.key == key), None)
        return v if spec is None or spec.kind == "variant" else v.unpack()

    def set(self, key, value):
        t = self.schema.get_key(key).get_value_type()
        v = value if isinstance(value, GLib.Variant) else GLib.Variant(t.dup_string(), value)
        if not self.schema.get_key(key).range_check(v):
            raise ValueError("That value is out of range.")
        self.settings.set_value(key, v)

    def reset(self, key):
        self.reset_on(self.settings, key)

    def set_many(self, pairs) -> None:
        """Several keys in one change set (delay, then apply): a reader sees them change together."""
        out = []
        for key, value in pairs:
            k = self.schema.get_key(key)
            v = value if isinstance(value, GLib.Variant) else GLib.Variant(k.get_value_type().dup_string(), value)
            if not k.range_check(v):
                raise ValueError("That value is out of range.")
            out.append((key, v))
        s = new_settings(self.schema)
        s.delay()
        for key, v in out:
            s.set_value(key, v)
        s.apply()

    def reset_many(self, keys) -> None:
        s = new_settings(self.schema)
        s.delay()
        for key in keys:
            self.reset_on(s, key)
        s.apply()

    def is_default(self, key):
        # Extensions often write a key back with the value it already had (Everbar on first start,
        # its prefs window on opening): a user value equal to the default is not a change.
        if key in self.defaults:
            return self.settings.get_value(key).equal(self.defaults[key])
        user = self.settings.get_user_value(key)
        return user is None or user.equal(self.settings.get_default_value(key))

    def is_stored(self, key):
        return self.settings.get_user_value(key) is not None

    def default_text(self, key) -> str:
        return self.default_value(key).print_(False)


def auto_group(specs: list[KeySpec], min_size: int = 4, general: str = "General") -> list[KeySpec]:
    """Group keys by their first word when enough share it; the rest go in "General"."""
    counts: dict[str, int] = {}
    for s in specs:
        counts[re.split(r"[-_]", s.key)[0]] = counts.get(re.split(r"[-_]", s.key)[0], 0) + 1
    general_title, general, grouped = general, [], {}
    for s in specs:
        p = re.split(r"[-_]", s.key)[0]
        if counts[p] >= min_size and len(specs) > 12:
            s.group = PREFIX_TITLES.get(p, humanize(p))
            grouped.setdefault(s.group, []).append(s)
        else:
            s.group = general_title
            general.append(s)
    # Simple switches first in each group, then the rest, so pages scan easily.
    rank = {"bool": 0, "choice": 1, "int": 2, "double": 2, "color": 3, "string": 4, "strv": 5, "variant": 6}
    out = sorted(general, key=lambda s: rank[s.kind])
    merged: dict[str, list[KeySpec]] = {}
    for title, items in grouped.items():
        merged.setdefault(title, []).extend(items)
    for title in sorted(merged):
        out += sorted(merged[title], key=lambda s: rank[s.kind])
    return out


# ---------------------------------------------------------------- JSON file
@contextlib.contextmanager
def _locked(path: Path, enabled: bool):
    if not enabled:
        yield
        return
    fd = os.open(path.with_name(f".{path.name}.lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def config_path(path: str) -> Path:
    """``~/.config/x`` honours $XDG_CONFIG_HOME, as the module apps themselves do."""
    if path.startswith("~/.config/") and os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / path[len("~/.config/"):]
    return Path(os.path.expanduser(path))


class JsonStore(Store):
    MAX_BYTES = 4 * 1024 * 1024

    def __init__(self, path: str, keys, lock=False, apply=(), hidden=frozenset(), defaults_file: str | None = None,
                 rules=(), turns_on=()):
        super().__init__()
        self.path = config_path(path)
        self.keys = {k.key: k for k in keys if k.key not in hidden}
        self.all_keys = {k.key: k for k in keys}     # hidden ones too: rules may name them
        self.rules = tuple(rules)
        # Elite's defaults for an app module are the settings file it installs (Dino's own setup);
        # the defaults in presentation.json only stand in for keys that file doesn't have.
        if defaults_file:
            shipped = read_json(Path(defaults_file))
            for name, k in list(self.keys.items()):
                if name in shipped:
                    self.keys[name] = dataclasses.replace(k, default=shipped[name])
        self.lock = lock
        self.turns_on = tuple(turns_on)
        self.is_on = lambda: True       # whether the module is on, as the bridge knows it
        self.applier = Applier(apply, lambda: self._all(self._data) if self.available else None,
                               lambda text: self.emit("problem", text))
        self.moved = False              # whether the last write changed something, which the applier now puts on
        self._data = self._read()
        self._monitor = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._monitor = Gio.File.new_for_path(str(self.path)).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self._monitor.connect("changed", self._on_file_changed)
        except (GLib.Error, OSError):
            pass

    def _read(self) -> dict:
        try:
            if self.path.is_symlink():
                raise OSError("the settings file is a link, so Elite leaves it alone")
            raw = self.path.read_bytes()[: self.MAX_BYTES + 1]
            if len(raw) > self.MAX_BYTES:
                raise OSError("the settings file is too big")
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("the settings file isn't a settings object")
            self.available, self.problem_text = True, ""
            return data
        except FileNotFoundError:
            damaged = self.path.with_name(self.path.name + ".damaged")
            if damaged.exists():
                # The module's own app found the file damaged and set it aside. Until the person repairs
                # it there, a new file from Elite would quietly replace their look with the defaults.
                self.available = False
                self.problem_text = (f"{self.path.name} was found damaged and set aside. "
                                     "Open the module's own app to repair it.")
            else:
                self.available, self.problem_text = True, ""
            return {}
        except (OSError, ValueError, RecursionError) as err:
            self.available = False
            self.problem_text = f"Elite can't read {self.path.name}: {err}. Open the module's own app to repair it."
            return {}

    def _on_file_changed(self, *_args):
        was = self.available
        old, self._data = self._data, self._read()
        if self.available != was:
            # Damaged, or repaired, by someone else while Elite is open: the page shows it now.
            self.emit("availability", self.available)
            return
        for k in self.keys:
            if old.get(k) != self._data.get(k):
                self.emit("changed", k)

    def specs(self):
        out = []
        for k in self.keys.values():
            kind = {"choice": "choice", "bool": "bool", "int": "int", "double": "double",
                    "string": "string", "color": "color"}[k.type]
            s = KeySpec(key=k.key, kind=kind, title=k.title, subtitle=k.subtitle, choices=k.choices,
                        group=k.group or "General")
            if kind == "int":
                s.min = k.min if k.min is not None else -2**31
                s.max = k.max if k.max is not None else 2**31 - 1
                s.step = k.step or 1
            elif kind == "double":
                s.min = k.min if k.min is not None else 0.0
                s.max = k.max if k.max is not None else 1.0
                s.step = k.step or 0.05
                s.digits = max(0, -int(math.floor(math.log10(s.step)))) if s.step < 1 else 0
            out.append(s)
        return out

    def get(self, key):
        v = self._data.get(key)
        return self.keys[key].default if v is None else v

    def stored(self, name: str):
        """What the settings file holds under a name Elite shows no setting for."""
        return self._data.get(name)

    def _write(self, mutate):
        self.moved = False
        if not self.available:
            raise OSError(self.problem_text)
        with _locked(self.path, self.lock):
            data = self._read()
            if not self.available:
                raise OSError(self.problem_text)
            before = dict(data)
            mutate(data)
            self._check_rules(data, {k for k in set(before) | set(data) if before.get(k) != data.get(k)})
            write_json(self.path, data)
        self._data = data
        self.moved = self.applier.changed(self._all(before))

    def _check(self, key, value):
        k = self.keys[key]
        if k.type == "bool" and not isinstance(value, bool):
            raise ValueError("expected on or off")
        if k.type in ("int", "double"):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("expected a number")
            if (k.min is not None and value < k.min) or (k.max is not None and value > k.max):
                raise ValueError("That value is out of range.")
            if k.type == "int":
                value = int(value)
        if k.type == "choice" and value not in [c[0] for c in k.choices]:
            raise ValueError("not one of the choices")
        if k.type in ("string", "color") and not isinstance(value, str):
            raise ValueError("expected text")
        if k.type == "color" and value and not COLOR_RE.match(value.strip()):
            raise ValueError("That isn’t a colour.")
        return value

    def _value(self, data: dict, key: str):
        v = data.get(key)
        k = self.keys.get(key) or self.all_keys.get(key)
        return k.default if v is None and k is not None else v

    def _check_rules(self, data: dict, touched=None) -> None:
        """Refuse a change the module's own program would reject when it reads the file. With `touched`, only
        rules about a key that changes: a file someone already left breaking a rule never blocks an
        unrelated setting."""
        for r in self.rules:
            if touched is not None and r.key not in touched and getattr(r, "other", None) not in touched:
                continue
            a = self._value(data, r.key)
            if not isinstance(a, (int, float)) or isinstance(a, bool):
                continue
            if r.kind == "zero_or_from":
                ok = a == 0 or a >= r.value
            else:
                b = self._value(data, r.other)
                if not isinstance(b, (int, float)) or isinstance(b, bool):
                    continue
                ok = a < b if r.kind == "below" else a <= b
            if not ok:
                raise ValueError(r.message)

    def set(self, key, value):
        value = self._check(key, value)
        self._write(lambda d: d.__setitem__(key, value))
        self.emit("changed", key)

    def reset(self, key):
        self.reset_many([key])

    def set_many(self, pairs) -> None:
        """Several keys in one write: rules between keys see the result, never a half-way state."""
        pairs = [(key, self._check(key, value)) for key, value in pairs]
        self._write(lambda d: d.update(pairs))
        for key, _v in pairs:
            self.emit("changed", key)

    def _change(self, sets, resets):
        """The mutation for writing `sets` (checked (key, value) pairs) and putting `resets` back, together."""
        defaults = {key: self.keys[key].default for key in resets}

        def mutate(d):
            for key, default in defaults.items():
                if default is None:
                    d.pop(key, None)
                else:
                    d[key] = default
            d.update(sets)
        return mutate

    def check_change(self, pairs, resets=()) -> None:
        """Raises ValueError if change(pairs, resets) would be refused; writes nothing."""
        pairs = [(key, self._check(key, value)) for key, value in pairs]
        data = dict(self._data)
        before = dict(data)
        self._change(pairs, list(resets))(data)
        self._check_rules(data, {k for k in set(before) | set(data) if before.get(k) != data.get(k)})

    def change(self, pairs, resets=()) -> None:
        """Writes and resets in one write, as loading a setup needs: rules between keys see only the result."""
        pairs = [(key, self._check(key, value)) for key, value in pairs]
        resets = list(resets)
        self._write(self._change(pairs, resets))
        for key in [*resets, *(k for k, _v in pairs)]:
            self.emit("changed", key)

    def reset_many(self, keys) -> None:
        keys = list(keys)
        defaults = {key: self.keys[key].default for key in keys}

        def mutate(d):
            for key, default in defaults.items():
                if default is None:
                    d.pop(key, None)
                else:
                    d[key] = default
        self._write(mutate)
        for key in keys:
            self.emit("changed", key)

    def is_default(self, key):
        d = self.keys[key].default
        return key not in self._data or d is None or self._data[key] == d

    def is_stored(self, key):
        return key in self._data

    # ---- the module's own command, which puts its settings on the desktop (applier.py)
    def follow(self, is_on, starts, at_rest, note: Path) -> None:
        """is_on(): whether the module is on now. starts(): its command starts. at_rest(): it isn't running, nor about
        to. note: the file that remembers what waits for the module to be on."""
        self.is_on = is_on
        self.applier.follow(self._may_apply, starts, at_rest, note, self.path)

    def _may_apply(self) -> bool:
        if not self.available:
            return False                # the command would put its own defaults on, and save them
        if not self.turns_on or self.is_on():
            return True
        switch = self._data
        for name in self.turns_on:
            switch = switch.get(name) if isinstance(switch, dict) else None
        return switch is False          # off by its own settings: the command leaves it so, and does the rest

    def _all(self, data: dict) -> dict:
        return {key: self._value(data, key) for key in {*data, *self.all_keys}}


def open_store(module, shell_path: str | None = None) -> Store:
    s = module.settings
    if s.backend == "gsettings":
        return GSettingsStore.open(s.schema, module.uuid, shell_path, s.hidden, s.groups,
                                   getattr(module, "defaults_ini", ""), s.parts)
    if s.backend == "json":
        apply = () if os.environ.get("ELITE_DEMO") == "1" else s.apply  # demo: never touch the desktop
        rel = s.path[len("~/.config/"):] if s.path.startswith("~/.config/") else None
        shipped = next((src for src, dest in module.default_files if dest == rel), None)
        return JsonStore(s.path, s.keys, s.lock, apply, s.hidden, shipped, s.rules, s.turns_on)
    return UnavailableStore("")
