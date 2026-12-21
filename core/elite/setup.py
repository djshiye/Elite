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
"""

from __future__ import annotations

import itertools
import os
import stat
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import __version__
from .modules import Manager, ModuleError, _optional_defaults
from .services import ServiceError
from .shell import ShellError, system_extension_dir, user_extension_dir
from .state import State, now_iso

MAX_ATTEMPTS = 3
COMMAND_TIMEOUT = 120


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


def run_setup(manager: Manager | None = None, *, force: bool = False, only: list[str] | None = None,
              run_command=_run_command, state_path: Path | None = None) -> SetupReport:
    """Set up every module this user hasn't had yet (or all of them with force=True)."""
    mgr = manager or Manager(state_path=state_path)
    path = state_path or mgr.state_path
    report = SetupReport()
    with State.locked(path) as st:
        todo = []
        for m in mgr.registry.modules:
            if only and m.id not in only:
                continue
            # A third-party module set up by an Elite older than 0.2.0 was installed system-wide by
            # that Elite's package, which the upgrade took away: set it up again, so it is installed.
            # One the person removed themselves after that stays removed.
            if not force and m.id in st.set_up and not (_from_ego(m) and set_up_before_ego(st.set_up[m.id])):
                continue
            failed = st.failed.get(m.id) or {}
            if not force and int(failed.get("attempts", 0)) >= MAX_ATTEMPTS:
                why = ("Not installed, as you chose; run" if failed.get("declined")
                       else "Skipped after failing several times; run")
                report.modules.append(ModuleSetup(m.id, skipped=True,
                                                  messages=[f"{why} `elite setup --force --module {m.id}` to "
                                                            + ("install it." if failed.get("declined") else "retry.")]))
                continue
            todo.append(m)
        taken_over = set(st.taken_over)
    # The state lock is released here: enable() takes it again for its own records.
    had_on, had_off = _had_before(mgr)
    defaults = _optional_defaults()
    results: dict[str, ModuleSetup] = {}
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
            kept_off = uuid is not None and not force and (
                uuid in had_off or (m.id in taken_over and uuid not in had_on))
            if kept_off:
                if installed_now:
                    mgr.disable(m.id)        # GNOME turns a newly installed extension on
                r.messages.append(f"{m.name} stays off, as you had it.")
            else:
                if m.setup_command:
                    run_command(m.setup_command)
                if m.enabled_by_default or (uuid is not None and uuid in had_on):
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
                st.set_up[mid] = {"elite_version": __version__, "at": now_iso()}
                st.failed.pop(mid, None)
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
    `elite setup --force` sets the modules up again."""
    mgr = manager or Manager(state_path=state_path)
    path = state_path or mgr.state_path
    report = SetupReport()
    with State.locked(path) as st:
        ids = [mid for mid in st.set_up if mid in mgr.registry.ids()]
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
