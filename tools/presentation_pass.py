#!/usr/bin/env python3
"""Presentation pass: plainer wording, real ranges, choices and units for extension settings.

Upstream GSettings schemas are written for developers ("Panel Visibility Status",
"0 means desktop, 1 means overview"). This tool reads each extension's own files under
vendor/ (its schema XML and its preferences-window .ui files) and derives, per key:

- a title and subtitle: the extension's own preferences-window wording where its .ui files
  have it, otherwise the schema's summary and description, tidied into sentence case;
- a real choice list, when a number key's summary spells out "0 means X, 1 means Y" or the
  .ui drop-down lists the items;
- a real range, for number keys the schema leaves unbounded, from the .ui spin buttons;
- "0 means default" shown as a word, a unit (px, ms, %), and a shortcut flag for key combos.

It never invents a range: only the schema's own <range> or the .ui adjustments are used.

Output: app/elite_app/data/presentation.generated.json (committed). Hand-written wording
belongs in presentation.json and wins over this file at run time.

    python3 -I tools/presentation_pass.py            write the file
    python3 -I tools/presentation_pass.py --check    exit 1 if the file is out of date

Standard library only.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_REL = "app/elite_app/data/presentation.generated.json"
HEADER = ("Made by tools/presentation_pass.py from vendor/. Do not edit: run the tool. "
          "Hand-written wording goes in presentation.json.")

# Same integer ranges as app/elite_app/backends/store.py, so "unbounded" means the same thing.
INT_TYPES = {"y": (0, 255), "n": (-2**15, 2**15 - 1), "q": (0, 2**16 - 1), "i": (-2**31, 2**31 - 1),
             "u": (0, 2**32 - 1), "x": (-2**53, 2**53), "t": (0, 2**53), "h": (-2**31, 2**31 - 1)}
COLOR_RE = re.compile(r"^(#[0-9A-Fa-f]{3,8}|rgba?\([^)]*\))$")

ACRONYM = {"osd": "OSD", "dpi": "DPI", "gnome": "GNOME", "rgb": "RGB", "id": "ID", "url": "URL", "x11": "X11"}
PROPER = {"super": "Super", "alt": "Alt", "tab": "Tab", "ctrl": "Ctrl", "shift": "Shift",
          "activities": "Activities", "intellihide": "Intellihide", "wayland": "Wayland"}
# "0 means desktop, 1: overview, 2 - both"
ENUM_RE = re.compile(r"(-?\d+)\s*(?:means|:|=|-)\s*([^,;()]+)")
# "0 means default", "-1 = disabled": one number that stands for a word.
SPECIAL_RE = re.compile(r"(-?\d+)\s*(?:means|=|:)\s*(?:use\s+)?(?:the\s+)?"
                        r"(shell theme|theme default|default(?: size| speed)?|hidden|no padding|no border|disabled)",
                        re.I)
SPECIAL_WORD = {"hidden": "Hidden", "no padding": "None", "no border": "None", "disabled": "Off"}
# A value that lets the extension or GNOME pick ("0 means default") is called Automatic: the word
# "default" belongs to Elite's default, and "Elite default: Default" says nothing.
AUTO = "Automatic"
# Dash to Panel writes them as "(0 for default)" and "(-1 for default)".
SPECIAL_FOR_RE = re.compile(r"\(\s*(-?\d+)\s+(?:is\s+|for\s+)(?:the\s+)?(?:theme\s+)?"
                            r"(default|none|disabled)\s*\)", re.I)
# Dash to Panel names some spin buttons differently from their keys.
ADJ_ALIAS = {
    "preview-custom-opacity": "preview_opacity", "status-icon-padding": "statusicon_padding",
    "showdesktop-button-width": "show_showdesktop_width", "show-window-previews-timeout": "preview_timeout",
    "window-preview-animation-time": "preview_animation_time", "window-preview-size": "preview_size",
    "window-preview-padding": "preview_padding", "window-preview-custom-icon-size": "preview_custom_icon_size",
    "window-preview-title-font-size": "preview_title_font_size", "highlight-appicon-hover-border-radius":
    "highlight_appicon_borderradius", "show-apps-icon-side-padding": "show_applications_side_padding",
    "scroll-icon-delay": "scroll_icon_options_delay", "scroll-panel-delay": "scroll_panel_options_delay",
    "shortcut-timeout": "shortcut_time", "trans-dynamic-distance": "trans_distance",
    "intellihide-enable-start-delay": "intellihide_enable_hide_delay",
}
# Words that add nothing to a subtitle: a subtitle made only of these and the title's own words
# ("Panel Visibility Status" under "Panel") is dropped.
FILLER = {"status", "visibility", "visiblity", "behavior", "behaviour", "the", "of", "in", "a", "an",
          "customize", "customise", "set", "change", "configure", "adjust", "define", "choose", "select"}
# Typographic apostrophes in words people read (titles, captions, choice names), never in values.
APOS = re.compile(r"(?<=[A-Za-z])'(?=[A-Za-z])|(?<=s)'(?= )")
READABLE = ("title", "subtitle", "choices", "special")
FORMAT_ONLY = "only formatting or the header differs"
PLAIN_NUMBER = re.compile(r"-?\d+\s*(px|%)?")


# ---------------------------------------------------------------- text helpers
def humanize(name):
    """``show-apps-icon_file`` -> ``Show apps icon file``."""
    words = re.split(r"[-_\s]+", name.strip())
    text = " ".join(w for w in words if w)
    if text.isupper():
        text = text.lower()
    return text[:1].upper() + text[1:]


def first_sentence(text, limit=160):
    text = " ".join(text.split())
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    s = m.group(1) if m else text
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def sentence_case(text):
    """Upstream titles are often Title Case ("Panel Visibility Status"). Lower the words that
    are not acronyms or proper nouns. Text that is already sentence case is left alone."""
    words = text.split(" ")
    if not any(w[:1].isupper() for w in words[1:]):
        return text[:1].upper() + text[1:]
    out = []
    for i, w in enumerate(words):
        pre, core, post = re.match(r"^([^\w]*)([\w'+]*)(.*)$", w).groups()
        low = core.lower()
        if low in ACRONYM:
            core = ACRONYM[low]
        elif low in PROPER:
            core = PROPER[low]
        elif i == 0:
            core = core[:1].upper() + core[1:]
        elif not (core.isupper() and len(core) > 1):
            core = low
        out.append(pre + core + post)
    return " ".join(out)


def tidy_subtitle(text, title, choices=None):
    """A short, one-line caption, or "" when it would only repeat the title or explain one choice."""
    t = " ".join((text or "").split()).replace("(s)", "s")
    t = re.sub(r"\s*\([^)]*\)", "", t)
    t = re.split(r",? e\.g\b|,? i\.e\b|;", t)[0]
    t = first_sentence(t).rstrip(".")
    if not t:
        return ""
    lead = re.match(r"^(\w[\w ]*):", t)
    if lead and choices and lead.group(1).lower() in {str(c[1]).lower() for c in choices}:
        return ""                                   # "Classic: two panes…" explains one choice
    if len(t) > 110:
        return ""
    t = t[:1].upper() + t[1:]
    if set(re.findall(r"\w+", t.lower())) - FILLER <= set(re.findall(r"\w+", title.lower())):
        return ""
    return t


def typeset(o, readable=False):
    """Curly apostrophes in the words people read."""
    if isinstance(o, str):
        return APOS.sub("’", o) if readable else o
    if isinstance(o, list):
        return [typeset(x, readable) for x in o]
    if isinstance(o, dict):
        return {k: typeset(v, readable or k in READABLE) for k, v in o.items()}
    return o


# ---------------------------------------------------------------- upstream files
def gvariant(text, t):
    """The few GVariant texts these schemas use, as Python values (None when unreadable)."""
    text = (text or "").strip()
    for prefix in ("uint32 ", "int32 ", "uint64 ", "int64 ", "byte ", "@as "):
        if text.startswith(prefix):
            text = text[len(prefix):]
    if t == "b":
        return text == "true"
    if t in INT_TYPES:
        try:
            return int(text, 0)
        except ValueError:
            return None
    if t == "d":
        try:
            return float(text)
        except ValueError:
            return None
    if t == "s":
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
            return text[1:-1]
        return text
    if t == "as":
        try:
            v = ast.literal_eval(text)
            return list(v) if isinstance(v, (list, tuple)) else None
        except (ValueError, SyntaxError):
            return None
    return text


def parse_schema(path, schema_id):
    """The keys of one schema in one .gschema.xml(.in) file."""
    text = Path(path).read_text(encoding="utf-8")
    text = text.replace("@rdnn@", schema_id)
    text = re.sub(r"@[A-Za-z_]+@", "x", text)        # other build-time placeholders
    root = ET.fromstring(text)
    enums = {e.get("id"): [v.get("nick") for v in e.findall("value")] for e in root.findall("enum")}
    keys = {}
    for schema in root.findall("schema"):
        if schema.get("id") != schema_id:
            continue
        for k in schema.findall("key"):
            name = k.get("name")
            t = k.get("type") or "s"
            choices = None
            if k.get("enum"):
                t = "s"
                choices = enums.get(k.get("enum"), [])
            c = k.find("choices")
            if c is not None:
                choices = [x.get("value") for x in c.findall("choice")]
            rng = k.find("range")
            keys[name] = dict(
                type=t,
                default=gvariant(k.findtext("default", ""), t),
                summary=(k.findtext("summary") or "").strip(),
                description=(k.findtext("description") or "").strip(),
                range=(float(rng.get("min")), float(rng.get("max"))) if rng is not None and rng.get("min") else None,
                choices=choices,
            )
    return keys


def _natural(path):
    """Sort 50 before 51 and 9 before 10, so "newest wins" works on per-GNOME folders."""
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", path.as_posix())]


def schema_files(root, mid, schema_id):
    """The schema files under vendor/<mid>: those naming the schema id, plus build templates
    (.gschema.xml.in) whose id is the @rdnn@ placeholder. Oldest first."""
    found = []
    for f in sorted(_rglob(root / "vendor" / mid, "*.gschema.xml*"), key=_natural):
        text = f.read_text(encoding="utf-8")
        names_it = f'id="{schema_id}"' in text or f"id='{schema_id}'" in text
        if names_it or (f.name.endswith(".in") and 'id="@rdnn@"' in text):
            found.append(f)
    return found


def _rglob(folder, pattern):
    """Files under a vendored tree, leaving out vendored Rust crates (SoundMix's cargo-vendor/):
    they are build inputs, not the extension's own files."""
    return (f for f in folder.rglob(pattern) if "cargo-vendor" not in f.relative_to(folder).parts)


def read_ui(vendor):
    """Titles, subtitles and drop-down items from an extension's own .ui files, and the
    ranges of its spin buttons."""
    rows, adj = {}, {}
    for f in sorted(_rglob(Path(vendor), "*.ui"), key=_natural):
        try:
            root = ET.parse(f).getroot()
        except ET.ParseError:
            continue
        models = {o.get("id"): [(it.text or "").strip() for it in o.iter("item")]
                  for o in root.iter("object") if o.get("class") == "GtkStringList" and o.get("id")}
        for o in root.iter("object"):
            oid = o.get("id") or ""
            props = {pp.get("name").replace("-", "_"): (pp.text or "").strip() for pp in o.findall("property")}
            if o.get("class") == "GtkAdjustment" and oid.endswith("_adjustment"):
                try:
                    adj[oid[: -len("_adjustment")]] = (float(props.get("lower", 0)), float(props["upper"]),
                                                       float(props.get("step_increment", 1)))
                except (KeyError, ValueError):
                    pass
            elif oid.endswith("_row") and props.get("title"):
                rows[oid[:-4].replace("_", "-")] = dict(title=props["title"], subtitle=props.get("subtitle", ""),
                                                        model=models.get(props.get("model", "")))
    return rows, adj


JS_CONST_RE = re.compile(r"const\s+([A-Z][A-Z0-9_]*)\s*=\s*\[([-\d,\s]+)\]")
JS_SCALE_RE = re.compile(r"\{[^{}]*?valueName:\s*'([a-z0-9-]+)'[^{}]*?range:\s*(\[[-\d,\s]+\]|[A-Z][A-Z0-9_]*)"
                         r"(?:[^{}]*?rangeFactor:\s*(\d+))?[^{}]*?\}", re.S)


def read_scale_ranges(vendor):
    """Sliders whose stops an extension sets in its preferences code, as Dash to Panel does:
    ``{ valueName: 'tray-padding', range: DEFAULT_PADDING_SIZES }`` with
    ``const DEFAULT_PADDING_SIZES = [32, 24, 16, 12, 8, 4, 0, -1]`` (and an optional rangeFactor).
    Returns {key: (lowest, highest)}."""
    out = {}
    for f in sorted(_rglob(Path(vendor), "prefs*.js"), key=_natural):
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        consts = {name: [int(x) for x in body.split(",") if x.strip()] for name, body in JS_CONST_RE.findall(text)}
        for key, rng, factor in JS_SCALE_RE.findall(text):
            values = ([int(x) for x in rng.strip("[]").split(",") if x.strip()] if rng.startswith("[")
                      else consts.get(rng))
            if values:
                f_ = int(factor or 1)
                out[key] = (min(values) * f_, max(values) * f_)
    return out


# ---------------------------------------------------------------- per-key polish
def spec(key, k):
    """The baseline row store.py derives from the schema alone."""
    summary = k["summary"].rstrip(".")
    description = k["description"]
    if summary and len(summary) <= 64:
        title, subtitle = summary[:1].upper() + summary[1:], first_sentence(description)
    else:
        title, subtitle = humanize(key.rpartition(".")[2]), first_sentence(summary or description)
    if subtitle.lower().rstrip(".") == title.lower():
        subtitle = ""
    t = k["type"]
    s = dict(key=key, title=title, subtitle=subtitle, kind="variant", type=t)
    if t == "b":
        s["kind"] = "bool"
    elif t in INT_TYPES:
        s["kind"] = "int"
        lo, hi = INT_TYPES[t]
        if k["range"]:
            lo, hi = k["range"]
        s.update(min=int(lo), max=int(hi), step=1)
    elif t == "d":
        s["kind"] = "double"
        lo, hi, step = -1e9, 1e9, 0.05
        if k["range"]:
            lo, hi = k["range"]
            span = hi - lo
            step = 0.01 if span <= 2 else (0.1 if span <= 20 else 1)
        s.update(min=lo, max=hi, step=step)
    elif t == "s" and k["choices"]:
        s["kind"] = "choice"
        s["choices"] = [[v, humanize(v)] for v in k["choices"]]
    elif t == "s":
        s["kind"] = "color" if COLOR_RE.match(k["default"] or "") else "string"
    elif t == "as":
        s["kind"] = "strv"
    return s


def polish(r, k, ui, adj, scales=None):
    """Improve the baseline row ``r`` in place from the extension's own words and widgets."""
    key, text = r["key"], " ".join([k["summary"], k["description"]])
    scales = scales or {}
    u = ui.get(key)
    if u:
        r["title"], r["subtitle"] = u["title"], u["subtitle"]
    elif re.search(r"^-?\d|\bmeans\b", r["title"]) and 0 < len(k["description"]) <= 60:
        r["title"], r["subtitle"] = k["description"], r["title"]      # summary and description swapped
    t = re.sub(r"\s*\([^)]*\)", "", r["title"]).rstrip(".")
    t = re.sub(r"\s+in (px|pt|ms|pixels|percent)$", "", t)
    r["title"] = sentence_case(t)
    if r["kind"] == "int":
        if r["max"] - r["min"] > 1e6:                        # the schema leaves it unbounded
            a = adj.get(ADJ_ALIAS.get(key, key.replace("-", "_")))
            coded = scales.get(key)
            if coded:
                # The slider's stops are set in the extension's code: their range is the real one.
                r.update(min=coded[0], max=coded[1], step=1)
            elif a and a[0] == int(a[0]) and a[1] == int(a[1]) and a[1] - a[0] >= 2:
                # A spin button's own range. A fractional range (0.33 to 1) is a slider position that
                # the extension maps to values in code, never the setting's range.
                r.update(min=int(a[0]), max=int(a[1]), step=max(1, int(a[2])))
        model = u and u.get("model")
        if model and len(model) == r["max"] - r["min"] + 1 and not any(PLAIN_NUMBER.fullmatch(x) for x in model[1:]):
            r["kind"] = "choice"
            r["choices"] = [[r["min"] + i, sentence_case(x)] for i, x in enumerate(model)]
        else:
            pairs = ENUM_RE.findall(text)
            labels = {int(n): lab.strip().rstrip(".") for n, lab in pairs}
            if (len(pairs) >= 2 and set(labels) == set(range(r["min"], r["max"] + 1))
                    and not any(re.search(r"\d", lab) for lab in labels.values())):
                r["kind"] = "choice"
                r["choices"] = [[n, sentence_case(ACRONYM.get(labels[n].lower(), labels[n]))] for n in sorted(labels)]
                r["subtitle"] = ""
        if r["kind"] == "int":
            special = {}
            for n, word in SPECIAL_RE.findall(text) + SPECIAL_FOR_RE.findall(text):
                special[n] = SPECIAL_WORD.get(word.lower(), AUTO)
            if model and model[0] and not PLAIN_NUMBER.fullmatch(model[0]):
                special[str(r["min"])] = AUTO               # drop-down whose first item is a word
                if any(x.endswith("px") for x in model[1:]):
                    r.setdefault("unit", "px")
            if special:
                r["special"] = special
                if SPECIAL_RE.search(r["subtitle"]):
                    r["subtitle"] = ""
            if "unit" not in r:
                if "opacity" in key and 0 <= r["min"] and r["max"] == 100 or "percent" in text:
                    r["unit"] = "%"
                elif (re.search(r"(^|-)(time|delay|timeout|duration)($|-)", key)
                      and r["max"] >= 100 and "second" not in text):
                    r["unit"] = "ms"
                elif (re.search(r"(size|padding|width|height|margins?|radius)$", key)
                      or re.search(r"\bpx\b|pixels?", text)):
                    r["unit"] = "px"
    if r["kind"] == "strv":
        accel = re.compile(r"^(<[A-Za-z]+>)+[^<>\s]+$")
        d = k["default"] or []
        if (d and all(accel.match(x) for x in d)) or re.search(r"shortcut|keybinding|hotkey|toggle-history", key):
            r["shortcut"] = True                    # shown as key caps, added by pressing the keys
    r["subtitle"] = tidy_subtitle(r["subtitle"], r["title"], r.get("choices"))
    return r


def unkey(text, names):
    """Upstream text sometimes names another setting by its key ("Show menu for managing ignore-list").
    People should not read key names, so write them as words."""
    def words(m):
        return re.sub(r"[-_]", " ", m.group(0))
    for name in sorted((n for n in names if re.search(r"[-_]", n)), key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(name)}(?![\w-])", words, text, flags=re.I)
    return re.sub(r"(?<=[A-Za-z])_(?=[A-Za-z])", " ", text)        # snake_case values and the like


def derive_row(key, k, ui, adj, names=(), scales=None):
    """The generated entry for one key: title and subtitle always; the rest only when derived."""
    base = spec(key, k)
    r = polish(dict(base), k, ui, adj, scales)
    plain = unkey(r["title"], names)
    if plain != r["title"]:
        r["title"] = sentence_case(plain)                   # "Super hot-Keys" -> "Super hot keys"
    r["subtitle"] = unkey(r["subtitle"], names)
    row = {"title": r["title"], "subtitle": r["subtitle"]}
    if base["kind"] == "int" and r["kind"] == "choice":
        row["kind"] = "choice"
        row["choices"] = r["choices"]
    elif base["kind"] == "int":
        for f in ("min", "max", "step"):
            if r[f] != base[f]:                     # only a range the .ui spin button stated
                row.update(min=r["min"], max=r["max"], step=r["step"])
                break
        for f in ("special", "unit"):
            if f in r:
                row[f] = r[f]
    if r.get("shortcut"):
        row["shortcut"] = True
    return typeset(row)


# ---------------------------------------------------------------- whole repo
def module_ids(root):
    return sorted(p.parent.name for p in (root / "modules").glob("*/module.json"))


def load_module(root, mid, presentation):
    """(schema id, merged keys, files used, ui rows, adjustments, coded slider ranges),
    or None for modules without an extension schema."""
    man = json.loads((root / "modules" / mid / "module.json").read_text(encoding="utf-8"))
    schemas = (man.get("extension") or {}).get("schemas") or []
    if not schemas:
        return None
    schema_id, files, keys = schemas[0], [], {}
    for sid in schemas:                             # an extension's parts have a schema each: their keys are "part.key"
        prefix = sid.removeprefix(schema_id).lstrip(".")
        found = schema_files(root, mid, sid)
        for f in found:                             # oldest first, so the newest version wins
            keys.update({f"{prefix}.{k}" if prefix else k: v for k, v in parse_schema(f, sid).items()})
        files += found
    ui, adj = read_ui(root / "vendor" / mid)
    scales = read_scale_ranges(root / "vendor" / mid)
    return schema_id, keys, files, ui, adj, scales


def build(root=ROOT):
    """(data, stats, notes): the whole generated document, per-module counters, files used."""
    presentation = json.loads((root / "app/elite_app/data/presentation.json").read_text(encoding="utf-8"))
    data, stats, notes = {"_generated": HEADER}, {}, []
    for mid in module_ids(root):
        loaded = load_module(root, mid, presentation)
        if loaded is None:
            continue
        schema_id, keys, files, ui, adj, scales = loaded
        hidden = set(presentation.get(mid, {}).get("hidden", []))
        rows = {}
        for key in sorted(keys):
            k = keys[key]
            if key in hidden or "deprecated" in k["summary"].lower():
                continue
            rows[key] = derive_row(key, k, ui, adj, keys, scales)
        data[mid] = {"schema": schema_id, "rows": rows}
        stats[mid] = dict(
            keys=len(rows), ui=sum(1 for key in rows if key in ui),
            choices=sum(1 for r in rows.values() if "choices" in r),
            special=sum(1 for r in rows.values() if "special" in r),
            unit=sum(1 for r in rows.values() if "unit" in r),
            shortcut=sum(1 for r in rows.values() if r.get("shortcut")),
        )
        used = ", ".join(f.relative_to(root).as_posix() for f in files) or "none found"
        notes.append(f"{mid}: schema files {used}")
    return data, stats, notes


def render(data):
    return json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def describe_diff(old_text, new):
    """A short list of the modules and keys that differ between the file on disk and ``new``."""
    try:
        old = json.loads(old_text)
    except ValueError:
        return ["the file on disk is not valid JSON"]
    lines = []
    for mid in sorted((set(old) | set(new)) - {"_generated"}):
        a, b = old.get(mid), new.get(mid)
        if a is None or b is None:
            lines.append(f"{mid}: " + ("missing on disk" if a is None else "no longer generated"))
            continue
        ra, rb = a.get("rows", {}), b.get("rows", {})
        changed = sorted(k for k in set(ra) | set(rb) if ra.get(k) != rb.get(k))
        extra = ["schema"] if a.get("schema") != b.get("schema") else []
        if changed or extra:
            shown = ", ".join(changed[:8]) + (f" and {len(changed) - 8} more" if len(changed) > 8 else "")
            what = f"{len(changed)} keys differ ({shown})" if changed else "schema id differs"
            lines.append(f"{mid}: {what}")
    if not lines:
        lines.append(FORMAT_ONLY)
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed file is out of date")
    args = ap.parse_args(argv)
    data, stats, notes = build(ROOT)
    text = render(data)
    out = ROOT / OUT_REL
    if args.check:
        current = out.read_text(encoding="utf-8") if out.exists() else None
        if current == text:
            print("presentation.generated.json is up to date")
            return 0
        print(f"{OUT_REL} is out of date. Run: python3 -I tools/presentation_pass.py")
        if current is None:
            print("  the file does not exist")
        else:
            lines = describe_diff(current, data)
            for line in lines[:20]:
                print("  " + line)
            if lines == [FORMAT_ONLY]:                # same rows: show where the text differs
                diff = difflib.unified_diff(current.splitlines(), text.splitlines(), lineterm="", n=0)
                for line in list(diff)[:6]:
                    print("  " + line)
        return 1
    for line in notes:
        print(line)
    out.write_text(text, encoding="utf-8")
    for mid, s in stats.items():
        print(f"{mid:16} {s['keys']:4} keys, {s['ui']:3} from the extension's own .ui, {s['choices']:2} choices, "
              f"{s['special']:2} specials, {s['unit']:2} units, {s['shortcut']:2} shortcuts")
    print(f"wrote {OUT_REL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
