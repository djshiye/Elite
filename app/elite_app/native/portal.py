"""GNOME's own file chooser, through the desktop portal (org.freedesktop.portal.FileChooser).

The app asks the portal for one file to save to or open, and the portal shows the desktop's own
dialog (GNOME's, with its places, recent files and search) in its own process. The app never
lists folders itself and gets back only the one file the person picked, as a file:// URI.

    chooser = FileChooser(bus)
    chooser.save("Save your setup", "Elite setup.elite", done)      # done(path or None, error or "")
    chooser.open("Load a setup", done)

When there is no portal (a session without xdg-desktop-portal, the demo, tests), done gets
(None, NO_PORTAL) and the caller does without it.
"""

from __future__ import annotations

import logging
import secrets

from gi.repository import Gio, GLib

log = logging.getLogger("elite.portal")

BUS_NAME = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
IFACE = "org.freedesktop.portal.FileChooser"
REQUEST = "org.freedesktop.portal.Request"
NO_PORTAL = "no-portal"
CANCELLED = 1

# Shown in the dialog's file type list: setup files first, then everything (a renamed file).
FILTERS = [("Elite setups", [(0, "*.elite")]), ("All files", [(0, "*")])]


def _path_from_uri(uri: str) -> str | None:
    if not isinstance(uri, str) or not uri.startswith("file://"):
        return None
    try:
        path, _host = GLib.filename_from_uri(uri)
    except GLib.Error:
        return None
    return path or None


class FileChooser:
    def __init__(self, bus: Gio.DBusConnection | None):
        self._bus = bus
        self._busy = False

    @property
    def available(self) -> bool:
        return self._bus is not None

    def save(self, title: str, name: str, done, folder: str = "") -> None:
        opts = {"current_name": GLib.Variant("s", name), "accept_label": GLib.Variant("s", "Save")}
        if folder:
            opts["current_folder"] = GLib.Variant("ay", folder.encode() + b"\0")
        self._ask("SaveFile", title, opts, done)

    def open(self, title: str, done) -> None:
        self._ask("OpenFile", title, {"accept_label": GLib.Variant("s", "Open"),
                                      "multiple": GLib.Variant("b", False)}, done)

    def folder(self, title: str, done) -> None:
        """The same dialog, to pick a folder."""
        self._ask("OpenFile", title, {"accept_label": GLib.Variant("s", "Pick"), "directory": GLib.Variant("b", True)}, done)

    def _ask(self, method: str, title: str, opts: dict, done) -> None:
        if self._bus is None:
            done(None, NO_PORTAL)
            return
        if self._busy:                  # one dialog at a time; a second click waits for the first
            return
        self._busy = True
        token = "elite" + secrets.token_hex(8)
        sender = (self._bus.get_unique_name() or "").lstrip(":").replace(".", "_")
        handle = f"{PATH}/request/{sender}/{token}"
        sub = 0

        def finish(path, error):
            nonlocal sub
            if sub:
                self._bus.signal_unsubscribe(sub)
                sub = 0
            if self._busy:
                self._busy = False
                done(path, error)

        def on_response(_conn, _sender, _path, _iface, _signal, params):
            code, results = params.unpack()
            if code != 0:
                finish(None, "" if code == CANCELLED else "The file chooser stopped.")
                return
            uris = results.get("uris") or []
            path = _path_from_uri(uris[0]) if uris else None
            finish(path, "" if path else "Elite can only use files on this computer.")

        # Subscribe before asking, at the path the portal will use, so a quick answer isn't missed.
        sub = self._bus.signal_subscribe(BUS_NAME, REQUEST, "Response", handle, None,
                                         Gio.DBusSignalFlags.NONE,
                                         on_response)
        opts = dict(opts, handle_token=GLib.Variant("s", token), modal=GLib.Variant("b", True))
        if "directory" not in opts:
            opts["filters"] = GLib.Variant("a(sa(us))", FILTERS)

        def on_called(conn, res):
            try:
                conn.call_finish(res)
            except GLib.Error as err:
                log.info("no file chooser portal: %s", err.message)
                finish(None, NO_PORTAL)

        # The parent window is left empty: Qt doesn't export its Wayland surface, and GNOME then
        # shows the dialog centred, on top.
        self._bus.call(BUS_NAME, PATH, IFACE, method, GLib.Variant("(ssa{sv})", ("", title, opts)),
                       GLib.VariantType.new("(o)"), Gio.DBusCallFlags.NONE, -1, None, on_called)
