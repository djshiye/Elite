#!/usr/bin/env python3
"""Turn a settings snapshot from Dino's desktop into Elite's out-of-box defaults.

The snapshot is the file the one-line command in defaults/README.md writes: a `dconf dump` of
/org/gnome/shell/extensions/, then `### enabled`, `### wheelguard` and `### glass` blocks.

    python3 -I tools/import-defaults.py SNAPSHOT [--out defaults]

Only preferences are kept. The Elite repository is public, so anything that records what the
user did (window titles, app histories, seen icons, version stamps) is dropped here, before it
can reach a commit. Both lists below are allowlists or denylists on purpose: a section or key
nobody looked at yet stays out until someone adds it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# dconf sections (relative to /org/gnome/shell/extensions/) that belong to an Elite module.
# A trailing "/*" also takes the sub-paths (relocatable settings, such as Spawn's folders).
KEEP_SECTIONS = (
    "dash-to-panel",
    "just-perfection",
    "extension-list",
    "deja-window",
    "spawn",
    "spawn/folders/*",
    "trayicons",
    "clipperino",
    "wheelguard",
    "soundmix",
    "liquid-glass",
)

# Keys that hold state or history, never preferences. "*" means every section.
DROP_KEYS = {
    "*": {"prefs-visible-page", "prefs-opened"},
    "deja-window": {"capture-state-request", "known-window-titles", "known-wm-classes",
                    "window-app-states"},
    "spawn": {"known-apps", "new-apps"},
    "trayicons": {"known-icons"},
    # primary-monitor names a monitor by its id (vendor and serial number): never ship it.
    "dash-to-panel": {"extension-version", "primary-monitor"},
    "just-perfection": {"support-notifier-showed-version"},
}

BASE = "/org/gnome/shell/extensions/"
# Elite module id -> its settings path under BASE (Fedora Glass kept its old name there).
MODULE_PATHS = {
    "dash-to-panel": "dash-to-panel",
    "just-perfection": "just-perfection",
    "extension-list": "extension-list",
    "deja-window": "deja-window",
    "spawn": "spawn",
    "trayicons": "trayicons",
    "clipperino": "clipperino",
    "wheelguard": "wheelguard",
    "soundmix": "soundmix",
    "fedora-glass": "liquid-glass",
}
PATH_MODULES = {v: k for k, v in MODULE_PATHS.items()}
# Snapshot block -> (module, file name under modules/<id>/defaults/).
JSON_BLOCKS = {"wheelguard": ("wheelguard", "config.json"),
               "glass": ("fedora-glass", "settings.json")}

# Dash to Panel keeps these per monitor, as JSON keyed by a monitor id: vendor plus serial number
# from Mutter (such as "SAM-<serial>"), else the connector ("DP-1"), else the screen index. An id
# from Dino's desk would match no one else's monitor (and a serial number does not belong in a
# public repository), so the import keys them by screen index "0".."5" instead. Dash to Panel
# reads an index key for that screen and, when it starts, rewrites index keys to the ids of the
# monitors actually connected (adjustMonitorSettings in vendor/dash-to-panel/src/panelSettings.js).
DTP_MONITOR_KEYS = ("panel-anchors", "panel-element-positions", "panel-lengths",
                    "panel-positions", "panel-sizes")
DTP_SCREENS = 6
# The single-value keys Dash to Panel falls back to for a screen with no entry.
DTP_FALLBACKS = {"panel-sizes": "panel-size", "panel-positions": "panel-position"}

SECTION = re.compile(r"^\[([A-Za-z0-9_./-]+)\]$")
KEY = re.compile(r"^([a-z0-9][a-z0-9-]*)=(.*)$")


def split_snapshot(text: str) -> dict[str, str]:
    """The snapshot's blocks: "dconf" and the names after each `### ` line."""
    blocks: dict[str, list[str]] = {"dconf": []}
    cur = "dconf"
    for line in text.splitlines():
        if line.startswith("### "):
            cur = line[4:].strip()
            blocks[cur] = []
        else:
            blocks[cur].append(line)
    return {k: "\n".join(v).strip() + "\n" for k, v in blocks.items()}


def _kept_section(name: str) -> bool:
    for s in KEEP_SECTIONS:
        if s.endswith("/*"):
            if name.startswith(s[:-1]) and "/" not in name[len(s) - 1:]:
                return True
        elif name == s:
            return True
    return False


def _base(name: str) -> str:
    return name.split("/", 1)[0]


def parse_dconf(text: str) -> dict[str, dict[str, str]]:
    """A dconf dump as {section: {key: value}}; values stay GVariant text, untouched."""
    out: dict[str, dict[str, str]] = {}
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        m = SECTION.match(line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, {})
            continue
        m = KEY.match(line)
        if not m or cur is None:
            raise ValueError(f"not a dconf dump line: {line[:60]!r}")
        out[cur][m.group(1)] = m.group(2)
    return out


def filter_dconf(sections: dict[str, dict[str, str]]) -> tuple[dict[str, dict[str, str]], list[str]]:
    kept: dict[str, dict[str, str]] = {}
    dropped: list[str] = []
    for name, keys in sections.items():
        if not _kept_section(name):
            dropped.append(f"[{name}] (not an Elite module)")
            continue
        deny = DROP_KEYS["*"] | DROP_KEYS.get(name, set()) | DROP_KEYS.get(_base(name), set())
        good = {k: v for k, v in keys.items() if k not in deny}
        dropped += [f"[{name}] {k}" for k in keys if k in deny]
        if name == "dash-to-panel":
            good = by_screen_index(good)
        if good:
            kept[name] = good
    return kept, dropped


def _gvariant_str(text: str) -> str:
    """The content of a GVariant string literal as `dconf dump` writes one ('...')."""
    if len(text) < 2 or text[0] != "'" or text[-1] != "'":
        raise ValueError(f"not a string value: {text[:40]!r}")
    return re.sub(r"\\(.)", r"\1", text[1:-1])


def _gvariant_quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def by_screen_index(keys: dict[str, str]) -> dict[str, str]:
    """Dash to Panel's per-monitor keys, re-keyed by screen index (see DTP_MONITOR_KEYS).

    Each screen gets the setting most of Dino's monitors use (ties: the one listed first), so on
    Dino's desk, where the monitors share one layout, the result looks the same as before; on any
    other desk every screen gets that layout. Also sets the fallback keys from it.
    """
    out = dict(keys)
    for name in DTP_MONITOR_KEYS:
        if name not in keys:
            continue
        per_monitor = json.loads(_gvariant_str(keys[name]))
        if not isinstance(per_monitor, dict) or not per_monitor:
            continue
        values = [json.dumps(v, separators=(",", ":")) for v in per_monitor.values()]
        common = max(values, key=lambda v: (values.count(v), -values.index(v)))
        value = json.loads(common)
        out[name] = _gvariant_quote(json.dumps({str(i): value for i in range(DTP_SCREENS)},
                                               separators=(",", ":")))
        if name in DTP_FALLBACKS:
            fb = DTP_FALLBACKS[name]
            out[fb] = str(value) if isinstance(value, int) else _gvariant_quote(str(value))
    return out


def split_by_module(sections: dict[str, dict[str, str]]) -> dict[str, dict[str, dict[str, str]]]:
    """{module: {section relative to the module's path ("/" for its root): keys}}."""
    out: dict[str, dict[str, dict[str, str]]] = {}
    for name, keys in sections.items():
        base, _, rest = name.partition("/")
        out.setdefault(PATH_MODULES[base], {})[rest or "/"] = keys
    return out


def format_dconf(sections: dict[str, dict[str, str]]) -> str:
    parts = []
    for name in sorted(sections):
        body = "\n".join(f"{k}={v}" for k, v in sorted(sections[name].items()))
        parts.append(f"[{name}]\n{body}\n")
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("snapshot", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "modules",
                    help="the modules folder (default: this repository's)")
    a = ap.parse_args(argv)

    blocks = split_snapshot(a.snapshot.read_text(encoding="utf-8"))
    kept, dropped = filter_dconf(parse_dconf(blocks["dconf"]))

    for module, files in sorted(split_by_module(kept).items()):
        mdir = a.out / module
        mdir.mkdir(parents=True, exist_ok=True)
        path = f"{BASE}{MODULE_PATHS[module]}/"
        header = (f"# path: {path}\n"
                  "# Elite's out-of-box settings for this module, in `dconf dump` format relative\n"
                  "# to the path above. Made by tools/import-defaults.py; re-import to change.\n\n")
        (mdir / "defaults.ini").write_text(header + format_dconf(files), encoding="utf-8")

    for block, (module, name) in JSON_BLOCKS.items():
        if block in blocks and blocks[block].strip():
            data = json.loads(blocks[block])          # refuses anything that is not JSON
            dest = a.out / module / "defaults" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        else:
            print(f"note: no {block} block in the snapshot; left as it was", file=sys.stderr)

    print(f"kept {sum(map(len, kept.values()))} settings in {len(kept)} sections; dropped:")
    for d in dropped:
        print("  -", d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
