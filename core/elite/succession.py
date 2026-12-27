"""One module takes over from modules an earlier Elite had.

Everbar does the work of Dash to Panel, Just Perfection, Deja Window and Extension List. Its module.json names them
under "succeeds", each with the part of Everbar that does its job. Someone who has one of them on is asked first, by the
Elite app: until they answer, and for as long as they say no, everything stays as it is and the new module stays off
(offer, decline). Turning the new module on is a yes at any time. Then this moves them over once, and they keep what
they had:

  - their settings: Everbar itself reads what a person set in each old extension, once, when it first starts;
  - on or off: a part whose extension was off stays off ("parts-off" in the new module's settings), a part they never
    had comes on like anything new, and with all of them off the new module stays off;
  - what the old ones had replaced (Ubuntu's dock) comes back when the new module is turned off.

A yes takes effect at once: the new module comes on and the old ones go off. If this GNOME session doesn't know the new
module yet (its package came after the login), it waits for the next login, so nobody is without a taskbar meanwhile.
`elite takeover --login`, before GNOME Shell starts, does that, and moves the copies of the old extensions, which a
running GNOME still uses, out of the way, into Elite's backup folder (takeover.py). Once GNOME runs the new module,
`elite setup` deletes them for good (remove_copies), so nobody is left without a taskbar if it can't start: until then
`elite takeover --restore dash-to-panel` brings one back, and the new module's part waits while that one is on.
Elite 1.0.0 kept the copies; the same step deletes those. A copy that came as a system package is only turned off: it
belongs to everyone on the computer, so the question says how to remove it (system_packages).

Nothing is noted as done before it is: an interruption leaves it to the next login. The records of the old modules stay
in the state file, so an older Elite still knows them.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import registry as _registry
from . import setup, takeover
from .modules import Manager, ModuleError, removal_command
from .shell import ExtensionState, ShellError, read_metadata, system_extension_dir, user_extension_dir, version_label
from .state import State, now_iso

PARTS_OFF = "parts-off"        # the setting of the new module that lists the parts that are off


@dataclass
class Handover:
    module_id: str = ""
    turned_off: list[str] = field(default_factory=list)     # names
    parts_off: list[str] = field(default_factory=list)
    on: bool = False


def _installed(uuid: str) -> bool:
    return (user_extension_dir(uuid) / "metadata.json").is_file() or system_extension_dir(uuid) is not None


def _is_known(old, st: State) -> bool:
    """Whether this person had the old module, or said no to it. One that never came (always offline) isn't."""
    return (old.id in st.set_up or bool((st.failed.get(old.id) or {}).get("declined"))
            or old.id in st.taken_over or _installed(old.uuid))


def _was_on(old, st: State, listed_on: set[str], left_on: set[str]) -> bool:
    if old.id in left_on:
        return True                       # on when the person turned Elite off
    if old.uuid not in listed_on:
        return False
    # Still on GNOME's list but gone from the disk: the person removed it, unless an Elite before 0.2.0 shipped it,
    # whose copy the upgrade took away.
    record = st.set_up.get(old.id)
    return _installed(old.uuid) or record is None or setup.set_up_before_ego(record)


def pending(m: _registry.Module, st: State) -> bool:
    return bool(m.succeeds) and m.id not in st.handed_over and system_extension_dir(m.extension.uuid) is not None


@dataclass
class _Now:
    """What this person has of the old modules, and of the new one."""
    known: list
    on: list
    enabled: list[str]
    record: dict | None       # Elite is turned off here (setup.undo, setup.leave), and wasn't installed again since
    had: bool                 # the new one is on: they had found it themselves, and set it up as they like
    refused: bool             # or turned it off themselves
    asked: dict | None        # the question, once it was noted: {"at", "on", "answer", "notified"}


def _look(mgr: Manager, m: _registry.Module, st: State) -> _Now:
    known = [old for old in m.succeeds if _is_known(old, st)]
    enabled, disabled = mgr.keys.enabled(), mgr.keys.disabled()
    listed_on = set(enabled) - set(disabled)
    left_on = setup._left_on(st)
    record = None
    if any(old.uuid in listed_on for old in known):      # turned on again since: what is on now counts
        left_on = {mid for mid in left_on if setup._before_reinstall(st.set_up[mid])}
    else:
        record = next((r for r in (st.set_up.get(old.id) for old in known)
                       if setup._undone(r) and not setup._before_reinstall(r)), None)
    asked = st.offered.get(m.id)
    if not isinstance(asked, dict) or setup._before_reinstall(asked):
        asked = None                      # installing Elite again asks again
    on = [old for old in known if _was_on(old, st, listed_on, left_on)
          or (asked and old.id in (asked.get("on") or []))]        # as it was when the question came up
    uuid = m.extension.uuid
    return _Now(known, on, enabled, record, uuid in listed_on, uuid in disabled, asked)


def _is_asked(now: _Now) -> bool:
    """Whether this person decides. Nobody is asked who had them all off, uses the new module already or turned it off,
    nor who has nothing left to keep (an Elite before 0.2.0 shipped the old ones, and the upgrade took them away)."""
    if now.had:
        return False
    if now.asked is not None:
        return True
    return now.record is None and not now.refused and any(_installed(old.uuid) for old in now.on)


def offer(mgr: Manager, m: _registry.Module) -> dict | None:
    """The question whether m may take over, while it isn't done: {"module", "names", "answer", "packages"}. names: the
    old ones that are on. answer: "" (open), "no", or "yes" (from the next login). packages: system_packages().
    None: nothing to ask."""
    st = State(mgr.state_path).load()
    if not pending(m, st):
        return None
    now = _look(mgr, m, st)
    if not _is_asked(now):
        return None
    return {"module": m.id, "names": [old.name for old in now.on], "answer": (now.asked or {}).get("answer") or "",
            "packages": system_packages(now.known)}


def system_packages(olds) -> list[dict]:
    """Those of the old ones that are installed for everyone on this computer: [{"name", "command"}]. Elite turns them
    off for this person and never removes them. command: what removes it, "" where no package has it."""
    found = [(old.name, system_extension_dir(old.uuid)) for old in olds]
    return [{"name": name, "command": removal_command(folder / "metadata.json")} for name, folder in found if folder]


def offers(mgr: Manager) -> list[dict]:
    return [o for m in mgr.registry.modules if m.succeeds and (o := offer(mgr, m))]


def _note(mgr: Manager, m: _registry.Module, now: _Now, answer: str | None = None) -> None:
    if now.asked is not None and answer is None:
        return
    with State.locked(mgr.state_path) as st:
        asked = now.asked or {"at": now_iso(), "on": [old.id for old in now.on], "answer": "", "notified": False}
        st.offered[m.id] = {**asked, **({} if answer is None else {"answer": answer})}


def _answer(mgr: Manager, m: _registry.Module, answer: str) -> bool:
    st = State(mgr.state_path).load()
    if not pending(m, st) or not _is_asked(now := _look(mgr, m, st)):
        return False
    _note(mgr, m, now, answer)
    takeover._withdraw_notification("succession")
    return True


def decline(mgr: Manager, m: _registry.Module) -> bool:
    """They keep what they have. Not asked again; turning m on switches after all."""
    return _answer(mgr, m, "no")


def agree(mgr: Manager, m: _registry.Module) -> bool:
    """m is being turned on, which is a yes. True: it waits for the next login, as this session doesn't know m yet."""
    up = mgr._shell_up()
    later = _answer(mgr, m, "yes") and up and not mgr._info(m.extension.uuid, up)
    if not later:
        hand_over(mgr, m, agreed=True)
    return later


def hand_over(mgr: Manager, m: _registry.Module, *, agreed: bool = False) -> Handover | None:
    """Move this person from the old modules to m, once. None when there is nothing to do, or they haven't said yes."""
    st = State(mgr.state_path).load()
    if not pending(m, st):
        return None
    now = _look(mgr, m, st)
    known, on, enabled, record = now.known, now.on, now.enabled, now.record
    if not known:
        with State.locked(mgr.state_path) as st:
            st.handed_over[m.id] = {"at": now_iso(), "from": []}
        return None
    uuid, up = m.extension.uuid, mgr._shell_up()
    if _is_asked(now):
        if not agreed and (now.asked or {}).get("answer") == "yes":
            agreed = not up or bool(mgr._info(uuid, up))
        if not agreed:
            _note(mgr, m, now)
            return None
    off = [old for old in known if old not in on]
    had, refused = now.had, now.refused and not agreed
    result = Handover(m.id)
    if not had and not refused and off and len(off) < len(m.succeeds):
        result.parts_off = [old.part for old in off]
        _turn_parts_off(m, result.parts_off)
    # The new one first: cut off half-way, the next login finds it on and finishes, and never takes the person for
    # someone who had everything off.
    wanted = had or (len(off) < len(m.succeeds) and not refused)
    if wanted and record is None:
        mgr._turn_on(uuid, up)
        result.on = True
    elif not wanted:
        mgr._turn_off(uuid, up)           # as setup reads it: off, as they had it
    if not refused:
        _rename_in_tray(known)
    for old in known:
        if old.uuid in enabled and not refused:
            mgr._turn_off(old.uuid, up)
            result.turned_off.append(old.name)
    with State.locked(mgr.state_path) as st:
        if record is not None and m.id not in st.set_up:
            st.set_up[m.id] = {k: v for k, v in record.items() if k != "from"}
            if wanted:
                st.data["left"].setdefault("on", [])
                st.left["on"] = sorted({*st.left["on"], m.id})
        for old in known:
            for other in st.replaced.get(old.id, []):
                st.add_replaced(m.id, other)
        st.handed_over[m.id] = {
            "at": now_iso(), "from": [old.id for old in known], "on": [old.id for old in on],
            "to_move": [] if refused else [old.id for old in known],
            "notified": agreed or not (on and result.on)}         # they asked for it: nothing to tell
        st.offered.pop(m.id, None)
    return result


def _turn_parts_off(m: _registry.Module, parts: list[str]) -> None:
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup(m.schemas[0], True) if source else None
    if schema is None or not schema.has_key(PARTS_OFF):
        raise ModuleError(f"{m.name}'s settings aren't installed")
    settings = Gio.Settings.new(m.schemas[0])
    now = settings.get_strv(PARTS_OFF)
    settings.set_strv(PARTS_OFF, [*now, *(p for p in parts if p not in now)])
    Gio.Settings.sync()


TRAY = "org.gnome.shell.extensions.trayicons"


def _rename_in_tray(known) -> None:
    """Tray Icons keeps an order, and what is hidden, by each button's name: the new button takes the old one's place.
    Only lists the person changed; the others follow the default."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup(TRAY, True) if source else None
    names = {f"ext:{old.uuid}": f"ext:{old.tray_item}" for old in known if old.tray_item}
    if schema is None or not names:
        return
    settings = Gio.Settings.new(TRAY)
    for key in ("icon-order", "hidden-icons", "collapsed-icons"):
        if not schema.has_key(key) or settings.get_user_value(key) is None:
            continue
        now = settings.get_strv(key)
        new = list(dict.fromkeys(names.get(item, item) for item in now))
        if new != now:
            settings.set_strv(key, new)
    Gio.Settings.sync()


def move_copies(mgr: Manager) -> list[dict]:
    """The old modules' copies in the home folder go to the backup folder, until remove_copies. Only while GNOME Shell
    isn't running. Returns what went wrong; those are tried again at the next login."""
    errors = []
    stamp = takeover._stamp()
    with State.locked(mgr.state_path) as st:
        for mid, record in st.handed_over.items():
            waiting = record.get("to_move") if isinstance(record, dict) else None
            if not waiting or mid not in mgr.registry.ids() or setup._undone(st.set_up.get(mid)):
                continue                  # (Elite turned off: what you had before it is back, and stays)
            m, still = mgr.registry.get(mid), []
            for old in (o for o in m.succeeds if o.id in waiting):
                src = user_extension_dir(old.uuid)
                if not takeover._exists(src) or old.id in st.own_copy:
                    continue
                dest = takeover._backup_dest(stamp, old.uuid)
                version = version_label(read_metadata(src))
                try:
                    takeover._move(src, dest)
                except (OSError, takeover.TakeoverError) as e:
                    errors.append({"module_id": old.id, "error": f"{src} could not be moved: {e}"})
                    still.append(old.id)
                    continue
                st.taken_over.setdefault(old.id, []).append(
                    {"uuid": old.uuid, "name": old.name, "from": str(src), "backup": str(dest), "version": version,
                     "elite_version": None, "at": now_iso(), "seen": False, "notified": True,
                     "succeeded_by": m.id, "was_on": old.id in (record.get("on") or [])})
            record["to_move"] = still
    return errors


def _is_running(mgr: Manager, m: _registry.Module, wait: float) -> bool:
    """Whether GNOME runs m. At login it may still be starting its extensions: give it a moment, if m is on."""
    end = time.monotonic() + wait
    while True:
        if mgr._info(m.extension.uuid, mgr._shell_up()).get("state") == ExtensionState.ACTIVE:
            return True
        if time.monotonic() >= end or not mgr._shell_up() or not mgr._keys_enabled(m.extension.uuid):
            return False
        time.sleep(0.5)


def _delete(backup: Path, uuid: str) -> None:
    """Delete one saved copy, never what a link points to, nor anything but <backup folder>/<time>/<uuid>."""
    if backup.name != uuid or backup.parent.parent != takeover.backup_root() or ".." in backup.parts:
        raise takeover.TakeoverError("it isn't in Elite's backup folder")
    if backup.is_symlink():
        backup.unlink()
    else:
        shutil.rmtree(backup)
    try:
        os.rmdir(backup.parent)
    except OSError:
        pass                              # others are still in it


def _saved(st: State, mid: str, successor: str) -> list[dict]:
    """The copies of an old module that the switch saved and that are still there."""
    return [e for e in st.taken_over.get(mid, []) if e.get("succeeded_by") == successor and not e.get("restored_at")
            and e.get("backup") and takeover._exists(Path(e["backup"]))]


def remove_copies(mgr: Manager, *, wait: float = 10) -> tuple[list[str], list[dict]]:
    """Delete the copies that the switch moved aside, once GNOME runs the module that took over (`elite setup`, at
    every login). One the person brought back stays, and so does everything else in the backup folder.
    Returns the names of what is gone, and what went wrong; those are tried again at the next login."""
    gone, errors = [], []
    st = State(mgr.state_path).load()
    for m in mgr.registry.modules:
        if not any(_saved(st, old.id, m.id) for old in m.succeeds) or not _is_running(mgr, m, wait):
            continue
        with State.locked(mgr.state_path) as now:
            for old in m.succeeds:
                if old.id in now.own_copy:
                    continue
                for entry in _saved(now, old.id, m.id):
                    try:
                        _delete(Path(entry["backup"]), old.uuid)
                    except (OSError, takeover.TakeoverError) as e:
                        errors.append({"module_id": old.id, "error": f"{entry['backup']} could not be deleted: {e}"})
                        continue
                    if old.name not in gone:
                        gone.append(old.name)
    return gone, errors


def _was_removed(st: State, old, successor: str) -> bool:
    """Whether the switch removed this one for good, and it hasn't come back since."""
    return (any(e.get("succeeded_by") == successor for e in st.taken_over.get(old.id, []))
            and old.id not in st.own_copy and not _saved(st, old.id, successor) and not _installed(old.uuid))


def _removed_text(old, m: _registry.Module) -> str:
    return (f"{old.name} was removed when you switched to {m.name}. "
            "You can install it again from extensions.gnome.org.")


def hand_over_all(mgr: Manager) -> list[Handover]:
    return [done for m in mgr.registry.modules if m.succeeds and (done := hand_over(mgr, m)) is not None]


def at_login(mgr: Manager) -> list[dict]:
    """Before GNOME Shell starts (`elite takeover --login`). A failure of one module never stops the rest."""
    errors = []
    for m in mgr.registry.modules:
        if not m.succeeds:
            continue
        try:
            hand_over(mgr, m)
        except (OSError, ValueError, ModuleError, ShellError) as e:
            errors.append({"module_id": m.id, "error": f"{m.name} couldn't take over yet: {e}"})
    if not mgr._shell_up():
        errors += move_copies(mgr)
    return errors


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def notify(mgr: Manager, *, send=None) -> bool:
    """Tell the person once, at login, that one module can do the work of several, or does now."""
    told = False
    with State.locked(mgr.state_path) as st:
        for m in mgr.registry.modules:
            asked = st.offered.get(m.id)
            if isinstance(asked, dict) and not asked.get("notified") and not asked.get("answer"):
                names = [old.name for old in m.succeeds if old.id in (asked.get("on") or [])]
                if names and (send or takeover._send_notification)(
                        f"Meet {m.name}", f"It can take over from {_listed(names)}, with your settings. "
                        "Click to choose.", "succession", "overview"):
                    asked["notified"] = told = True
                continue
            record = st.handed_over.get(m.id)
            if not isinstance(record, dict) or record.get("notified", True):
                continue
            names = [old.name for old in m.succeeds if old.id in (record.get("on") or [])]
            if not names:
                continue
            listed, verb = _listed(names), "is" if len(names) == 1 else "are"
            if (send or takeover._send_notification)(
                    f"{listed} {verb} now {m.name}", "Your settings came along. Click to see them.",
                    "succession", f"module/{m.id}"):
                record["notified"] = told = True
    return told


def restore(mid: str, reg: _registry.Registry, *, state_path: Path | None = None) -> list[str]:
    """Bring an old module's extension back (`elite takeover --restore dash-to-panel`), on again if it was on.
    Elite leaves it alone from then on, and the new module's part waits while it is on."""
    m, old = reg.predecessor(mid)
    from .shell import ExtensionKeys
    with State.locked(state_path) as st:
        entry = takeover._latest_backup([e for e in st.taken_over.get(mid, []) if e.get("succeeded_by")])
        if entry is None:
            if _was_removed(st, old, m.id):
                raise takeover.TakeoverError(_removed_text(old, m))
            raise takeover.TakeoverError(f"There is no saved copy of {old.name} to bring back.")
        dest = user_extension_dir(old.uuid)
        if takeover._exists(dest):
            raise takeover.TakeoverError(f"There is already a copy of {old.name} in {dest}.")
        try:
            takeover._move(Path(entry["backup"]), dest)
        except OSError as e:
            raise takeover.TakeoverError(f"The saved copy of {old.name} could not be put back: {e}") from e
        entry["restored_at"], entry["seen"] = now_iso(), True
        st.own_copy[mid] = {"uuid": old.uuid, "version": entry.get("version"), "at": now_iso()}
        try:
            os.rmdir(Path(entry["backup"]).parent)
        except OSError:
            pass                          # others are still in it
    if entry.get("was_on"):
        ExtensionKeys().enable(old.uuid)
    return [f"{old.name} is back. {m.name} leaves its work to it while it is on. Log out and back in to use it."]


def put_back_own(mgr: Manager) -> list[str]:
    """Before Elite is removed (setup.leave): an old extension the person had before Elite is back, on if it was on,
    if its copy is still there; else this says where to get it. One Elite had installed isn't brought back.
    Installing Elite again moves it aside again."""
    st = State(mgr.state_path).load()
    messages = []
    for m in mgr.registry.modules:
        for old in m.succeeds:
            record = st.set_up.get(old.id)
            if m.id not in st.handed_over or (record is not None and setup._origin(record) != "own"):
                continue
            if _was_removed(st, old, m.id):
                messages.append(_removed_text(old, m))
                continue
            try:
                restore(old.id, mgr.registry, state_path=mgr.state_path)
            except (OSError, takeover.TakeoverError, ShellError):
                continue                  # none was moved, or there is one already
            with State.locked(mgr.state_path) as now:
                now.own_copy.pop(old.id, None)
                waiting = now.handed_over[m.id]
                waiting["to_move"] = [*(waiting.get("to_move") or []), old.id]
            messages.append(f"{old.name} is back, as you had it.")
    return messages


def use_successor(mid: str, reg: _registry.Registry, *, state_path: Path | None = None) -> list[str]:
    """The other way round: `elite takeover --use-elite dash-to-panel`."""
    m, old = reg.predecessor(mid)
    from .shell import ExtensionKeys
    with State.locked(state_path) as st:
        was = st.own_copy.pop(mid, None)
        there = takeover._exists(user_extension_dir(old.uuid))
        if there:
            record = st.handed_over.setdefault(m.id, {"at": now_iso(), "from": [mid]})
            record["to_move"] = sorted({*(record.get("to_move") or []), mid})
    if was is None and not there:
        return [f"{m.name} does the work of {old.name} already."]
    ExtensionKeys().disable(old.uuid)
    return [f"{m.name} does the work of {old.name} again. Your copy is removed at your next login."]
