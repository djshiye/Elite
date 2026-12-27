"""Check and repair: what is broken in Elite, and putting it right.

``diagnose()`` only looks. Each Finding says what is wrong and what fixing it would do, in words for
people, and who can do it:

* ``fix``: ``repair()`` does it. Nothing here deletes anything: a settings file or autostart entry that is
  replaced stays beside the new one as a backup.
* ``login``: GNOME does it at the next login (it can't restart a failed extension in the same session).
* ``manual``: only the package manager, another version (undo.py) or the module's author can.

A module the person turned off is not a problem and is never turned on. GNOME still asks before it
installs an extension from extensions.gnome.org.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import SUPPORTED_SHELLS, __version__, moduleversion, setup, takeover, undo
from . import modules as _m
from .modules import Manager, ModuleError
from .services import ServiceError
from .shell import ShellError, damaged_file, system_extension_dir, user_extension_dir
from .state import State
from .updates import MODULE_PACKAGES, _family

FIX, LOGIN, MANUAL = "fix", "login", "manual"
AUTOSTART = "io.github.djshiye.Elite.Setup.desktop"      # packaging/ installs it in /etc/xdg/autostart
MAX_SETTINGS_FILE = 4 * 1024 * 1024
FAILURES = (ModuleError, ShellError, ServiceError, undo.UndoError, OSError, ValueError, subprocess.SubprocessError)


@dataclass
class Finding:
    code: str
    title: str                       # what is wrong
    detail: str                      # what fixing it does, or what to do
    action: str = FIX
    module_id: str | None = None
    command: str = ""                # for "manual": what to run in a terminal, if that is what it takes

    @property
    def key(self) -> str:
        return f"{self.code}:{self.module_id or ''}"

    def to_dict(self) -> dict:
        return {"key": self.key, **asdict(self)}


@dataclass
class Fixed:
    finding: Finding
    ok: bool
    message: str
    declined: bool = False           # the person said no in GNOME's own dialog


@dataclass
class RepairReport:
    results: list[Fixed] = field(default_factory=list)
    remaining: list[Finding] = field(default_factory=list)
    needs_relogin: bool = False

    @property
    def ok(self) -> bool:
        return all(r.ok for r in self.results)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "needs_relogin": self.needs_relogin,
                "results": [{"key": r.finding.key, "title": r.finding.title, "module_id": r.finding.module_id,
                             "ok": r.ok, "declined": r.declined, "message": r.message} for r in self.results],
                "remaining": [f.to_dict() for f in self.remaining]}


# -- the login step -----------------------------------------------------------------------------------------

def _system_autostart() -> Path | None:
    dirs = os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg"
    for d in dirs.split(":"):
        p = Path(d) / "autostart" / AUTOSTART
        if os.path.isabs(d) and p.is_file():
            return p
    return None


def _user_autostart() -> Path:
    return _m._config_home() / "autostart" / AUTOSTART


def _runs(entry: Path) -> bool:
    """Whether GNOME runs this autostart entry. An entry naming a phase other than "Application" is
    skipped by today's gnome-session: Elite before 0.2.2 shipped one, and its setup never ran."""
    from gi.repository import GLib
    kf = GLib.KeyFile.new()
    try:
        kf.load_from_file(str(entry), GLib.KeyFileFlags.NONE)
    except GLib.Error:
        return False

    def get(key: str, default: str) -> str:
        try:
            return kf.get_string("Desktop Entry", key).strip()
        except GLib.Error:
            return default
    return (get("Hidden", "false").lower() != "true"
            and get("X-GNOME-Autostart-enabled", "true").lower() != "false"
            and get("X-GNOME-Autostart-Phase", "Application") == "Application"
            and get("Exec", "") != "")


def _login_step() -> Finding | None:
    mine = _user_autostart()
    if os.path.lexists(mine):
        if _runs(mine):
            return None
        return Finding("login-step", "Elite’s login step is turned off",
                       "Elite sets modules up as you log in. Fixing this turns that step back on.")
    system = _system_autostart()
    if system is not None and _runs(system):
        return None
    if system is None and os.environ.get("ELITE_DEV") == "1":
        return None                                  # a checkout has no autostart entry
    return Finding("login-step-missing", "Elite’s login step is missing",
                   "Elite sets modules up as you log in, and that part of its package is damaged. "
                   "Installing Elite again brings it back.", MANUAL, command=_reinstall("elite"))


def _turn_login_step_on() -> str:
    mine = _user_autostart()
    # Autostart reads only names ending in .desktop, so the person's entry stays, unread.
    n, backup = 1, mine.with_name(mine.name + ".elite-backup")
    while os.path.lexists(backup):
        n += 1
        backup = mine.with_name(f"{mine.name}.elite-backup-{n}")
    os.rename(mine, backup)
    return "Elite’s login step is back on."


# -- looking ------------------------------------------------------------------------------------------------

def _reinstall(package: str) -> str:
    module = moduleversion.module_of(package)
    fam, there = _family(), _m.package_versions([module], whole=True).get(module)
    if fam == "arch" and there and module in moduleversion.skipped(fam):
        try:                                         # its newest version is the one you went back from
            return " || ".join(f"sudo pacman -U {a}" for a in moduleversion.Pacman().addresses(package, there))
        except moduleversion.Failed:
            return ""
    return {"fedora": f"sudo dnf {'reinstall' if there else 'install'} {package}",
            "debian": f"sudo apt install --reinstall {package}",
            "arch": f"sudo pacman -S {package}"}.get(fam, "")


def _damaged_files(m) -> list:
    """The module's own JSON settings files that can't be read as JSON (missing is fine: the module
    then starts on its defaults)."""
    out = []
    for f in m.default_files:
        dest = _m._config_home() / f.dest
        if dest.suffix != ".json" or dest.is_symlink() or not dest.is_file():
            continue
        try:
            if dest.stat().st_size > MAX_SETTINGS_FILE:
                raise ValueError("too big")
            if not isinstance(json.loads(dest.read_text(encoding="utf-8")), dict):
                raise ValueError("not an object")
        except PermissionError:
            continue                                 # not damaged, and not ours to replace
        except (OSError, ValueError):
            out.append(f)
    return out


def _files_damaged(m, s) -> bool:
    """Whether the copy of the extension that GNOME loads has lost files. (An extra copy in the home
    folder doesn't count: "second-copy" moves it away, broken or not.)"""
    if m.extension is None or (s.shadowed and not s.own_copy):
        return False
    uuid = m.extension.uuid
    mine = user_extension_dir(uuid)
    where = mine if (m.per_user or s.own_copy) and mine.is_dir() else system_extension_dir(uuid)
    return where is not None and damaged_file(where, uuid) is not None


def _broken(mgr: Manager, m, s) -> Finding:
    """An extension whose files are there but empty or cut off, as a forced power-off can leave them."""
    title = f"{m.name}’s files are damaged"
    if undo.kept(m, mgr.state_path):
        return Finding("files-damaged", title, "Puts back the copy Elite kept of it. Your settings stay.", FIX, m.id)
    if m.from_ego:
        return Finding("files-damaged", title, "Installs a fresh copy from extensions.gnome.org. Your settings stay. "
                       "GNOME asks you to confirm.", FIX, m.id)
    if m.per_user:
        return Finding("files-damaged", title, "Sets it up again with fresh files. Your settings stay.", FIX, m.id)
    if s.own_copy:
        return Finding("files-damaged", title, "This is your own copy. Fixing it moves that copy to Elite’s backup "
                       "folder and uses Elite’s. Your settings stay.", FIX, m.id)
    package = _m.package_name(m.id) if m.id in MODULE_PACKAGES else "elite"
    return Finding("files-damaged", title,
                   f"Installing the {package} package again brings them back. Your settings stay.",
                   MANUAL, m.id, _reinstall(package))


def _module_findings(mgr: Manager, m, s, up: bool, pending: set[str]) -> list[Finding]:
    out: list[Finding] = []
    if _files_damaged(m, s):
        return [_broken(mgr, m, s)]                  # it can't run, whatever GNOME says about it
    if s.state == _m.NOT_INSTALLED:
        if m.from_ego:
            out.append(Finding("not-installed", f"{m.name} isn’t installed",
                               "Installs it from extensions.gnome.org with your Elite settings. GNOME asks you "
                               "to confirm.", FIX, m.id))
        elif m.extension is not None and m.extension.installed_by == "app" and _m.package_version(m.id):
            out.append(Finding("not-set-up", f"{m.name} isn’t set up", "Sets it up again.", FIX, m.id))
        else:
            package = _m.package_name(m.id) if m.id in MODULE_PACKAGES else "elite"
            out.append(Finding("files-missing", f"{m.name}’s files are missing",
                               f"Installing the {package} package again brings them back.", MANUAL, m.id,
                               _reinstall(package)))
        return out
    if m.id in pending:
        out.append(Finding("not-set-up", f"{m.name} was never set up",
                           "Runs the setup that should have run when you logged in.", FIX, m.id))
        return out
    if s.shadowed and not s.own_copy:
        out.append(Finding("second-copy", f"Two copies of {m.name}",
                           "Moves the extra copy in your home folder to Elite’s backup folder. Your settings stay.",
                           FIX, m.id))
    if _damaged_files(m):
        out.append(Finding("settings-damaged", f"{m.name}’s settings file is damaged",
                           "Puts Elite’s settings back. The damaged file is kept beside it.", FIX, m.id))
    if not s.enabled:
        return out                                   # off by choice: nothing below matters
    for uuid in s.clashing:
        other = mgr._ext_name(uuid, up)
        out.append(Finding("clash", f"{other} and {m.name} do the same job",
                           f"Turns {other} off, so only {m.name} runs.", FIX, m.id))
        break                                        # one press turns every one of them off
    if s.state == _m.WAITING_FOR_LOGIN or s.needs_relogin:
        out.append(Finding("relogin", f"{m.name} is waiting for a new login",
                           "GNOME finishes loading it when you log in.", LOGIN, m.id))
    elif s.state == _m.ERROR:
        how, command = undo.way_out(mgr, m.id)
        out.append(Finding("stopped", f"{m.name} stopped working",
                           f"{how} If a new login doesn’t help, this does." if how else
                           "GNOME starts it again when you log in.", MANUAL if how else LOGIN, m.id, command))
    elif s.state == _m.OUT_OF_DATE:
        how, command = undo.way_out(mgr, m.id)
        how = how or ("Its author has to release a version for it. GNOME then installs it by itself."
                      if m.origin == "third-party" else f"The next {m.name} update brings one that does.")
        out.append(Finding("out-of-date", f"{m.name} doesn’t support your GNOME version yet", how, MANUAL, m.id,
                           command))
    if s.service_active is False:
        out.append(Finding("service-stopped", f"{m.name}’s background service isn’t running",
                           "Starts it again.", FIX, m.id))
    return out


def diagnose(manager: Manager | None = None) -> list[Finding]:
    """Everything that needs fixing, most basic first. Changes nothing."""
    mgr = manager or Manager()
    up = mgr._shell_up()
    if not up:
        return [Finding("no-shell", "GNOME Shell isn’t running here",
                        "Elite can check your modules once you are logged in to GNOME.", MANUAL)]
    out: list[Finding] = []
    try:
        major = mgr.shell.shell_version().split(".")[0]
    except ShellError:
        major = ""
    if major and major not in SUPPORTED_SHELLS:
        out.append(Finding("unsupported-gnome", f"This Elite doesn’t support GNOME {major}",
                           f"It is made for GNOME {' and '.join(SUPPORTED_SHELLS)}. Some modules may not start until "
                           "Elite and your system match.", MANUAL))
    try:
        allowed = mgr.shell.user_extensions_enabled()
    except ShellError:
        allowed = True
    if not allowed:
        out.append(Finding("extensions-off", "All extensions are switched off in GNOME",
                           "Switches them back on, so your modules can run."))
    step = _login_step()
    if step is not None:
        out.append(step)
    # While `elite setup` is still at work after a login, what it hasn't reached yet isn't broken.
    busy = setup.running(mgr.state_path)
    pending = set() if busy else set(setup.pending(mgr))
    for s in mgr.statuses():
        found = _module_findings(mgr, mgr.registry.get(s.id), s, up, pending)
        out += [f for f in found if not (busy and f.code in ("not-installed", "not-set-up"))]
    return out


# -- fixing -------------------------------------------------------------------------------------------------

def _set_up(mgr: Manager, f: Finding, run_command) -> Fixed:
    m = mgr.registry.get(f.module_id)
    uuid = m.extension.uuid if m.extension else ""
    was_off = uuid in mgr._safe_disabled()
    # Setup that never ran gets its normal first run (what the person had off stays off); one that
    # ran before, or gave up, is run again.
    st = State(mgr.state_path).load()
    first = setup._to_do(m, st) and not setup._gave_up(m, st)
    rep = setup.run_setup(mgr, force=not first, only=[m.id], run_command=run_command)
    r = rep.modules[0]
    if r.declined:
        return Fixed(f, False, f"{m.name} wasn’t installed, as you chose.", declined=True)
    if r.errors:
        return Fixed(f, False, r.errors[-1])
    if was_off:
        mgr.disable(m.id)                            # it was off before it went missing: it stays off
        return Fixed(f, True, f"{m.name} is back. It stays off, as you had it.")
    return Fixed(f, True, f"{m.name} is back." if f.code in ("not-installed", "files-damaged")
                 else f"{m.name} is set up.")


def _set_aside(uuid: str) -> Path:
    """Move an extension's folder into Elite's backup folder, so GNOME installs into an empty place."""
    dest = takeover._backup_dest(time.strftime("%Y%m%d-%H%M%S"), uuid)
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.move(user_extension_dir(uuid), dest)
    return dest


def _fix(mgr: Manager, f: Finding, run_command) -> Fixed:
    if f.code == "extensions-off":
        mgr.shell.set_user_extensions_enabled(True)
        return Fixed(f, True, "Extensions are on again in GNOME.")
    if f.code == "login-step":
        return Fixed(f, True, _turn_login_step_on())
    m = mgr.module(f.module_id)
    if f.code in ("not-installed", "not-set-up"):
        return _set_up(mgr, f, run_command)
    if f.code == "files-damaged":
        if not m.per_user:
            mgr.remove_user_copy(m.id)
            return Fixed(f, True, f"{m.name} uses Elite’s copy. Yours is in Elite’s backup folder.")
        if undo.kept(m, mgr.state_path):
            undo.put_kept_back(m, mgr.state_path)
            return Fixed(f, True, f"{m.name} is back.")
        kept = _set_aside(m.extension.uuid)
        r = _set_up(mgr, f, run_command)
        if not r.ok:                                 # said no, or offline: as it was, so the check still finds it
            back = user_extension_dir(m.extension.uuid)
            if not os.path.lexists(back):
                shutil.move(kept, back)
        return r
    if f.code == "second-copy":
        mgr.remove_user_copy(m.id)
        return Fixed(f, True, f"The extra copy of {m.name} is in Elite’s backup folder.")
    if f.code == "settings-damaged":
        for d in _damaged_files(m):
            _m._restore_file(d.src, d.dest)
        return Fixed(f, True, f"{m.name} is back to Elite’s settings.")
    if f.code in ("clash", "service-stopped"):
        mgr.enable(m.id)
        after = mgr.status(m.id)
        if f.code == "clash" and after.clashing:
            return Fixed(f, False, f"{mgr._ext_name(after.clashing[0], True)} couldn’t be turned off.")
        if f.code == "service-stopped" and after.service_active is False:
            return Fixed(f, False, f"{m.name}’s background service stopped again right away.")
        return Fixed(f, True, f"{m.name} is running on its own again." if f.code == "clash"
                     else f"{m.name}’s background service is running.")
    raise ModuleError("Elite can’t fix that by itself.")


def repair(manager: Manager | None = None, *, keys: Iterable[str] | None = None,
           on_step: Callable[[Finding], None] | None = None, run_command=setup._run_command) -> RepairReport:
    """Fix what Elite can (only the findings named by keys, if given), each on its own, then look again."""
    mgr = manager or Manager()
    wanted = set(keys) if keys is not None else None
    report = RepairReport()
    for f in diagnose(mgr):
        if f.action != FIX or (wanted is not None and f.key not in wanted):
            continue
        if on_step is not None:
            on_step(f)
        try:
            r = _fix(mgr, f, run_command)
        except FAILURES as e:
            r = Fixed(f, False, str(e) or type(e).__name__)
        if not r.ok and not r.declined:
            print(f"elite repair: {f.key}: {r.message}", file=sys.stderr)
        report.results.append(r)
        if r.ok and f.code in ("second-copy", "settings-damaged", "files-damaged"):
            report.needs_relogin = True              # what is running now still uses the old one
    report.remaining = diagnose(mgr)
    report.needs_relogin = report.needs_relogin or any(f.action == LOGIN for f in report.remaining)
    return report


def text_report(manager: Manager | None = None, findings: list[Finding] | None = None) -> str:
    """The check as plain text, to paste into a bug report: versions and states, no settings, and the home
    folder's name left out."""
    mgr = manager or Manager()
    try:
        shell = mgr.shell.shell_version()
    except ShellError:
        shell = "not running"
    with_errors = []
    lines = [f"Elite {__version__}", f"GNOME Shell {shell}", f"System: {_family()}", ""]
    for s in mgr.statuses():
        lines.append(f"{s.name}: {s.state}{' ' + s.installed_version if s.installed_version else ''}")
        if s.error:
            with_errors.append(f"{s.name}: {s.error}")
    failed = State(mgr.state_path).load().failed
    with_errors += [f"Setup of {mid}: {e.get('error')}" for mid, e in failed.items()
                    if isinstance(e, dict) and e.get("error")]
    if with_errors:
        lines += ["", "Errors:", *with_errors]
    found = diagnose(mgr) if findings is None else findings
    lines += ["", "To fix:" if found else "Nothing to fix.", *(f"- {f.title} ({f.code})" for f in found)]
    home = str(Path.home())
    text = "\n".join(lines) + "\n"
    return text.replace(home, "~") if len(home) > 1 else text
