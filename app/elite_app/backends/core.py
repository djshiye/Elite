"""The bridge to Elite's core library (``elite``), the one place that drives modules.

Installed, the library lives in ``/usr/share/elite/lib``; in a checkout it is ``core/``.
When it can be imported, the app uses it for the module list, on/off (which also turns
off the extensions a module replaces, and keeps the undo record), opening a module's
own settings, and updates. The app's own backends (``shell.py``, ``updates.py``) are
only the fallback for running the app without the library.
"""

from __future__ import annotations

import contextlib
import logging
import sys
import threading
from pathlib import Path

from gi.repository import GLib, GObject

from .shell import Status
from .updates import Report, UpdateInfo

LIB_DIRS = (Path("/usr/share/elite/lib"), Path(__file__).resolve().parents[3] / "core")


log = logging.getLogger(__name__)


def import_core():
    """The ``elite`` package, or None when it isn't installed."""
    for d in LIB_DIRS:
        if (d / "elite" / "modules.py").is_file() and str(d) not in sys.path:
            sys.path.insert(0, str(d))
    try:
        import elite.modules  # noqa: F401
        import elite.registry  # noqa: F401
        import elite.takeover  # noqa: F401
        import elite.updates  # noqa: F401
    except ImportError:
        return None
    try:
        import elite.loginglass  # noqa: F401
    except ImportError:
        pass                    # an older core: no reminder about the glass login screen
    try:
        import elite.setup  # noqa: F401
    except ImportError:
        pass                    # no Install button then
    try:
        import elite.repair  # noqa: F401
    except ImportError:
        pass                    # no Check and repair then
    try:
        import elite.undo  # noqa: F401
    except ImportError:
        pass                    # a module's update can't be undone then
    try:
        import elite.succession  # noqa: F401
    except ImportError:
        pass                    # nothing to switch from then
    try:
        import elite.session  # noqa: F401
    except ImportError:
        pass
    return sys.modules["elite"]


def load_modules_from_core(core):
    """The registry through the library, turned into the app's Module objects."""
    from ..registry import ManifestError, load_presentation, parse_manifest
    try:
        reg = core.registry.load()
    except core.registry.RegistryError as err:
        details = getattr(err, "problems", None) or []
        return None, [str(err), *map(str, details[:3])]
    pres, mods, problems = load_presentation(), [], []
    for m in reg.modules:
        try:
            mods.append(parse_manifest(m.to_dict(), m.id, pres, m.dir))
        except ManifestError as err:
            problems.append(str(err))
    mods.sort(key=lambda m: (m.order, m.name.lower()))
    return (reg, mods), problems


_STATES = {
    "active": "on", "inactive": "off", "error": "error", "out-of-date": "outdated",
    "waiting-for-login": "needs-relogin", "not-installed": "not-installed", "unknown": "unknown",
}


def _installed_version(ms) -> str:
    v = getattr(ms, "installed_version", None)      # a core that knows the installed release
    if isinstance(v, str):
        return v
    return ms.disk_version or ms.loaded_version or ms.version or ""


def in_words(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def to_status(ms) -> Status:
    state = _STATES.get(ms.state) or ("on" if ms.enabled else "off")   # starting / stopping
    st = Status(on=bool(ms.enabled), installed=bool(ms.installed), state=state,
                # What is installed now (modules update by themselves), not what this Elite was built with.
                version=_installed_version(ms))
    st.offer = getattr(ms, "offer", None)
    if st.offer and st.offer["answer"] == "yes":
        st.detail = f"{ms.name} takes over the next time you log in."
        st.state = "needs-relogin"
    elif st.offer:
        st.detail = f"You use {in_words(st.offer['names'])}. {ms.name} can take over."
    elif ms.state == "waiting-for-login" or ms.needs_relogin:
        st.detail = "Log out and back in to finish loading it."
        # One that runs goes on until then. One that doesn't has another version now, which starts then.
        st.waits = ms.state == "active"
        st.state = "on" if st.waits else "needs-relogin"
    elif ms.state == "error":
        st.detail = ms.error or "It stopped with an error."
    elif ms.state == "out-of-date":
        st.detail = "This version doesn't support your GNOME version yet."
    elif ms.state == "not-installed" and getattr(ms, "origin", "") == "third-party":
        st.can_install = True
        st.detail = ("Not installed yet. Elite installs it from extensions.gnome.org at your next login, "
                     "or now with Install.")
    elif ms.state == "not-installed":
        st.detail = "Not installed. Reinstall Elite to get it back."
    if ms.shadowed and getattr(ms, "own_copy", False):
        st.own_copy = True
        st.detail = "You use your own copy of this module, not Elite's, so Elite doesn't update it."
    elif ms.shadowed:
        st.detail = ("A separate copy in your home folder is still in use. Elite switches to its own copy at "
                     "your next login, and keeps yours in its backup folder.")
    if ms.clashing:
        st.detail = "Another extension that does the same job is also on: " + ", ".join(ms.clashing) + "."
    if not ms.can_change:
        st.detail = st.detail or "Your system's settings lock this module, so it can't be changed here."
    return st


class InstallError(RuntimeError):
    """Installing a module didn't work; str() is a sentence about it, without its name."""


class CoreShell(GObject.Object):
    """The app's shell backend, backed by ``elite.modules.Manager``."""

    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "message": (GObject.SignalFlags.RUN_FIRST, None, (str,)),   # sentences to show as toasts
    }

    def __init__(self, core, registry):
        super().__init__()
        self.core = core
        self.manager = core.modules.Manager(registry)
        self._watch = self.manager.watch(lambda mid: self.emit("changed", mid or ""))
        self._cache: dict[str, Status] = {}

    def module_status(self, module) -> Status:
        try:
            return to_status(self.manager.status(module.id))
        except self.core.modules.ModuleError as err:
            return Status(installed=False, state="unknown", detail=str(err))

    def module_statuses(self) -> dict[str, Status]:
        """All of them in one look: GNOME Shell and the package manager are asked once."""
        return {ms.id: to_status(ms) for ms in self.manager.statuses()}

    def set_module(self, module, on: bool) -> None:
        try:
            res = (self.manager.enable if on else self.manager.disable)(module.id)
        except self.core.modules.ModuleError as err:
            raise RuntimeError(str(err)) from err
        for msg in res.messages:
            self.emit("message", msg)

    def open_module_settings(self, module) -> None:
        try:
            self.manager.open_settings(module.id)
        except self.core.modules.ModuleError as err:
            raise RuntimeError(str(err)) from err

    def install_module(self, module) -> list[str]:
        """Install a module Elite brings from extensions.gnome.org, with Elite's settings, exactly as setup
        at login does (GNOME asks the person to confirm). Waits for that answer: call it off the UI thread."""
        setup = getattr(self.core, "setup", None)
        if setup is None:
            raise RuntimeError(f"Run `elite setup --force --module {module.id}` to install {module.name}.")
        report = setup.run_setup(self.manager, force=True, only=[module.id])
        for m in report.modules:
            if not m.errors:
                continue
            reason = getattr(m, "reason", "")
            if getattr(m, "detail", ""):
                log.info("installing %s: %s", module.id, m.detail)
            if reason == "declined":
                return []                      # they said no in GNOME's dialog: nothing more to say
            if reason == "offline":
                raise InstallError("Couldn’t reach extensions.gnome.org. Check your connection and press "
                                   "Install again.")
            if reason == "shell":
                raise InstallError("GNOME Shell couldn’t install it just now. Press Install again in a moment.")
            raise InstallError(m.errors[0])
        return [msg for m in report.modules for msg in m.messages]

    # -- check and repair (elite.repair) -------------------------------------------------------------------
    # All three wait on GNOME Shell and systemd: call them off the UI thread.
    def diagnose(self) -> list[dict]:
        rep = getattr(self.core, "repair", None)
        return [f.to_dict() for f in rep.diagnose(self.manager)] if rep else []

    def repair(self, keys: list[str], on_step) -> dict:
        return self.core.repair.repair(self.manager, keys=keys, on_step=lambda f: on_step(f.title)).to_dict()

    def repair_report(self) -> str:
        return self.core.repair.text_report(self.manager)

    # -- undoing a module's update (elite.undo) ----------------------------------------------------------
    # Looking and changing wait on other programs (the package manager, the password dialog): off the UI thread.
    def undo_list(self, *, quick: bool = False, only: str | None = None) -> list[dict]:
        """For each installed module (or only that one): the version before, what it was updated from and when, what is
        skipped. quick: from Elite's own notes, without a question to the package manager."""
        undo, mgr, here = getattr(self.core, "undo", None), self.manager, None
        if undo is None:
            return []
        with contextlib.suppress(OSError):                  # what can be undone is known without the note
            here = undo.note(mgr.registry, mgr.state_path)
        return [u.to_dict() for u in undo.look(mgr.registry, here=here, state_path=mgr.state_path, only=only,
                                               gnome=undo.running_gnome(mgr), ask=not quick)]

    def undo_apply(self, mid: str, newest: bool, now: str, target: str) -> dict:
        """The version before (target), or the newest again, if the installed one still is now. Returns {"outcome",
        "title", "text", "login"}: "done", "declined" (the password dialog was closed) or "changed" (another version is
        there by now), the last two without having changed anything. Raises elite.undo.UndoError when it didn't work."""
        undo = self.core.undo
        try:
            done = undo.use_newest(self.manager, mid, now=now) if newest else \
                undo.go_back(self.manager, mid, now=now, target=target)
        except (undo.Declined, undo.Changed) as err:
            return {"outcome": "declined" if isinstance(err, undo.Declined) else "changed", "title": "", "text": str(err),
                    "login": False}
        return {"outcome": "done", "title": done.title, "text": done.text, "login": done.needs_login}

    def undo_tell(self, mid: str, title: str, text: str) -> None:
        """How it went, once there is no window to say it in: a notification that opens the module's page."""
        self.core.undo.tell(mid, title, text)

    def keep_old(self, module) -> None:
        """No, thanks: the extensions this module would take over from stay (elite.succession)."""
        self.core.succession.decline(self.manager, self.manager.module(module.id))

    # -- separate copies Elite took over (elite.takeover) --------------------------------------------------
    def takeover_unseen(self) -> list[dict]:
        """Copies Elite moved aside that the person hasn't been told about: {module_id, version, ...}."""
        return self.core.takeover.unseen(state_path=self.manager.state_path)

    def takeover_mark_seen(self) -> None:
        self.core.takeover.mark_seen(state_path=self.manager.state_path)

    def takeover_restorable(self) -> list[dict]:
        """For each module, the latest copy Elite took over that can still be put back."""
        return self.core.takeover.restorable(state_path=self.manager.state_path)

    def takeover_backup_folder(self) -> Path:
        return self.core.takeover.backup_root()

    def put_back_own_copy(self, module) -> list[str]:
        try:
            return self.core.takeover.restore(module.id, self.manager.registry, state_path=self.manager.state_path)
        except self.core.takeover.TakeoverError as err:
            raise RuntimeError(str(err)) from err

    def use_elite_copy(self, module) -> list[str]:
        try:
            if self.manager.registry.predecessor(module.id):
                return self.core.takeover.use_elite(module.id, self.manager.registry, state_path=self.manager.state_path)
            return self.manager.remove_user_copy(module.id).messages
        except (self.core.modules.ModuleError, self.core.takeover.TakeoverError) as err:
            raise RuntimeError(str(err)) from err

    # -- the glass login screen, when it is off (elite.loginglass) -------------------------------
    # pending and turn_on wait on other programs (the helper, the password prompt): call them off the UI thread.
    def login_glass_pending(self) -> dict | None:
        lg = getattr(self.core, "loginglass", None)
        r = lg.due(state_path=self.manager.state_path) if lg else None
        return r.to_dict() if r else None

    def login_glass_turn_on(self) -> dict:
        return self.core.loginglass.turn_on(state_path=self.manager.state_path).to_dict()

    def login_glass_dismiss(self) -> None:
        self.core.loginglass.dismiss(state_path=self.manager.state_path)

    def login_glass_open_fedora_glass(self) -> None:
        self.core.loginglass.open_fedora_glass()


class CoreUpdater(GObject.Object):
    """Updates through ``elite.updates`` (PackageKit, or the pacman command on Arch), off the UI thread."""

    __gsignals__ = {"finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str))}
    busy = GObject.Property(type=bool, default=False)
    available = True

    def __init__(self, core):
        super().__init__()
        self.core = core
        self.report: Report | None = None
        self.checked_at = None
        self.cancelled = False          # the last install: the person closed the password dialog

    def check(self):
        self._run("check", self.core.updates.check)

    def install(self):
        self._run("install", self.core.updates.apply)

    def _run(self, action, fn):
        if self.busy:
            return
        self.busy = True

        def work():
            cancelled = False
            try:
                info, err = fn(), ""
            except self.core.updates.Cancelled as e:
                info, err, cancelled = None, str(e), True
            except Exception as e:  # noqa: BLE001 - any failure is shown, never crashes the window
                info, err = None, str(e) or "The update stopped with an error."
            # Not when idle: the spinner that waits for this leaves a slow computer no idle moment for seconds.
            GLib.idle_add(self._done, action, info, err, cancelled, priority=GLib.PRIORITY_DEFAULT)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, action, info, err, cancelled):
        self.busy, self.cancelled = False, cancelled
        if info is not None:
            self.report = report_from_core(info)
            self.checked_at = GLib.DateTime.new_now_local()
            if action == "install" and info.message:
                err = "" if info.update_available is False and "installed" in info.message else err
        self.emit("finished", action, err)
        return False


def report_from_core(info) -> Report:
    r = Report(bundle=UpdateInfo("elite", info.installed or "",
                                 (info.available or "?") if info.update_available and not getattr(info, "modules", None)
                                 else (info.available or "")))
    r.command = info.command or ""
    r.message = info.message or ""
    r.warning = getattr(info, "warning", "") or ""
    r.unknown = info.update_available is None
    r.method = getattr(info, "method", "") or ""
    for m in getattr(info, "modules", None) or []:
        if isinstance(m, dict) and isinstance(m.get("id"), str):
            r.modules[m["id"]] = UpdateInfo(m["id"], str(m.get("installed") or ""), str(m.get("available") or ""),
                                            name=str(m.get("name") or ""))
    return r
