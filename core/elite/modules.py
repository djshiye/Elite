"""Driving modules: state, enable, disable, settings, reset and health.

Manager is what the control app and the `elite` command use. Every message it returns is written for
people, so the app can show it as is.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import SUPPORTED_SHELLS, moduleversion
from . import registry as _registry
from .services import ServiceError, UserServices
from .shell import (
    ExtensionKeys,
    ExtensionState,
    ExtensionType,
    ShellError,
    ShellExtensions,
    read_metadata,
    site_version,
    system_extension_dir,
    user_extension_dir,
    version_label,
)
from .state import State

# States as Elite reports them (ModuleStatus.state).
ACTIVE = "active"                       # running
INACTIVE = "inactive"                   # installed, turned off
ERROR = "error"                         # GNOME Shell tried and it failed (see .error)
OUT_OF_DATE = "out-of-date"             # doesn't support the running GNOME
STARTING = "starting"
STOPPING = "stopping"
WAITING_FOR_LOGIN = "waiting-for-login"  # turned on, starts at the next login
NOT_INSTALLED = "not-installed"
UNKNOWN = "unknown"                     # GNOME Shell isn't running, so only the settings are known

_SHELL_STATES = {
    ExtensionState.ACTIVE: ACTIVE,
    ExtensionState.INACTIVE: INACTIVE,
    ExtensionState.INITIALIZED: INACTIVE,
    ExtensionState.ERROR: ERROR,
    ExtensionState.OUT_OF_DATE: OUT_OF_DATE,
    ExtensionState.DOWNLOADING: STARTING,
    ExtensionState.ACTIVATING: STARTING,
    ExtensionState.DEACTIVATING: STOPPING,
}

_DCONF = "/usr/bin/dconf"


class ModuleError(Exception):
    """Something the person asked for can't be done. str(e) is a sentence for people."""


@dataclass
class ModuleStatus:
    id: str
    name: str
    category: str
    origin: str
    version: str                  # the version Elite ships
    parts: tuple[str, ...]
    installed: bool
    enabled: bool                 # turned on (whether or not it is running yet)
    state: str
    error: str | None = None
    shadowed: bool = False        # a copy in ~/.local/share/gnome-shell/extensions is used instead
    shadow_path: str | None = None
    own_copy: bool = False        # ...because the person brought their own copy back (takeover.restore)
    needs_relogin: bool = False
    loaded_version: str | None = None
    disk_version: str | None = None
    service_active: bool | None = None
    release: str | None = None    # the release installed now, as people know it (None: it has no such number)
    clashing: list[str] = field(default_factory=list)
    can_change: bool = True
    has_settings: bool = True
    offer: dict | None = None     # {"names", "answer", "packages"}: it may take over from these (succession)

    @property
    def installed_version(self) -> str:
        """The version installed now: since 0.2.0 each module updates through its own package (or
        extensions.gnome.org), so it moves on from the version this Elite was built with. "" when the
        installed copy has no release number (an extensions.gnome.org upload counter isn't one)."""
        if self.installed:
            return self.release or ""
        return self.version

    def to_dict(self) -> dict:
        d = asdict(self)
        d["parts"] = list(self.parts)
        d["installed_version"] = self.installed_version
        return d


@dataclass
class ChangeResult:
    module_id: str
    changed: bool = False
    needs_relogin: bool = False
    messages: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Issue:
    severity: str                 # "error", "warning" or "info"
    module_id: str | None
    code: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def _config_home() -> Path:
    v = os.environ.get("XDG_CONFIG_HOME")
    return Path(v) if v and os.path.isabs(v) else Path.home() / ".config"


def _optional_defaults():
    """elite.defaults (the packaging part) if present; setup and reset work without it."""
    try:
        from . import defaults
        return defaults
    except ImportError:
        return None


class Manager:
    def __init__(self, reg: _registry.Registry | None = None, *, shell: ShellExtensions | None = None,
                 keys: ExtensionKeys | None = None, services: UserServices | None = None,
                 state_path: Path | None = None):
        self.registry = reg if reg is not None else _registry.load()
        self.shell = shell if shell is not None else ShellExtensions()
        self.keys = keys if keys is not None else ExtensionKeys()
        self.services = services if services is not None else UserServices()
        self.state_path = state_path

    # -- lookups ------------------------------------------------------------------------------------------
    def module(self, module_id: str) -> _registry.Module:
        try:
            return self.registry.get(module_id)
        except KeyError:
            if now := self.registry.predecessor(module_id):
                raise ModuleError(f"{now[1].name} is part of {now[0].name} now. Use “{now[0].id}” "
                                  "instead.") from None
            known = ", ".join(self.registry.ids())
            raise ModuleError(f"There is no module called “{module_id}”. Modules: {known}.") from None

    def _shell_up(self) -> bool:
        try:
            return self.shell.available()
        except ShellError:
            return False

    def _infos(self, up: bool) -> dict[str, dict]:
        if not up:
            return {}
        try:
            return self.shell.list()
        except ShellError:
            return {}

    def _info(self, uuid: str, up: bool) -> dict:
        if not up:
            return {}
        try:
            return self.shell.info(uuid)
        except ShellError:
            return {}

    def _ext_installed(self, uuid: str, info: dict) -> bool:
        return bool(info) or system_extension_dir(uuid) is not None or \
            (user_extension_dir(uuid) / "metadata.json").is_file()

    def _is_on(self, uuid: str, up: bool, infos: dict | None = None) -> bool:
        """Turned on and (if the Shell is running) known to it."""
        info = (infos or {}).get(uuid) if infos is not None else self._info(uuid, up)
        if up and info:
            if "enabled" in info:
                return bool(info["enabled"])
            return info.get("state") in (ExtensionState.ACTIVE, ExtensionState.ACTIVATING)
        try:
            return self.keys.is_enabled(uuid) and self._ext_installed(uuid, {})
        except ShellError:
            return False

    def _might_be_on(self, uuid: str, up: bool) -> bool:
        """For turning clashing extensions off: offline, an installed extension not in disabled-extensions
        may be on through the session mode (Ubuntu's dock and AppIndicator extensions are)."""
        if up:
            info = self._info(uuid, up)
            if info:
                return self._is_on(uuid, up, {uuid: info})
        if not self._ext_installed(uuid, {}):
            return False
        try:
            return uuid not in self.keys.disabled()
        except ShellError:
            return False

    def _ext_name(self, uuid: str, up: bool) -> str:
        m = self.registry.by_uuid(uuid)
        if m:
            return m.name
        info = self._info(uuid, up)
        name = info.get("name") or read_metadata(system_extension_dir(uuid)).get("name")
        return str(name) if name else uuid

    def _turn_on(self, uuid: str, up: bool) -> bool:
        """Returns True if it took effect now, False if it waits for the next login."""
        if up:
            try:
                if self.shell.enable(uuid):
                    return True
            except ShellError:
                pass
        self.keys.enable(uuid)
        return False

    def _turn_off(self, uuid: str, up: bool) -> None:
        if up:
            try:
                if self.shell.disable(uuid):
                    return
            except ShellError:
                pass
        self.keys.disable(uuid)

    # -- status -------------------------------------------------------------------------------------------
    def statuses(self) -> list[ModuleStatus]:
        package_versions(m.id for m in self.registry.modules if m.origin == "own")   # one look for all
        up = self._shell_up()
        infos = self._infos(up)
        own = self._own_copies()
        return [self._status(m, up, infos, own) for m in self.registry.modules]

    def _own_copies(self) -> set[str]:
        return set(State(self.state_path).load().own_copy)

    def status(self, module_id: str) -> ModuleStatus:
        m = self.module(module_id)
        # The app asks module by module: the first one looks up every own module's package at once.
        package_versions(o.id for o in self.registry.modules if o.origin == "own")
        up = self._shell_up()
        infos = {}
        if up and m.extension:
            infos = {m.extension.uuid: self._info(m.extension.uuid, up)}
            for uuid in m.replaces:
                infos[uuid] = self._info(uuid, up)
        return self._status(m, up, infos, self._own_copies())

    def _status(self, m: _registry.Module, up: bool, infos: dict, own: set[str] = frozenset()) -> ModuleStatus:
        st = ModuleStatus(id=m.id, name=m.name, category=m.category, origin=m.origin, version=m.version,
                          parts=m.parts, installed=False, enabled=False, state=UNKNOWN,
                          has_settings=m.settings_ui != "none")
        if m.extension:
            uuid = m.extension.uuid
            info = infos.get(uuid) or {}
            per_user = m.per_user   # its app, or extensions.gnome.org, installs it in the home folder
            sys_dir = system_extension_dir(uuid)
            user_dir = user_extension_dir(uuid)
            user_copy = (user_dir / "metadata.json").is_file()
            meta = read_metadata(user_dir if per_user and user_copy else sys_dir)
            st.disk_version = version_label(meta)
            st.release = _release(m, meta)
            st.installed = sys_dir is not None or bool(info) or (per_user and user_copy)
            if user_copy and not per_user:
                st.shadowed, st.shadow_path = True, str(user_dir)
                st.own_copy = m.id in own
            if up and info and info.get("state") != ExtensionState.UNINSTALLED:
                state = info.get("state")
                st.state = _SHELL_STATES.get(state, UNKNOWN) if isinstance(state, int) else UNKNOWN
                st.enabled = bool(info["enabled"]) if "enabled" in info else self._keys_enabled(uuid)
                st.loaded_version = version_label(info)
                if st.state == ERROR:
                    st.error = str(info.get("error") or "") or self._first_error(uuid)
                if info.get("type") == ExtensionType.PER_USER and not per_user:
                    st.shadowed = True
                    st.shadow_path = str(info.get("path") or user_dir)
                    st.own_copy = m.id in own
                st.can_change = bool(info.get("canChange", True))
                # Another version is installed than the one GNOME runs, or couldn't run: a new login starts that one.
                st.needs_relogin = (st.state in (ACTIVE, ERROR, OUT_OF_DATE) and not st.shadowed
                                    and st.loaded_version is not None and st.disk_version is not None
                                    and st.loaded_version != st.disk_version)
            else:
                st.enabled = self._keys_enabled(uuid)
                if not st.installed:
                    st.state = NOT_INSTALLED
                elif up:
                    st.state = WAITING_FOR_LOGIN if st.enabled else INACTIVE
                    st.needs_relogin = st.enabled
                else:
                    st.state = UNKNOWN
            if m.succeeds:
                from . import succession  # which needs this module
                if offer := succession.offer(self, m):
                    st.offer = {k: offer[k] for k in ("names", "answer", "packages")}
                    if offer["answer"] == "yes":
                        st.enabled, st.state, st.needs_relogin = True, WAITING_FOR_LOGIN, True
            if st.enabled:
                st.clashing = [u for u in m.replaces if self._is_on(u, up, infos if u in infos else None)]
        if m.service:
            try:
                st.service_active = self.services.is_active(m.service.unit)
                if not m.extension:
                    st.enabled = self.services.enabled_state(m.service.unit) == "enabled"
                    st.installed = self.services.enabled_state(m.service.unit) != "not-found"
                    st.state = (ACTIVE if st.service_active else INACTIVE) if st.installed else NOT_INSTALLED
            except ServiceError:
                st.service_active = None
        if m.app and not m.extension and not m.service:
            st.installed = _desktop_app(m.app.desktop_id) is not None
            st.enabled = st.installed
            st.state = ACTIVE if st.installed else NOT_INSTALLED
        return st

    def _keys_enabled(self, uuid: str) -> bool:
        try:
            return self.keys.is_enabled(uuid)
        except ShellError:
            return False

    def _first_error(self, uuid: str) -> str | None:
        try:
            errs = self.shell.errors(uuid)
        except ShellError:
            return None
        return errs[0] if errs else None

    # -- enable / disable ---------------------------------------------------------------------------------
    def enable(self, module_id: str) -> ChangeResult:
        m = self.module(module_id)
        res = ChangeResult(m.id)
        up = self._shell_up()
        if m.extension and not self._ext_installed(m.extension.uuid, self._info(m.extension.uuid, up)):
            if m.extension.installed_by == "app":
                raise ModuleError(f"{m.name} isn't set up yet. Open {m.name} once, or run "
                                  f"`elite setup --force --module {m.id}`.")
            if m.from_ego:
                raise ModuleError(f"{m.name} isn't installed yet. Elite installs it from extensions.gnome.org "
                                  f"at your next login, or now with `elite setup --force --module {m.id}`.")
            raise ModuleError(f"{m.name} isn't installed. Reinstall Elite to get it back.")
        if m.succeeds:
            from . import succession  # which needs this module
            asked = succession.offer(self, m)
            if succession.agree(self, m):
                res.changed = res.needs_relogin = True
                res.messages.append(f"{m.name} takes over the next time you log in.")
                return res

        with State.locked(self.state_path) as st:
            if isinstance(st.set_up.get(m.id), dict):
                st.set_up[m.id].pop("undone_at", None)      # on again: from here the person's own switch counts
            for uuid in m.replaces:
                if self._might_be_on(uuid, up):
                    name = self._ext_name(uuid, up)
                    self._turn_off(uuid, up)
                    st.add_replaced(m.id, uuid)
                    res.changed = True
                    res.messages.append(f"Turned off {name}, which {m.name} replaces.")

        if m.extension:
            uuid = m.extension.uuid
            self._ensure_extensions_allowed(up, res)
            info = self._info(uuid, up)
            if up and info.get("state") == ExtensionState.ERROR:
                # GNOME never runs an extension that failed again in the same session: it enables only
                # one that is off, disables only one that is running, and can't reload one over D-Bus.
                # Keep it on, so it gets a fresh start at the next login, and say so; never "already on".
                if not self._keys_enabled(uuid):
                    self.keys.enable(uuid)
                    res.changed = True
                res.needs_relogin = True
                res.messages.append(f"GNOME can't restart {m.name} while you're logged in. "
                                    "It starts again the next time you log in.")
                return res
            was_on = self._is_on(uuid, up, {uuid: info} if up else None)
            # Installed after the Shell started (Everglass's app does this at first login, and already lists
            # it as enabled): GNOME only loads it at the next login, whatever the enabled list says.
            unknown_to_shell = up and not info
            now = self._turn_on(uuid, up)
            res.changed = res.changed or not was_on
            if not now and (not was_on or unknown_to_shell):
                res.needs_relogin = True
                if up:
                    res.messages.append(f"{m.name} starts the next time you log in.")
                else:
                    res.messages.append(f"{m.name} will start when you log in to GNOME.")
        if m.service:
            try:
                if not self.services.is_active(m.service.unit):
                    res.changed = True
                self.services.enable(m.service.unit)
            except ServiceError as e:
                raise ModuleError(f"{m.name}'s background service could not start: {e}") from e
        if res.needs_relogin:
            pass  # "starts the next time you log in" says it all
        elif res.changed:
            kept = ", with the settings you had" if m.succeeds and asked else ""
            res.messages.append(f"{m.name} is on{kept}.")
        else:
            res.messages.append(f"{m.name} was already on.")
        return res

    def _ensure_extensions_allowed(self, up: bool, res: ChangeResult) -> None:
        """GNOME's global Extensions switch stops every extension; turning a module on needs it on."""
        try:
            allowed = self.shell.user_extensions_enabled() if up else self.keys.user_extensions_enabled()
        except ShellError:
            return
        if allowed:
            return
        try:
            if up:
                self.shell.set_user_extensions_enabled(True)
            else:
                self.keys.set_user_extensions_enabled(True)
        except ShellError as e:
            raise ModuleError(f"Extensions are switched off in GNOME and could not be switched on: {e}") from e
        res.changed = True
        res.messages.append("Switched extensions back on in GNOME (they were all off).")

    def disable(self, module_id: str) -> ChangeResult:
        m = self.module(module_id)
        res = ChangeResult(m.id)
        up = self._shell_up()
        if m.succeeds:
            from . import succession  # which needs this module
            if (offer := succession.offer(self, m)) and offer["answer"] == "yes":
                res.changed = succession.decline(self, m)
                res.messages.append(f"{m.name} stays off. You keep what you have.")
                return res
        if m.extension:
            uuid = m.extension.uuid
            was_on = self._is_on(uuid, up)
            self._turn_off(uuid, up)
            res.changed = was_on
        service_error = None
        if m.service:
            try:
                if self.services.is_active(m.service.unit) or self.services.enabled_state(m.service.unit) == "enabled":
                    res.changed = True
                self.services.disable(m.service.unit)
            except ServiceError as e:
                # Said after what it replaced is back on: the extension is already off.
                service_error = ModuleError(f"{m.name}'s background service could not be stopped: {e}")

        with State.locked(self.state_path) as st:
            for uuid in st.replaced.pop(m.id, []):
                still_wanted_off = [o for o in self.registry.modules
                                    if o.id != m.id and uuid in o.replaces and o.extension
                                    and self._is_on(o.extension.uuid, up)]
                if still_wanted_off:
                    # Another module that is still on replaces it too: keep it off, and let that one restore it.
                    st.add_replaced(still_wanted_off[0].id, uuid)
                    continue
                if not self._ext_installed(uuid, self._info(uuid, up)) or self._is_on(uuid, up):
                    continue
                if uuid not in self._safe_disabled():
                    # Someone else already changed it: leave it as they set it.
                    continue
                name = self._ext_name(uuid, up)
                self._turn_on(uuid, up)
                res.changed = True
                res.messages.append(f"Turned {name} back on.")
        if service_error is not None:
            raise service_error
        res.messages.insert(0, f"{m.name} is off." if res.changed else f"{m.name} was already off.")
        return res

    def _safe_disabled(self) -> list[str]:
        try:
            return self.keys.disabled()
        except ShellError:
            return []

    # -- settings -----------------------------------------------------------------------------------------
    def open_settings(self, module_id: str, parent_window: str = "") -> None:
        m = self.module(module_id)
        if m.settings_ui == "extension-prefs":
            if not self._shell_up():
                raise ModuleError(f"{m.name}'s settings open from a GNOME session. Log in to GNOME and try again.")
            try:
                self.shell.open_prefs(m.extension.uuid, parent_window)
            except ShellError as e:
                raise ModuleError(f"{m.name}'s settings could not open: {e}") from e
        elif m.settings_ui == "app":
            app = _desktop_app(m.app.desktop_id)
            if app is None:
                raise ModuleError(f"{m.name}'s app isn't installed. Reinstall Elite to get it back.")
            from gi.repository import GLib
            try:
                app.launch([], None)
            except GLib.Error as e:
                raise ModuleError(f"{m.name} could not open: {e.message}") from e
        else:
            raise ModuleError(f"{m.name} has no settings to open.")

    def reset(self, module_id: str, *, files: bool = False) -> ChangeResult:
        """Back to Elite's defaults (Dino's settings). files=True also restores default settings files, keeping
        a backup of the current ones next to them."""
        m = self.module(module_id)
        res = ChangeResult(m.id)
        d = _optional_defaults()
        missing = False
        for schema_id in m.schemas:
            if _reset_schema(schema_id):
                res.changed = True
            else:
                missing = True
        if missing and d is not None and _reset_defaults_path(m, d):
            # The extensions.gnome.org modules keep their schema in their own folder, where the system's
            # schema source can't see it: clear their settings in dconf, and Elite's values go back below.
            res.changed = True
        if m.schemas and d is not None and hasattr(d, "apply_relocatable"):
            if d.apply_relocatable(m):
                res.changed = True
        if m.schemas and not res.changed:
            raise ModuleError(f"{m.name}'s settings aren't installed, so there is nothing to reset yet.")
        if files:
            for f in m.default_files:
                backup = _restore_file(f.src, f.dest)
                res.changed = True
                if backup:
                    res.messages.append(f"Your previous {f.dest} is kept as {backup.name}.")
        if m.schemas or (files and m.default_files):
            res.messages.insert(0, f"{m.name} is back to Elite's settings.")
        elif m.default_files:
            res.messages.append(f"{m.name} keeps its settings in a file. Reset with --files to restore Elite's "
                                "(your current file is kept as a backup).")
        else:
            res.messages.append(f"{m.name} has no settings to reset.")
        return res

    def remove_user_copy(self, module_id: str) -> ChangeResult:
        """Use Elite's copy: move a separate copy in ~/.local/share/gnome-shell/extensions (which hides
        Elite's) into Elite's backup folder, as the login takeover does, also if the person had brought it
        back themselves."""
        from . import takeover
        m = self.module(module_id)
        res = ChangeResult(m.id)
        if not m.extension:
            raise ModuleError(f"{m.name} has no extension.")
        with State.locked(self.state_path) as st:
            st.own_copy.pop(m.id, None)
        if not os.path.lexists(user_extension_dir(m.extension.uuid)):
            res.messages.append(f"There is no separate copy of {m.name} in your home folder.")
            return res
        report = takeover.take_over(self.registry, only=[m.id], state_path=self.state_path, seen=True)
        if report.errors:
            raise ModuleError(report.errors[0]["error"])
        if not report.moved:
            raise ModuleError(f"Elite's own copy of {m.name} isn't installed, so your copy stays. Reinstall Elite.")
        res.changed = True
        res.needs_relogin = True
        res.messages.append(f"Moved your separate copy of {m.name} to Elite's backup folder. Log out and back "
                            "in to use Elite's.")
        return res

    # -- health -------------------------------------------------------------------------------------------
    def _broken(self, s: ModuleStatus) -> Issue:
        from .undo import way_out  # which needs this module
        how, command = way_out(self, s.id)
        how = f"{how} Run `{command}`." if how else ""
        if s.state == ERROR:
            why = f"{s.name} failed to start{f': {s.error}' if s.error else '.'}"
            return Issue("error", s.id, "error", f"{why.rstrip('.')}. {how}" if how else why)
        return Issue("warning", s.id, "out-of-date", f"{s.name} doesn't support this GNOME version yet. " + (
            how or ("Its author has to release a version for it; GNOME then installs it."
                    if s.origin == "third-party" else f"The next {s.name} update brings one that does.")))

    def health(self, statuses: list[ModuleStatus] | None = None) -> list[Issue]:
        up = self._shell_up()
        issues: list[Issue] = []
        if not up:
            issues.append(Issue("info", None, "no-shell",
                                "GNOME Shell isn't running here, so Elite can only check settings, not what is "
                                "running."))
        else:
            try:
                major = self.shell.shell_version().split(".")[0]
            except ShellError:
                major = None
            if major and major not in SUPPORTED_SHELLS:
                issues.append(Issue("warning", None, "unsupported-gnome",
                                    f"This Elite supports GNOME {' and '.join(SUPPORTED_SHELLS)}, and you are running "
                                    f"GNOME {major}. Some modules may not start until Elite is updated."))
            elif major and major != self.registry.shell_major:
                issues.append(Issue("warning", None, "wrong-build",
                                    f"This Elite was built for GNOME {self.registry.shell_major}, and you are running "
                                    f"GNOME {major}. Update Elite to get the matching build."))
        try:
            allowed = self.shell.user_extensions_enabled() if up else self.keys.user_extensions_enabled()
        except ShellError:
            allowed = True
        if not allowed:
            issues.append(Issue("warning", None, "extensions-off",
                                "Extensions are switched off in GNOME, so no Elite module runs. Turning any module "
                                "on switches them back on."))
        for s in (statuses if statuses is not None else self.statuses()):
            if s.state == NOT_INSTALLED:
                m = self.registry.get(s.id)
                if m.extension and m.extension.installed_by == "app":
                    issues.append(Issue("warning", s.id, "not-set-up",
                                        f"{s.name} isn't set up yet. Open {s.name} once to finish."))
                elif m.from_ego:
                    issues.append(Issue("warning", s.id, "not-set-up",
                                        f"{s.name} isn't installed yet. Run `elite setup --force --module {s.id}` "
                                        "to install it from extensions.gnome.org."))
                else:
                    issues.append(Issue("error", s.id, "not-installed", f"{s.name} is missing. Reinstall Elite."))
                continue
            if s.shadowed and s.own_copy:
                issues.append(Issue("info", s.id, "own-copy",
                                    f"You use your own copy of {s.name}, not Elite's. Elite leaves it alone and "
                                    "doesn't update it."))
            elif s.shadowed:
                issues.append(Issue("warning", s.id, "shadowed",
                                    f"A separate copy of {s.name} in your home folder is used instead of Elite's. "
                                    "Elite moves it to its backup folder at your next login."))
            if s.state == WAITING_FOR_LOGIN:
                issues.append(Issue("info", s.id, "relogin", f"Log out and back in to start {s.name}."))
            elif s.needs_relogin:
                what = f"{s.name} {s.installed_version}" if s.installed_version else f"Another version of {s.name}"
                issues.append(Issue("info", s.id, "relogin", f"{what} is installed. Log out and back in to finish."))
            elif s.state in (ERROR, OUT_OF_DATE):
                issues.append(self._broken(s))
            for uuid in s.clashing:
                issues.append(Issue("warning", s.id, "clash",
                                    f"{self._ext_name(uuid, up)} is on and clashes with {s.name}. Turning {s.name} "
                                    "off and on again turns it off."))
            if s.enabled and s.service_active is False:
                issues.append(Issue("warning", s.id, "service-stopped",
                                    f"{s.name}'s background service isn't running. Turn {s.name} off and on again."))
        return issues

    # -- watching -----------------------------------------------------------------------------------------
    def watch(self, callback) -> tuple:
        """callback(module_id or None) when a module's state may have changed. Needs a GLib main loop."""
        interesting = {m.extension.uuid: m.id for m in self.registry.modules if m.extension}
        replaced = {u: m.id for m in self.registry.modules for u in m.replaces}

        def on_state(uuid, _info):
            if uuid in interesting:
                callback(interesting[uuid])
            elif uuid in replaced:
                callback(replaced[uuid])

        handles = []
        try:
            handles.append(("shell", self.shell.subscribe(on_state)))
        except ShellError:
            pass
        try:
            s = self.keys.settings
            handles.append(("keys", s, s.connect("changed", lambda *_a: callback(None))))
        except ShellError:
            pass
        return tuple(handles)

    def unwatch(self, handles: tuple) -> None:
        for h in handles:
            if h[0] == "shell":
                self.shell.unsubscribe(h[1])
            else:
                h[1].disconnect(h[2])


# ---------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------

def _desktop_app(desktop_id: str):
    from gi.repository import Gio
    try:
        return Gio.DesktopAppInfo.new(desktop_id)
    except TypeError:
        return None


def _reset_schema(schema_id: str) -> bool:
    """Reset every key of a schema (and its declared children). Returns False if the schema isn't installed."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup(schema_id, True) if source else None
    if schema is None:
        return False
    settings = Gio.Settings.new_full(schema, None, None)
    _reset_settings(settings)
    Gio.Settings.sync()
    path = schema.get_path()
    # Relocatable children (e.g. per-folder entries) live under the schema path in dconf only.
    if path and os.environ.get("GSETTINGS_BACKEND", "dconf") == "dconf" and os.access(_DCONF, os.X_OK) \
            and path.startswith("/") and path.endswith("/") and ".." not in path:
        subprocess.run([_DCONF, "reset", "-f", path], check=False, timeout=30,
                       stdin=subprocess.DEVNULL, capture_output=True)
    return True


_NUMBERED = re.compile(r"v?(\d+)(\.0)?")


def _release(m, meta: dict) -> str | None:
    """The installed release's number: the module's own package's version (Dino's modules ship as packages,
    and not all write a version-name), else the extension's version-name. For an extensions.gnome.org
    extension without a version-name, its integer version is the site's upload counter: a release number
    only for a project numbered that way itself (Dash to Panel's v74, Just Perfection's 38.0)."""
    if m.origin == "own":
        pkg = package_version(m.id)
        if pkg:
            return pkg
    name = meta.get("version-name")
    if name:
        return str(name)
    v = site_version(meta)
    if v is not None:
        if m.origin == "own" or _NUMBERED.fullmatch(str(m.version or "")):
            return str(v)
        return None
    return None if m.origin == "third-party" else (m.version or None)


_PKG_DBS = ("/var/lib/dpkg/status", "/usr/lib/sysimage/rpm/rpmdb.sqlite", "/var/lib/rpm/rpmdb.sqlite",
            "/var/lib/pacman/local")
_pkg_cache: dict[str, tuple[float, str | None]] = {}


def _pkg_stamp() -> float:
    stamp = 0.0
    for p in _PKG_DBS:
        with contextlib.suppress(OSError):
            stamp = max(stamp, os.stat(p).st_mtime)
    return stamp


_PKG_NAME = re.compile(r"[a-z0-9][a-z0-9.+-]*")
_PACMAN_LOCAL = Path("/var/lib/pacman/local")


def _pacman_versions(names: list[str]) -> dict[str, str]:
    """Read straight from pacman's local database (a folder per package): no program to start."""
    out = {}
    for name in names:
        for d in _PACMAN_LOCAL.glob(f"{name}-*"):
            try:
                desc = (d / "desc").read_text(encoding="utf-8", errors="replace").split("\n")
            except OSError:
                continue
            fields = {desc[i]: desc[i + 1] for i in range(len(desc) - 1) if desc[i].startswith("%")}
            if fields.get("%NAME%") == name and fields.get("%VERSION%"):
                out[name] = fields["%VERSION%"].split(":", 1)[-1]
                break
    return out


def _run_lines(argv: list[str]) -> list[str]:
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False,
                           env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"})
    except (OSError, subprocess.SubprocessError):
        return []
    return r.stdout.splitlines()


def package_versions(names, *, whole: bool = False) -> dict[str, str | None]:
    """The upstream version of each installed distro package (dpkg, rpm or pacman), None where not installed;
    a module's package counts under the module's id, whatever it is called by now (moduleversion.RENAMED);
    whole: as the package manager has it, with its release (1.4.1-1.fc45), without an epoch.
    One look for all of them, cached until the package database changes: the app asks at every status
    refresh, and its start-up waits for the first."""
    names = [n for n in dict.fromkeys(names) if _PKG_NAME.fullmatch(n)]
    now = _installed_packages([p for n in names for p in moduleversion.packages(n)])
    out = {n: next((now[p] for p in moduleversion.packages(n) if now[p]), None) for n in names}
    return {n: v if whole or v is None else v.rsplit("-", 1)[0] for n, v in out.items()}


def package_name(module_id: str) -> str:
    """What a module's package is called on this computer. (None is here: the old name, which brings the new.)"""
    names = moduleversion.packages(module_id)
    now = _installed_packages(names) if len(names) > 1 else {}
    return next((p for p in names if now.get(p)), module_id)


def _installed_packages(names) -> dict[str, str | None]:
    """The whole version of each of these packages, None where it isn't installed."""
    names, stamp = list(dict.fromkeys(names)), _pkg_stamp()
    todo = [n for n in names if _pkg_cache.get(n, (None,))[0] != stamp]
    if todo:
        # A folder or program can be there without being the system's package manager (Ubuntu and
        # Fedora both package pacman, Arch packages dpkg), so go on to the next until one knows them.
        found: dict[str, str] = {}
        if _PACMAN_LOCAL.is_dir():
            found = _pacman_versions(todo)
        if not found and os.access("/usr/bin/dpkg-query", os.X_OK):
            for line in _run_lines(["/usr/bin/dpkg-query", "-W", "-f=${Package} ${db:Status-Status} ${Version}\n",
                                    *todo]):
                parts = line.split()
                if len(parts) == 3 and parts[1] == "installed":
                    found[parts[0]] = parts[2].split(":", 1)[-1]
        if not found and os.access("/usr/bin/rpm", os.X_OK):
            for line in _run_lines(["/usr/bin/rpm", "-q", "--qf", "%{NAME} %{VERSION}-%{RELEASE}\n", *todo]):
                parts = line.split()
                if len(parts) == 2 and parts[0] in todo:
                    found[parts[0]] = parts[1]
        for n in todo:
            _pkg_cache[n] = (stamp, found.get(n))
    return {n: _pkg_cache[n][1] for n in names}


def removal_command(path: Path) -> str:
    """What someone types to remove the system package that a file came with, "" where none has it. Cached until the
    package database changes, like package_versions."""
    stamp, key = _pkg_stamp(), str(path)
    if _owner_cache.get(key, (None,))[0] != stamp:
        _owner_cache[key] = (stamp, _removal_command(key))
    return _owner_cache[key][1]


_owner_cache: dict[str, tuple] = {}


def _removal_command(path: str) -> str:
    # As above: a package manager can be there without being the system's, so the one that knows the file counts.
    for ask, remove in ((["/usr/bin/pacman", "-Qqo", "--", path], "sudo pacman -R"),
                        (["/usr/bin/dpkg-query", "-S", path], "sudo apt remove"),
                        (["/usr/bin/rpm", "-qf", "--qf", "%{NAME}\n", path], "sudo dnf remove")):
        lines = _run_lines(ask) if os.access(ask[0], os.X_OK) else []
        name = lines[0].split(":", 1)[0].strip() if len(lines) == 1 else ""
        if _PKG_NAME.fullmatch(name):     # (rpm says "file ... is not owned by any package" here)
            return f"{remove} {name}"
    return ""


def package_version(name: str) -> str | None:
    return package_versions([name]).get(name)


def _reset_defaults_path(m, defaults) -> bool:
    """`dconf reset -f` on the path of the module's defaults.ini, for a schema that isn't installed system-wide."""
    name = (getattr(m, "defaults", None) or {}).get("dconf")
    if not name or not os.access(_DCONF, os.X_OK) or os.environ.get("GSETTINGS_BACKEND", "dconf") != "dconf":
        return False
    try:
        ini = (Path(m.dir) / name)
        if ".." in Path(name).parts or Path(name).is_absolute() or not ini.is_file():
            return False
        paths = defaults.read_defaults_ini(ini.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    base = min(paths, key=len) if paths else None
    if not base:
        return False
    r = subprocess.run([_DCONF, "reset", "-f", base], check=False, timeout=30, stdin=subprocess.DEVNULL,
                       capture_output=True)
    return r.returncode == 0


def _reset_settings(settings) -> None:
    for key in settings.props.settings_schema.list_keys():
        settings.reset(key)
    for child in settings.props.settings_schema.list_children():
        _reset_settings(settings.get_child(child))


def _restore_file(src: Path, dest_rel: str) -> Path | None:
    """Copy a default settings file over the user's, keeping theirs as a backup. Returns the backup path."""
    base = _config_home()
    dest = base / dest_rel
    parent = dest.parent
    parent.mkdir(parents=True, exist_ok=True)
    if not parent.resolve().is_relative_to(base.resolve()):
        raise ModuleError(f"Refusing to write {dest}: it leads outside your config folder.")
    if dest.is_symlink():
        raise ModuleError(f"Refusing to replace {dest}: it is a link.")
    # The default goes to a temporary file first: if that fails, the person's own file is untouched.
    tmp = dest.with_name(f".{dest.name}.elite-tmp")
    try:
        shutil.copyfile(src, tmp)
        os.chmod(tmp, 0o600)
    except OSError as e:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise ModuleError(f"Elite's default {dest.name} could not be written: {e.strerror or e}") from None
    backup = None
    if dest.exists():
        # A hard link keeps the person's file under a name nobody else has: an older backup is never
        # overwritten, even when two resets land in the same second.
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        n = 1
        while True:
            backup = dest.with_name(f"{dest.name}.elite-backup-{stamp}" + (f"-{n}" if n > 1 else ""))
            try:
                os.link(dest, backup)
                break
            except FileExistsError:
                n += 1
            except OSError as e:
                with contextlib.suppress(OSError):
                    os.unlink(tmp)
                raise ModuleError(f"Your {dest.name} could not be kept as a backup: {e.strerror or e}") from None
    os.replace(tmp, dest)
    return backup
