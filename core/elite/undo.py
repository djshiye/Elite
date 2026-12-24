"""Undoing a module's update: the version before it back, and the bad one skipped until a newer one is out.

Six modules are packages. Their repositories keep the last three releases, so the package manager puts an
earlier one back itself, signature and all; that part runs as root (moduleversion.py).

The other four come from extensions.gnome.org into the home folder, where GNOME replaces them as you log
in and keeps nothing. So Elite keeps a copy of the version that is here (`at_login()`, before GNOME Shell
starts), and `go_back()` puts the earlier one in its place. GNOME asks the site for updates by the version
number in metadata.json: the copy carries the number of the version it was put back from, so GNOME finds it
up to date until a newer one is out, and brings that by itself. What was there goes only when the other one
is whole and on the disk; a change that was cut off is finished or taken back at the next login (`_mend()`).

Settings aren't touched either way: they live in GNOME's settings database and in ~/.config.

`note()` writes down in Elite's state which version of each module an update replaced, and when, so the app
can say so. Only this computer's own history counts; nothing is asked of the network.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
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
    ShellError,
    _data_home,
    damaged_file,
    read_metadata,
    site_version,
    system_extension_dir,
    user_extension_dir,
)
from .state import State, now_iso
from .takeover import _withdraw_notification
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


class Changed(UndoError):
    """Another version is installed than the one the person was asked about. Nothing was done: ask again."""


@dataclass
class Undo:
    """What can be undone for one module. Versions as people know them; "" where one has no such number."""
    id: str
    name: str
    now: str = ""                 # the installed version, as the package manager or the site numbers it
    installed: str = ""
    target: str = ""              # what go_back() puts in place ("" when there is no earlier version)
    back_to: str = ""             # its number
    updated_from: str = ""        # the version its last update on this computer replaced
    updated_at: str = ""          # when Elite first saw that update; "" when it saw none
    recent: bool = False          # an update of the last two weeks, and go_back() undoes it
    skipping: bool = False        # the person went back, and a newer version is being skipped
    skips: str = ""               # its number
    newer: str = ""               # Arch: a newer one is out by now, which pacman skips as well
    password: bool = False        # the system asks for the password: it is a package

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Done:
    """What go_back() or use_newest() did, for people."""
    title: str
    text: str
    version: str = ""             # the one installed now
    needs_login: bool = True      # GNOME still runs the version from before

    def __str__(self) -> str:
        return f"{self.title}. {self.text}"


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


def _here(reg, *, packages: bool = True, only: str | None = None) -> dict[str, dict]:
    """Each module's version now: {"version": as the package manager or the site numbers it, "label": as
    people know it, "shells": the GNOME versions it says it supports}."""
    packages = packages and (only is None or only in MODULE_PACKAGES)
    found = _m.package_versions(MODULE_PACKAGES, whole=True) if packages else {}
    out = {m.id: _package_here(m, found[m.id]) if m.id in MODULE_PACKAGES else
           _copy_here(m, user_extension_dir(m.extension.uuid))
           for m in reg.modules
           if only in (None, m.id) and (found.get(m.id) if m.id in MODULE_PACKAGES else m.from_ego)}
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
    four = [m for m in reg.modules if m.from_ego]
    if not any(_left_over(m.extension.uuid) or user_extension_dir(m.extension.uuid).is_dir() for m in four):
        return
    with _alone():
        for m in four:
            _mend(m.extension.uuid)                   # first: it needs nothing of what follows
        here = note(reg, state_path, packages=False)
        state = State(state_path).load()
        for m in four:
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


def _number(text) -> int:
    return int(text) if isinstance(text, str) and re.fullmatch(r"[0-9]{1,9}", text) else 0


@contextlib.contextmanager
def _alone(patience: float = 5):
    """Only one at a time changes the copies and the four's folders: the app, `elite undo` or a login."""
    root = _data_home() / "elite" / "versions"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(root / ".lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        until = time.monotonic() + patience
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > until:
                    raise UndoError("Elite is changing a module’s version already.", code="busy") from None
                time.sleep(0.1)
        yield
    finally:
        os.close(fd)


def _fits(folder: Path) -> bool:
    files = size = 0
    for base, _dirs, names in os.walk(folder):
        for name in names:
            files += 1
            size += os.lstat(os.path.join(base, name)).st_size
            if files > MAX_FILES or size > MAX_BYTES:
                return False
    return True


def _sync(path: str | Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _whole_copy(src: Path, dest: Path) -> None:
    """A copy whose files are on the disk, not only in memory. After a power cut a folder that was given its
    name just before is there, but its files can be empty."""
    shutil.copytree(src, dest, symlinks=True)
    for base, _dirs, names in os.walk(dest, topdown=False):
        for path in [os.path.join(base, name) for name in names] + [base]:
            if not os.path.islink(path):
                _sync(path)


def _keep(m, version: str, before: str) -> None:
    """A copy of the version that is here, unless there is a whole one, and no more copies than can be of use: this
    one, the one before it, and the one being skipped (it can be had back)."""
    uuid = m.extension.uuid
    src, root = user_extension_dir(uuid), copies(uuid)
    dest = root / version
    meta = read_metadata(src)
    if damaged_file(dest, uuid) is not None and not src.is_symlink() and PUT_BACK not in meta \
            and damaged_file(src, uuid) is None and _fits(src):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".new-", dir=root))
        try:
            _whole_copy(src, tmp / "copy")
            shutil.rmtree(dest, ignore_errors=True)
            os.rename(tmp / "copy", dest)
            _sync(root)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    needed = {_number(version), _number(before), _number(meta.get(SKIPS))}
    for n in _numbers(uuid):
        if n not in needed and len(_numbers(uuid)) > 2:
            shutil.rmtree(root / str(n), ignore_errors=True)


def _beside(dest: Path) -> tuple[Path, Path]:
    """Where the new and the old folder of an extension wait while they change places: on the same disk as it."""
    return dest.with_name(f".elite-new-{dest.name}"), dest.with_name(f".elite-old-{dest.name}")


def _left_over(uuid: str) -> bool:
    return any(os.path.lexists(p) for p in _beside(user_extension_dir(uuid)))


def _mend(uuid: str) -> None:
    """After a change, and what is left of one that was cut off: the old folder is back in its place, or gone when
    the new one took it."""
    dest = user_extension_dir(uuid)
    new, old = _beside(dest)
    if old.is_dir() and not os.path.lexists(dest):
        os.rename(old, dest)
        _sync(dest.parent)
    for left in (new, old, *copies(uuid).glob(".new-*")):
        shutil.rmtree(left, ignore_errors=True)


def _swap(m, src: Path, change: Callable[[dict], None] | None = None) -> None:
    """The copy in src in place of the extension's folder, with change() made to its metadata. All of it or nothing."""
    uuid = m.extension.uuid
    if damaged_file(src, uuid) is not None:
        raise UndoError(f"The copy Elite kept of {m.name} is damaged.")
    dest = user_extension_dir(uuid)
    new, old = _beside(dest)
    try:
        with _alone():
            _mend(uuid)
            try:
                _whole_copy(src, new)
                if change is not None:
                    file = new / "metadata.json"
                    meta = json.loads(file.read_text(encoding="utf-8"))
                    change(meta)
                    file.unlink()                     # a kept copy's file may be read-only
                    file.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    _sync(file)
                    _sync(new)
                if damaged_file(new, uuid) is not None:
                    raise OSError("the new copy isn't whole")
                if os.path.lexists(dest):
                    os.rename(dest, old)
                os.rename(new, dest)
                _sync(dest.parent)
            finally:
                _mend(uuid)
    except (OSError, ValueError) as e:                # shutil.Error too: a list of every file it couldn't copy
        detail = str(e)[:1000]
        if re.search(rf"\[Errno (?:{errno.ENOSPC}|{errno.EDQUOT})\]", str(e)):
            raise UndoError(_root.FULL, detail, "disk") from e
        raise UndoError(f"The files of {m.name} couldn’t be changed.", detail) from e
    # An update GNOME has downloaded already would replace it at the next login; GNOME looks again after that.
    shutil.rmtree(_data_home() / "gnome-shell" / "extension-updates" / uuid, ignore_errors=True)


def _put_back(m, number: str, turned_down: int, label: str) -> None:
    """The kept copy of an earlier version in place, as the update turned_down in GNOME's eyes."""
    def change(meta: dict) -> None:
        meta[PUT_BACK], meta[SKIPS] = number, str(turned_down)
        meta["version"] = turned_down                 # what GNOME asks the site about
        if label and not meta.get("version-name"):
            meta["version-name"] = label              # what GNOME's Extensions app shows
    _swap(m, copies(m.extension.uuid) / number, change)
    if m.id == "dash-to-panel":
        # It says "You are now running version N" when the number in its metadata isn't the one it ran last. Here
        # that number isn't its own, so it counts as said.
        said = dconf_text({"extension-version": str(turned_down)})
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            Dconf.load("/org/gnome/shell/extensions/dash-to-panel/", said)


def kept(m, state_path: Path | None = None) -> str:
    """The number of a whole copy of the version you had last, for one of the four; "" when Elite has none."""
    number = str(_known(State(state_path).load(), m.id)[0].get("version") or "")
    there = m.from_ego and _number(number) and damaged_file(copies(m.extension.uuid) / number, m.extension.uuid) is None
    return number if there else ""


def put_kept_back(m, state_path: Path | None = None) -> None:
    """That copy in place of an extension whose files are damaged (repair.py)."""
    number = kept(m, state_path)
    if not number:
        raise UndoError(f"Elite has no copy of {m.name}.")
    before = _number(_known(State(state_path).load(), m.id)[1].get("version"))
    if before > int(number):                          # you had gone back to it
        _put_back(m, number, before, _m._release(m, read_metadata(copies(m.extension.uuid) / number)) or "")
    else:
        _swap(m, copies(m.extension.uuid) / number)


# -- what can be undone ---------------------------------------------------------------------------------

def _can_change_packages() -> bool:
    return os.access(_root.HELPER, os.X_OK) and (os.geteuid() == 0 or os.access(PKEXEC, os.X_OK))


def _in_pacman_cache(module: str) -> list[str]:
    name = re.compile(re.escape(module) + r"-([^-]+-[^-]+)-(?:any|x86_64|aarch64)\.pkg\.tar\.(?:xz|zst)")
    try:
        return [f.group(1) for f in map(name.fullmatch, os.listdir(PACMAN_CACHE)) if f]
    except OSError:
        return []


def _ask_dnf(modules: list[str]) -> dict[str, list[str]]:
    """What the modules' repositories have, asked as the person: PackageKit hasn't read every one of them yet."""
    there = [m for m in modules if os.path.exists(f"/etc/yum.repos.d/{m}.repo")]
    if not there or not os.access(_root.Dnf.DNF, os.X_OK):
        return {}
    # -y: the person's own dnf has yet to be shown the key that came with the module's package.
    argv = [_root.Dnf.DNF, "-y", "-q", *(f"--repo={m}" for m in there), "repoquery", "--available",
            "--qf", "%{name} %{repoid} %{version}-%{release}\\n", *there]
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           timeout=60, check=False, env={**os.environ, "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.SubprocessError):
        return {}
    out: dict[str, list[str]] = {}
    for name, repo, version in (line.split() for line in r.stdout.splitlines() if len(line.split()) == 3):
        if name == repo and name in there:
            out.setdefault(name, []).append(version)
    return out


def _on_offer(fam: str, packagekit: PackageKit | None, modules: list[str]) -> dict[str, list[str]]:
    """The versions of each module that its repository has. A module whose repository nobody could read is left out."""
    if fam == "debian":
        return _root.Apt().listed(modules)
    if fam == "fedora":
        pk, offer = packagekit or PackageKit(), {}
        with contextlib.suppress(UpdateError):
            if pk.available():
                offer = pk.versions(modules)
        rest = [m for m in modules if m not in offer]
        return offer | (_ask_dnf(rest) if rest else {})
    return {}                                         # pacman's index names only the newest


def _recent(at: str) -> bool:
    try:
        return datetime.now(UTC) - datetime.fromisoformat(at) < RECENT
    except (TypeError, ValueError):
        return False


def look(reg, *, here: dict[str, dict] | None = None, state_path: Path | None = None, only: str | None = None,
         packagekit: PackageKit | None = None, family: str | None = None, gnome: str = "",
         ask: bool = True) -> list[Undo]:
    """For each module: its version, where it can go back to, and what is being skipped. Changes nothing.
    here: what note() just wrote down. gnome: the version that runs here (else the one this Elite is for counts).
    ask=False: only what Elite wrote down itself, at once, without a question to the package manager."""
    fam = family or _family()
    gnome = gnome or reg.shell_major
    here = _here(reg, only=only) if here is None else {mid: now for mid, now in here.items() if only in (None, mid)}
    state = State(state_path).load()
    packages = [mid for mid in MODULE_PACKAGES if mid in here]
    changeable = bool(packages) and _can_change_packages()
    called = {mid: _m.package_name(mid) for mid in packages}
    offer = _on_offer(fam, packagekit, list(called.values())) if changeable and ask else {}
    skipped = _root.skipped(fam) if packages else {}
    out = []
    for m in reg.modules:
        now = here.get(m.id)
        if now is None:
            continue
        record, before = _known(state, m.id)
        was = str(before.get("version") or "") if record.get("version") == now["version"] else ""
        u = Undo(m.id, m.name, now["version"], now["label"], password=m.id in MODULE_PACKAGES)
        if u.password:
            # The version before counts too where nobody could say what there is: then only the root step finds out.
            package = called[m.id]
            offered = set(offer[package]) if package in offer else \
                {was, *(_in_pacman_cache(package) if fam == "arch" else ())}
            shells = before.get("shells")
            if isinstance(shells, list) and shells and gnome not in shells:
                # It was made for another GNOME, and so were those before it.
                offered = {v for v in offered if _newer(m.id, v, was)}
            if not changeable or (m.extension is not None and not m.per_user
                                  and user_extension_dir(m.extension.uuid).is_dir()):
                offered = set()                       # (or GNOME runs that separate copy, whatever package is here)
            _package(u, was, offered, skipped.get(m.id, []), package)
            if u.skipping and fam == "arch":
                newest = _root.Pacman().newest(package)
                if newest and _newer(m.id, newest, skipped[m.id][-1]):
                    u.newer = _root.upstream(newest)
        else:
            _extension(u, m, was, gnome)
            u.updated_from = str(before.get("label") or "")
        if was and _newer(m.id, now["version"], was):
            u.updated_at = str(record.get("at") or "")
            u.recent = u.target == was and _recent(u.updated_at)
        else:
            u.updated_from = ""
        out.append(u)
    return out


def _newer(mid: str, a: str, b: str) -> bool:
    if mid in MODULE_PACKAGES:
        return _root.is_version(a) and _root.is_version(b) and _root.order(a) > _root.order(b)
    return a.isdigit() and b.isdigit() and int(a) > int(b)


def _names(versions: Iterable[str]) -> Callable[[str], str]:
    """How to call these versions of a package: 1.4.1, or 1.4.1-2 where only the package's own number differs."""
    orders = {_root.order(v) for v in versions if _root.is_version(v)}
    if len({number for number, _ in orders}) == len(orders):
        return _root.upstream
    return lambda v: "{}-{}".format(".".join(map(str, _root.order(v)[0])), _root.order(v)[1]) if v else ""


def _package(u: Undo, was: str, offered: Iterable[str], skipped: list[str], package: str) -> None:
    if not _root.is_version(u.now):
        return
    earlier = [v for v in offered if _newer(u.id, u.now, v) and _root.allowed(package, v)]
    if earlier:
        u.target = was if was in earlier else max(earlier, key=_root.order)
    u.skipping = bool(skipped) and _newer(u.id, skipped[-1], u.now)
    named = _names({u.now, u.target, was, *skipped[-1:]})
    u.installed, u.back_to, u.updated_from = named(u.now), named(u.target), named(was)
    u.skips = named(skipped[-1]) if u.skipping else ""


def _extension(u: Undo, m, was: str, gnome: str) -> None:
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
        if n < int(u.now) and gnome in _shells(copy) and damaged_file(copies(uuid) / str(n), uuid) is None:
            earlier[str(n)] = _m._release(m, copy) or ""
    if earlier:
        u.target = was if was in earlier else max(earlier, key=int)
        u.back_to = earlier[u.target]


# -- doing it -------------------------------------------------------------------------------------------

@contextlib.contextmanager
def _not_interrupted():
    """Ctrl-C still closes the password dialog, but Elite doesn't lose sight of a change that is under way."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before = signal.signal(signal.SIGINT, lambda *_: None)    # not SIG_IGN: the programs started here would inherit it
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)


def _as_root(*args: str) -> dict:
    """The root step, after the system's own password dialog. Its answer; raises UndoError."""
    from .setup import check_command
    try:
        check_command((_root.HELPER,))
    except _m.ModuleError as e:
        raise UndoError("Elite’s package is damaged. Install it again to undo updates.", str(e)) from None
    argv = [_root.HELPER, *args] if os.geteuid() == 0 else [PKEXEC, _root.HELPER, *args]
    try:
        with _not_interrupted():
            r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                               check=False)
    except OSError as e:
        raise UndoError("Your system couldn’t ask for your password.", str(e)) from None
    if argv[0] == PKEXEC and r.returncode in (126, -signal.SIGINT):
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


def running_gnome(mgr) -> str:
    """The GNOME that runs here ("51"), "" when nobody can tell."""
    try:
        return mgr.shell.shell_version().split(".")[0]
    except ShellError:
        return ""


def _find(mgr, module_id: str, now: str, target: str, *, ask: bool = True, **kw) -> tuple:
    """The module, and what can be undone for it. now and target: the installed version and the one to put in place,
    as the person was asked about them (Undo.now, Undo.target). Then nothing else is asked, and nothing else done."""
    m, here = mgr.module(module_id), None
    with contextlib.suppress(OSError):
        here = note(mgr.registry, mgr.state_path)     # an update this very session
    found = look(mgr.registry, here=here, state_path=mgr.state_path, only=m.id, gnome=running_gnome(mgr),
                 ask=ask and not target, **kw)
    if not found:
        if m.from_ego and kept(m, mgr.state_path):
            raise UndoError(f"The files of {m.name} are damaged. `elite repair` puts them back.")
        raise UndoError(f"{m.name} isn’t installed in a way Elite can change.")
    u = found[0]
    if now and u.now != now:
        raise Changed(f"{f'{m.name} {u.installed}'.strip()} is installed by now, so nothing was changed.")
    if target and u.password:
        u.target, u.back_to = target, _root.upstream(target)
    elif target and u.target != target:
        raise Changed(f"The version of {m.name} from before isn’t there any more.")
    return m, u


def _done(mgr, m, u: Undo, title: str) -> Done:
    """The answer. The change is made: whatever goes wrong from here on doesn't make it a failure."""
    try:
        here = note(mgr.registry, mgr.state_path)
    except OSError:
        here = _here(mgr.registry, only=m.id)
    now = here.get(m.id, {})
    text, waits = "Log out and back in to finish.", True
    with contextlib.suppress(ShellError, _m.ModuleError, OSError):
        st = mgr.status(m.id)
        if st.state == _m.INACTIVE and not st.enabled:
            text, waits = "It’s turned off, so there is nothing else to do.", False
        elif st.state == _m.ACTIVE and st.loaded_version and st.loaded_version == st.disk_version \
                and m.service is None:                # a service may have started anew when the package changed
            text, waits = "GNOME never stopped running that version, so there is nothing else to do.", False
    return Done(title, text, str(now.get("label") or ""), waits)


def go_back(mgr, module_id: str, *, now: str = "", target: str = "", as_root=_as_root, **kw) -> Done:
    """The version before the installed one, which is skipped from now on."""
    m, u = _find(mgr, module_id, now, target, **kw)
    if not u.target:
        raise UndoError(f"Elite can’t see an earlier version of {m.name} to go back to.")
    if u.password:
        try:
            as_root(m.id, "back", u.now, u.target)
        except UndoError as e:
            if e.code == "changed":
                raise Changed(f"{m.name} was updated in the meantime, so nothing was changed.", e.detail) from None
            raise
    else:
        meta = read_metadata(user_extension_dir(m.extension.uuid))
        with contextlib.suppress(OSError, UndoError), _alone():
            _keep(m, u.now, u.target)                 # for use_newest()
        _put_back(m, u.target, max(int(u.now), _number(meta.get(SKIPS))), u.back_to)
    return _done(mgr, m, u, f"{m.name} is back to {u.back_to or 'the version before'}")


def use_newest(mgr, module_id: str, *, now: str = "", as_root=_as_root, **kw) -> Done:
    """The newest version again, after going back."""
    m, u = _find(mgr, module_id, now, "", ask=False, **kw)
    if not u.skipping:
        raise UndoError(f"{m.name} isn’t held back.")
    if u.password:
        as_root(m.id, "newest")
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
            # GNOME asks with the numbers it read as you logged in, and puts an update in place as you log in.
            return Done(f"{m.name} isn’t held back any more", "GNOME fetches the newest version after your next login, "
                        "and starts it at the one after that.", u.installed)
        _swap(m, src)
    done = _done(mgr, m, u, "")
    again = " again" if done.version == u.skips else ""
    done.title = f"{f'{m.name} {done.version}'.strip()} is installed{again}"
    return done


def way_out(mgr, module_id: str) -> tuple[str, str]:
    """For a module that doesn't run: what to try with its version, and the command that does it. From Elite's own
    notes, at once; ("", "") when another version wouldn't help."""
    try:
        found = look(mgr.registry, state_path=mgr.state_path, only=module_id, gnome=running_gnome(mgr), ask=False)
    except (OSError, ValueError):
        found = []
    for u in found:
        if u.recent:
            what = f"from {u.updated_from} to {u.installed}" if u.updated_from else "a short while ago"
            return f"It was updated {what}. You can go back to the version before.", f"elite undo {u.id}"
        if u.skipping:
            what = u.skips or "a newer version"
            return (f"You went back from {what}, so that one is skipped. You can use it again.",
                    f"elite undo --newest {u.id}")
    return "", ""


# -- at login: an update that broke a module ------------------------------------------------------------

def _note_id(module_id: str) -> str:
    return f"undo-{module_id}"


def tell(module_id: str, title: str, text: str) -> bool:
    """How a change went, when there is no window any more to say it in: a click opens the module's page. False when
    nothing could show it."""
    from .takeover import _send_notification
    return _send_notification(title, text, _note_id(module_id), module_id)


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
        found = look(mgr.registry, state_path=mgr.state_path, only=m.id, gnome=running_gnome(mgr), **kw)
        if not found or not found[0].recent:
            continue                                  # the version before wouldn't help, or it is gone
        u = found[0]
        what = f"It was updated from {u.updated_from} to {u.installed}." if u.updated_from else "It was just updated."
        if send(f"{m.name} stopped working", f"{what} Click to go back to the version you had.", _note_id(m.id), m.id):
            told.append(m.id)
    if told:
        with State.locked(mgr.state_path) as st:
            for mid in told:
                _known(st, mid)[0]["told"] = True
    return told
