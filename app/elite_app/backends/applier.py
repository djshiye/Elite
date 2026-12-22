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
        """settings(): {setting: value} as they are now. problem(text): the command failed, and why."""
        self.command = tuple(command)
        self.may_run = lambda: True         # whether the module is on, so that the command turns nothing on
        self.at_rest = lambda: None         # called each time nothing runs and nothing is about to
        self._settings, self._problem = settings, problem
        self._waits: dict = {}              # what isn't on the desktop yet: {setting: what it was}
        self._whole = False                 # the whole look is to be put on, changed or not
        self._note: Path | None = None      # what waits, on disk
        self._timer = self._limit = 0
        self._proc = None

    @property
    def running(self) -> bool:
        return self._proc is not None

    @property
    def busy(self) -> bool:
        return self.running or bool(self._timer)

    def follow(self, may_run, at_rest, note: Path, settings_file: Path) -> None:
        self.may_run, self.at_rest, self._note = may_run, at_rest, note
        if not self.command:
            return
        try:
            # Fedora Glass saves its settings each time it puts them on (its app and its command alike). Saved
            # after the note was written, they are on the desktop already.
            if note.stat().st_mtime_ns < settings_file.stat().st_mtime_ns:
                note.unlink()
            else:
                self._waits = read_json(note)
        except OSError:
            pass

    # ---- what there is to do
    def changed(self, before: dict) -> None:
        """Settings were written; before is what they all were."""
        if not self.command:
            return
        now = self._settings()
        for key in before.keys() | now.keys():
            if before.get(key) != now.get(key):
                self._waits.setdefault(key, before.get(key))
        # The command that runs now may have read the settings already, or not yet: after it, all of it once more.
        self._whole |= self.running
        self._soon()

    def put_on(self) -> None:
        """The desktop shows another look than the module's own: all of it is put on, once the module is on."""
        if self.command:
            self._whole = True
            self._soon()

    def forget_whole(self) -> None:
        self._whole = False

    def catch_up(self) -> None:
        """The module may have gone on or off."""
        if self.running:
            return
        if self._timer and not self.may_run():      # nothing is about to run any more
            self._stop_timer()
            self._start()
        elif not self._timer and (self._waits or self._whole) and self.may_run():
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
        now = self._settings()
        # A setting that is back to what it was has nothing to put on.
        self._waits = {key: was for key, was in self._waits.items() if now.get(key) != was}
        if not (self._waits or self._whole) or not self.may_run():
            self._remember()
            self.at_rest()
            return
        self._waits, self._whole = {}, False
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
            if self._waits:
                self._note.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                write_json(self._note, self._waits)
            else:
                self._note.unlink(missing_ok=True)
        except OSError as err:
            log.warning("couldn't note what waits: %s", err)
