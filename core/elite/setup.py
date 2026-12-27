"""First-login setup: `elite setup`, run by an autostart entry at each login.

Each module is set up once per user. For a module this user hasn't had before, in order:
  1. defaults the schema override can't express (elite.defaults, from the packaging part): relocatable dconf
     sections where empty, default settings files where absent;
  2. its setup_command, if any;
  3. turn it on (which turns off what it replaces, and starts its service), if enabled_by_default.
A module the user later turns off stays off: setup never handles a module twice. A step that fails is
retried at the next login, at most MAX_ATTEMPTS times.

Someone who had the extension before Elite keeps it the way they had it: the UUIDs are the same, so
org.gnome.shell's enabled-extensions and disabled-extensions still describe their choice. On there means
steps 2 and 3 run whatever enabled_by_default says; off (listed in disabled-extensions, or a separate copy
Elite took over that wasn't on) means only step 1 runs, and the module stays off.

Installing Elite again after removing it is a new start with the same rules: every module is set up once more,
settings stay, and what the person had off stays off. The packages write INSTALLED at a first install, never at
an update, so a set-up record older than that file is from before the removal.
"""

from __future__ import annotations

import contextlib
import fcntl
import itertools
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .modules import Manager, ModuleError, _optional_defaults
from .services import ServiceError
from .shell import ShellError, system_extension_dir, user_extension_dir
from .state import State, now_iso, state_dir

MAX_ATTEMPTS = 3
COMMAND_TIMEOUT = 120
INSTALLED = Path("/var/lib/elite/installed")


@dataclass
class ModuleSetup:
    module_id: str
    done: bool = False
    skipped: bool = False
    needs_relogin: bool = False
    messages: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    transient: bool = False       # failed for a reason outside the module (offline): not counted as an attempt
    declined: bool = False        # the person said no to installing it: not asked again at login
    reason: str = ""              # why it failed, for the app's own words: "offline", "shell", "declined"
    detail: str = ""              # the technical error behind it, for logs


@dataclass
class SetupReport:
    modules: list[ModuleSetup] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(not m.errors for m in self.modules)

    @property
    def needs_relogin(self) -> bool:
        return any(m.needs_relogin for m in self.modules)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "needs_relogin": self.needs_relogin, "modules": [asdict(m) for m in self.modules]}


def check_command(argv: tuple[str, ...] | list[str], *, require_root_owned: bool = True) -> None:
    """Refuse anything but an existing, root-owned, not group/world-writable program under /usr."""
    if not argv:
        raise ModuleError("empty setup command")
    prog = argv[0]
    if not prog.startswith("/usr/") or ".." in prog.split("/"):
        raise ModuleError(f"setup command {prog!r} is not under /usr")
    real = os.path.realpath(prog)
    try:
        st = os.stat(real)
    except OSError:
        raise ModuleError(f"setup command {prog!r} is not installed") from None
    if not stat.S_ISREG(st.st_mode) or not os.access(real, os.X_OK):
        raise ModuleError(f"setup command {prog!r} is not a program")
    if require_root_owned and (st.st_uid != 0 or st.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
        raise ModuleError(f"setup command {prog!r} is not a protected system file")


def _run_command(argv: tuple[str, ...]) -> None:
    check_command(argv, require_root_owned=os.environ.get("ELITE_DEV") != "1")
    try:
        res = subprocess.run(list(argv), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             timeout=COMMAND_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise ModuleError(f"{argv[0]} took longer than {COMMAND_TIMEOUT} seconds") from None
    except OSError as e:
        raise ModuleError(f"{argv[0]} could not run: {e}") from None
    if res.returncode != 0:
        tail = (res.stderr or res.stdout).strip().splitlines()[-1:] or [f"exit code {res.returncode}"]
        raise ModuleError(f"{argv[0]} failed: {tail[0]}")


def _had_before(mgr: Manager) -> tuple[set[str], set[str]]:
    """The extensions this person already had on, and had off, before Elite set them up."""
    try:
        enabled, disabled = set(mgr.keys.enabled()), set(mgr.keys.disabled())
    except ShellError:
        return set(), set()
    return enabled - disabled, disabled


def _from_ego(m) -> bool:
    """A third-party module that isn't installed: since Elite 0.2.0 these come from
    extensions.gnome.org through GNOME Shell's own installer, into the person's home folder."""
    uuid = m.extension.uuid if m.extension else None
    if m.origin != "third-party" or not uuid:
        return False
    return not (user_extension_dir(uuid) / "metadata.json").is_file() and system_extension_dir(uuid) is None


EGO_SINCE = (0, 2, 0)


def _download_failed(err) -> bool:
    """GNOME Shell's InstallRemoteExtension couldn't download (no network, DNS, the site down)."""
    text = str(err)
    return any(w in text for w in ("DownloadFailed", "InfoDownloadFailed", "Error resolving", "Could not connect",
                                   "Network is unreachable", "timed out"))


def set_up_before_ego(record) -> bool:
    """True when this set-up record is from an Elite that still shipped third-party modules itself."""
    version = record.get("elite_version", "") if isinstance(record, dict) else ""
    parts = []
    for piece in str(version).split(".")[:3]:
        digits = "".join(itertools.takewhile(str.isdigit, piece))
        parts.append(int(digits) if digits else 0)
    return tuple(parts) < EGO_SINCE


def _before_reinstall(record) -> bool:
    """True when this record is older than the Elite installed now: Elite was removed in between."""
    try:
        at = datetime.fromisoformat(record["at"])
        return (at if at.tzinfo else at.replace(tzinfo=UTC)).timestamp() < int(INSTALLED.stat().st_mtime)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _failed(m, st: State) -> dict:
    """What went wrong with module m so far. Before a removal and a new install doesn't count."""
    record = st.failed.get(m.id) or {}
    return {} if _before_reinstall(record) else record


def _to_do(m, st: State) -> bool:
    """Whether this person still needs module m set up.

    A third-party module set up by an Elite older than 0.2.0 was installed system-wide by that Elite's
    package, which the upgrade took away: set it up again, so it is installed. One the person removed
    themselves after that stays removed."""
    return (m.id not in st.set_up or _before_reinstall(st.set_up[m.id])
            or (_from_ego(m) and set_up_before_ego(st.set_up[m.id])))


def _gave_up(m, st: State) -> bool:
    return int(_failed(m, st).get("attempts", 0)) >= MAX_ATTEMPTS


def pending(manager: Manager) -> list[str]:
    """Modules setup should have handled at login and hasn't: the login step never ran, or it failed.
    One the person said no to in GNOME's dialog isn't among them."""
    from . import succession  # which needs this module
    st = State(manager.state_path).load()
    waiting = {o["module"] for o in succession.offers(manager)}       # for the person's answer
    return [m.id for m in manager.registry.modules
            if m.id not in waiting and _to_do(m, st) and not _failed(m, st).get("declined")]


def _undone(record) -> bool:
    return isinstance(record, dict) and "undone_at" in record


def _left_on(st: State) -> set[str]:
    """What was on when undo() or leave() turned Elite off, but for what the person switched since (Manager.enable)."""
    noted = st.left.get("on")
    return {mid for mid in noted if _undone(st.set_up.get(mid))} if isinstance(noted, list) else set()


def _origin(record) -> str:
    return record.get("from", "") if isinstance(record, dict) else ""


def _lock_file(state_path: Path | None) -> Path:
    return (state_path.parent if state_path else state_dir()) / "setup.lock"


@contextlib.contextmanager
def _marked_running(state_path: Path | None):
    """Held while setup works, so the app doesn't call what setup hasn't reached yet broken. Only a
    marker: setup goes on when it can't be taken."""
    fd = None
    try:
        path = _lock_file(state_path)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        pass
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)


def running(state_path: Path | None = None) -> bool:
    """Whether a setup run is at work now, in any process."""
    try:
        fd = os.open(_lock_file(state_path), os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)
    return False


def run_setup(manager: Manager | None = None, *, force: bool = False, only: list[str] | None = None,
              run_command=_run_command, state_path: Path | None = None) -> SetupReport:
    """Set up every module this user hasn't had yet (or all of them with force=True)."""
    mgr = manager or Manager(state_path=state_path)
    path = state_path or mgr.state_path
    with _marked_running(path):
        return _run_setup(mgr, path, force=force, only=only, run_command=run_command)


def _run_setup(mgr: Manager, path: Path | None, *, force: bool, only: list[str] | None, run_command) -> SetupReport:
    from . import succession  # which needs this module
    report = SetupReport()
    # One that would take over from extensions the person uses waits for their yes. Asked for by name, that is one.
    waiting = {o["module"] for o in succession.offers(mgr)} - set(only or ())
    with State.locked(path) as st:
        todo = []
        for m in mgr.registry.modules:
            if (only and m.id not in only) or m.id in waiting:
                continue
            if not force and not _to_do(m, st):
                continue
            failed = _failed(m, st)
            if not failed:
                st.failed.pop(m.id, None)
            if not force and _gave_up(m, st):
                why = ("Not installed, as you chose; run" if failed.get("declined")
                       else "Skipped after failing several times; run")
                report.modules.append(ModuleSetup(m.id, skipped=True,
                                                  messages=[f"{why} `elite setup --force --module {m.id}` to "
                                                            + ("install it." if failed.get("declined") else "retry.")]))
                continue
            todo.append(m)
        taken_over = set(st.taken_over)
        known = set(st.set_up)
        was_on = _left_on(st)
        # Turned off by undo() or leave(), which noted what was on: the others among them stay off.
        left_off = {mid for mid, r in st.set_up.items() if was_on and _undone(r) and mid not in was_on}
    # The state lock is released here: enable() takes it again for its own records.
    had_on, had_off = _had_before(mgr)
    defaults = _optional_defaults()
    results: dict[str, ModuleSetup] = {}
    from_ego: set[str] = set()              # installed from extensions.gnome.org in this run
    # Third-party modules that are here and that Elite never set up: the person's own.
    origins = {m.id: "own" for m in todo if m.id not in known and m.origin == "third-party" and not _from_ego(m)}
    for m in todo:
        r = ModuleSetup(m.id)
        results[m.id] = r
        report.modules.append(r)
        try:
            if defaults is not None:
                if m.schemas and hasattr(defaults, "apply_relocatable"):
                    defaults.apply_relocatable(m)
                if m.default_files and hasattr(defaults, "install_files"):
                    defaults.install_files(m)
            uuid = m.extension.uuid if m.extension else None
            installed_now = False
            if _from_ego(m):
                # After its settings (above), so it starts with Dino's defaults.
                try:
                    result = mgr.shell.install_remote(uuid)
                except ShellError as e:
                    # Offline, or GNOME Shell not ready yet: not the module's fault, so it doesn't count
                    # toward MAX_ATTEMPTS, and the next login simply tries again. The details go to the
                    # log; people get plain words.
                    r.transient = True
                    r.reason = "offline" if _download_failed(e) else "shell"
                    r.detail = str(e)
                    print(f"elite setup: {m.id}: {e}", file=sys.stderr)
                    raise ModuleError(f"Couldn’t reach extensions.gnome.org to install {m.name}. Elite tries "
                                      "again at your next login." if r.reason == "offline" else
                                      f"GNOME Shell couldn’t install {m.name} just now. Elite tries again at "
                                      "your next login.") from None
                if result == "cancelled":
                    # The person said no in GNOME's dialog: never ask again at login. The Elite app's
                    # Install button, or `elite setup --force`, installs it when they want it.
                    r.declined = True
                    r.reason = "declined"
                    raise ModuleError(f"You chose not to install {m.name}. Install it any time from its page in "
                                      f"the Elite app, or with `elite setup --force --module {m.id}`.")
                if result != "successful":
                    raise ModuleError(f"{m.name} was not installed from extensions.gnome.org ({result}). "
                                      "Elite asks again at your next login.")
                r.messages.append(f"{m.name} is installed from extensions.gnome.org.")
                installed_now = True
                from_ego.add(m.id)
            # (Turning Elite off put what was on among GNOME's disabled ones: that isn't the person's choice.)
            kept_off = uuid is not None and m.id not in was_on and (
                (m.id in left_off and uuid not in had_on and not only) if force
                else (uuid in had_off or (m.id in taken_over and uuid not in had_on)))
            if kept_off:
                if installed_now:
                    mgr.disable(m.id)        # GNOME turns a newly installed extension on
                r.messages.append(f"{m.name} stays off, as you had it.")
            else:
                if m.setup_command:
                    run_command(m.setup_command)
                if m.enabled_by_default or m.id in was_on or (uuid is not None and uuid in had_on):
                    res = mgr.enable(m.id)
                    r.needs_relogin = res.needs_relogin
                    r.messages += res.messages
                elif installed_now:
                    mgr.disable(m.id)        # off by Elite's default
            r.done = True
        except (ModuleError, ShellError, ServiceError, OSError, ValueError, subprocess.SubprocessError) as e:
            # dconf and systemctl failures included: one module's problem never loses the others' results.
            r.errors.append(str(e) or type(e).__name__)
    with State.locked(path) as st:
        for mid, r in results.items():
            if r.done:
                before = st.set_up.get(mid)
                st.set_up[mid] = {"elite_version": __version__, "at": now_iso()}
                origin = "elite" if mid in from_ego else origins.get(mid) or _origin(before)
                if origin:
                    st.set_up[mid]["from"] = origin
                st.failed.pop(mid, None)
                if mid in was_on:
                    st.left["on"] = [x for x in st.left.get("on") or [] if x != mid]
            else:
                prev = st.failed.get(mid) or {}
                attempts = int(prev.get("attempts", 0))
                if r.declined:
                    attempts = max(attempts, MAX_ATTEMPTS)
                elif not r.transient:
                    attempts += 1
                st.failed[mid] = {"attempts": attempts, "at": now_iso(),
                                  "error": r.errors[-1][:300] if r.errors else ""}
                if r.declined:
                    st.failed[mid]["declined"] = True
    return report


def undo(manager: Manager | None = None, *, state_path: Path | None = None) -> SetupReport:
    """Turn off every module setup turned on and bring back what they replaced. Settings are kept.

    The set-up records stay (marked undone), so the login autostart doesn't turn everything back on:
    `elite setup --force` turns on again what was on, and so does installing Elite again after removing it.
    What was on is noted for that, and stays noted when this runs twice."""
    mgr = manager or Manager(state_path=state_path)
    path = state_path or mgr.state_path
    report = SetupReport()
    with State.locked(path) as st:
        ids = [mid for mid in st.set_up if mid in mgr.registry.ids()]
    on = {s.id for s in mgr.statuses() if s.id in ids and s.enabled}
    with State.locked(path) as st:
        st.data["left"] = {"on": sorted(on | _left_on(st)), "at": now_iso()}
    for mid in ids:
        r = ModuleSetup(mid)
        report.modules.append(r)
        try:
            res = mgr.disable(mid)
            r.messages += res.messages
            r.done = True
        except (ModuleError, ShellError, ServiceError, OSError, subprocess.SubprocessError) as e:
            r.errors.append(str(e) or type(e).__name__)
    with State.locked(path) as st:
        for r in report.modules:
            if r.done and isinstance(st.set_up.get(r.module_id), dict):
                st.set_up[r.module_id]["undone_at"] = now_iso()
    return report


# -- removing Elite -------------------------------------------------------------------------------------

def community_copies(manager: Manager) -> list[tuple[str, str, str]]:
    """The third-party modules in this person's home folder: (id, name, whose). They came from
    extensions.gnome.org, so removing Elite's packages doesn't take them away. whose is "elite" where setup
    installed it, "own" where the person had it before Elite, "" where nothing says (set up by Elite 0.5 or older)."""
    st = State(manager.state_path).load()
    out = []
    for m in manager.registry.modules:
        if m.origin != "third-party" or not m.extension:
            continue
        if not (user_extension_dir(m.extension.uuid) / "metadata.json").is_file():
            continue
        record = st.set_up.get(m.id)
        whose = record.get("from", "") if isinstance(record, dict) else "own"
        if m.id in st.taken_over or m.id in st.own_copy:
            whose = "own"
        out.append((m.id, m.name, whose if whose in ("elite", "own") else ""))
    return out


def leave(manager: Manager | None = None, *, ask=None, state_path: Path | None = None) -> SetupReport:
    """Before Elite is removed (install.sh --remove): undo(), and the third-party modules Elite installed go.

    What the person had before Elite stays, and is on again if it was on. ask(names) is asked about those
    nobody can tell of, and says whether they go; without it they stay. Settings are kept, all of them."""
    mgr = manager or Manager(state_path=state_path)
    copies = community_copies(mgr)
    unknown = [name for _, name, whose in copies if not whose]
    go = bool(unknown) and ask is not None and bool(ask(unknown))
    report = undo(mgr, state_path=state_path)
    results = {r.module_id: r for r in report.modules}
    was_on = State(state_path or mgr.state_path).load().left.get("on") or []
    for mid, name, whose in copies:
        r = results.get(mid)
        if r is None:
            continue                                     # never set up by Elite: not its business
        uuid = mgr.module(mid).extension.uuid
        try:
            if whose == "elite" or (not whose and go):
                if not _uninstall(mgr, uuid):
                    raise ModuleError(f"{name} couldn’t be removed. GNOME’s Extensions app can remove it.")
                r.messages = [m for m in r.messages if not m.startswith(f"{name} ")]
                r.messages.insert(0, f"{name} is removed.")
                with State.locked(state_path or mgr.state_path) as st:
                    st.set_up[mid].pop("from", None)     # if there is one again, it may be the person's own
            else:
                if mid in was_on:
                    mgr._turn_on(uuid, mgr._shell_up())
                r.messages = [m for m in r.messages if not m.startswith(f"{name} ")]
                r.messages.insert(0, f"{name} stays, as you had it." if whose == "own" else f"{name} stays.")
        except (ModuleError, ShellError, OSError) as e:
            r.done = False
            r.errors.append(str(e) or type(e).__name__)
    from . import succession  # which needs this module
    for o in succession.offers(mgr):
        r = ModuleSetup(o["module"], done=True)
        r.messages.append(f"You use {succession._listed(o['names'])}. GNOME’s Extensions app can remove "
                          f"{'it' if len(o['names']) == 1 else 'them'}.")
        report.modules.append(r)
    back = succession.put_back_own(mgr)
    for mid, r in results.items():
        if mgr.module(mid).succeeds:
            r.messages += back
    return report


def _uninstall(mgr: Manager, uuid: str) -> bool:
    """GNOME Shell removes it; with no GNOME running, its folder goes (never what a link points to)."""
    if mgr._shell_up():
        return mgr.shell.uninstall(uuid)
    folder = user_extension_dir(uuid)
    if folder.is_symlink():
        folder.unlink()
    else:
        shutil.rmtree(folder)
    return True
