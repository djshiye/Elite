"""Checking for and installing updates, through the ``elite`` command.

Elite updates through the system package manager: the elite package, and one package
per module (elite-<module>) that updates by itself when the module has a new release. The app
never downloads or installs anything itself. It asks the ``elite`` command, in the background:

- ``elite update --check --json``: what is installed and what is available, as
  ``{"bundle": {"installed": "1.0", "available": "1.1"},
    "modules": [{"id": "spawn", "installed": "1.8.0", "available": "1.9.0", "notes": "…"}],
    "command": "sudo pacman -Syu elite"}``
  (``available`` is empty or missing when up to date; ``command`` is set when the update
  must be run by hand, as on Arch)
- ``elite update --json``: installs the update and prints the same shape afterwards.

``$ELITE_CLI`` points at another copy of the command, for development.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field

from gi.repository import Gio, GLib, GObject


@dataclass
class UpdateInfo:
    id: str
    installed: str = ""
    available: str = ""
    notes: str = ""
    name: str = ""

    @property
    def pending(self) -> bool:
        return bool(self.available) and self.available != self.installed


@dataclass
class Report:
    bundle: UpdateInfo = field(default_factory=lambda: UpdateInfo("elite"))
    modules: dict[str, UpdateInfo] = field(default_factory=dict)
    command: str = ""
    message: str = ""          # a sentence from the core library, when it gives one
    unknown: bool = False      # it couldn't tell whether an update is waiting
    method: str = ""           # core: packagekit, pacman, none, or file (installed from a package file)
    warning: str = ""          # a sentence to read before the system is updated (Arch: a GNOME that Elite isn't ready for)

    @property
    def pending(self) -> list[UpdateInfo]:
        return [u for u in self.modules.values() if u.pending]

    @property
    def has_update(self) -> bool:
        return self.bundle.pending or bool(self.pending)


def _info(it: dict, default_id: str = "") -> UpdateInfo:
    return UpdateInfo(id=str(it.get("id") or default_id), installed=str(it.get("installed") or ""),
                      available=str(it.get("available") or ""), notes=str(it.get("notes") or "")[:500],
                      name=str(it.get("name") or "")[:80])


def parse_report(text: str) -> Report:
    data = json.loads(text)
    if isinstance(data, list):
        data = {"modules": data}
    if not isinstance(data, dict):
        raise ValueError("unexpected answer from elite")
    r = Report()
    if isinstance(data.get("bundle"), dict):
        r.bundle = _info(data["bundle"], "elite")
    items = data.get("modules", [])
    if not isinstance(items, list):
        raise ValueError("unexpected answer from elite")
    for it in items:
        if isinstance(it, dict) and isinstance(it.get("id"), str):
            r.modules[it["id"]] = _info(it)
    cmd = data.get("command")
    r.command = cmd[:300] if isinstance(cmd, str) else ""
    return r


def find_cli() -> str | None:
    env = os.environ.get("ELITE_CLI")
    if env:
        return env if os.path.isabs(env) and os.access(env, os.X_OK) else None
    return shutil.which("elite")


class Updater(GObject.Object):
    """Runs checks and installs in the background; ``busy`` is True meanwhile."""

    __gsignals__ = {
        "finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str)),  # action, "" or why it failed
    }
    busy = GObject.Property(type=bool, default=False)

    def __init__(self):
        super().__init__()
        self.cli = find_cli()
        self.report: Report | None = None
        self.checked_at: GLib.DateTime | None = None
        self._action = ""

    @property
    def available(self) -> bool:
        return self.cli is not None

    def check(self):
        self._run("check", ["update", "--check", "--json"])

    def install(self):
        self._run("install", ["update", "--json"])

    def _run(self, action, args):
        if self.busy:
            return
        if not self.cli:
            self.emit("finished", action, "The elite command isn't installed, so updates can't be checked.")
            return
        self.busy, self._action = True, action
        try:
            proc = Gio.Subprocess.new([self.cli, *args], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as err:
            self.busy = False
            self.emit("finished", action, err.message)
            return
        proc.communicate_utf8_async(None, None, self._done)

    def _done(self, proc, res):
        self.busy = False
        try:
            _ok, out, err = proc.communicate_utf8_finish(res)
        except GLib.Error as e:
            self.emit("finished", self._action, e.message)
            return
        if proc.get_exit_status() != 0:
            lines = (err or "").strip().splitlines()
            self.emit("finished", self._action, lines[-1][:240] if lines else "It stopped with an error.")
            return
        try:
            self.report = parse_report(out or "{}")
        except ValueError:
            self.emit("finished", self._action, "The elite command gave an answer this app doesn't understand.")
            return
        self.checked_at = GLib.DateTime.new_now_local()
        self.emit("finished", self._action, "")
