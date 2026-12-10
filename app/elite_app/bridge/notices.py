"""Words and small rules for the two one-time notices, toolkit-neutral.

- Takeover: Elite never leaves two copies of an extension. At login it moves a separate copy in the
  home folder aside, so its own copy runs (elite.takeover); settings and on/off choices stay. The app
  says so once, lists each copy with its old and new version, and can put any of them back.
- The glass login screen on Arch: switching from the fedora-glass package may have turned it off.
  Turn On runs Fedora Glass's own code (elite.loginglass): one password prompt, Fedora Glass's safety.
"""

from __future__ import annotations

# ---- takeover --------------------------------------------------------------------------------
TAKEOVER_TITLE = "Extensions You Already Had"
TAKEOVER_INTRO = ("Elite now runs its own copy of each of these, so there is only one and it updates with Elite. "
                  "Your settings, and which ones are on, stayed as they were. Your old copies are saved in case "
                  "you want one back.")
PUT_BACK_DONE = "Your own copy is back from your next login. Elite leaves it alone."


def summary(entries: list[dict]) -> str:
    n = len(entries)
    return (f"Elite took over {n} extension{'s' if n != 1 else ''} you already had. "
            "Your settings were kept.")


def merge_entries(unseen: list[dict], restorable: list[dict]) -> list[dict]:
    """One row per module: what the person hasn't seen yet, and every copy that can still be put back
    (can_restore=True), oldest first."""
    by_module = {e["module_id"]: dict(e, can_restore=False) for e in unseen if isinstance(e, dict) and e.get("module_id")}
    for e in restorable:
        if isinstance(e, dict) and e.get("module_id"):
            by_module[e["module_id"]] = dict(e, can_restore=True)
    return sorted(by_module.values(), key=lambda e: str(e.get("at") or ""))


def versions_text(entry: dict) -> str:
    """"Your copy 72  →  Elite's 74", in words that hold when a version is missing."""
    old, new = entry.get("version"), entry.get("elite_version")
    if old and old == new:
        return f"Your copy {old}  →  Elite’s, the same version"
    mine = f"Your copy {old}" if old else "Your copy"
    theirs = f"Elite’s {new}" if new else "Elite’s copy"
    return f"{mine}  →  {theirs}"


# ---- the glass login screen on Arch ------------------------------------------------------------
LOGIN_GLASS_TITLE = "Turn the glass login screen back on?"
LOGIN_GLASS_WHY = "If you had it on, switching to Elite turned it off."
LOGIN_GLASS_HOW = "Turn it back on with the look you last applied in Fedora Glass."
LOGIN_GLASS_TIP = ("Asks for your password, then turns on the glass login screen. You’ll see it the next time "
                   "you restart.")
LOGIN_GLASS_DONE_TITLE = "Turned back on"
LOGIN_GLASS_WAITING = "Fedora Glass is asking for your password…"
LOGIN_GLASS_FALLBACK = ("Fedora Glass couldn’t do it from here, so it is open now. On its Lock page, click "
                        "Turn on glass login screen.")
LOGIN_GLASS_LATER = "You can turn it on any time in Fedora Glass, on its Lock page."


def login_glass_card(pending: dict | None) -> dict | None:
    """What the card shows for a pending reminder from the core, or None when there is nothing to ask."""
    if not isinstance(pending, dict):
        return None
    title = pending.get("title") if isinstance(pending.get("title"), str) and pending.get("title") else LOGIN_GLASS_TITLE
    why = pending.get("why") if isinstance(pending.get("why"), str) and pending.get("why") else LOGIN_GLASS_WHY
    return {"title": title, "why": why, "how": LOGIN_GLASS_HOW, "tip": LOGIN_GLASS_TIP}


def login_glass_outcome(result) -> dict:
    """The card's next state after Turn On: {phase, note, warn, message, fallback}.

    phase "on": done (message says what happens next); "failed": nothing changed and it says why (warn);
    "": ask again with a note (a closed password prompt, say). fallback: open Fedora Glass's own page.
    """
    if isinstance(result, BaseException):
        return {"phase": "failed", "note": f"Nothing was changed: {result}", "warn": True, "message": "",
                "fallback": False}
    if not isinstance(result, dict):
        return {"phase": "failed", "note": "Nothing was changed.", "warn": True, "message": "", "fallback": False}
    message = str(result.get("message") or "")
    if result.get("ok"):
        return {"phase": "on", "note": "", "warn": False, "message": message, "fallback": False}
    if result.get("fallback"):
        return {"phase": "failed", "note": LOGIN_GLASS_FALLBACK, "warn": True, "message": message, "fallback": True}
    failed = bool(result.get("failed"))
    return {"phase": "failed" if failed else "", "note": message, "warn": failed, "message": "", "fallback": False}
