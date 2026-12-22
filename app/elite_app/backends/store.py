"""Where a module's settings live, behind one small interface the pages use.

- ``GSettingsStore``: GNOME Shell extensions. Reads the extension's own schema, so every
  key the extension has is editable here with its real type, range and choices, and a
  change reaches the running extension at once (it is the same dconf key).
- ``JsonStore``: modules that are apps with a JSON config file (Fedora Glass,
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
import logging
import math
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Gio, GLib, GObject

log = logging.getLogger("elite.settings")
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
        if section != "" or not eq or not schema.has_key(key):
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
    def __init__(self, schema, hidden=frozenset(), groups=(), defaults: dict | None = None):
        super().__init__()
        self.schema = schema
        self.settings = Gio.Settings.new_full(schema, None, None)
        self.hidden = hidden
        self.groups = groups
        self.defaults = dict(defaults or {})     # key -> Elite's value, where the schema's default isn't it
        self._specs: list[KeySpec] | None = None
        self.settings.connect("changed", lambda _s, key: self.emit("changed", key))

    @classmethod
    def open(cls, schema_id: str, uuid: str = "", shell_path: str | None = None, hidden=frozenset(), groups=(),
             defaults_ini: str = ""):
        schema = find_schema(schema_id, extension_schema_dirs(uuid, shell_path) if uuid else [])
        if schema is None:
            return UnavailableStore("Its settings aren't installed yet. Install or update the module to edit them here.")
        return cls(schema, hidden, groups, elite_defaults(defaults_ini, schema))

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
            title, subtitle = humanize(key), _first_sentence(summary or description)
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
        s = Gio.Settings.new_full(self.schema, None, None)
        s.delay()
        for key, v in out:
            s.set_value(key, v)
        s.apply()

    def reset_many(self, keys) -> None:
        s = Gio.Settings.new_full(self.schema, None, None)
        s.delay()
        for key in keys:
            self.reset_on(s, key)
        s.apply()

    def is_default(self, key):
        # Extensions often write a key back with the value it already had (Dash to Panel on first start,
        # its prefs window on opening): a user value equal to the default is not a change.
        if key in self.defaults:
            return self.settings.get_value(key).equal(self.defaults[key])
        user = self.settings.get_user_value(key)
        return user is None or user.equal(self.settings.get_default_value(key))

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


def _read_json(path: Path) -> dict:
    try:
        if path.stat().st_size > 4 * 1024 * 1024:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    """Written whole or not at all; a new file is for this person only."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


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
            shipped = _read_json(Path(defaults_file))
            for name, k in list(self.keys.items()):
                if name in shipped:
                    self.keys[name] = dataclasses.replace(k, default=shipped[name])
        self.lock = lock
        self.apply = tuple(apply)
        self.turns_on = tuple(turns_on)
        self.is_on = lambda: True       # whether the module is on, as the bridge knows it
        self._waits: dict = {}          # what isn't on the desktop yet: {setting: what it was before}
        self._note: Path | None = None  # and where that is kept while the module is off
        self._apply_source = 0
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
        except (OSError, ValueError) as err:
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
        if not self.available:
            raise OSError(self.problem_text)
        with _locked(self.path, self.lock):
            data = self._read()
            if not self.available:
                raise OSError(self.problem_text)
            before = dict(data)
            mutate(data)
            self._check_rules(data, {k for k in set(before) | set(data) if before.get(k) != data.get(k)})
            _write_json(self.path, data)
        self._data = data
        self._to_put_on(before)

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

    # ---- the module's own command, which puts its settings on the desktop
    # Fedora Glass's (`fedora-glass apply`) turns Fedora Glass on, which nobody asks for by changing a setting of
    # a module that is off. There a change waits, in a note on disk too, and is put on once the module is on.
    # Turning it on with nothing waiting runs nothing: the command also writes over colours and margins the
    # person may have given Dash to Panel or Spawn since.
    WHOLE = ""                          # in _waits: all of it, whatever its settings were

    def follow(self, is_on, note: Path) -> None:
        """is_on() says whether the module is on now; note is the file that remembers what waits for that."""
        if self.turns_on:
            self.is_on, self._note, self._waits = is_on, note, _read_json(note)

    def _applies(self) -> bool:
        """Whether the module's own command may run now."""
        if not self.turns_on or self.is_on():
            return True
        switch = self._data
        for name in self.turns_on:
            switch = switch.get(name) if isinstance(switch, dict) else None
        return switch is False          # off by its own settings: the command leaves it so, and does the rest

    def _to_put_on(self, before: dict) -> None:
        if self.apply and self.turns_on:
            for k in set(before) | set(self._data):
                if before.get(k) != self._data.get(k):
                    self._waits.setdefault(k, before.get(k))
        self._schedule_apply()

    def put_on_when_on(self) -> None:
        """The module is about to be turned on, and what the desktop shows isn't its look yet."""
        if self.apply and self.turns_on:
            self._waits[self.WHOLE] = None
            self._remember()

    def catch_up(self) -> None:
        """Puts on what waited, once the module is on. Called whenever a module may have gone on or off."""
        if self._waits and not self._apply_source and self._applies():
            self._schedule_apply()

    def _remember(self) -> None:
        """Keeps what waits on disk: Elite may be closed before the module is turned on."""
        if self._note is None:
            return
        try:
            if self._waits:
                self._note.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                _write_json(self._note, self._waits)
            else:
                self._note.unlink(missing_ok=True)
        except OSError as err:
            log.warning("couldn't note what waits for %s: %s", self.path.parent.name, err)

    def finish(self) -> None:
        """Elite is closing: a change made a moment ago still reaches the desktop."""
        if self._apply_source:
            GLib.source_remove(self._apply_source)
            self._run_apply(closing=True)

    def _schedule_apply(self):
        if not self.apply:
            return
        if self._apply_source:
            GLib.source_remove(self._apply_source)
        self._apply_source = GLib.timeout_add(700, self._run_apply)

    def _run_apply(self, closing: bool = False):
        self._apply_source = 0
        if self.turns_on:
            # A setting that is back to what it was has nothing to put on.
            waits = {k: was for k, was in self._waits.items() if k == self.WHOLE or self._data.get(k) != was}
            now = self._applies()
            self._waits = {} if now else waits
            self._remember()
            if not (now and waits):
                return GLib.SOURCE_REMOVE
        # Closing, nobody is left to read what it says: writing that into a closed pipe would stop it half way.
        errors = Gio.SubprocessFlags.STDERR_SILENCE if closing else Gio.SubprocessFlags.STDERR_PIPE
        try:
            proc = Gio.Subprocess.new(list(self.apply), Gio.SubprocessFlags.STDOUT_SILENCE | errors)
            if not closing:
                proc.communicate_utf8_async(None, None, self._apply_done)
        except GLib.Error as err:
            self.emit("problem", f"Couldn't apply the change: {err.message}")
        return GLib.SOURCE_REMOVE

    def _apply_done(self, proc, res):
        try:
            _ok, _out, err = proc.communicate_utf8_finish(res)
        except GLib.Error as e:
            self.emit("problem", f"Couldn't apply the change: {e.message}")
            return
        if proc.get_exit_status() != 0:
            line = (err or "").strip().splitlines()[-1:] or ["it stopped with an error"]
            self.emit("problem", f"Couldn't apply the change: {line[0][:200]}")


def open_store(module, shell_path: str | None = None) -> Store:
    s = module.settings
    if s.backend == "gsettings":
        return GSettingsStore.open(s.schema, module.uuid, shell_path, s.hidden, s.groups,
                                   getattr(module, "defaults_ini", ""))
    if s.backend == "json":
        apply = () if os.environ.get("ELITE_DEMO") == "1" else s.apply  # demo: never touch the desktop
        rel = s.path[len("~/.config/"):] if s.path.startswith("~/.config/") else None
        shipped = next((src for src, dest in module.default_files if dest == rel), None)
        return JsonStore(s.path, s.keys, s.lock, apply, s.hidden, shipped, s.rules, s.turns_on)
    return UnavailableStore("")
