"""Child process for test_app_boot.py: the real app in demo mode, with a stand-in for Fedora Glass's command, quits
right after a change ("change") or while that command runs and a switch waits for its end ("switch"). Prints as one
JSON line (after 'RESULT ') what there was to see while it closed. Not a test itself."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from elite_app import application  # noqa: E402

start, seen, running = application.start, {}, None


def started(argv, opts, gapp=None):
    from gi.repository import Gio, GLib
    from PySide6.QtCore import QTimer
    global running
    running = start(argv, opts, gapp)
    bridge, app = running.bridge, running.app
    glass = bridge._stores["fedora-glass"].applier
    glass.command = ("sh", "-c", 'sleep 0.8; echo ran >> "$0"', sys.argv[2])

    def there():
        name = GLib.Variant("(s)", (gapp.get_application_id(),))
        owned = gapp.get_dbus_connection().call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                                     "NameHasOwner", name, None, Gio.DBusCallFlags.NONE, 1000, None)
        return {"window": running.win.isVisible(), "name": owned.unpack()[0], "command": glass.running,
                "on": bridge.statuses["fedora-glass"]["on"]}

    def look():
        seen["closing"] = there()

    def ask():
        seen["said"] = [bridge.setValue("fedora-glass", "frost", 0.9)]
        if sys.argv[1] == "switch":
            glass.hurry()
            seen["said"].append(bridge.setEnabled("fedora-glass", False))
        GLib.timeout_add(300, look)
        seen["open"], seen["at"] = there(), time.monotonic()
        app.quit()
    QTimer.singleShot(400, ask)
    return running


application.start = started
rc = application.main(["elite"])
took = time.monotonic() - seen.pop("at")
print("RESULT " + json.dumps({"rc": rc, "took": took, "left": "fedora-glass" in running.bridge.shell.on, **seen}), flush=True)
