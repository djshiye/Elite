"""Undoing a module's update: the version before it back, and the bad one skipped until a newer one is out.

Six modules are packages. Their repositories keep the last three releases, so the package manager puts an
earlier one back itself, signature and all; that part runs as root (moduleversion.py).

The other four come from extensions.gnome.org into the home folder, where GNOME replaces them as you log
in and keeps nothing. So Elite keeps a copy of the version that is here (`at_login()`, before GNOME Shell
starts), and `go_back()` puts the earlier one in its place. GNOME asks the site for updates by the version
number in metadata.json: the copy carries the number of the version it was put back from, so GNOME finds it
up to date until a newer one is out, and brings that by itself.

Settings aren't touched either way: they live in GNOME's settings database and in ~/.config.

`note()` writes down in Elite's state which version of each module an update replaced, and when, so the app
can say so. Only this computer's own history counts; nothing is asked of the network.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import modules as _m
from . import moduleversion as _root
from .defaults import Dconf, dconf_text
from .shell import (
    PUT_BACK,
    SKIPS,
    _data_home,
    damaged_file,
    read_metadata,
    site_version,
    system_extension_dir,
    user_extension_dir,
)
from .state import State, now_iso
from .takeover import TakeoverError, _move, _withdraw_notification
from .updates import MODULE_PACKAGES, PackageKit, UpdateError, _family

PKEXEC = "/usr/bin/pkexec"
RECENT = timedelta(days=14)          # for so long an update is offered to be undone in plain sight
MAX_FILES, MAX_BYTES = 20_000, 100 * 1024 * 1024       # of a copy: an extension is a few megabytes
PACMAN_CACHE = Path("/var/cache/pacman/pkg")


class UndoError(Exception):
    """Why it didn't happen, as a sentence. detail: what the package manager said."""

    def __init__(self, message: str, detail: str = "", code: str = ""):
        super().__init__(message)
        self.detail, self.code = detail, code


class Declined(UndoError):
    """The person closed the system's password dialog."""


@dataclass
class Undo:
    """What can be undone for one module. Versions as people know them; "" where one has no such number."""
    id: str
    name: str
    installed: str = ""
    target: str = ""              # what go_back() puts in place ("" when there is no earlier version)
    back_to: str = ""             # its number
    updated_from: str = ""        # the version its last update on this computer replaced
    updated_at: str = ""          # when Elite first saw that update; "" when it saw none
    recent: bool = False          # an update of the last two weeks, and go_back() undoes it
    skipping: bool = False        # the person went back, and a newer version is being skipped
    skips: str = ""               # its number
    password: bool = False        # the system asks for the password: it is a package

    def to_dict(self) -> dict:
        return asdict(self)


# -- what is here now, and what was here before ---------------------------------------------------------

def _shells(meta: dict) -> list[str]:
    v = meta.get("shell-version")
    return sorted({str(x).split(".")[0] for x in v}) if isinstance(v, list) else []


def _package_here(m, version: str) -> dict:
    meta = read_metadata(system_extension_dir(m.extension.uuid)) if m.extension else {}
    return {"version": version, "label": _root.upstream(version), "shells": _shells(meta)}


def _copy_here(m, folder: Path) -> dict | None:
    meta = read_metadata(folder)
    number = site_version(meta)
    return None if number is None else {"version": str(number), "label": _m._release(m, meta) or "",
                                        "shells": _shells(meta)}


def _here(reg, *, packages: bool = True) -> dict[str, dict]:
    """Each module's version now: {"version": as the package manager or the site numbers it, "label": as
    people know it, "shells": the GNOME versions it says it supports}."""
    found = _m.package_versions(MODULE_PACKAGES, whole=True) if packages else {}
    out = {m.id: _package_here(m, found[m.id]) if m.id in MODULE_PACKAGES else
           _copy_here(m, user_extension_dir(m.extension.uuid))
           for m in reg.modules if (found.get(m.id) if m.id in MODULE_PACKAGES else m.from_ego)}
    return {mid: now for mid, now in out.items() if now is not None}


def _known(state: State, module_id: str) -> tuple[dict, dict]:
    """What Elite wrote down about a module, and about the version before that one."""
    record = state.versions.get(module_id)
    record = record if isinstance(record, dict) else {}
    before = record.get("before")
    return record, before if isinstance(before, dict) else {}


def note(reg, state_path: Path | None = None, *, packages: bool = True) -> dict[str, dict]:
    """Write down each module's version, with the one it replaced. Returns the versions."""
    here, outdated = _here(reg, packages=packages), []
    state = State(state_path).load()
    if any(_known(state, mid)[0].get("version") != now["version"] for mid, now in here.items()):
        with State.locked(state_path) as st:
            for mid, now in here.items():
                was, _ = _known(st, mid)
                if was.get("version") != now["version"]:
                    if was.get("told"):
                        outdated.append(mid)
                    st.versions[mid] = {**now, "at": now_iso(), "before": {k: was.get(k) for k in now}} if was else now
    for mid in outdated:
        _withdraw_notification(_note_id(mid))         # it was about the version that is gone (notify())
    return here


def at_login(reg, state_path: Path | None = None) -> None:
    """Before GNOME Shell starts: a copy of each of the four, which it may be about to replace. The packages
    are noted a little later (`elite setup`, once you are logged in), so that nothing waits for them here."""
    here = note(reg, state_path, packages=False)
    state = State(state_path).load()
    for m in reg.modules:
        if m.id in here:
            with contextlib.suppress(OSError):
                _keep(m, here[m.id]["version"], str(_known(state, m.id)[1].get("version")))


# -- copies of the four from extensions.gnome.org -------------------------------------------------------

def copies(uuid: str) -> Path:
    """The kept versions of one extension: a folder for each, named by its number."""
    return _data_home() / "elite" / "versions" / uuid


def _numbers(uuid: str) -> list[int]:
    try:
        return sorted(int(d.name) for d in copies(uuid).iterdir() if re.fullmatch(r"\d{1,9}", d.name) and d.is_dir())
    except OSError:
        return []


def _fits(folder: Path) -> bool:
    files = size = 0
    for base, _dirs, names in os.walk(folder):
        for name in names:
            files += 1
            size += os.lstat(os.path.join(base, name)).st_size
            if files > MAX_FILES or size > MAX_BYTES:
                return False
    return True


def _number(text) -> int:
    return int(text) if isinstance(text, str) and re.fullmatch(r"[0-9]{1,9}", text) else 0


def _keep(m, version: str, before: str) -> None:
    """A copy of the version that is here, unless there is one, and no more copies than can be of use: this
    one, the one before it, and the one being skipped (it can be had back)."""
    uuid = m.extension.uuid
    src, root = user_extension_dir(uuid), copies(uuid)
    dest = root / version
    meta = read_metadata(src)
    if not dest.is_dir() and not src.is_symlink() and PUT_BACK not in meta and damaged_file(src, uuid) is None \
            and _fits(src):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".new-", dir=root))
        try:
            shutil.copytree(src, tmp / "copy", symlinks=True)
            os.rename(tmp / "copy", dest)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    needed = {_number(version), _number(before), _number(meta.get(SKIPS))}
    for n in _numbers(uuid):
        if n not in needed and len(_numbers(uuid)) > 2:
            shutil.rmtree(root / str(n), ignore_errors=True)


def _announced(m, number: int) -> None:
    """Dash to Panel says "You are now running version N" when the number in its metadata isn't the one it ran last.
    In a copy that was put back that number isn't its own, so it counts as said."""
    if m.id == "dash-to-panel":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            Dconf.load("/org/gnome/shell/extensions/dash-to-panel/", dconf_text({"extension-version": str(number)}))


def _swap(m, src: Path, change: Callable[[dict], None] | None = None) -> None:
    """The copy in src in place of the extension's folder, with change() made to its metadata."""
    uuid = m.extension.uuid
    if damaged_file(src, uuid) is not None:
        raise UndoError(f"The copy Elite kept of {m.name} is damaged.")
    dest, root = user_extension_dir(uuid), copies(uuid)
    work = Path(tempfile.mkdtemp(prefix=".new-", dir=root))
    try:
        shutil.copytree(src, work / "new", symlinks=True)
        if change is not None:
            file = work / "new" / "metadata.json"
            meta = json.loads(file.read_text(encoding="utf-8"))
            change(meta)
            file.unlink()
            file.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        _move(dest, work / "old")
        try:
            _move(work / "new", dest)
        except (OSError, TakeoverError):
            _move(work / "old", dest)
            raise
    except (OSError, ValueError, TakeoverError) as e:
        raise UndoError(f"{m.name} couldn’t be put back.", str(e)) from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # An update GNOME has downloaded already would replace it at the next login; GNOME looks again after that.
    shutil.rmtree(_data_home() / "gnome-shell" / "extension-updates" / uuid, ignore_errors=True)


# -- what can be undone ---------------------------------------------------------------------------------

def _can_change_packages() -> bool:
    return os.access(_root.HELPER, os.X_OK) and (os.geteuid() == 0 or os.access(PKEXEC, os.X_OK))


def _in_pacman_cache(module: str) -> list[str]:
    name = re.compile(re.escape(module) + r"-([^-]+-[^-]+)-(?:any|x86_64|aarch64)\.pkg\.tar\.(?:xz|zst)")
    try:
        return [f.group(1) for f in map(name.fullmatch, os.listdir(PACMAN_CACHE)) if f]
    except OSError:
        return []


def _on_offer(fam: str, packagekit: PackageKit | None) -> tuple[dict[str, list[str]], set[str]]:
    """The versions of each module's package that can be had, and the modules for which these are all there are.
    For the others (an index nobody has read yet) only the root step finds out."""
    if fam == "debian":
        pm = _root.Apt()
        offer = {mid: found for mid in MODULE_PACKAGES if (found := pm.available(mid))}
        return offer, set(offer)
    if fam == "fedora":
        pk = packagekit or PackageKit()
        with contextlib.suppress(UpdateError):
            if pk.available():
                offer = pk.versions(MODULE_PACKAGES)
                return offer, set(offer)
        return {}, set()
    # pacman's index names only the newest. What it downloaded before is in its cache; the module's site has more.
    return {mid: found for mid in MODULE_PACKAGES if (found := _in_pacman_cache(mid))}, set()


def _recent(at: str) -> bool:
    try:
        return datetime.now(UTC) - datetime.fromisoformat(at) < RECENT
    except (TypeError, ValueError):
        return False


def look(reg, *, state_path: Path | None = None, packagekit: PackageKit | None = None,
         family: str | None = None, only: str | None = None) -> list[Undo]:
    """For each module: its version, where it can go back to, and what is being skipped. Changes nothing."""
    fam = family or _family()
    here, state = _here(reg), State(state_path).load()
    changeable = _can_change_packages()
    offer, complete = _on_offer(fam, packagekit) if changeable else ({}, set(MODULE_PACKAGES))
    skipped = _root.skipped(fam)
    out = []
    for m in reg.modules:
        now = here.get(m.id)
        if now is None or (only is not None and m.id != only):
            continue
        record, before = _known(state, m.id)
        was = str(before.get("version") or "") if record.get("version") == now["version"] else ""
        u = Undo(m.id, m.name, now["label"], password=m.id in MODULE_PACKAGES)
        if u.password:
            offered = set(offer.get(m.id, ())) | ({was} if m.id not in complete else set())
            shells = before.get("shells")
            if isinstance(shells, list) and shells and reg.shell_major not in shells:
                offered.discard(was)                  # made for an older GNOME: this one wouldn't start it
            if m.extension is not None and not m.per_user and user_extension_dir(m.extension.uuid).is_dir():
                offered = ()                          # GNOME runs that separate copy, whatever package is here
            _package(u, now["version"], was, offered, skipped.get(m.id, []))
        else:
            _copy(u, m, was, reg.shell_major)
        if was and _newer(m.id, now["version"], was):
            u.updated_from, u.updated_at = str(before.get("label") or ""), str(record.get("at") or "")
            u.recent = u.target == was and _recent(u.updated_at)
        out.append(u)
    return out


def _newer(mid: str, a: str, b: str) -> bool:
    if mid in MODULE_PACKAGES:
        return _root.is_version(a) and _root.is_version(b) and _root.order(a) > _root.order(b)
    return a.isdigit() and b.isdigit() and int(a) > int(b)


def _package(u: Undo, installed: str, was: str, offered: Iterable[str], skipped: list[str]) -> None:
    if not _root.is_version(installed):
        return
    earlier = [v for v in offered if _newer(u.id, installed, v)]
    if earlier:
        u.target = was if was in earlier else max(earlier, key=_root.order)
        u.back_to = _root.upstream(u.target)
    if skipped and _newer(u.id, skipped[-1], installed):
        u.skipping, u.skips = True, _root.upstream(skipped[-1])


def _copy(u: Undo, m, was: str, gnome: str) -> None:
    uuid = m.extension.uuid
    here = user_extension_dir(uuid)
    if here.is_symlink():
        return                                        # somebody works on it: not ours to replace
    meta = read_metadata(here)
    if PUT_BACK in meta:
        skips = read_metadata(copies(uuid) / str(_number(meta.get(SKIPS))))
        u.skipping, u.skips = True, (_m._release(m, skips) or "") if skips else ""
    earlier = {}
    for n in _numbers(uuid):
        copy = read_metadata(copies(uuid) / str(n))
        if n < site_version(meta) and gnome in _shells(copy):
            earlier[str(n)] = _m._release(m, copy) or ""
    if earlier:
        u.target = was if was in earlier else max(earlier, key=int)
        u.back_to = earlier[u.target]


# -- doing it -------------------------------------------------------------------------------------------

def _as_root(*args: str) -> dict:
    """The root step, after the system's own password dialog. Its answer; raises UndoError."""
    from .setup import check_command
    try:
        check_command((_root.HELPER,))
    except _m.ModuleError as e:
        raise UndoError("Elite’s package is damaged. Install it again to undo updates.", str(e)) from None
    argv = [_root.HELPER, *args] if os.geteuid() == 0 else [PKEXEC, _root.HELPER, *args]
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           check=False)
    except OSError as e:
        raise UndoError("Your system couldn’t ask for your password.", str(e)) from None
    if argv[0] == PKEXEC and r.returncode == 126:
        raise Declined("You closed the password dialog, so nothing changed.")
    try:
        answer = json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        answer = None
    if not isinstance(answer, dict):
        if argv[0] == PKEXEC and r.returncode == 127:
            raise UndoError("Your system didn’t allow it.", r.stderr.strip()[-2000:])
        raise UndoError("Something went wrong while changing the version.", (r.stderr or r.stdout).strip()[-2000:])
    if not answer.get("ok"):
        raise UndoError(str(answer.get("message") or "Something went wrong."), str(answer.get("detail") or ""),
                        str(answer.get("code") or ""))
    return answer


def _find(mgr, module_id: str, **kw) -> tuple:
    m = mgr.module(module_id)
    with contextlib.suppress(OSError):
        note(mgr.registry, mgr.state_path)            # an update this very session
    found = look(mgr.registry, state_path=mgr.state_path, only=m.id, **kw)
    if not found:
        raise UndoError(f"{m.name} isn’t installed in a way Elite can change.")
    return m, found[0]


def go_back(mgr, module_id: str, *, as_root=_as_root, **kw) -> str:
    """The version before the installed one, which is skipped from now on. Returns what happened, for people."""
    m, u = _find(mgr, module_id, **kw)
    if not u.target:
        raise UndoError(f"There is no earlier version of {m.name} to go back to.")
    if u.password:
        as_root("back", m.id, u.target)
    else:
        uuid = m.extension.uuid
        meta = read_metadata(user_extension_dir(uuid))
        now = site_version(meta)
        with contextlib.suppress(OSError):
            _keep(m, str(now), u.target)              # for use_newest()
        turned_down = max(now, _number(meta.get(SKIPS)))

        def change(new: dict) -> None:
            new[PUT_BACK], new[SKIPS] = u.target, str(turned_down)
            new["version"] = turned_down              # what GNOME asks the site about
            if u.back_to and not new.get("version-name"):
                new["version-name"] = u.back_to       # what GNOME's Extensions app shows
        _swap(m, copies(uuid) / u.target, change)
        _announced(m, turned_down)
    note(mgr.registry, mgr.state_path)
    back = f"{m.name} is back to {u.back_to}." if u.back_to else f"The version of {m.name} from before is back."
    return f"{back} Log out and back in to finish."


def use_newest(mgr, module_id: str, *, as_root=_as_root, **kw) -> str:
    """The newest version again, after going back. Returns what happened, for people."""
    m, u = _find(mgr, module_id, **kw)
    if not u.skipping:
        raise UndoError(f"{m.name} isn’t held back.")
    if u.password:
        as_root("newest", m.id)
    else:
        uuid = m.extension.uuid
        here = user_extension_dir(uuid)
        src = copies(uuid) / str(_number(read_metadata(here).get(SKIPS)))
        if damaged_file(src, uuid) is not None:       # no copy of it: GNOME fetches it, once it may again
            def change(new: dict) -> None:
                new["version"] = site_version(new)
                for key in (PUT_BACK, SKIPS):
                    new.pop(key, None)
            _swap(m, here, change)
            return f"GNOME brings the newest {m.name} the next time it looks for updates."
        _swap(m, src)
    label = note(mgr.registry, mgr.state_path).get(m.id, {}).get("label", "")
    return f"{f'{m.name} {label}'.strip()} is installed again. Log out and back in to finish."


# -- at login: an update that broke a module ------------------------------------------------------------

def _note_id(module_id: str) -> str:
    return f"undo-{module_id}"


def _started(mgr, module_id: str, until: float):
    """The module's status once GNOME is through with starting it. It starts extensions and the programs of a
    login (this one too) side by side."""
    st = mgr.status(module_id)
    while st.enabled and st.state in (_m.INACTIVE, _m.STARTING, _m.WAITING_FOR_LOGIN) and time.monotonic() <= until:
        time.sleep(0.5)
        st = mgr.status(module_id)
    return st


def notify(mgr, *, send: Callable[[str, str, str, str], bool] | None = None, patience: float = 60, **kw) -> list[str]:
    """Once for each update: a module that doesn't run any more since it came. A click opens the module's
    page in the app, which offers the version before. Returns the modules it told about."""
    if send is None:
        from .takeover import _send_notification as send
    state, told, until = State(mgr.state_path).load(), [], time.monotonic() + patience
    for m in mgr.registry.modules:
        record, before = _known(state, m.id)
        if not before or not _recent(str(record.get("at"))) or record.get("told"):
            continue
        st = _started(mgr, m.id, until)
        if st.state not in (_m.ERROR, _m.OUT_OF_DATE) or st.needs_relogin:
            continue                                  # it runs, or the next login starts another version
        u = next(iter(look(mgr.registry, state_path=mgr.state_path, only=m.id, **kw)), None)
        if u is None or not u.recent:
            continue
        what = f"It was updated from {u.updated_from} to {u.installed}." if u.updated_from else "It was just updated."
        if send(f"{m.name} stopped working", f"{what} Click to go back to the version you had.", _note_id(m.id), m.id):
            told.append(m.id)
    if told:
        with State.locked(mgr.state_path) as st:
            for mid in told:
                _known(st, mid)[0]["told"] = True
    return told
