"""The same setup on every computer: whose change is the newest, and what comes in here.

Each computer's Elite keeps one small file of its own in a folder you already sync (samefolder.py), with every
setting changed on it, when, and on which computer:

    {"elite_same_setup": 1, "id": "5f0c1a2b3c4d", "computer": "studio", "elite": "0.4.0", "at": 1766368900456,
     "group": [1766368800123, "5f0c1a2b3c4d"],
     "modules": {"spawn": {"on": {"t": 1766368800123, "by": "5f0c1a2b3c4d", "v": true},
                           "settings": {"menu-height": {"t": 1766368800123, "by": "5f0c1a2b3c4d", "v": 640},
                                        "avatar-style": {"t": 1766368900456, "by": "0a1b2c3d4e5f", "v": 0, "d": true}}}}}

"d": the value is Elite's own default there, so the computer that takes it over puts it back to the default too when
its Elite has the same one. Elite reads the other computers' files and takes over what is newer than its own, setting
by setting. So:

* No two computers ever write the same file: a sync app has no conflict to solve, and its "conflicted copy" files are
  never read.
* The newest change to a setting wins on every computer, in whatever order the files arrive. "Newest" doesn't trust
  the clocks alone: a change made after seeing another one is always later than it.
* Only a choice travels. A module's on or off goes out when you switch it in Elite, never because GNOME stopped it. A
  setting that shows another value because another screen was plugged in hasn't changed, and the colours that
  Everglass works out for one desktop are that desktop's own. A computer whose settings are all gone at once asks you
  instead of telling the others.
* Two setups are never mixed. Computers that share one are a "group", named by when and where it began. One that finds
  an older group in the folder asks you whose setup they share, also when the sync app brought those files only after
  it had started a group of its own. Until you answer, neither takes the other's settings for changes.
* What the others say is untrusted data, as any setup file is (setupfile.py): every value is checked against its
  setting before it is written. A setting that would add a command is held until you say yes, and one this Elite can't
  use is left alone.

No Qt and no files here. `desk` (desk.py) reads and changes this computer's settings.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets

from . import restorepoints, setupfile

FORMAT = 1
ID = re.compile(r"[0-9a-f]{12}")
NOT_IN_NAMES = re.compile(r"[^\w .'’()+-]")      # a computer's name, which is said inside Elite's own sentences
MAX_NAME = 40
ON = ""                         # the "key" of a module's own on or off, beside its settings' names
MAX_TIME = 2 ** 53
AHEAD_MS = 366 * 86_400_000     # nothing was changed a year from now: a clock is wrong
WIPED = 8                       # this many settings of your own gone at once, or
WIPED_WHOLE = 3                 # this many and every one that a module had: not a choice
TOGETHER_MS = 10 * 60 * 1000    # changes that come in this close together are one "last change", with one Undo


class Reason(setupfile.SetupError):
    """Why another computer's file isn't used, as a sentence to show."""


def new_id() -> str:
    return secrets.token_hex(6)


def plain_name(text: str) -> str:
    """A computer's name as the others take it: a few words, with nothing in them that makes a sentence or a link."""
    return re.sub(r"\.+(?= )", "", NOT_IN_NAMES.sub("", text)).strip(" .-")[:MAX_NAME].strip(" .-")


def new_state(folder: str, own_id: str = "") -> dict:
    """What a computer remembers (samefolder.py keeps it). About the others: the folder; its id in there; its `group`,
    None until it started; `others`: every one in the folder as it was last seen; `sent`: the time in its own file, as
    it wrote it last.
    About the settings: `mine`: the newest it knows of each; `raw`: every screen's own values at the last look; `kept`:
    those that are Everglass's own to work out here; `left`: the values it left behind when you turned it off.
    About you: the held changes you said `yes` or `no` to; the modules kept `apart` here; `last`: the last change that
    came in, for Undo; `ask`: why it waits for you ("met", "wiped"), or "". `taking`: what is coming in right now."""
    return {"folder": folder, "id": own_id or new_id(), "group": None, "others": [], "sent": 0,
            "mine": {}, "raw": {}, "kept": set(), "left": {}, "taking": {},
            "yes": set(), "no": set(), "apart": set(), "last": None, "ask": ""}


# ---------------------------------------------------------------- the file
def entry(t: int, by: str, value, default: bool = False) -> dict:
    return {"t": t, "by": by, "v": value, **({"d": True} if default else {})}


def build(own_id: str, entries: dict, *, group=None, computer: str = "", elite: str = "", at: int = 0) -> dict:
    """The file's content. entries: {(module id, key or ON): entry}."""
    mods: dict[str, dict] = {}
    for (mid, key), e in sorted(entries.items()):
        m = mods.setdefault(mid, {"settings": {}})
        if key == ON:
            m["on"] = e
        else:
            m["settings"][key] = e
    return {"elite_same_setup": FORMAT, "id": own_id, "computer": str(computer)[:64], "elite": str(elite)[:32], "at": at,
            "group": list(group or (0, own_id)), "modules": mods}


def _whole(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= MAX_TIME


def _is_id(v) -> bool:
    return isinstance(v, str) and ID.fullmatch(v) is not None


def parse(data: bytes, *, limit: int = setupfile.MAX_BYTES) -> dict:
    """{"id", "computer", "elite", "at", "group", "entries": {(module id, key or ON): entry}}. Checks the shape only:
    values are checked against each setting by desk.why_not. Raises SetupError."""
    if len(data) > limit:
        raise setupfile.SetupError("That file is too big to be an Elite setup.")
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise setupfile.SetupError("That file isn’t an Elite setup.") from None
    version = doc.get("elite_same_setup") if isinstance(doc, dict) else None
    if not _whole(version) or version < 1:
        raise setupfile.SetupError("That file isn’t an Elite setup.")
    computer = setupfile._text(doc.get("computer"), 64)
    computer = computer if computer == plain_name(computer) else ""
    if version > FORMAT:
        raise Reason(f"{computer or 'Another computer'} has a newer Elite. Update Elite here to follow it.")
    mods, own_id, group = doc.get("modules"), doc.get("id"), doc.get("group")
    if not _is_id(own_id) or not isinstance(mods, dict) or len(mods) > setupfile.MAX_MODULES \
            or not isinstance(group, list) or len(group) != 2 or not _whole(group[0]) or not _is_id(group[1]):
        raise setupfile.SetupError("That setup file is damaged.")
    entries: dict[tuple[str, str], dict] = {}
    old: dict[tuple[str, str], dict] = {}
    for mid, m in mods.items():
        settings = m.get("settings", {}) if isinstance(m, dict) else None
        if not setupfile.NAME.fullmatch(mid) or not isinstance(settings, dict):
            raise setupfile.SetupError("That setup file is damaged: a module in it can’t be read.")
        for key, e in [*settings.items(), *([(ON, m["on"])] if "on" in m else [])]:
            if (key != ON and not setupfile.NAME.fullmatch(key)) or not isinstance(e, dict) or not _is_id(e.get("by")) \
                    or not _whole(e.get("t")) or "v" not in e or (key == ON and not isinstance(e["v"], bool)):
                raise setupfile.SetupError("That setup file is damaged: a setting in it can’t be read.")
            if setupfile.is_state(mid, key):
                continue
            if mid not in setupfile.SUCCEEDED:
                entries[mid, key] = entry(e["t"], e["by"], e["v"], e.get("d") is True)
            elif setupfile.SUCCEEDED[mid][0] not in mods:
                old[mid, key] = entry(e["t"], e["by"], e["v"], e.get("d") is True)
        if len(entries) + len(old) > setupfile.MAX_KEYS:
            raise setupfile.SetupError("That setup has more settings than Elite has.")
    entries |= _as_now(old)
    return {"id": own_id, "computer": computer, "elite": setupfile._text(doc.get("elite"), 32),
            "at": doc["at"] if _whole(doc.get("at")) else 0, "group": tuple(group), "entries": entries}


def _as_now(old: dict[tuple[str, str], dict]) -> dict[tuple[str, str], dict]:
    """What a computer said of the modules Everbar took over from, as said of Everbar (setupfile.SUCCEEDED). Each keeps
    its time, so a change made there since still counts. Everbar is on while one of them was: since the first of those
    that are on, or off since the last one was turned off."""
    out, switches = {}, {}
    for (mid, key), e in old.items():
        where = setupfile.new_name(mid, key)
        if key == ON:
            switches.setdefault(where[0], []).append(e)
            e = {**e, "d": True} if e["v"] else {k: v for k, v in e.items() if k != "d"}
        if is_newer(e, out.get(where)) or (key == ON and e["v"] is False):
            out[where] = e
    for mid, es in switches.items():
        on = [e for e in es if e["v"]]
        last = min(on, key=_rank) if on else max(es, key=_rank)
        out[mid, ON] = entry(last["t"], last["by"], bool(on))
        if not on:
            for part in [w for w in out if w[0] == mid and w[1].startswith("parts.")]:
                del out[part]                    # all of them off: that is Everbar's own switch
    return out


# ---------------------------------------------------------------- whose change is the newest
def _rank(e: dict) -> tuple[int, str]:
    return e["t"], e["by"]


def is_newer(e: dict, than: dict | None) -> bool:
    return than is None or _rank(e) > _rank(than)


def newest(docs: list[dict]) -> dict[tuple[str, str], dict]:
    """Of what the computers say about each setting, the newest. Two at the very same moment: the same one
    everywhere, whichever computer looks."""
    out: dict[tuple[str, str], dict] = {}
    for doc in docs:
        for where, e in doc["entries"].items():
            if is_newer(e, out.get(where)):
                out[where] = e
    return out


def after(now_ms: int, *known: dict) -> int:
    """A time for a change made now: later than every change this computer has seen, however wrong the clocks are."""
    seen = max((e["t"] for entries in known for e in entries.values()), default=0)
    return min(MAX_TIME, max(now_ms, seen + 1))


def out_of_time(entries: dict, now_ms: int) -> list[tuple[str, str]]:
    """The settings with a change from far ahead, which nothing done today could follow: that clock was wrong."""
    return [where for where, e in entries.items() if e["t"] > now_ms + AHEAD_MS]


# ---------------------------------------------------------------- which computers share one setup
def company(state: dict, docs: list[dict]) -> list[dict]:
    """The files of the oldest group in the folder. Is this computer in it too, they are the ones it shares its setup
    with; else it has to ask you before it joins them, and no younger group counts for anyone until you answered there."""
    oldest = min((g for g in (state["group"], *(d["group"] for d in docs)) if g is not None), default=None)
    return [d for d in docs if d["group"] == oldest]


def _meet(state: dict, docs: list[dict]) -> list[dict]:
    """The files that count, and whether to ask you whose setup they share."""
    near = company(state, docs)
    if state["ask"] != "wiped":
        state["ask"] = "met" if any(d["group"] != state["group"] for d in near) else ""
    return near


# ---------------------------------------------------------------- what was changed here
def note(state: dict, now: dict, at: int) -> int:
    """Write down what was changed on this computer since the last look, as changed at `at`. Returns how many settings.
    A module or a setting that can't be read now stays as it is known."""
    mine, raw, left, n = state["mine"], state["raw"], state["left"], 0
    for mid, m in now.items():
        if mid in state["apart"] or (mid, ON) not in mine:
            continue
        for key in m["changed"] | m["raw"].keys() | {k for i, k in [*mine, *left] if i == mid and k in m["values"]}:
            where, value, default = (mid, key), m["values"][key], key not in m["changed"]
            if key in m["raw"]:
                was, raw[where] = raw.get(where), m["raw"][key]
                if was == raw[where]:
                    continue                     # nothing was changed: another screen is the main one now
            have = mine.get(where)
            if where in left:
                if _as_left(state, where, value):
                    continue
                del left[where]                  # you chose another one, be it the one from before Everglass
            elif (have is None and default) or (have is not None and restorepoints.same(have["v"], value)):
                continue
            elif have is not None and have.get("d") and default:
                # Still at Elite's default, which an update moved: no choice of yours, but news for the others.
                mine[where] = {**have, "t": have["t"] + 1, "v": value}
                continue
            mine[where] = entry(at, state["id"], value, default)
            n += 1
    return n


def _as_left(state: dict, where: tuple[str, str], value) -> bool:
    """Whether a setting is still as Everglass left it when it was turned off."""
    return where in state["left"] and restorepoints.same(state["left"][where], value)


def wiped(state: dict, now: dict, desk, meant=()) -> bool:
    """Whether many settings of your own are at the defaults all at once, and nearly all or all that a module had: a
    settings store that was reset or lost (`dconf reset`), which mustn't reset every other computer too. meant: what
    you changed in Elite itself."""
    gone, left = {}, {}
    for (mid, key), e in state["mine"].items():
        if key == ON or e.get("d") or mid in state["apart"] or key not in now.get(mid, {}).get("values", ()) \
                or (mid, key) in meant or _as_left(state, (mid, key), now[mid]["values"][key]):
            continue
        lost = not restorepoints.same(e["v"], now[mid]["values"][key]) and desk.at_default(mid, key)
        side = gone if lost else left
        side[mid] = side.get(mid, 0) + 1
    return (sum(n for mid, n in gone.items() if mid not in left) >= WIPED_WHOLE
            or sum(n for mid, n in gone.items() if n >= 3 * left.get(mid, 0)) >= WIPED)


def _glass(state: dict, theirs: dict, desk) -> dict[str, frozenset[str]]:
    """The settings of Everbar and Spawn that Everglass works out by itself here, once this look is done. It
    does while it is on, and one that only stopped here (GNOME's doing, not yours) goes on later."""
    mid = setupfile.GLASS
    mine, e = state["mine"].get((mid, ON)), theirs.get((mid, ON))
    if mid in state["apart"]:
        on = desk.on(mid)
    elif e is not None and is_newer(e, mine):
        on = e["v"]
    else:
        on = desk.on(mid) or (mine is not None and mine["v"])
    return desk.glass() if on else {}


def _set_aside(state: dict, now: dict, theirs: dict, desk) -> None:
    """Move Everglass's own settings from each module's "values" to its "glass": they were nobody's choice, so they
    neither go out nor come in. Once it is off they aren't its own any more, and stay as it left them until you or
    another computer changes one."""
    own, kept, left = _glass(state, theirs, desk), state["kept"], state["left"]
    for mid, m in now.items():
        keys = own.get(mid, frozenset()) & m["values"].keys()
        m["glass"] = {key: m["values"].pop(key) for key in keys}
        m["changed"] -= keys
        kept |= {(mid, key) for key in keys}
        for where in [w for w in kept if w[0] == mid]:
            if where[1] in keys:
                left.pop(where, None)
            elif where[1] in m["values"]:
                kept.discard(where)
                left.setdefault(where, m["values"][where[1]])


# ---------------------------------------------------------------- what comes in
def mark(value) -> str:
    """Stands for a value: your yes is for this one, not for what takes its place a moment later."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:32]


def take(state: dict, theirs: dict, now: dict, desk) -> tuple[dict, dict]:
    """(taken, held): the entries of `theirs` that are newer and change something here. held: the ones that wait, each
    with "why": "commands" (for your yes), "unknown" (this Elite can't use the value) or "absent" (a picture that isn't
    here). An entry that says what is so here already only has its time written down."""
    mine, taken, held = state["mine"], {}, {}
    for (mid, key), e in sorted(theirs.items()):
        where, m = (mid, key), now.get(mid)
        if m is None or mid in state["apart"] or not is_newer(e, mine.get(where)):
            continue
        if key == ON:
            if desk.on(mid) == e["v"]:
                mine[where] = e
            else:
                taken[where] = e
            continue
        if key not in m["values"]:
            if key in m["glass"]:
                mine[where] = e                  # Everglass has another one here: no news once it is turned off
            continue                             # else a setting this Elite doesn't have
        if restorepoints.same(e["v"], m["values"][key]):
            mine[where] = e
            state["left"].pop(where, None)
            continue
        why = desk.why_not(mid, key, e["v"])
        asked = (mid, key, mark(e["v"])) if why == "commands" else None
        if why and asked not in state["yes"]:
            held[where] = {**e, "why": why, "ask": asked, "no": asked in state["no"]}
        else:
            taken[where] = e
    for mid, pairs in setupfile.COMMAND_NAMES.items():
        for names, cmds in pairs.items():            # a menu's two lists come in together, or wait together
            for one, other in ((mid, names), (mid, cmds)), ((mid, cmds), (mid, names)):
                if one in taken and other in held:
                    held[one] = {**held[other], **taken.pop(one), "ask": None}
    return taken, held


# ---------------------------------------------------------------- bringing it in
def _write(desk, entries: dict) -> dict[str, str]:
    """Write each module's entries. Returns {module id: why some of it couldn't be written}."""
    by_module: dict[str, dict] = {}
    for (mid, key), e in entries.items():
        if key != ON:
            by_module.setdefault(mid, {})[key] = e["v"]
    return {mid: err for mid, values in by_module.items() if (err := _load(desk, mid, values))}


def _load(desk, mid: str, values: dict) -> str:
    """One module's values, all in one go. Where they don't fit together, one after the other, as often as that lets
    another one in: a single one that can't be used here doesn't stop the rest."""
    def load(some: dict) -> str:
        resets = [k for k, v in some.items() if restorepoints.same(desk.default(mid, k), v)]
        return desk.load(mid, {k: v for k, v in some.items() if k not in resets}, resets)
    err, left = load(values), dict(values)
    while err and len(left) > 1:
        done = [k for k, v in left.items() if not load({k: v})]
        if not done:
            return err
        for k in done:
            del left[k]
        err = load(left) if left else ""
    return err


def _bring(state: dict, taken: dict, held: dict, desk, now: dict, at: int, who: list[str], as_left: set) -> dict:
    """Bring `taken` in and remember it. What doesn't take (a combination the module refuses) is held with the reason,
    and tried again at the next look. A module that won't turn on is not: its own page says why. as_left: what was still
    as Everglass had left it."""
    if not taken:
        return {}
    raws = {(mid, key): desk.raw(mid, key) for mid, key in taken if key in now[mid]["raw"]}
    state["taking"] = dict(taken)
    desk.before_change()
    refused, after_, errors, changes = _write(desk, taken), desk.now(), [], []
    for (mid, key), e in taken.items():
        if key == ON:
            if err := desk.turn(mid, e["v"]):
                errors.append(err)
            changes.append([mid, key, not e["v"], e["v"]])
        else:
            m = after_.get(mid, {"values": {}, "raw": {}})
            if not restorepoints.same(m["values"].get(key), e["v"]):
                held[mid, key] = {**e, "why": "refused", "ask": None, "no": False,
                                  "text": refused.get(mid) or "It couldn’t be changed here."}
                continue
            if key in m["raw"]:
                state["raw"][mid, key] = m["raw"][key]
            state["left"].pop((mid, key), None)
            changes.append([mid, key, now[mid]["values"][key], e["v"]])
        state["mine"][mid, key] = e
    state["taking"] = {}
    if changes:
        # Turned on, Everglass may put its own over these: Undo brings them back.
        glass = [[mid, key, v, None] for mid, m in now.items() for key, v in m["glass"].items()
                 if [setupfile.GLASS, ON, False, True] in changes]
        state["last"] = _together(state["last"], {
            "since": at, "t": at, "from": who, "changes": changes + glass,
            "raw": [[mid, key, raws[mid, key]] for mid, key, _before, _now in changes if (mid, key) in raws]}, as_left)
    return {"changes": changes, "errors": errors}


def _took(state: dict, now: dict, desk) -> None:
    """Elite ended while changes came in. The ones that are here now weren't made here."""
    for (mid, key), e in state["taking"].items():
        m = now.get(mid)
        if m is not None and restorepoints.same(desk.on(mid) if key == ON else m["values"].get(key), e["v"]):
            state["mine"][mid, key] = e
            state["left"].pop((mid, key), None)
            if key in m["raw"]:
                state["raw"][mid, key] = m["raw"][key]
    state["taking"] = {}


def _together(last: dict | None, new: dict, as_left: set) -> dict | None:
    """One "last change" for what comes in close together (a slider moved on the other computer), with what was here
    before the first of them, or before the first since you changed it yourself. None when it all went back to that. A
    change to None: to whatever Everglass makes it, and as_left says where that is still what is here."""
    if last is None or not 0 <= new["t"] - last["since"] < TOGETHER_MS:
        return new
    changes = {(mid, key): [mid, key, before, took] for mid, key, before, took in last["changes"]}
    raws, fresh = ({(mid, key): raw for mid, key, raw in one["raw"]} for one in (last, new))
    for mid, key, before, took in new["changes"]:
        was = changes.get((mid, key))
        if was and ((mid, key) in as_left if was[3] is None else restorepoints.same(was[3], before)):
            before = was[2]
        else:
            raws[mid, key] = fresh.get((mid, key))
        changes[mid, key] = [mid, key, before, took]
    # Everglass on and off again is still a change: your own colours are gone with it, and Undo brings them back.
    glass = [setupfile.GLASS, ON] if any(c[3] is None for c in changes.values()) else None
    left = [c for c in changes.values() if c[:2] == glass or not restorepoints.same(c[2], c[3])]
    return {"since": last["since"], "t": new["t"], "from": sorted({*last["from"], *new["from"]}), "changes": left,
            "raw": [[mid, key, raws[mid, key]] for mid, key, _b, _t in left if raws.get((mid, key)) is not None]} \
        if left else None


# ---------------------------------------------------------------- what a computer does
def _met(state: dict, theirs: dict, now: dict, desk) -> dict:
    """Modules this computer never spoke of: all of them when it starts to follow the others, one that was installed
    or brought back since. Where the others know the module, its settings here are older than anything they say, and
    what only this computer had changed goes back to Elite's default, as it is there. Returns that."""
    known, out = {w[0] for w in theirs}, {}
    for mid in [m for m in now if m not in state["apart"] and (m, ON) not in state["mine"]]:
        _rebase(state, now, desk, mid, 0 if mid in known else 1)
        for key in now[mid]["changed"]:
            if mid in known and (mid, key) not in theirs:
                out[mid, key] = entry(1, state["id"], desk.default(mid, key), True)
    return out


def _rebase(state: dict, now: dict, desk, mid: str, at: int) -> None:
    """Write one module's settings down as they are here now, as changed at `at`."""
    state["mine"][mid, ON] = entry(at, state["id"], desk.on(mid))
    for key in now[mid]["changed"]:
        state["mine"][mid, key] = entry(at, state["id"], now[mid]["values"][key])
        state["left"].pop((mid, key), None)
    for key, text in now[mid]["raw"].items():
        state["raw"][mid, key] = text


def _forget(state: dict, mids) -> None:
    for where in [w for w in state["mine"] if w[0] in mids]:
        del state["mine"][where]


def look(state: dict, docs: list[dict], desk, now_ms: int, *, meant=(), bring: bool = True) -> dict:
    """One look: this computer's changes are written down in `state` (which then goes out to the others), and newer ones
    come in. meant: the settings you changed in Elite itself, {(module id, key)}, or True when you reset a module or
    loaded a setup there: when those are all gone at once, it's your choice. bring: False when nothing can come in: Elite
    closes, or the folder isn't there. Returns {"changes": [[module id, key or ON, before, now]], "from": [ids of the
    computers they came from], "held": {(id, key): entry}, "errors": [sentences]}."""
    near, now = _meet(state, docs), desk.now()
    _took(state, now, desk)
    return _go(state, newest(near), now, desk, now_ms, meant, bring)


def _go(state: dict, theirs: dict, now: dict, desk, now_ms: int, meant, bring: bool = True) -> dict:
    """look, once it is clear which computers count. theirs: the newest they say."""
    out = {"changes": [], "from": [], "held": {}, "errors": []}
    if state["ask"]:
        return out
    as_left = {(mid, key) for mid, key in state["left"] if mid in now and _as_left(state, (mid, key), now[mid]["values"].get(key))}
    _set_aside(state, now, theirs if bring else {}, desk)
    if meant is not True and wiped(state, now, desk, meant):
        state["ask"] = "wiped"
        return out
    if bring:
        theirs.update(_met(state, theirs, now, desk))
    note(state, now, after(now_ms, state["mine"], theirs))
    if not bring:
        return out
    taken, held = take(state, theirs, now, desk)
    who = sorted({e["by"] for e in taken.values()} - {state["id"]})
    out.update(_bring(state, taken, held, desk, now, now_ms, who, as_left), held=held)
    out["from"] = who if out["changes"] else []
    waiting, news = {e["ask"] for e in held.values()}, taken.keys() | held.keys()
    state["yes"] &= waiting
    # A no stands until something else takes the place of what you refused, also while that file can't be read.
    state["no"] = {asked for asked in state["no"] if asked in waiting or asked[:2] not in news}
    return out


def _on_offer(state: dict, docs: list[dict]) -> tuple[list[dict], dict]:
    """What your answer is about: (the files that count, the newest they say). For a computer that lost its settings,
    those of its own group, and what it still knows itself."""
    if state["ask"] != "wiped":
        near = company(state, docs)
        return near, newest(near)
    near = [d for d in docs if d["group"] == state["group"]]
    return near, newest([*near, {"entries": dict(state["mine"])}])


def start(state: dict, docs: list[dict], desk, keep: str, now_ms: int) -> dict:
    """A computer starts to follow the folder, or you answered why it waits. keep "mine": this computer's setup is the
    newest, and the others take it over. keep "theirs": it becomes like them. Returns what look does."""
    now, (near, theirs) = desk.now(), _on_offer(state, docs)
    at, mids = after(now_ms, state["mine"], newest(docs)), [mid for mid in now if mid not in state["apart"]]
    _forget(state, mids)
    state.update(group=near[0]["group"] if near else state["group"] or (now_ms, state["id"]),
                 ask="", yes=set(), no=set(), last=None, taking={}, kept=set(), left={})
    if keep == "mine":
        _set_aside(state, now, {}, desk)
        for mid in mids:
            _rebase(state, now, desk, mid, at)
        glass = {(mid, key) for mid, keys in desk.glass().items() for key in keys}
        for mid, key in theirs.keys() | glass:   # at Elite's default here, and so there from now on
            if mid in mids and (mid, key) not in state["mine"] and key in now[mid]["values"]:
                state["mine"][mid, key] = entry(at, state["id"], now[mid]["values"][key], True)
    out = _go(state, theirs, desk.now(), desk, now_ms, True)
    state["last"] = None                         # undoing this as a change would make this setup the newest for all
    return out


def preview(state: dict, docs: list[dict], desk) -> tuple[dict, dict]:
    """(taken, held) of start(keep="theirs"), with nothing changed: what the sheet shows before you choose."""
    now, (_near, theirs) = desk.now(), _on_offer(state, docs)
    trial = {**new_state(state["folder"], state["id"]), "apart": set(state["apart"])}
    _set_aside(trial, now, theirs, desk)
    theirs.update(_met(trial, theirs, now, desk))
    return take(trial, theirs, now, desk)


def glass_look(desk) -> dict:
    """What Everglass worked out here, as it is now: {(module id, key): value}."""
    now = desk.now()
    return {(mid, key): now[mid]["values"][key] for mid, keys in desk.glass().items() if mid in now
            for key in keys & now[mid]["values"].keys()}


def turned(state: dict, docs: list[dict], mid: str, on: bool, now_ms: int, left: dict) -> None:
    """You switched a module on or off in Elite. left: for Everglass, turned off, its glass_look at that moment. That
    is no change of yours, and what you change from there on is."""
    if state["ask"]:
        return
    if mid not in state["apart"]:
        state["mine"][mid, ON] = entry(after(now_ms, state["mine"], newest(docs)), state["id"], on)
    if mid == setupfile.GLASS and not on:
        state["left"] |= left


def answer(state: dict, asked: list, yes: bool) -> None:
    """Your answer to held changes ("ask" of each): use them here, or leave this computer as it is."""
    for a in map(tuple, asked):
        (state["no"] if yes else state["yes"]).discard(a)
        (state["yes"] if yes else state["no"]).add(a)


def set_apart(state: dict, docs: list[dict], desk, mid: str, apart: bool, now_ms: int) -> dict:
    """Keep one module's settings to this computer, or the same as on the others again (theirs then win)."""
    if apart:
        state["apart"].add(mid)
    elif mid in state["apart"]:
        state["apart"].discard(mid)
        _forget(state, [mid])
    return look(state, docs, desk, now_ms)


def undo(state: dict, docs: list[dict], desk, now_ms: int) -> dict:
    """Undo the last change that came in, where nothing changed it again since. It is a change made here, now: the
    other computers follow it as any other. Returns what look does, and "turned": the modules it switched, [{"id", "on",
    "left"}] as for turned."""
    last, back, errors, switched = state["last"], {}, [], []
    if last is None or state["ask"]:
        return {**look(state, docs, desk, now_ms), "turned": []}
    state["last"], here = None, desk.now()
    for mid, key, before, took in last["changes"]:
        if key == ON and mid in here and before != took and desk.on(mid) == took:
            if err := desk.turn(mid, before):
                errors.append(err)
                continue
            left = glass_look(desk) if mid == setupfile.GLASS and not before else {}
            turned(state, docs, mid, before, now_ms, left)
            switched.append({"id": mid, "on": before, "left": left})
    raws = {(mid, key): raw for mid, key, raw in last["raw"]}
    for mid, key, before, took in last["changes"]:
        value = here.get(mid, {"values": {}})["values"].get(key)
        if key == ON or not (_as_left(state, (mid, key), value) if took is None else restorepoints.same(value, took)):
            continue
        if (mid, key) not in raws:
            back[mid, key] = {"v": before}
        elif here[mid]["raw"].get(key) == state["raw"].get((mid, key)) and (err := desk.put_raw(mid, key, raws[mid, key])):
            errors.append(err)
    errors += _write(desk, back).values()
    out = look(state, docs, desk, now_ms, meant=True)
    return {**out, "errors": [*errors, *out["errors"]], "turned": switched}
