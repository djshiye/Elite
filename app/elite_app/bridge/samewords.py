"""What the screens say of the same setup on every computer: Bridge.same, the sentences in it, and the toasts."""

from __future__ import annotations

import os
from pathlib import Path

from . import restorepoints, samefolder, samesetup, setupfile

# mode: "off"; "asking": you choose whose setup it will be (`plan` says what changes here for theirs); or "on". why: what it
# asks for: "" when this computer starts, "met" when another one turns out to use the folder too, with a setup of its own,
# "wiped" when the settings here are gone. names: the computers that share a setup, inside a sentence; waiting: those that
# have another one, until you answer there.
OFF = {"mode": "off", "why": "", "busy": False, "error": "", "folder": "", "place": "", "missing": False, "computers": [],
       "names": "", "waiting": "", "held": [], "notes": [], "last": {}, "modules": [], "plan": {}, "suggestions": []}


def joined(words: list[str]) -> str:
    return f"{', '.join(words[:-1])} and {words[-1]}" if len(words) > 1 else "".join(words)


def who(ids: list[str], docs: list[dict], quoted: bool = False) -> str:
    """Computers inside a sentence: "laptop and tv", or "your other computer" for one that its name doesn't tell apart
    (this computer or another one has the same). quoted: the names in quotation marks, where a sentence asks you to
    allow something: whoever can write to the folder chose them."""
    names = [samefolder.computer_name(), *(d["computer"] for d in docs)]
    known = sorted(d["computer"] for d in docs if d["id"] in ids and d["computer"] and names.count(d["computer"]) == 1)
    rest = len(set(ids)) - len(known)
    if quoted:
        known = [f"“{name}”" for name in known]
    if known:
        return joined([*known, *(["another one"] if rest == 1 else [f"{rest} others"] if rest else [])])
    if rest == 1:
        return "your other computer" if [d["id"] for d in docs] == list(ids) else "another computer"
    return "your other computers"


def settings(n: int) -> str:
    return "1 setting" if n == 1 else f"{n} settings"


def tilde(path: str, home: Path) -> str:
    """A path in your home folder, as people write it."""
    return "~" + path[len(str(home)):] if path.startswith(str(home) + os.sep) else path


def _title(b, mid: str, key: str) -> str:
    model = b._models.get(mid)
    return str(((model.row(key) if model else None) or {}).get("title") or key)


def _parts(b, changes: list) -> tuple[list[tuple[str, str]], list[str]]:
    """What changed: (module's name, setting's name) each, and the modules turned on or off, in words. A menu's two
    lists are one setting."""
    sets, turns = [], []
    for mid, key, _before, now in changes:
        if key == samesetup.ON:
            turns.append(f"{b._module_name(mid)} turned {'on' if now else 'off'}")
        elif now is not None:                    # None: Fedora Glass, turned on, works it out
            sets.append((b._module_name(mid), _title(b, mid, key)))
    return list(dict.fromkeys(sets)), turns


def arrived(b, changes: list, them: str) -> str:
    """The toast: "“Menu height” now matches laptop", "Spawn turned off, as on laptop"."""
    sets, turns = _parts(b, changes)
    if not sets:
        return f"{joined(turns)}, as on {them}"
    what = f"“{sets[0][1]}” now matches {them}" if len(sets) == 1 else f"{settings(len(sets))} now match {them}"
    return what + (f", and {joined(turns)}" if turns else "")


def offers(found: list[dict], home: Path) -> list[dict]:
    """The folders the sheet offers, with their paths as people write them."""
    return [{**f, "shown": tilde(f["path"], home)} for f in found]


def words(b, state: dict, docs: list[dict], problems: list[str], *, held: dict | None = None, desk) -> dict:
    """Bridge.same for a computer that follows a folder, or is about to."""
    folder, near = Path(state["folder"]), [d["id"] for d in samesetup.company(state, docs)]
    far = [d["id"] for d in docs if d["id"] not in near]
    others = [{"id": d["id"], "name": d["computer"] or "Another computer", "waits": d["id"] in far,
               "when": b.when(d["at"] // 1000) if d["at"] else ""} for d in docs]
    waiting, notes = _held(b, held or {}, docs, desk)
    asking, inner = bool(state["ask"]) or held is None, folder.name == samefolder.SUBFOLDER
    return {"folder": tilde(str(folder), b._same.home), "place": folder.parent.name if inner else folder.name,
            "why": state["ask"], "computers": others, "names": who(near, docs) if near else "",
            "waiting": who(far, docs) if far else "", "held": waiting, "notes": list(dict.fromkeys([*problems, *notes])),
            "last": _last(b, state["last"], docs),
            "plan": _plan(b, state, docs, desk) if asking else {},
            "modules": [{"id": m["id"], "name": m["name"], "same": m["id"] not in state["apart"]} for m in b._qml_modules
                        if m["available"] and b._statuses.get(m["id"], {}).get("installed")]}


def _held(b, held: dict, docs: list[dict], desk) -> tuple[list[dict], list[str]]:
    """The changes that wait: those with commands in them, by module, for you to answer ("no": you kept this computer
    as it is, and can still change your mind), and a sentence for what can't be used here."""
    waiting, notes, unknown = {}, [], []
    for (mid, key), e in held.items():
        if e["ask"]:
            w = waiting.setdefault((mid, e["no"]), {"id": mid, "name": b._module_name(mid), "no": e["no"], "commands": [], "ask": [],
                                                    "from": []})
            w["ask"].append(list(e["ask"]))
            w["from"].append(e["by"])
            w["commands"] += desk.new_commands(mid, key, e["v"])
        elif e["why"] == "commands":
            pass                                 # the names of a menu, which wait with its commands
        elif e["why"] == "unknown":
            unknown.append(e["by"])
        else:
            why = e.get("text") or "Its picture isn’t on this computer."
            notes.append(f"{b._module_name(mid)}’s “{_title(b, mid, key)}” stays as it is here. {why}")
    if unknown:
        need = "needs" if len(unknown) == 1 else "need"
        notes.append(f"{settings(len(unknown))} from {who(unknown, docs)} {need} a newer Elite here.")
    out = []
    for w in waiting.values():
        w["from"] = who(sorted(set(w["from"])), docs, quoted=True)
        if (lines := setupfile.lines_to_read(w["commands"])) is None:
            notes.append(f"{w['name']} got more commands from {w['from']} than Elite can show you, so they are left out here.")
        else:
            out.append({**w, "commands": lines})
    return out, notes


def _last(b, last: dict | None, docs: list[dict]) -> dict:
    """The last change that came in: "3 settings in Spawn, from laptop" with their names, or "5 settings and Wheelguard
    turned off, from laptop and tv" with the modules'."""
    if not last:
        return {}
    sets, turns = _parts(b, last["changes"])
    mods, titles = list(dict.fromkeys(m for m, _ in sets)), [t for _, t in sets]
    what = [f"“{titles[0]}”" if len(sets) == 1 else settings(len(sets))] if sets else []
    if len(mods) == 1:
        what[0] += f" in {mods[0]}"
    return {"title": f"{joined([*what, *turns])}, from {who(last['from'], docs)}", "when": b.when(last["t"] // 1000),
            "names": mods if len(mods) > 1 else titles if len(titles) > 1 else []}


def _plan(b, state: dict, docs: list[dict], desk) -> dict:
    """What this computer would change to be like the others, module by module, as the sheet for a setup file has it."""
    mods, n = {}, 0
    taken, held = samesetup.preview(state, docs, desk)
    for (mid, key), e in taken.items():
        m = mods.setdefault(mid, {"id": mid, "name": b._module_name(mid), "set": [], "reset": [], "turn": ""})
        if key == samesetup.ON:
            m["turn"] = "on" if e["v"] else "off"
        else:
            n += 1
            m["reset" if restorepoints.same(desk.default(mid, key), e["v"]) else "set"].append(_title(b, mid, key))
    order = {m["id"]: i for i, m in enumerate(b._qml_modules)}
    return {"modules": sorted(mods.values(), key=lambda m: order.get(m["id"], len(order))), "changes": n,
            "commands": sum(1 for e in held.values() if e["why"] == "commands")}
