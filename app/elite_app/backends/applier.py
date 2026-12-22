"""When a module's own command runs: the one that puts its settings on the desktop.

Only Fedora Glass has one, ``fedora-glass apply``. Three things about it decide how Elite runs it:

- It turns Fedora Glass on. Nobody asks for that by changing a setting of a module that is off, so there a change
  waits, in a note on disk too (Elite may be closed first), and is put on once the module is on.
- It writes over the colours and shapes a person may have given Dash to Panel or Spawn since. So it never runs
  with nothing to put on.
- It takes about half a second. One runs at a time, and what has to come after it (turning the module off, a
  person's own colours) waits until the applier is at rest.
"""

from __future__ import annotations

import logging
from pathlib import Path

from gi.repository import Gio, GLib

from .files import read_json, write_json

log = logging.getLogger("elite.settings")


class Applier:
    PAUSE_MS = 700          # after a change, for the next one: a slider sends many
    LIMIT_S = 30            # a command that takes longer hangs: what waits for it goes on

    def __init__(self, command, settings, problem):
        """settings(): {setting: value} as they are now, None when they can't be read. problem(text): the command
        failed, and why."""
        self.command = tuple(command)
        self.may_run = lambda: True         # whether the module is on, so that the command turns nothing on
        self.starts = lambda: None          # called each time the command starts
        self.at_rest = lambda: None         # called each time nothing runs and nothing is about to
        self._settings, self._problem = settings, problem
        self._waits: dict = {}              # what isn't on the desktop yet: {setting: what it was}
        self._whole = False                 # the whole look is to be put on, changed or not (put_on)
        self._again = False                 # a setting changed while the command ran
        self._note: Path | None = None      # what waits, on disk
        self._timer = self._limit = 0
        self._proc = None

    @property
    def running(self) -> bool:
        return self._proc is not None

    @property
    def busy(self) -> bool:
        return self.running or bool(self._timer)

    @property
    def waiting(self) -> bool:
        """Something isn't on the desktop yet."""
        return self._whole or self._again or bool(self._left())

    def _left(self) -> dict:
        """What waits, without the settings that are back to what they were: they have nothing to put on."""
        now = self._settings() if self._waits else None
        return self._waits if now is None else {key: was for key, was in self._waits.items() if now.get(key) != was}

    def follow(self, may_run, starts, at_rest, note: Path, settings_file: Path) -> None:
        self.may_run, self.starts, self.at_rest, self._note = may_run, starts, at_rest, note
        if not self.command:
            return
        try:
            if note.stat().st_mtime_ns < _put_on_at(settings_file):
                note.unlink()               # on the desktop already: Fedora Glass's own app did that since
                return
        except OSError:
            return
        kept = read_json(note)
        self._waits = kept["waits"] if isinstance(kept.get("waits"), dict) else {}
        self._whole, self._again = kept.get("whole") is True, kept.get("again") is True

    # ---- what there is to do
    def changed(self, before: dict) -> bool:
        """Settings were written; before is what they all were. Returns whether there is anything to put on."""
        if not self.command:
            return False
        now = self._settings()
        changed = [key for key in before.keys() | now.keys() if before.get(key) != now.get(key)]
        for key in changed:
            self._waits.setdefault(key, before.get(key))
        # The command that runs now may have read the settings already, or not yet: after it, all of it once more.
        self._again |= self.running and bool(changed)
        self._soon()                        # also when nothing changed: the note must be newer than the settings file
        return bool(changed)

    def put_on(self) -> None:
        """The desktop shows another look than the module's own: all of it is put on, once the module is on."""
        if self.command:
            self._whole = True
            self._soon()

    def forget_whole(self) -> None:
        """What put_on was asked for isn't wanted any more."""
        self._whole = False
        if not self.busy:
            self._remember()

    def catch_up(self) -> None:
        """The module may have gone on or off."""
        if self.running:
            return
        if self._timer and not self.may_run():      # nothing is about to run any more
            self._stop_timer()
            self._start()
        elif not self._timer and self.waiting and self.may_run():
            self._soon()

    def hurry(self) -> None:
        """What would run in a moment runs now."""
        if self._timer:
            self._stop_timer()
            self._start()

    def finish(self) -> None:
        """Elite ends now: what isn't on the desktop yet is put on when it starts again."""
        self._stop_timer()
        self._remember()

    # ---- doing it
    def _soon(self) -> None:
        self._stop_timer()
        self._timer = GLib.timeout_add(self.PAUSE_MS, self._due)

    def _stop_timer(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _due(self) -> bool:
        self._timer = 0
        self._start()
        return GLib.SOURCE_REMOVE

    def _start(self) -> None:
        if self.running:
            return                          # one at a time: _ended starts the next
        self._waits = self._left()
        if not self.waiting or not self.may_run():
            self._remember()
            self.at_rest()
            return
        self._waits, self._whole, self._again = {}, False, False
        flags = Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE
        try:
            self._proc = Gio.Subprocess.new(list(self.command), flags)
        except GLib.Error as err:
            self._problem(f"Couldn't apply the change: {err.message}")
            self._remember()
            self.at_rest()
            return
        self._limit = GLib.timeout_add_seconds(self.LIMIT_S, self._hangs)
        self._proc.communicate_utf8_async(None, None, self._heard)
        self.starts()

    def _heard(self, proc, res) -> None:
        try:
            _ok, _out, err = proc.communicate_utf8_finish(res)
            if not proc.get_successful():
                line = (err or "").strip().splitlines()[-1:] or ["it stopped with an error"]
                self._problem(f"Couldn't apply the change: {line[0][:200]}")
        except GLib.Error as err:
            self._problem(f"Couldn't apply the change: {err.message}")
        if proc is self._proc:
            GLib.source_remove(self._limit)
            self._ended()

    def _hangs(self) -> bool:
        log.warning("%s doesn't end", self.command[0])
        self._ended()
        return GLib.SOURCE_REMOVE

    def _ended(self) -> None:
        self._proc, self._limit = None, 0
        if not self._timer:                 # else a change since goes on from there
            self._start()

    def _remember(self) -> None:
        """What waits, on disk: Elite may be closed before the module is turned on."""
        if self._note is None:
            return
        try:
            if self.waiting:
                self._note.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                write_json(self._note, {"waits": self._left(), "whole": self._whole, "again": self._again})
            else:
                self._note.unlink(missing_ok=True)
        except OSError as err:
            log.warning("couldn't note what waits: %s", err)


def _put_on_at(settings_file: Path) -> int:
    """When Fedora Glass put these settings on last, in nanoseconds. It saves them each time it does, so that is the
    file's own time. But its app saves a few without putting them on, and keeps the time from before that beside the
    file (its settings.py, applied_at)."""
    saved = settings_file.stat().st_mtime_ns
    beside = read_json(settings_file.with_name("settings.applied.json"))
    at = beside.get("applied_at")
    if beside.get("for_mtime_ns") == saved and isinstance(at, (int, float)) and 0 <= at < saved / 1e9:
        return int(at * 1e9)
    return saved
