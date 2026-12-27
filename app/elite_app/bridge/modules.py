"""Each module as QML shows it: its card, its sections of settings, and how each setting reads and writes.

A setting row is built in three layers, later ones winning:
1. the live schema (or the JSON keys of an app module), through the backend store: key, kind, range,
   choices and the schema's own words;
2. ``presentation.generated.json``: plain-English wording, real ranges, choices and units derived at
   build time from the extension's own preferences window (tools/presentation_pass.py);
3. ``presentation.json`` "rows": Elite's hand-written wording and extras (units, percentages, special
   values, which ids a list holds).
A layer can only describe a key the live schema has, and choices only for values the key accepts.
When a layer narrows a range, the range still includes the real default and the current value: the
app never shows a value as something it isn't.

Everbar keeps its position and size per screen, as JSON text keyed by screen (``panel-positions``,
``panel-sizes``), and falls back to the deprecated ``panel-position`` and ``panel-size`` for screens it
hasn't seen. Elite shows the value Everbar uses on the primary screen, found the way Everbar
finds it (the screen's id, then its index, then the fallback); a change sets every screen and the
fallback in one write.
"""

from __future__ import annotations

import errno
import json
import logging
import math
import re
from pathlib import Path

from gi.repository import Gio, GLib

from ..backends.store import COLOR_RE, PREFIX_TITLES, GSettingsStore, JsonStore, KeySpec, humanize, new_settings
from ..registry import DATA_DIR
from . import setupfile, variants

log = logging.getLogger("elite.modules")
GENERATED = DATA_DIR / "presentation.generated.json"
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_APOS = re.compile(r"(?<=[A-Za-z])'(?=[A-Za-z])|(?<=s)'(?= )")
RANK = {"bool": 0, "choice": 1, "int": 2, "double": 2, "color": 3, "string": 4, "strv": 5, "variant": 6}
MAX_STRV = 2000
MAX_TEXT = 64 * 1024
ITEM_SOURCES = frozenset({"trayicons-known", "extensions", "apps"})
UNIT_RE = re.compile(r"^(?:%|/s|[A-Za-z ]{1,12})$")
# Richer controls a hand-written row can ask for (presentation.json "control"), and what each needs:
# "pictures": a choice drawn as small pictures, {value: sketch} from SKETCHES;
# "spot": a choice picked by clicking a spot on a small screen, {value: [column, row]} on a 3 x 3 grid;
# "presets": a number picked from a few common values, with "Custom" for any other.
SKETCHES = frozenset({
    "edge-top", "edge-bottom", "edge-left", "edge-right",
    "area-left", "area-center", "area-right",
    "style-system", "style-dark", "style-light",
    "menu-classic", "menu-grid", "pins-list", "pins-grid",
    "size-compact", "size-comfortable", "size-large",
    "avatar-round", "avatar-square",
    "search-top", "search-bottom", "search-auto",
    "icons-original", "icons-symbolic", "icons-gray",
    "tray-plain", "tray-pill",
})
MAX_PRESETS = 6


def sentence(err) -> str:
    """An exception as a sentence: GLib errors keep their message, others their text, with a full stop."""
    if isinstance(err, OSError) and err.errno in (errno.ENOSPC, errno.EDQUOT):
        return "There’s no space left on your disk."
    text = getattr(err, "message", None) or str(err) or "It stopped with an error."
    text = text.strip()
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?", "…")) else text + "."


def typeset(text):
    """Typographic apostrophes in words people read (never in values)."""
    return _APOS.sub("’", text) if isinstance(text, str) else text


def load_generated(path: Path = GENERATED) -> dict:
    """The build-time wording, or {} when it's missing or unreadable (the schema's words then show)."""
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def normalize_version(version: str, variants_: tuple = (), gnome_major: str = "") -> str:
    """"v74" reads as "74"; a commit pin reads as "Snapshot e21a9b7"; per-GNOME pins use the running GNOME."""
    v = str(version or "")
    if not v and variants_:
        table = dict(variants_)
        v = table.get(gnome_major) or variants_[-1][1]
    if re.fullmatch(r"v\d.*", v):
        v = v[1:]
    if re.fullmatch(r"[0-9a-f]{12,40}", v):
        v = "Snapshot " + v[:7]
    return v


def credit(module) -> str:
    if module.origin == "own":
        return "By Dino"
    names = [re.sub(r"\s*\(@[^)]*\)", "", a).strip() for a in module.authors if "contributors" not in a.lower()]
    names = [n for n in names if n]
    if names:
        return "By " + (names[0] if len(names) == 1 else ", ".join(names[:2])) + " and contributors"
    return "Community module"


# ---------------------------------------------------------------- grouping (the prototype's rules)
def auto_group(rows: list[dict], general: str, taken=frozenset(), named=()) -> list[dict]:
    """Group keys by their first word when enough share it; the rest go under `general`. named: [(title, keys)], the
    groups some keys belong to whatever their name says, in that order. A key ending in * stands for all that begin so."""
    def prefix(r):
        return re.split(r"[-_]", r["key"])[0]
    counts: dict[str, int] = {}
    for r in rows:
        counts[prefix(r)] = counts.get(prefix(r), 0) + 1
    gen, grouped, by_hand, left = [], {}, {}, {r["key"]: r for r in rows}
    for title, keys in named:
        for k in keys:
            for key in [x for x in left if x.startswith(k[:-1])] if k.endswith("*") else [k] if k in left else []:
                left[key]["group"] = title
                by_hand.setdefault(title, []).append(left.pop(key))
    for r in left.values():
        p = prefix(r)
        if counts[p] >= 4 and len(rows) > 12:
            title = PREFIX_TITLES.get(p, humanize(p))
            if title in taken:
                title = "More " + title.lower()
            r["group"] = title
            grouped.setdefault(title, []).append(r)
        else:
            r["group"] = general
            gen.append(r)
    out = sorted(gen, key=lambda r: RANK.get(r["kind"], 9))
    for title in sorted(grouped.keys() | by_hand.keys()):
        out += by_hand.get(title, []) + sorted(grouped.get(title, []), key=lambda r: RANK.get(r["kind"], 9))
    return out


# ---------------------------------------------------------------- values
def _plain(v):
    """A backend value as QML takes it: GVariants become plain lists and objects, or their text."""
    if isinstance(v, GLib.Variant):
        t = v.get_type_string()
        return variants.to_json(v) if variants.is_jsonable(t) else variants.to_text(v)
    if isinstance(v, tuple):
        return [_plain(x) for x in v]
    return v


def _storable(text: str) -> bool:
    """Whether settings can keep this text: no zero character, and no half of a character (JSON can hold one)."""
    try:
        return b"\x00" not in text.encode()
    except UnicodeEncodeError:
        return False


def _number(value, integral: bool):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise variants.ValueMismatch("Expected a number.")
    if integral:
        if isinstance(value, float):
            if not value.is_integer():
                raise variants.ValueMismatch("Expected a whole number.")
            value = int(value)
        return value
    return float(value)


# ---------------------------------------------------------------- screens
# Mutter's screens, read only: Everbar keys its per-screen settings by them.
DISPLAY_BUS = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
DISPLAY_STATE = "(ua((ssss)a(siiddada{sv})a{sv})a(iiduba(ssss)a{sv})a{sv})"


def screen_ids(logical_monitors) -> list[tuple[str, int, bool]]:
    """The screens GNOME shows now, as (id, index, primary), named as Everbar names them for its
    per-screen settings (panelSettings.js setMonitorsInfo): "<vendor>-<serial>"; the connector when two
    screens share that; the index when there is neither. logical_monitors: the third value of Mutter's
    org.gnome.Mutter.DisplayConfig.GetCurrentState, a(iiduba(ssss)a{sv})."""
    out: list[tuple[str, int, bool]] = []
    taken: set[str] = set()
    for i, lm in enumerate(logical_monitors if isinstance(logical_monitors, (list, tuple)) else ()):
        try:
            primary = bool(lm[4])
            connector, vendor, _product, serial = (str(x) for x in lm[5][0])
        except (IndexError, TypeError, ValueError):
            primary, connector, vendor, serial = False, "", "", ""
        sid = f"{vendor}-{serial}" if vendor and serial else str(i)
        if sid in taken:
            sid = connector if connector and connector not in taken else str(i)
        out.append((sid, i, primary))
        taken.add(sid)
    return out


def connected_screens(bus) -> list[tuple[str, int, bool]]:
    """The screens as GNOME knows them now, by one short call on `bus` (a Gio.DBusConnection, or None); []
    when it can't say."""
    if bus is None:
        return []
    name, path, iface = DISPLAY_BUS
    try:
        reply = bus.call_sync(name, path, iface, "GetCurrentState", None, GLib.VariantType.new(DISPLAY_STATE),
                              Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
    except GLib.Error as err:
        log.info("no screens from GNOME: %s", err.message)
        return []
    return screen_ids(reply.get_child_value(2).unpack())


class Screens:
    """The connected screens, shared by every per-screen setting; empty while GNOME hasn't said."""

    def __init__(self, connected=()):
        self.connected: list[tuple[str, int, bool]] = list(connected)


class PerMonitor:
    """One value for an Everbar per-screen key (JSON text keyed by screen id)."""

    def __init__(self, store: GSettingsStore, key: str, conf: dict, screens: Screens | None = None):
        self.store, self.key, self.conf = store, key, conf
        self.screens = screens if screens is not None else Screens()
        self.fallback = conf.get("fallback") if isinstance(conf.get("fallback"), str) else ""
        if self.fallback and not store.schema.has_key(self.fallback):
            self.fallback = ""
        self.kind = conf.get("kind", "choice")
        self.choices = [c[0] for c in conf.get("choices", []) if isinstance(c, list) and c]
        self.lo, self.hi = int(conf.get("min", 16)), int(conf.get("max", 128))

    @property
    def sources(self) -> tuple[str, ...]:
        return (self.key, self.fallback) if self.fallback else (self.key,)

    def _valid(self, v) -> bool:
        if self.kind == "choice":
            return isinstance(v, str) and v in self.choices
        return isinstance(v, int) and not isinstance(v, bool) and self.lo <= v <= self.hi

    @staticmethod
    def _parse(text) -> dict:
        try:
            obj = json.loads(text) if isinstance(text, str) and len(text) < 64 * 1024 else None
        except ValueError:
            return {}
        return obj if isinstance(obj, dict) else {}

    def _fallback(self, default: bool):
        s = self.store.settings
        if self.fallback:
            v = (self.store.default_value(self.fallback) if default else s.get_value(self.fallback)).unpack()
            if self._valid(v):
                return v
        return "BOTTOM" if self.kind == "choice" else 48     # Everbar's own last resort

    def _first(self, obj: dict):
        return next((v for v in obj.values() if self._valid(v)), None)

    def _per_screen(self, default: bool) -> list[tuple[bool, object]]:
        """(primary, value) for each connected screen, as Everbar looks it up (getMonitorSetting):
        the entry for the screen's id, else for its index, else the fallback key. With no screens known
        (no GNOME session), one entry: screen 0's, else the first, else the fallback."""
        s = self.store.settings
        obj = self._parse(self.store.default_value(self.key).unpack() if default else s.get_string(self.key))
        fallback = self._fallback(default)
        if not self.screens.connected:
            v = obj.get("0") if self._valid(obj.get("0")) else self._first(obj)
            return [(True, v if v is not None else fallback)]
        out = []
        for sid, index, primary in self.screens.connected:
            v = obj.get(sid)
            if not self._valid(v):
                v = obj.get(str(index))
            out.append((primary, v if self._valid(v) else fallback))
        return out

    def _shown(self, default: bool):
        each = self._per_screen(default)
        return next((v for primary, v in each if primary), each[0][1])

    def value(self):
        return self._shown(False)

    def default(self):
        return self._shown(True)

    def mixed(self) -> bool:
        """The connected screens don't all use the same value (no screens known: the entries differ)."""
        if not self.screens.connected:
            obj = self._parse(self.store.settings.get_string(self.key))
            return len({json.dumps(v) for v in obj.values() if self._valid(v)}) > 1
        return len({json.dumps(v) for _, v in self._per_screen(False)}) > 1

    def _writer(self):
        s = new_settings(self.store.schema)
        s.delay()               # one change set: every screen and the fallback together
        return s

    def set(self, value) -> None:
        if self.kind == "int":
            value = _number(value, True)
        if not self._valid(value):
            raise variants.ValueMismatch("That value is out of range." if self.kind == "int" else "Not one of the choices.")
        obj = self._parse(self.store.settings.get_string(self.key))
        s = self._writer()
        s.set_string(self.key, json.dumps({k: value for k in obj}, separators=(",", ":")))
        if self.fallback:
            if self.kind == "choice":
                s.set_string(self.fallback, value)
            else:
                s.set_value(self.fallback, GLib.Variant(self.store.schema.get_key(self.fallback).get_value_type().dup_string(),
                                                        value))
        s.apply()

    def reset(self) -> None:
        s = self._writer()
        for k in self.sources:
            self.store.reset_on(s, k)
        s.apply()

    # Every screen's own value, for a restore point on this computer: value() shows the primary
    # screen's alone, and set() gives every screen the same.
    def raw(self) -> dict:
        """The setting's keys as they are stored: the text with each screen's value, and the fallback."""
        return {k: self.store.settings.get_value(k).unpack() for k in self.sources}

    def check_raw(self, raw: dict) -> None:
        """Raises ValueMismatch unless raw is what raw() could have given."""
        if set(raw) != set(self.sources) or not isinstance(raw[self.key], str):
            raise variants.ValueMismatch("That isn’t a value for every screen.")
        obj = self._parse(raw[self.key])
        if (raw[self.key].strip() not in ("", "{}") and not obj) or not all(self._valid(v) for v in obj.values()):
            raise variants.ValueMismatch("That value is out of range.")
        if self.fallback:
            t = self.store.schema.get_key(self.fallback).get_value_type().dup_string()
            if isinstance(raw[self.fallback], str) != (t == "s"):
                raise variants.ValueMismatch("That isn’t a value for every screen.")
            try:
                ok = self.store.schema.get_key(self.fallback).range_check(GLib.Variant(t, raw[self.fallback]))
            except (TypeError, OverflowError):
                ok = False
            if not ok:
                raise variants.ValueMismatch("That value is out of range.")

    def set_raw(self, raw: dict) -> None:
        self.check_raw(raw)
        s = self._writer()
        for k in self.sources:
            t = self.store.schema.get_key(k).get_value_type().dup_string()
            s.set_value(k, GLib.Variant(t, raw[k]))
        s.apply()


# ---------------------------------------------------------------- one module
class ModuleModel:
    """A module's card and rows for QML, and reading and writing its settings."""

    def __init__(self, module, store, presentation: dict | None = None, generated: dict | None = None,
                 gnome_major: str = "", screens: Screens | None = None):
        self.module, self.store = module, store
        self.screens = screens if screens is not None else Screens()
        self.pres = presentation if isinstance(presentation, dict) else {}
        gen = generated.get(module.id) if isinstance(generated, dict) else None
        self.gen_rows = gen.get("rows", {}) if isinstance(gen, dict) and isinstance(gen.get("rows"), dict) else {}
        self.hand_rows = self.pres.get("rows") if isinstance(self.pres.get("rows"), dict) else {}
        self.gnome_major = gnome_major
        self.adapters: dict[str, PerMonitor] = {}
        self.text_copies = self._text_copies()
        self.specs: dict[str, KeySpec] = {}
        self.rows: list[dict] = []
        self.sections: list[dict] = []
        self._source_to_row: dict[str, str] = {}
        self.switches: dict[str, tuple[str, str]] = {}       # row -> (the list it is a member of while off, its name there)
        self._has_old_settings = False
        self._build()

    def waits_for_old_settings(self) -> bool:
        """Whether this module took over from others and hasn't brought their settings over yet: Everbar does when it
        first runs. Until then its own look like nobody ever chose any."""
        conf = self.pres.get("imports")
        if self._has_old_settings or not isinstance(conf, dict) or not isinstance(self.store, GSettingsStore) \
                or not self.store.available:
            return False
        done = self.store.settings.get_value(conf["list"]).unpack()
        waits = any(self.store.has_values(schema) for part, schema in conf["from"].items() if part not in done)
        self._has_old_settings = not waits
        return waits

    # ---- building
    def _text_copies(self) -> dict[str, str]:
        """Keys an extension keeps a text copy of for its own window ("shortcut-text"
        beside "shortcut"): a list of shortcuts, and a text key the first one is copied into."""
        given = self.pres.get("textCopies")
        if not isinstance(given, dict) or not isinstance(self.store, GSettingsStore):
            return {}
        schema, out = self.store.schema, {}
        for key, copy in given.items():
            if (isinstance(key, str) and isinstance(copy, str) and schema.has_key(key) and schema.has_key(copy)
                    and schema.get_key(key).get_value_type().dup_string() == "as"
                    and schema.get_key(copy).get_value_type().dup_string() == "s"):
                out[key] = copy
        return out

    def _baseline(self, spec: KeySpec) -> dict:
        r = {"key": spec.key, "title": spec.title, "subtitle": spec.subtitle, "kind": spec.kind}
        if spec.type_string:
            r["type"] = spec.type_string
        if spec.kind in ("int", "double"):
            r["min"], r["max"], r["step"] = spec.min, spec.max, spec.step
            if spec.kind == "int":
                r["min"], r["max"], r["step"] = int(spec.min), int(spec.max), max(1, int(spec.step or 1))
        if spec.kind == "choice":
            r["choices"] = [[v, label] for v, label in spec.choices]
        return r

    @staticmethod
    def _apply_choices(r: dict, given) -> None:
        """Relabel existing choices, or show a whole-number row as choices.

        A list for a whole-number key is used only when every value is one the key accepts; any other
        list is ignored (the row stays a number). The real default and current value are added later
        when the list leaves them out, so a value never shows as something it isn't.
        """
        if isinstance(given, dict):
            pairs = list(given.items())
        elif isinstance(given, list):
            pairs = [(c[0], c[1]) for c in given if isinstance(c, list) and len(c) == 2]
        else:
            return
        pairs = [(v, lbl) for v, lbl in pairs if isinstance(lbl, str) and lbl and not isinstance(v, bool)]
        if r["kind"] == "choice":
            labels = {str(v): lbl for v, lbl in pairs}
            r["choices"] = [[v, labels.get(str(v), lbl)] for v, lbl in r["choices"]]
            return
        if r["kind"] == "int":
            conv: list[tuple[int, str]] = []
            for v, lbl in pairs:
                if isinstance(v, float) and v.is_integer():
                    v = int(v)
                if isinstance(v, str) and re.fullmatch(r"-?\d{1,10}", v):
                    v = int(v)
                if not isinstance(v, int) or not r["min"] <= v <= r["max"]:
                    return                       # outside what the key accepts: not this key's list
                conv.append((v, lbl))
            values = [v for v, _ in conv]
            if conv and len(conv) <= 64 and len(set(values)) == len(values):
                r["kind"] = "choice"
                r["choices"] = [[v, lbl] for v, lbl in conv]

    @staticmethod
    def _keep_choice(r: dict, v) -> None:
        """A value the choices leave out (set elsewhere) joins them under its own name."""
        if r["kind"] != "choice" or v is None or isinstance(v, bool):
            return
        if not any(c[0] == v for c in r.get("choices", [])):
            r.setdefault("choices", []).append([v, str(v)])

    def _overlay(self, r: dict, layer: dict, hand: bool) -> None:
        if not isinstance(layer, dict):
            return
        for f in ("title", "subtitle"):
            if isinstance(layer.get(f), str) and (layer[f] or f == "subtitle"):
                r[f] = layer[f]
        if r["kind"] in ("int", "double"):
            for f in ("min", "max", "step"):
                v = layer.get(f)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                    r[f] = int(v) if r["kind"] == "int" else float(v)
            if r["min"] > r["max"]:
                r["min"], r["max"] = r["max"], r["min"]
        if "choices" in layer:
            self._apply_choices(r, layer["choices"])
        if isinstance(layer.get("unit"), str) and (layer["unit"] == "" or UNIT_RE.match(layer["unit"])):
            if layer["unit"]:
                r["unit"] = layer["unit"]
            else:
                r.pop("unit", None)
        if isinstance(layer.get("special"), dict):
            r["special"] = {str(k): str(v) for k, v in layer["special"].items() if isinstance(v, str)}
        if layer.get("shortcut") is True and r["kind"] == "strv":
            r["shortcut"] = True
        if hand:
            if isinstance(layer.get("percent"), bool) and r["kind"] == "double":
                r["percent"] = layer["percent"]
            if layer.get("items") in ITEM_SOURCES and r["kind"] in ("strv", "string"):
                r["items"] = layer["items"]
            if isinstance(layer.get("ordered"), bool):
                r["ordered"] = layer["ordered"]
            if isinstance(layer.get("addLabel"), str):
                r["addLabel"] = layer["addLabel"]
            if isinstance(layer.get("noneLabel"), str) and r["kind"] == "string" and "items" in r:
                r["noneLabel"] = layer["noneLabel"]     # what an empty value does
            self._control(r, layer)

    @staticmethod
    def _control(r: dict, layer: dict) -> None:
        """A richer control for this row, when the row can take it; anything else keeps the usual control."""
        ctl = layer.get("control")
        values = {str(c[0]) for c in r.get("choices", [])}
        if ctl == "pictures" and r["kind"] == "choice" and isinstance(layer.get("pictures"), dict):
            pics = {str(k): v for k, v in layer["pictures"].items() if str(k) in values and v in SKETCHES}
            if pics:
                r["control"], r["pictures"] = "pictures", pics
        elif ctl == "spot" and r["kind"] == "choice" and isinstance(layer.get("spots"), dict):
            spots = {}
            for k, v in layer["spots"].items():
                if (str(k) in values and isinstance(v, list) and len(v) == 2
                        and all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 2 for n in v)):
                    spots[str(k)] = v
            if len(spots) >= 2 and len({tuple(v) for v in spots.values()}) == len(spots):
                r["control"], r["spots"] = "spot", spots
        elif ctl == "presets" and r["kind"] == "int" and isinstance(layer.get("presets"), list):
            # Kept to the row's final range once every layer and the real values have widened it (_build).
            nums = sorted({n for n in layer["presets"] if isinstance(n, int) and not isinstance(n, bool)})
            r["control"], r["presets"] = "presets", nums

    def _adapter_row(self, key: str, conf: dict) -> dict | None:
        if not isinstance(self.store, GSettingsStore) or not isinstance(conf, dict) or not self.store.schema.has_key(key):
            return None
        if conf.get("adapter") != "per-monitor" or conf.get("kind") not in ("choice", "int"):
            return None
        ad = PerMonitor(self.store, key, conf, self.screens)
        self.adapters[key] = ad
        for src in ad.sources:
            self._source_to_row[src] = key
        r = {"key": key, "title": str(conf.get("title") or humanize(key)), "subtitle": str(conf.get("subtitle") or ""),
             "kind": ad.kind, "group": str(conf.get("group") or ""), "adapter": "per-monitor"}
        if ad.kind == "choice":
            r["choices"] = [list(c) for c in conf.get("choices", []) if isinstance(c, list) and len(c) == 2]
        else:
            r.update(min=ad.lo, max=ad.hi, step=1)
            if isinstance(conf.get("unit"), str) and conf["unit"]:
                r["unit"] = conf["unit"]
        self._control(r, conf)
        return r

    def _switch_row(self, key: str, conf: dict) -> dict | None:
        """An on/off row for one member of a list of what is off (Everbar's "parts-off")."""
        if not isinstance(self.store, GSettingsStore) or not isinstance(conf, dict) or key in self.specs:
            return None
        source, member = conf.get("list"), conf.get("item")
        if (not isinstance(source, str) or not isinstance(member, str) or not self.store.schema.has_key(source)
                or self.store.schema.get_key(source).get_value_type().dup_string() != "as"):
            return None
        self.switches[key] = (source, member)
        return {"key": key, "title": str(conf.get("title") or humanize(member)),
                "subtitle": str(conf.get("subtitle") or ""), "kind": "bool"}

    def _switch(self, key: str, on: bool | None) -> None:
        """on: None puts it back to Elite's default. The list's other members stay as they are."""
        source, member = self.switches[key]
        on = self._default_of(key) if on is None else on
        now = self.store.settings.get_value(source).unpack()
        if (member not in now) != on:
            self.store.set(source, GLib.Variant("as", [x for x in now if x != member] if on else [*now, member]))

    def _default_of(self, key: str):
        if key in self.adapters:
            return self.adapters[key].default()
        if key in self.switches:
            source, member = self.switches[key]
            return member not in self.store.default_value(source).unpack()
        if isinstance(self.store, GSettingsStore):
            return _plain(self.store.default_value(key).unpack()
                          if self.specs[key].kind != "variant" else self.store.default_value(key))
        if isinstance(self.store, JsonStore):
            return _plain(self.store.keys[key].default)
        return None

    def _build(self) -> None:
        store = self.store
        if not getattr(store, "available", False):
            return
        specs = store.specs()
        self.specs = {s.key: s for s in specs}
        drop = set(self.pres.get("drop", [])) if isinstance(self.pres.get("drop"), list) else set()
        rows: dict[str, dict] = {}
        for spec in specs:
            if spec.key in drop:
                continue
            r = self._baseline(spec)
            self._overlay(r, self.gen_rows.get(spec.key), hand=False)
            self._overlay(r, self.hand_rows.get(spec.key), hand=True)
            self._source_to_row[spec.key] = spec.key
            rows[spec.key] = r
        adapters = self.pres.get("adapters") if isinstance(self.pres.get("adapters"), dict) else {}
        for key, conf in adapters.items():
            r = self._adapter_row(key, conf)
            if r is not None:
                rows[key] = r

        switches = self.pres.get("switches") if isinstance(self.pres.get("switches"), dict) else {}
        for key, conf in switches.items():
            r = self._switch_row(key, conf)
            if r is not None:
                rows[key] = r

        if self.pres.get("percentDoubles") is True:
            for r in rows.values():
                if r["kind"] == "double" and r.get("max", 1) <= 1:
                    r.setdefault("percent", True)

        for key, r in rows.items():
            r["default"] = self._default_of(key)
            current = self.value(key)
            for v in (r["default"], current):
                self._widen(r, v)
                self._keep_choice(r, v)
            if r.get("control") == "presets":
                r["presets"] = [n for n in r["presets"] if r["min"] <= n <= r["max"]]
                if not 2 <= len(r["presets"]) <= MAX_PRESETS:
                    del r["control"], r["presets"]

        # Sections: curated groups first, in their order; then the prototype's automatic groups.
        curated = [(g[0], g[1]) for g in getattr(self.module.settings, "groups", ())]
        if isinstance(store, JsonStore):
            ordered = []
            for spec in specs:
                if spec.key in rows:
                    rows[spec.key]["group"] = spec.group or "General"
                    ordered.append(rows[spec.key])
            picked: set[str] = set()
        else:
            placed, ordered = set(), []
            for title, keys in curated:
                for k in keys:
                    if k in rows and k not in placed:
                        rows[k]["group"] = title
                        ordered.append(rows[k])
                        placed.add(k)
            rest = [rows[k] for k in sorted(rows) if k not in placed]
            taken = {t for t, _ in curated}
            named = [(str(g["title"]), [str(k) for k in g["keys"]]) for g in self.pres.get("moreGroups", [])]
            ordered += auto_group(rest, "Other settings" if curated else "General", taken, named)
            picked = taken
        for r in ordered:
            for f in ("title", "subtitle", "addLabel", "noneLabel", "group"):
                if f in r:
                    r[f] = typeset(r[f])
            if "choices" in r:
                r["choices"] = [[v, typeset(lbl)] for v, lbl in r["choices"]]
            if "special" in r:
                r["special"] = {k: typeset(v) for k, v in r["special"].items()}
        self.rows = ordered
        by_title: dict[str, list[dict]] = {}
        for r in ordered:
            by_title.setdefault(r["group"], []).append(r)
        self.sections = [{"title": t, "rows": rs, "curated": (t in picked) or not picked} for t, rs in by_title.items()]

    @staticmethod
    def _widen(r: dict, v) -> None:
        if r["kind"] in ("int", "double") and isinstance(v, (int, float)) and not isinstance(v, bool):
            if v < r["min"]:
                r["min"] = int(v) if r["kind"] == "int" else v
            if v > r["max"]:
                r["max"] = int(v) if r["kind"] == "int" else v

    # ---- what QML gets
    def to_qml(self) -> dict:
        m, p = self.module, self.pres
        tile = p.get("tile") if isinstance(p.get("tile"), list) else []
        tile = tile if len(tile) == 2 and all(isinstance(c, str) and _COLOR.match(c) for c in tile) else [m.accent, m.accent]
        is_json = isinstance(self.store, JsonStore)
        out = {
            "id": m.id, "uuid": m.uuid, "name": m.name, "summary": typeset(m.summary),
            "group": p.get("group") if isinstance(p.get("group"), str) else "Tools",
            "version": normalize_version(m.version, m.version_variants, self.gnome_major),
            "credit": credit(m), "homepage": m.homepage, "origin": m.origin, "tile": tile,
            "settingsUi": m.settings_ui, "hasPrefs": m.has_prefs,
            "alsoFind": p.get("alsoFind") if isinstance(p.get("alsoFind"), str) else "",     # names a search finds it by
            "appName": p.get("appName") if isinstance(p.get("appName"), str) else "",
            "sections": self.sections, "settingCount": len(self.rows),
            "allCount": 0 if is_json else len(self.rows),
            "available": bool(getattr(self.store, "available", False)),
            "problem": str(getattr(self.store, "problem_text", "") or ""),
        }
        if not is_json:
            out["curated"] = bool(getattr(m.settings, "groups", ()))
        return out

    def row(self, key: str) -> dict | None:
        return next((r for r in self.rows if r["key"] == key), None)

    def refresh_screen_defaults(self) -> list[str]:
        """After the screens changed: the per-screen rows' defaults again, as the new screens see them.
        Returns those rows' keys (their values change too)."""
        keys = []
        for key, ad in self.adapters.items():
            r = self.row(key)
            if r is not None:
                r["default"] = ad.default()
                self._widen(r, r["default"])
                keys.append(key)
        return keys

    def rows_for_source(self, source_key: str) -> list[str]:
        """The rows a changed store key belongs to (an adapter row has two source keys, and one list can have
        several switches)."""
        row = self._source_to_row.get(source_key)
        return ([row] if row else []) + [key for key, (source, _) in self.switches.items() if source == source_key]

    # ---- values
    def value(self, key: str):
        if key in self.adapters:
            return self.adapters[key].value()
        if key in self.switches:
            source, member = self.switches[key]
            return member not in self.store.settings.get_value(source).unpack()
        return _plain(self.store.get(key))

    def values(self) -> dict:
        return {r["key"]: self.value(r["key"]) for r in self.rows}

    def is_stored(self, key: str) -> bool:
        """Whether a value was ever written for the setting, by you, Elite or the module itself."""
        keys = (self.adapters[key].sources if key in self.adapters else self.switches.get(key, (key,))[:1])
        return any(self.store.is_stored(k) for k in keys)

    def own_default(self, key: str):
        """The module's own default, where Elite's may be another one: Elite installs a settings file of its own."""
        store = self.store
        return store.all_keys[key].default if isinstance(store, JsonStore) and key in store.all_keys else self._default_of(key)

    def _coerce(self, r: dict, value):
        kind = r["kind"]
        if kind == "bool":
            if not isinstance(value, bool):
                raise variants.ValueMismatch("Expected on or off.")
            return value
        if kind in ("int", "double"):
            v = _number(value, kind == "int")
            if not r["min"] <= v <= r["max"]:
                raise variants.ValueMismatch("That value is out of range.")
            return v
        if kind == "choice":
            allowed = [c[0] for c in r.get("choices", [])]
            if isinstance(value, float) and value.is_integer() and any(isinstance(a, int) for a in allowed):
                value = int(value)
            if value not in allowed or isinstance(value, bool):
                raise variants.ValueMismatch("Not one of the choices.")
            return value
        if kind in ("string", "color"):
            if not isinstance(value, str):
                raise variants.ValueMismatch("Expected text.")
            if len(value) > MAX_TEXT or not _storable(value):
                raise variants.ValueMismatch("That text can’t be saved here.")
            if kind == "color" and value and not COLOR_RE.match(value.strip()):
                raise variants.ValueMismatch("That isn’t a colour.")
            return value
        if kind == "strv":
            if not isinstance(value, (list, tuple)) or not all(isinstance(x, str) for x in value):
                raise variants.ValueMismatch("Expected a list of text.")
            if len(value) > MAX_STRV or any(len(x) > 4096 for x in value):
                raise variants.ValueMismatch("That list is too long.")
            if not all(map(_storable, value)):
                raise variants.ValueMismatch("That text can’t be saved here.")
            return list(value)
        if kind == "variant":
            t = r.get("type", "")
            if variants.is_jsonable(t):
                return variants.from_json(t, value)
            return variants.from_text(t, value if isinstance(value, str) else "")
        raise variants.ValueMismatch("This setting can’t be changed here.")

    def check(self, key: str, value, own: bool = False) -> None:
        """Raises ValueMismatch when set(key, value) would refuse the value; writes nothing. A setup
        file is checked whole this way before any of it is written. own: the value was this computer's own
        already, so a menu only its program can read is left to it."""
        try:
            self._check(key, value, own)
        except variants.ValueMismatch:
            raise
        except Exception as err:  # noqa: BLE001 - a number with 400 digits, half a character: no way to use it
            raise variants.ValueMismatch("Elite can’t use that value.") from err

    def _check(self, key: str, value, own: bool) -> None:
        r = self.row(key)
        if r is None:
            raise variants.ValueMismatch("That setting isn’t here.")
        ad = self.adapters.get(key)
        if ad is not None:
            v = value
            if ad.kind == "int":
                v = _number(value, True)
            if not ad._valid(v):
                raise variants.ValueMismatch("That value is out of range." if ad.kind == "int" else "Not one of the choices.")
            return
        self._coerce(r, value)
        if not own and r["kind"] == "string" and key in setupfile.COMMAND_KEYS.get(self.module.id, ()):
            try:
                setupfile.menu_entries(value)
            except ValueError as err:
                raise variants.ValueMismatch("It isn’t a list of menu entries.") from err

    def set(self, key: str, value) -> None:
        r = self.row(key)
        if r is None:
            raise variants.ValueMismatch("That setting isn’t here.")
        if key in self.adapters:
            self.adapters[key].set(value)
            return
        v = self._coerce(r, value)
        if key in self.switches:
            self._switch(key, v)
            return
        if isinstance(self.store, GSettingsStore) and r["kind"] == "strv":
            v = GLib.Variant("as", v)
        copy = self.text_copies.get(key)
        if copy:                     # the list and its text copy in one change set
            s = new_settings(self.store.schema)
            s.delay()
            s.set_value(key, v)
            s.set_string(copy, v.unpack()[0] if v.n_children() else "")
            s.apply()
            return
        self.store.set(key, v)

    def _together(self, keys) -> None:
        for key in keys:
            if self.row(key) is None:
                raise variants.ValueMismatch("That setting isn’t here.")
            if key in self.adapters or key in self.text_copies or key in self.switches:
                raise variants.ValueMismatch("These settings can’t be saved together.")

    def set_many(self, pairs) -> None:
        """Keys written in one change set, as a menu's two lists must be: Everbar shows a pair
        only while both have the same length."""
        self._together(k for k, _v in pairs)
        done = []
        for key, value in pairs:
            r = self.row(key)
            v = self._coerce(r, value)
            if isinstance(self.store, GSettingsStore) and r["kind"] == "strv":
                v = GLib.Variant("as", v)
            done.append((key, v))
        if isinstance(self.store, (GSettingsStore, JsonStore)):
            self.store.set_many(done)
        else:
            for key, v in done:
                self.store.set(key, v)

    def check_change(self, writes: dict, resets=()) -> None:
        """Raises ValueError when change(writes, resets) would break a rule between keys that a module's own
        program checks (Wheelguard's hold under its lock). Writes nothing."""
        if isinstance(self.store, JsonStore) and (writes or resets):
            self.store.check_change(list(writes.items()), list(resets))

    def change(self, writes: dict, resets=()) -> list[str]:
        """Write some settings and put others back to Elite's defaults. Returns a sentence for each problem;
        the rest still goes in."""
        errors = []

        def tried(fn, *args):
            try:
                fn(*args)
            except Exception as err:  # noqa: BLE001 - said by the caller, never raised into Qt
                errors.append(sentence(err))
        if isinstance(self.store, JsonStore):
            # One write: each key on its own could break a rule between keys half-way through.
            if writes or resets:
                tried(lambda: self.store.change([(k, self._coerce(self.row(k), v)) for k, v in writes.items()], resets))
            return errors
        for key in resets:
            tried(self.reset, key)
        for key, value in writes.items():
            tried(self.set, key, value)
        return errors

    def reset_many(self, keys) -> None:
        keys = list(keys)
        self._together(keys)
        if isinstance(self.store, (GSettingsStore, JsonStore)):
            self.store.reset_many(keys)
        else:
            for key in keys:
                self.store.reset(key)

    def reset(self, key: str) -> None:
        if key in self.adapters:
            self.adapters[key].reset()
        elif key in self.switches:
            self._switch(key, None)
        elif self.row(key) is not None:
            copy = self.text_copies.get(key)
            if copy:
                s = new_settings(self.store.schema)
                s.delay()
                self.store.reset_on(s, key)
                self.store.reset_on(s, copy)
                s.apply()
                return
            self.store.reset(key)
        else:
            raise variants.ValueMismatch("That setting isn’t here.")

    def variant_text(self, key: str) -> str:
        r = self.row(key)
        if r is None or r["kind"] != "variant" or not isinstance(self.store, GSettingsStore):
            return ""
        return variants.to_text(self.store.settings.get_value(key))

    def set_variant_text(self, key: str, text: str) -> None:
        r = self.row(key)
        if r is None or r["kind"] != "variant" or not isinstance(self.store, GSettingsStore):
            raise variants.ValueMismatch("That setting isn’t written as text.")
        self.store.set(key, variants.from_text(r["type"], text))
