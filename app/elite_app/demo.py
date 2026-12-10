"""Demo mode (``ELITE_DEMO=1``): the real UI on stand-in backends.

Used for screenshots and UI tests on machines without GNOME Shell. Nothing here touches
the real desktop: settings live in memory (``GSETTINGS_BACKEND=memory``) and the JSON
files of app modules go to a throwaway folder.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from gi.repository import GLib, GObject

from .backends.shell import Status
from .backends.updates import Report, UpdateInfo

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures"


def prepare():
    os.environ["GSETTINGS_BACKEND"] = "memory"
    os.environ.setdefault("ELITE_MODULES_DIR", str(FIXTURES / "modules"))
    if "XDG_CONFIG_HOME" not in os.environ or not os.environ.get("ELITE_DEMO_KEEP_CONFIG"):
        cfg = Path(tempfile.mkdtemp(prefix="elite-demo-"))
        os.environ["XDG_CONFIG_HOME"] = str(cfg)
        (cfg / "liquid-glass").mkdir()
        (cfg / "liquid-glass/settings.json").write_text(json.dumps({"frost": 0.4, "radius": 20, "tint": "#8fa8c8"}))
        (cfg / "wheelguard").mkdir()
        (cfg / "wheelguard/config.json").write_text(json.dumps({"enabled": True, "lock_ms": 300, "scroll_speed": 120}))


class DemoShell(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, (str,))}
    shell_running = True

    def __init__(self):
        super().__init__()
        self.on = {"fedora-glass", "dash-to-panel", "just-perfection", "spawn", "clipperino", "wheelguard",
                   "deja-window", "trayicons"}

    def module_status(self, module):
        on = module.id in self.on
        return Status(on=on, state="on" if on else "off", version=module.version)

    def set_module(self, module, on):
        (self.on.add if on else self.on.discard)(module.id)
        GLib.idle_add(lambda: self.emit("changed", module.id) and False)

    def open_prefs(self, uuid):
        pass


class DemoUpdater(GObject.Object):
    __gsignals__ = {"finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str))}
    busy = GObject.Property(type=bool, default=False)
    available = True

    def __init__(self):
        super().__init__()
        self.report = None
        self.checked_at = None

    def check(self):
        self.busy = True
        GLib.timeout_add(400, self._done)

    def install(self):
        self.check()

    def _done(self):
        if os.environ.get("ELITE_DEMO_UPDATES") == "file":
            r = Report(bundle=UpdateInfo("elite", "1.0.0", ""), unknown=True, method="file",
                       message="Elite was installed from a package file, not from a package repository, so there is "
                               "nowhere to check for updates. To update, install the newer Elite package the same way.")
            self.report, self.checked_at, self.busy = r, GLib.DateTime.new_now_local(), False
            self.emit("finished", "check", "")
            return False
        if os.environ.get("ELITE_DEMO_UPDATES") == "arch":
            r = Report(bundle=UpdateInfo("elite", "1.0.0", ""), command="sudo pacman -Syu", unknown=True,
                       message="Elite updates come with your system updates (sudo pacman -Syu).")
            self.report, self.checked_at, self.busy = r, GLib.DateTime.new_now_local(), False
            self.emit("finished", "check", "")
            return False
        r = Report(bundle=UpdateInfo("elite", "1.0.0", "1.1.0"))
        r.modules = {
            "spawn": UpdateInfo("spawn", "1.8.0", "1.9.0", "Faster search and a new compact layout"),
            "clipperino": UpdateInfo("clipperino", "2.0.2", "2.1.0", "Pin favourite clips to the top"),
        }
        self.report = r
        self.checked_at = GLib.DateTime.new_now_local()
        self.busy = False
        self.emit("finished", "check", "")
        return False
