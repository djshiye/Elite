"""Your setup in one file: every setting you changed in Elite, and which modules are on.

Save it on one computer, load it on another (Fedora, Ubuntu or Arch alike) and that computer's
Elite matches. The file is small JSON:

    {"elite_setup": 1, "saved": "2026-12-14T15:20:00Z", "computer": "studio", "elite": "0.1.1",
     "modules": {"fedora-glass": {"on": true, "settings": {"frost": 0.4}}, ...}}

Only settings that differ from Elite's defaults are written, so loading a file means: every module
in it goes back to Elite's defaults, then gets the file's settings and its on or off. Only what
Everglass works out by itself on each computer (GLASS_KEYS) stays as it is while it is on. Modules the
file doesn't name are left alone, and so is any setting this Elite doesn't show (an older or newer
Elite, or an unknown module): those are counted and said, never guessed at.

A setup file is read as untrusted data. It is size-capped, every name must look like a module id or
a setting name, and every value is checked against the setting's own type, range and choices
(ModuleModel.check) before anything is written: a file with one bad value changes nothing.
Settings that hold state or history rather than a choice (apps seen, icons seen, the monitor's
serial number) are never written to a file nor read from one.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, UTC

FORMAT = 1
SUFFIX = ".elite"
MAX_BYTES = 2 * 1024 * 1024
MAX_MODULES = 64
MAX_KEYS = 4000
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,127}")

# Keys that hold state or history, not a choice (tools/import-defaults.py drops the same ones from
# Elite's defaults), or that something is paused right now. They stay on the computer they belong to.
STATE_KEYS = {
    "*": {"prefs-visible-page", "prefs-opened"},
    "clipperino": {"pause-recording"},
    "everbar": {"parts-off", "parts-waiting", "imported", "replaced-extensions", "changed-start-in-overview",
                "primary-monitor", "intellihide-persisted-state", "desktop-tweaks.changed-start-in-overview",
                "window-memory.paused", "window-memory.per-app-rules", "window-memory.request",
                "window-memory.saved-states"},
    # In setups from before Everbar (SUCCEEDED):
    "deja-window": {"capture-state-request", "known-window-titles", "known-wm-classes", "window-app-states"},
    "spawn": {"known-apps", "new-apps"},
    "trayicons": {"known-icons"},
    "dash-to-panel": {"extension-version", "primary-monitor"},
    "just-perfection": {"support-notifier-showed-version"},
}

# Settings of other modules that Everglass writes while it is on, worked out from its own look and from this
# computer's style, accent and wallpaper (dtp_values and arcmenu_values in its render/shell.py). They belong to
# that look on this computer: another one's Everglass works out its own.
GLASS = "fedora-glass"
GLASS_KEYS = {
    "everbar": frozenset({
        "trans-use-custom-bg", "trans-bg-color", "trans-use-custom-opacity", "trans-panel-opacity",
        "trans-use-dynamic-opacity", "preview-use-custom-opacity", "preview-custom-opacity", "trans-use-custom-gradient",
        "trans-use-border", "trans-border-width", "trans-border-use-custom-color", "trans-border-custom-color",
        "global-border-radius", "panel-top-bottom-margins", "panel-side-margins", "panel-top-bottom-padding",
        "panel-side-padding", "highlight-appicon-hover-background-color", "highlight-appicon-pressed-background-color",
        "highlight-appicon-hover-border-radius", "focus-highlight-color", "focus-highlight-opacity", "dot-style-focused",
        "dot-style-unfocused", "dot-size", "dot-color-override", "dot-color-1", "dot-color-2", "dot-color-3",
        "dot-color-4", "dot-color-unfocused-different", "dot-color-unfocused-1", "dot-color-unfocused-2",
        "dot-color-unfocused-3", "dot-color-unfocused-4", "desktop-line-use-custom-color", "desktop-line-custom-color",
        "window-preview-title-font-color"}),
    "spawn": frozenset({
        "override-menu-theme", "menu-background-color", "menu-foreground-color", "menu-border-color", "menu-border-width",
        "menu-border-radius", "menu-separator-color", "menu-item-hover-bg-color", "menu-item-hover-fg-color",
        "menu-item-active-bg-color", "menu-item-active-fg-color", "search-entry-border-radius", "menu-button-fg-color",
        "menu-button-bg-color", "menu-button-hover-bg-color", "menu-button-hover-fg-color", "menu-button-active-bg-color",
        "menu-button-active-fg-color", "menu-button-border-radius", "menu-button-border-width",
        "menu-button-border-color"}),
}

# Settings whose entries can run a command line when picked: Everbar's menus, and Spawn's
# lists (an entry that isn't an app, a path, a link or one of Spawn's own runs as a command; Spawn's
# own settings backup treats the same four keys this way). A loaded file that adds such entries
# says so in the sheet, with every command, before anything is written.
COMMAND_KEYS = {
    "everbar": ("context-menu-entries", "show-apps-button-context-menu-commands"),
    "spawn": ("pinned-apps", "directory-shortcuts", "application-shortcuts", "context-menu-items"),
}
DESKTOP_ID = re.compile(r"[A-Za-z0-9_.+-]+\.desktop")
# What a sheet can list for someone to read: a file that adds more commands than this isn't loaded.
MOST_COMMANDS, MOST_TEXT = 200, 20_000
GAP = re.compile(r" {4,}")
FOREIGN = re.compile(r"[^\x00-\x7f]{41,}")
# Characters that draw nothing, though Python calls them printable: fillers, the marks that only pick a letter's
# shape (Unicode's Default_Ignorable_Code_Point), the empty braille cell, a note without a head, and the one Qt
# keeps for a picture in the text.
BLANK = frozenset(map(chr, (0x34f, 0x115f, 0x1160, 0x17b4, 0x17b5, *range(0x180b, 0x1810), 0x2800, 0x3164,
                            *range(0xfe00, 0xfe10), 0xffa0, 0xfffc, 0x1d159, *range(0xe0100, 0xe01f0))))
HOST = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}", re.IGNORECASE | re.ASCII)
# A menu kept in two lists, its commands and the names they show under: Everbar shows the menu only
# while both are the same length, so one is never taken over without the other.
COMMAND_NAMES = {
    "everbar": {"show-apps-button-context-menu-titles": "show-apps-button-context-menu-commands"},
}

# Everbar does the work of four modules an earlier Elite had, each as one of its parts. Setups saved then (files,
# restore points, the other computers' in a shared folder) still name those. {old module: (new one, its part, what
# goes before a setting's name there)}. The bar's settings are Everbar's own; the switch of a part is "parts.<part>".
SUCCEEDED = {
    "dash-to-panel": ("everbar", "bar", ""),
    "just-perfection": ("everbar", "desktop-tweaks", "desktop-tweaks."),
    "deja-window": ("everbar", "window-memory", "window-memory."),
    "extension-list": ("everbar", "extension-menu", "extension-menu."),
}
RENAMED = {("deja-window", "show-window-menu"): "show-in-window-menu",
           ("deja-window", "show-quick-settings"): "show-in-quick-settings"}


class SetupError(ValueError):
    """A file that isn't a setup Elite can load; the text says why, as a sentence."""


def is_state(mid: str, key: str) -> bool:
    return key in STATE_KEYS["*"] or key in STATE_KEYS.get(mid, ())


def glass_keeps(on: bool, parts) -> dict[str, frozenset[str]]:
    """The settings of each other module that Everglass keeps while it is on. parts: its own switches, by
    module: one it leaves alone ("everbar": false) is the person's, like any other setting."""
    parts = parts if isinstance(parts, dict) else {}
    return {mid: keys for mid, keys in GLASS_KEYS.items() if on and parts.get(mid) is not False}


def new_name(mid: str, key: str) -> tuple[str, str]:
    """(module, setting) as they are named now, for a setting an old setup names. key "" is the module's on or off."""
    if mid not in SUCCEEDED:
        return mid, key
    new, part, prefix = SUCCEEDED[mid]
    if not key or (mid, key) == ("deja-window", "functionality-enabled"):
        return new, f"parts.{part}"
    return new, prefix + RENAMED.get((mid, key), key)


def as_now(mods: dict[str, dict]) -> dict[str, dict]:
    """A setup's modules, with the ones Everbar took over from as its parts. They were on or off by themselves:
    Everbar is on when one of them was, without the parts that were off."""
    out: dict[str, dict] = {mid: m for mid, m in mods.items() if mid not in SUCCEEDED}
    for mid, m in mods.items():
        if mid not in SUCCEEDED or SUCCEEDED[mid][0] in mods:
            continue                             # (a setup that has Everbar's own settings says it all)
        new = out.setdefault(SUCCEEDED[mid][0], {"on": None, "settings": {}})
        if m["on"] is not None:
            new["on"] = bool(new["on"]) or m["on"]
        settings = {new_name(mid, key)[1]: v for key, v in m["settings"].items()}
        if m["on"] is False:
            settings[new_name(mid, "")[1]] = False
        if mid == "dash-to-panel" and m["settings"].get("group-apps") is False \
                and m["settings"].get("group-apps-label-max-width") != 0:
            settings["show-window-titles"] = True     # there, names came with every window having its own button
        new["settings"] |= settings
    for new, m in out.items():
        parts = [new_name(mid, "")[1] for mid, (to, *_rest) in SUCCEEDED.items() if to == new and mid in mods]
        if new not in mods and m["on"] is False:
            for key in parts:                    # all of them were off: that is Everbar's own switch
                m["settings"].pop(key, None)
    return out


def build(modules: dict[str, dict], *, saved: datetime | None = None, computer: str = "", elite: str = "") -> dict:
    """The file's content. modules: {id: {"on": bool, "settings": {key: value}}} (changed settings only)."""
    out = {}
    for mid, m in modules.items():
        settings = {k: v for k, v in (m.get("settings") or {}).items() if not is_state(mid, k)}
        out[mid] = {"on": bool(m.get("on")), "settings": settings}
    when = (saved or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    return {"elite_setup": FORMAT, "saved": when.isoformat().replace("+00:00", "Z"),
            "computer": str(computer)[:64], "elite": str(elite)[:32], "modules": out}


def dumps(doc: dict) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def parse(data: bytes) -> dict:
    """A setup file's bytes as {"saved", "computer", "elite", "modules": {id: {"on": bool|None,
    "settings": {key: value}}}}. Checks the shape only; values are checked against each setting
    by the caller (ModuleModel.check). Raises SetupError."""
    if len(data) > MAX_BYTES:
        raise SetupError("That file is too big to be an Elite setup.")
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise SetupError("That file isn’t an Elite setup.") from None
    if not isinstance(doc, dict) or "elite_setup" not in doc:
        raise SetupError("That file isn’t an Elite setup.")
    version = doc.get("elite_setup")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise SetupError("That file isn’t an Elite setup.")
    if version > FORMAT:
        raise SetupError("That setup was saved by a newer Elite. Update Elite on this computer, then load it.")
    mods = doc.get("modules")
    if not isinstance(mods, dict) or len(mods) > MAX_MODULES:
        raise SetupError("That setup file is damaged: it has no list of modules.")
    out, total = {}, 0
    for mid, m in mods.items():
        if not isinstance(mid, str) or not NAME.fullmatch(mid) or not isinstance(m, dict):
            raise SetupError("That setup file is damaged: a module in it has no proper name.")
        on = m.get("on")
        if on is not None and not isinstance(on, bool):
            raise SetupError("That setup file is damaged: a module is neither on nor off.")
        settings = m.get("settings", {})
        if not isinstance(settings, dict):
            raise SetupError("That setup file is damaged: a module’s settings aren’t a list of settings.")
        total += len(settings)
        if total > MAX_KEYS:
            raise SetupError("That setup has more settings than Elite has.")
        for key in settings:
            if not isinstance(key, str) or not NAME.fullmatch(key):
                raise SetupError("That setup file is damaged: a setting in it has no proper name.")
        out[mid] = {"on": on, "settings": {k: v for k, v in settings.items() if not is_state(mid, k)}}
    out = as_now(out)
    computer = _text(doc.get("computer"), 64)
    # Only what can be a computer's name: a sentence there would read as Elite's own words.
    return {"saved": _text(doc.get("saved"), 40), "computer": computer if HOST.fullmatch(computer) else "",
            "elite": _text(doc.get("elite"), 32), "modules": out}


def _text(v, limit: int) -> str:
    return "".join(ch for ch in v[:limit] if ch.isprintable()) if isinstance(v, str) else ""


def saved_at(text: str) -> datetime | None:
    """When the file was saved, from its "saved" field, or None."""
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def spawn_runs(entry, in_pinned: bool) -> bool:
    """Whether Spawn runs this entry as a command line (Spawn's core/entries.js isCommandEntry)."""
    if not isinstance(entry, dict):
        return False
    eid = entry.get("id")
    if not isinstance(eid, str) or not eid.strip():
        return False
    if in_pinned and entry.get("isFolder") == "true":
        return False
    if eid.startswith(("Spawn_", "ArcMenu_")):
        return False
    if eid.endswith(".desktop"):
        return in_pinned and not DESKTOP_ID.fullmatch(eid)
    if eid.startswith("/") or "://" in eid:
        return False
    return not DESKTOP_ID.fullmatch(eid)


def menu_entries(text: str) -> list[dict]:
    """Everbar's own right-click entries, from the text it keeps them in. Raises ValueError for text
    it can't use, or that reads differently here than there: nobody could be shown what that would run."""
    def refuse(name):
        raise ValueError(f"{name} isn't JSON")
    try:
        entries = json.loads(text, parse_constant=refuse)
    except RecursionError as err:
        raise ValueError("nested too deep") from err
    if not isinstance(entries, list) or not all(
            isinstance(e, dict) and isinstance(e.get("cmd"), str) and isinstance(e.get("title", ""), str) for e in entries):
        raise ValueError("not a list of entries")
    return entries


def commands(mid: str, key: str, value) -> list[tuple[str, str]]:
    """The commands a command setting's value holds (Everbar's menus, Spawn's lists), whole and as
    they are, each with the name it shows under ("" for none)."""
    if key not in COMMAND_KEYS.get(mid, ()):
        return []
    if mid == "spawn":
        entries = value if isinstance(value, list) else []
        return [(_name(e.get("name")), e["id"]) for e in entries if spawn_runs(e, key == "pinned-apps")]
    if isinstance(value, list):
        return [("", c) for c in value if isinstance(c, str) and c.strip()]
    if not isinstance(value, str):
        return []
    try:
        return [(_name(e.get("title")), e["cmd"]) for e in menu_entries(value) if e["cmd"].strip()]
    except ValueError:
        return [("", value)] if value.strip() else []       # never passed over: shown as it is


def _name(v) -> str:
    return v if isinstance(v, str) else ""


def new_commands(mid: str, key: str, value, current) -> list[tuple[str, str]]:
    """The commands value would add that the setting doesn't hold now."""
    have = set(commands(mid, key, current))
    return [c for c in commands(mid, key, value) if c not in have]


def command_lines(found: list[tuple[str, str]]) -> list[str]:
    """Commands as a sheet lists them: each once, and whole. The name comes with it: that is what you'd click, so
    a harmless name over a harmful command is plain to see."""
    lines = []
    for name, cmd in dict.fromkeys(found):
        name = in_plain_sight(name.replace("“", '"').replace("”", '"'), 60)
        cmd = in_plain_sight(cmd)
        lines.append(f"“{name}” runs {cmd}" if name and name != cmd else cmd)
    return lines


def lines_to_read(found: list[tuple[str, str]]) -> list[str] | None:
    """command_lines, or None when they are more than anyone reads through."""
    if len(set(found)) > MOST_COMMANDS or sum(len(cmd) for _name, cmd in set(found)) > MOST_TEXT:
        return None
    lines = command_lines(found)
    return lines if sum(map(len, lines)) <= MOST_TEXT else None


def in_plain_sight(text: str, limit: int = 0) -> str:
    """text on one line with nothing hidden in it: characters that draw nothing (a line break, a character that
    turns the text around, a filler) are written out, and so are marks piled on one letter and a long row of
    letters that aren't ASCII, which a font may not have. A long gap is counted, and what is over limit too."""
    out, marks = [], 0
    for c in text.strip():
        marks = marks + 1 if unicodedata.category(c) in ("Mn", "Me") else 0
        out.append(c if c.isprintable() and c not in BLANK and marks < 4 else _spelled(c))
    line = FOREIGN.sub(lambda m: "".join(map(_spelled, m[0])), "".join(out))
    line = GAP.sub(lambda m: f" [{len(m[0])} spaces] ", line)
    over = len(line) - limit if limit else 0
    return line if over <= 0 else f"{line[:limit]} … [{over:,} more character{'s' if over > 1 else ''}]"


def _spelled(c: str) -> str:
    return c.encode("unicode_escape").decode("ascii")


def file_name(computer: str, day: datetime | None = None) -> str:
    """A name to save under: "Elite setup – studio – 2026-12-14.elite"."""
    day = day or datetime.now()
    host = re.sub(r"[^\w .-]", "", computer or "").strip()[:40]
    parts = ["Elite setup"] + ([host] if host else []) + [day.strftime("%Y-%m-%d")]
    return " – ".join(parts) + SUFFIX
