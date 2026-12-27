"""Shared test setup: an isolated GSettings (memory backend, test schemas), temporary XDG folders, and fakes
for GNOME Shell and systemd. Import this before anything that touches Gio."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
MODULES = FIXTURES / "modules"
sys.path.insert(0, str(REPO / "core"))

_TMP = Path(tempfile.mkdtemp(prefix="elite-tests-"))
atexit.register(shutil.rmtree, _TMP, True)

# GSettings: memory backend with the fixture schemas (a subset of org.gnome.shell plus a module schema).
SCHEMA_DIR = _TMP / "schemas"
shutil.copytree(FIXTURES / "schemas", SCHEMA_DIR)
subprocess.run(["glib-compile-schemas", "--strict", str(SCHEMA_DIR)], check=True)
os.environ["GSETTINGS_SCHEMA_DIR"] = str(SCHEMA_DIR)
os.environ["GSETTINGS_BACKEND"] = "memory"
# GLib caches the XDG folders on first use (the trash, for one, follows that cache): point them inside the
# temporary folder before anything loads GLib, so no test touches the real home folder.
for _name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
    os.environ[_name] = str(_TMP / "glib" / _name.lower())
# Never reach a real desktop session from a test (a notification, say): a session bus that isn't there.
os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={_TMP / 'no-session-bus'}"
os.environ.pop("ELITE_REGISTRY", None)
os.environ.pop("ELITE_DEV", None)

import gi  # noqa: E402

gi.require_version("Gio", "2.0")
from gi.repository import Gio  # noqa: E402

from elite import loginglass, registry, setup  # noqa: E402
from elite.shell import ExtensionKeys, ExtensionState, ExtensionType, read_metadata  # noqa: E402

# Never read the real pacman log or package list, or ask the real Everglass helper (an Arch PC running
# the tests): places that aren't there. Tests that need them point these at fixtures.
REAL_HELPER = loginglass.HELPER
loginglass.PACMAN_LOG = _TMP / "no-pacman.log"
loginglass.PACMAN_DB = _TMP / "no-pacman-db"
loginglass.HELPER = _TMP / "no-fedora-glass-login"
setup.INSTALLED = _TMP / "no-elite-installed"


def with_community(modules_root: Path) -> Path:
    """Elite's modules, and two from extensions.gnome.org beside them. Elite has none of those now, but still knows how
    to treat them."""
    both = Path(tempfile.mkdtemp(prefix="modules-", dir=_TMP))
    for d in (*modules_root.iterdir(), *(FIXTURES / "community").iterdir()):
        if (d / "module.json").is_file():
            (both / d.name).symlink_to(d)
    return both


def community_registry():
    from elite import registry
    return registry.from_dict(registry.build_registry(with_community(REPO / "modules"), "51"), source="modules")


def fresh_dirs() -> Path:
    """New XDG folders for one test; returns the root."""
    root = Path(tempfile.mkdtemp(prefix="t-", dir=_TMP))
    for name in ("data", "sysdata", "state", "config"):
        (root / name).mkdir()
    os.environ["XDG_DATA_HOME"] = str(root / "data")
    os.environ["XDG_DATA_DIRS"] = str(root / "sysdata")
    os.environ["XDG_STATE_HOME"] = str(root / "state")
    os.environ["XDG_CONFIG_HOME"] = str(root / "config")
    return root


def install_extension(root: Path, uuid: str, version_name: str = "1.0", *, user: bool = False,
                      name: str | None = None) -> Path:
    base = root / ("data" if user else "sysdata") / "gnome-shell" / "extensions" / uuid
    base.mkdir(parents=True, exist_ok=True)
    meta = {"uuid": uuid, "name": name or uuid.split("@")[0], "shell-version": ["50", "51"],
            "version-name": version_name}
    (base / "metadata.json").write_text(json.dumps(meta))
    (base / "extension.js").write_text("export default class {}\n")
    return base


def reset_keys() -> ExtensionKeys:
    keys = ExtensionKeys()
    for key in ("enabled-extensions", "disabled-extensions", "disable-user-extensions"):
        keys.settings.reset(key)
    s = Gio.Settings.new("org.gnome.shell.extensions.elite-test")
    for key in s.props.settings_schema.list_keys():
        s.reset(key)
    s.get_child("advanced").reset("animate")
    return keys


def load_registry(shell_major: str = "51") -> registry.Registry:
    data = registry.build_registry(MODULES, shell_major)
    return registry.from_dict(data, source="fixtures")


class FakeShell:
    """Behaves like elite.shell.ShellExtensions backed by GNOME Shell's ExtensionManager rules."""

    def __init__(self, keys: ExtensionKeys, root: Path, *, running: bool = True, version: str = "51.1",
                 session_mode: tuple[str, ...] = ()):
        self.keys = keys
        self.root = root
        self.running = running
        self.version = version
        self.session_mode = set(session_mode)   # extensions the session mode turns on (Ubuntu's dock)
        self.known: set[str] = set()            # what the Shell scanned at login
        self.loaded_versions: dict[str, str] = {}
        self.errors_by_uuid: dict[str, str] = {}
        self.out_of_date: set[str] = set()
        self.opened: list[tuple[str, str]] = []
        self.subscribers = []
        self.remote_installs: list[str] = []
        self.remote_answer = "successful"       # what the person answers GNOME's install dialog

    def login(self):
        """Scan extension folders like the Shell does at login (user folder wins)."""
        self.known.clear()
        for base in (self.root / "data", self.root / "sysdata"):
            d = base / "gnome-shell" / "extensions"
            if d.is_dir():
                for ext in d.iterdir():
                    if ext.name not in self.known and (ext / "metadata.json").is_file():
                        self.known.add(ext.name)
                        self.loaded_versions[ext.name] = read_metadata(ext).get("version-name", "")
        return self

    def _path(self, uuid):
        for base, typ in ((self.root / "data", ExtensionType.PER_USER), (self.root / "sysdata", ExtensionType.SYSTEM)):
            p = base / "gnome-shell" / "extensions" / uuid
            if (p / "metadata.json").is_file():
                return p, typ
        return None, None

    def _enabled(self, uuid):
        if not self.keys.user_extensions_enabled():
            return uuid in self.session_mode and uuid not in self.keys.disabled()
        return (uuid in self.keys.enabled() or uuid in self.session_mode) and uuid not in self.keys.disabled()

    # -- ShellExtensions API --
    def available(self):
        return self.running

    def shell_version(self):
        return self.version

    def user_extensions_enabled(self):
        return self.keys.user_extensions_enabled()

    def set_user_extensions_enabled(self, v):
        self.keys.set_user_extensions_enabled(v)

    def info(self, uuid):
        if uuid not in self.known:
            return {}
        path, typ = self._path(uuid)
        enabled = self._enabled(uuid)
        if uuid in self.errors_by_uuid and enabled:
            state = ExtensionState.ERROR
        elif uuid in self.out_of_date:
            state = ExtensionState.OUT_OF_DATE
        else:
            state = ExtensionState.ACTIVE if enabled else ExtensionState.INACTIVE
        return {"uuid": uuid, "name": uuid.split("@")[0], "state": int(state), "type": int(typ or 1),
                "enabled": enabled, "path": str(path), "error": self.errors_by_uuid.get(uuid, ""),
                "hasPrefs": True, "canChange": True, "version-name": self.loaded_versions.get(uuid, "")}

    def list(self):
        return {u: self.info(u) for u in sorted(self.known)}

    def errors(self, uuid):
        return [self.errors_by_uuid[uuid]] if uuid in self.errors_by_uuid else []

    def enable(self, uuid):
        if uuid not in self.known:
            return False
        self.keys.enable(uuid)
        return True

    def disable(self, uuid):
        if uuid not in self.known:
            return False
        self.keys.disable(uuid)
        return True

    def install_remote(self, uuid, timeout_ms=600_000):
        """GNOME's InstallRemoteExtension: asks the person, installs per user and turns it on."""
        if getattr(self, "remote_error", False):
            from elite.shell import ShellError
            raise ShellError("GDBus.Error:org.gnome.Shell.Extensions.Error.DownloadFailed: Error resolving "
                             "“cdn.extensions.gnome.org”: Name or service not known")
        self.remote_installs.append(uuid)
        if self.remote_answer == "successful":
            install_extension(self.root, uuid, user=True)
            self.login()
            self.keys.enable(uuid)
        return self.remote_answer

    def uninstall(self, uuid):
        path, typ = self._path(uuid)
        if uuid not in self.known or typ != ExtensionType.PER_USER:
            return False
        shutil.rmtree(path)
        self.known.discard(uuid)
        return True

    def open_prefs(self, uuid, parent_window="", modal=False):
        self.opened.append((uuid, parent_window))

    def subscribe(self, cb):
        self.subscribers.append(cb)
        return len(self.subscribers)

    def unsubscribe(self, handle):
        self.subscribers[handle - 1] = None


class FakeServices:
    def __init__(self, units=("test-mouse.service",)):
        self.units = {u: {"enabled": "disabled", "active": False} for u in units}
        self.calls = []

    def is_active(self, unit):
        return self.units.get(unit, {}).get("active", False)

    def enabled_state(self, unit):
        return self.units[unit]["enabled"] if unit in self.units else "not-found"

    def enable(self, unit):
        from elite.services import ServiceError
        self.calls.append(("enable", unit))
        if unit not in self.units:
            raise ServiceError(f"Unit {unit} not found.")
        self.units[unit] = {"enabled": "enabled", "active": True}

    def disable(self, unit):
        self.calls.append(("disable", unit))
        if unit in self.units:
            self.units[unit] = {"enabled": "disabled", "active": False}
