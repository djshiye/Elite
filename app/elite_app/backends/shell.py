"""Turning modules on and off, and reading whether they are running.

Extensions are toggled through GNOME Shell's own D-Bus service
(``org.gnome.Shell.Extensions``), the same one GNOME Extensions uses: the change is
saved in ``org.gnome.shell enabled-extensions`` and takes effect at once. When the Shell
isn't reachable (another desktop, a test), the app falls back to that key directly.

Services are user units toggled with ``systemctl --user enable|disable --now``.
"""

from __future__ import annotations

from dataclasses import dataclass

from gi.repository import Gio, GLib, GObject

# GNOME Shell's ExtensionState values.
ACTIVE, INACTIVE, ERROR, OUT_OF_DATE, DOWNLOADING, INITIALIZED, DEACTIVATING, ACTIVATING = 1, 2, 3, 4, 5, 6, 7, 8


@dataclass
class Status:
    """What the sidebar and pages show for a module."""
    on: bool = False
    installed: bool = True
    state: str = "off"            # on, off, error, outdated, not-installed, needs-relogin, unknown
    detail: str = ""
    version: str = ""
    path: str | None = None
    own_copy: bool = False        # the person's own copy runs instead of Elite's, by their choice
    can_install: bool = False     # not installed, and Elite can install it now (from extensions.gnome.org)
    offer: dict | None = None     # {"names", "answer", "packages"}: it may take over from these extensions, once the person says so
    waits: bool = False           # it runs, but as another version: the installed one starts at the next login


class ShellBackend(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, (str,))}  # uuid or unit, "" for all

    def __init__(self):
        super().__init__()
        self._proxy = None
        self._fallback = None
        try:
            self._proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None,
                "org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions", None)
            if self._proxy.get_name_owner() is None:
                self._proxy = None
            else:
                self._proxy.connect("g-signal", self._on_signal)
        except GLib.Error:
            self._proxy = None
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup("org.gnome.shell", True):
            self._fallback = Gio.Settings.new("org.gnome.shell")
            self._fallback.connect("changed::enabled-extensions", lambda *_: self.emit("changed", ""))

    @property
    def shell_running(self) -> bool:
        return self._proxy is not None

    def _on_signal(self, _proxy, _sender, signal, params):
        if signal == "ExtensionStateChanged":
            self.emit("changed", params.unpack()[0])

    def _call(self, method, args=None):
        return self._proxy.call_sync(method, args, Gio.DBusCallFlags.NONE, 5000, None).unpack()

    # -- extensions
    def extension_status(self, uuid: str) -> Status:
        if self._proxy is not None:
            try:
                info = self._call("GetExtensionInfo", GLib.Variant("(s)", (uuid,)))[0]
            except GLib.Error:
                info = {}
            if info:
                state = int(info.get("state", 0))
                version = str(info.get("version-name") or info.get("version") or "")
                st = Status(version=version, path=info.get("path"))
                if state in (ACTIVE, ACTIVATING):
                    st.on, st.state = True, "on"
                elif state == ERROR:
                    st.on, st.state = bool(info.get("enabled", True)), "error"
                    st.detail = str(info.get("error") or "It stopped with an error.")
                elif state == OUT_OF_DATE:
                    st.state = "outdated"
                    st.detail = "This version doesn't support your GNOME version yet. Update it to turn it on."
                elif state == INITIALIZED:
                    st.state, st.on = "needs-relogin", bool(info.get("enabled", False))
                    st.detail = "Log out and back in to finish loading it."
                else:
                    st.state = "off"
                return st
        if self._fallback is not None:
            from .store import extension_schema_dirs  # local import: no cycle at load time
            on = uuid in self._fallback.get_strv("enabled-extensions")
            installed = bool(extension_schema_dirs(uuid)) or self._installed_on_disk(uuid)
            if not installed:
                return Status(on=False, installed=False, state="not-installed",
                              detail="Not installed yet. Install Elite's modules to use it.")
            if self._proxy is None and on:
                return Status(on=True, state="on")
            return Status(on=on, state="on" if on else "off")
        return Status(installed=False, state="unknown", detail="GNOME Shell isn't running here.")

    @staticmethod
    def _installed_on_disk(uuid: str) -> bool:
        import os
        from pathlib import Path
        roots = [Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")]
        roots += [Path(d) for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/share").split(":") if d]
        return any((r / "gnome-shell/extensions" / uuid / "metadata.json").is_file() for r in roots)

    def set_extension(self, uuid: str, on: bool) -> None:
        if self._proxy is not None:
            try:
                if self._call("EnableExtension" if on else "DisableExtension", GLib.Variant("(s)", (uuid,)))[0]:
                    return
            except GLib.Error:
                pass
            # The Shell doesn't know this extension yet (installed since login): save the
            # choice in the keys, and it applies at the next login.
        if self._fallback is None:
            raise RuntimeError("GNOME Shell isn't running here.")
        enabled = [u for u in self._fallback.get_strv("enabled-extensions") if u != uuid]
        disabled = [u for u in self._fallback.get_strv("disabled-extensions") if u != uuid]
        (enabled if on else disabled).append(uuid)
        self._fallback.set_strv("enabled-extensions", enabled)
        self._fallback.set_strv("disabled-extensions", disabled)
        self.emit("changed", uuid)

    def open_prefs(self, uuid: str) -> None:
        if self._proxy is not None:
            try:
                self._call("OpenExtensionPrefs", GLib.Variant("(ssa{sv})", (uuid, "", {})))
                return
            except GLib.Error:
                self._call("LaunchExtensionPrefs", GLib.Variant("(s)", (uuid,)))
                return
        Gio.Subprocess.new(["gnome-extensions", "prefs", uuid], Gio.SubprocessFlags.NONE)

    # -- user services
    def unit_status(self, unit: str) -> Status:
        try:
            p = Gio.Subprocess.new(["systemctl", "--user", "is-enabled", unit],
                                   Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            _ok, out, _err = p.communicate_utf8(None, None)
        except GLib.Error:
            return Status(installed=False, state="unknown", detail="systemd isn't available here.")
        out = (out or "").strip()
        if out in ("", "not-found"):
            return Status(installed=False, state="not-installed", detail="Not installed yet.")
        return Status(on=out in ("enabled", "enabled-runtime", "static", "alias"),
                      state="on" if out.startswith("enabled") else "off")

    def set_unit(self, unit: str, on: bool) -> None:
        p = Gio.Subprocess.new(["systemctl", "--user", "enable" if on else "disable", "--now", unit],
                               Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE)
        _ok, _out, err = p.communicate_utf8(None, None)
        if p.get_exit_status() != 0:
            lines = (err or "").strip().splitlines()
            raise RuntimeError((lines[-1] if lines else "systemctl failed")[:200])
        self.emit("changed", unit)

    # -- modules
    def module_status(self, module) -> Status:
        if not module.toggles:
            return Status(on=True, state="on")
        parts = [self.extension_status(t.target) if t.type == "extension" else self.unit_status(t.target)
                 for t in module.toggles]
        main = parts[0]
        for p in parts[1:]:
            if not p.installed:
                main.installed, main.state, main.detail = False, p.state, p.detail
            main.on = main.on and p.on
        if main.state == "on" and not main.on:
            main.state = "off"
        return main

    def set_module(self, module, on: bool) -> None:
        for t in module.toggles:
            if t.type == "extension":
                self.set_extension(t.target, on)
            else:
                self.set_unit(t.target, on)
