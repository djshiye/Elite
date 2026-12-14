"""Your setup in one file: every setting you changed in Elite, and which modules are on.

Save it on one computer, load it on another (Fedora, Ubuntu or Arch alike) and that computer's
Elite matches. The file is small JSON:

    {"elite_setup": 1, "saved": "2026-12-14T15:20:00Z", "computer": "studio", "elite": "0.1.1",
     "modules": {"fedora-glass": {"on": true, "settings": {"frost": 0.4}}, ...}}

Only settings that differ from Elite's defaults are written, so loading a file means: every module
in it goes back to Elite's defaults, then gets the file's settings and its on or off. Modules the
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
from datetime import datetime, UTC

FORMAT = 1
SUFFIX = ".elite"
MAX_BYTES = 2 * 1024 * 1024
MAX_MODULES = 64
MAX_KEYS = 4000
NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")

# Keys that hold state or history, not a choice (tools/import-defaults.py drops the same ones from
# Elite's defaults). They stay on the computer they belong to.
STATE_KEYS = {
    "*": {"prefs-visible-page", "prefs-opened"},
    "deja-window": {"capture-state-request", "known-window-titles", "known-wm-classes", "window-app-states"},
    "spawn": {"known-apps", "new-apps"},
    "trayicons": {"known-icons"},
    "dash-to-panel": {"extension-version", "primary-monitor"},
    "just-perfection": {"support-notifier-showed-version"},
}

# Settings whose entries can run a command line when picked: Dash to Panel's menus, and Spawn's
# lists (an entry that isn't an app, a path, a link or one of Spawn's own runs as a command; Spawn's
# own settings backup treats the same four keys this way). A loaded file that adds such entries
# says so in the sheet, with the commands, before anything is written.
COMMAND_KEYS = {
    "dash-to-panel": ("context-menu-entries", "panel-context-menu-commands", "show-apps-button-context-menu-commands"),
    "spawn": ("pinned-apps", "directory-shortcuts", "application-shortcuts", "context-menu-items"),
}
DESKTOP_ID = re.compile(r"^[A-Za-z0-9_.+-]+\.desktop$")


class SetupError(ValueError):
    """A file that isn't a setup Elite can load; the text says why, as a sentence."""


def is_state(mid: str, key: str) -> bool:
    return key in STATE_KEYS["*"] or key in STATE_KEYS.get(mid, ())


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
    except (UnicodeDecodeError, ValueError):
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
        if not isinstance(mid, str) or not NAME.match(mid) or not isinstance(m, dict):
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
            if not isinstance(key, str) or not NAME.match(key):
                raise SetupError("That setup file is damaged: a setting in it has no proper name.")
        out[mid] = {"on": on, "settings": {k: v for k, v in settings.items() if not is_state(mid, k)}}
    return {"saved": _text(doc.get("saved"), 40), "computer": _text(doc.get("computer"), 64),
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
        return in_pinned and not DESKTOP_ID.match(eid)
    if eid.startswith("/") or "://" in eid:
        return False
    return not DESKTOP_ID.match(eid)


def _line(name, cmd: str) -> str:
    """A command as the sheet shows it, with the name its entry shows under: the name is what you'd
    click, so a harmless name over a harmful command is plain to see."""
    cmd = cmd.strip()[:160]
    name = "".join(ch for ch in name if ch.isprintable()).strip()[:60] if isinstance(name, str) else ""
    return f"“{name}” runs {cmd}" if name and name != cmd else cmd


def commands(mid: str, key: str, value) -> list[str]:
    """The commands a command setting's value holds (Dash to Panel's menus, Spawn's lists), each with
    the name it shows under, for the sheet to show."""
    if key not in COMMAND_KEYS.get(mid, ()):
        return []
    if mid == "spawn":
        entries = value if isinstance(value, list) else []
        return [_line(e.get("name"), e["id"]) for e in entries if spawn_runs(e, key == "pinned-apps")]
    if isinstance(value, list):
        return [_line("", c) for c in value if isinstance(c, str) and c.strip()]
    if isinstance(value, str):
        try:
            entries = json.loads(value)
        except ValueError:
            return []
        if isinstance(entries, list):
            return [_line(e.get("title"), str(e.get("cmd", ""))) for e in entries
                    if isinstance(e, dict) and str(e.get("cmd", "")).strip()]
    return []


def new_commands(mid: str, key: str, value, current) -> list[str]:
    """The commands value would add that the setting doesn't hold now."""
    have = set(commands(mid, key, current))
    return [c for c in commands(mid, key, value) if c not in have]


def file_name(computer: str, day: datetime | None = None) -> str:
    """A name to save under: "Elite setup – studio – 2026-12-14.elite"."""
    day = day or datetime.now()
    host = re.sub(r"[^\w .-]", "", computer or "").strip()[:40]
    parts = ["Elite setup"] + ([host] if host else []) + [day.strftime("%Y-%m-%d")]
    return " – ".join(parts) + SUFFIX
