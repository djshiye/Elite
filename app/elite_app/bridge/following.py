"""The app's side of the same setup on every computer (samesetup.py, samefolder.py): when to look at the folder, and
what you decide. What the screens say of it is in samewords.py.

Reading and writing the folder waits on disks, so a worker does that (samefolder.Session). Only the settings themselves
are read and changed on the UI thread, in between. One look at a time, in the order they were asked for.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

from ..native.portal import NO_PORTAL
from . import restorepoints, samefolder, samesetup, samewords, setupfile
from .desk import Desk
from .modules import sentence

log = logging.getLogger("elite.same")

SETTLE_MS = 1500        # after the last change here: a slider being moved is one change
ARRIVED_MS = 700        # after the last file that came in
EVERY_S = 300           # a shared disk doesn't say when something on it changed
CLOSE_S = 4             # the app closes: how long the folder may take to answer
GLASS_MS = 100          # Everglass's command runs: how soon to see whether it has ended


class _Work:
    """fn() on a worker, then done(its result, or the exception) on the UI thread: from GLib's loop, or from finish()
    when there is no loop any more. wait(): whether done can't be called yet."""

    def __init__(self, fn, done, wait=lambda: False):
        self.result, self._done, self._wait = None, done, wait

        def work():
            try:
                self.result = fn()
            except Exception as err:  # noqa: BLE001 - said in the sheet
                self.result = err
            GLib.idle_add(self.finish, priority=GLib.PRIORITY_DEFAULT)      # as Bridge._in_background does
        self.thread = threading.Thread(target=work, daemon=True, name="elite-same")
        self.thread.start()

    def finish(self) -> bool:
        if self._done is not None and self._wait():
            GLib.timeout_add(GLASS_MS, self.finish)
            return GLib.SOURCE_REMOVE
        done, self._done = self._done, None
        if done is not None:
            done(self.result)
        return GLib.SOURCE_REMOVE


class Following:
    def __init__(self, bridge, state_dir: Path, home: Path):
        """home: where folders to offer are looked for (the demo has one of its own)."""
        self.b, self.state_dir, self.home = bridge, state_dir, home
        self.info = dict(samewords.OFF)
        self.own = False                    # changing settings itself: not something you changed
        self._asked: dict | None = None     # the folder you picked has others in it, and you haven't chosen yet
        self._tried = False                 # and what you chose couldn't be done
        self._jobs: list[tuple] = []
        self._work: _Work | None = None
        self._meant: set | bool = set()     # the settings you changed in Elite since the last look; True: a whole lot
        self._turned: list[dict] = []       # the modules you switched, until that is saved (samefolder.keep_turned)
        self._closing = False
        self._waits = False                 # on a slow start: for how the modules are
        self._soon = self._every = 0
        self._monitor, self._watched = None, ""
        self._found: list[dict] = []        # folders to offer, as they were last seen

    @property
    def on(self) -> bool:
        return self.info["mode"] != "off" and self._asked is None

    # ---------------------------------------------------------------- when to look
    def begin(self) -> None:
        """The app is up."""
        state = samefolder.load_state(self.state_dir)
        if state is None:
            self.suggest()                       # the sheet has them the moment it opens
            return
        self._turned = samefolder.load_turned(self.state_dir)      # Elite ended before they were saved
        # What it knew when it last looked, from the first frame on: the folder may take a while to answer.
        self._say(**samewords.words(self.b, {**state, "ask": ""}, state["others"], [], held={}, desk=self.desk()), mode="on")
        self._watch(state["folder"])             # also when this look fails
        self._run(self._look)

    def changed(self) -> None:
        """A setting changed here, whoever changed it."""
        if self.on and not self.own:
            self._look_in(SETTLE_MS)

    def meant(self, mid: str = "", key: str = "") -> None:
        """You changed a setting in Elite itself, or, without a name, many at once: a module reset, a setup loaded."""
        if not self.own:
            self._meant = self._meant is True or not key or self._meant | {(mid, key)}

    def turned(self, mid: str, on: bool) -> None:
        """You switched a module on or off in Elite."""
        if self.on:
            left = samesetup.glass_look(self.desk()) if mid == setupfile.GLASS and not on else {}
            self._switched([{"id": mid, "on": on, "left": left}])
            self._run(self._look)

    def _switched(self, turned: list[dict]) -> None:
        if turned:
            self._turned += [{**t, "at": samefolder.now_ms()} for t in turned]
            samefolder.keep_turned(self.state_dir, self._turned)

    def close(self) -> None:
        """The app closes: what you just changed or decided still goes out, while the folder answers."""
        waits, self._soon, self._every = bool(self._soon), self._drop(self._soon), self._drop(self._every)
        if self._monitor is not None:
            self._monitor.cancel()
        self._closing = True
        if waits:
            self._run(self._look)
        until = time.monotonic() + CLOSE_S
        if any(job[-1] for job in self._jobs):   # decided on a slow start, before it was known how the modules are
            self.b._know(CLOSE_S)
            if not self.b._known:
                log.warning("the modules don't answer: what you decided for the shared setup is not done")
        while (work := self._work) is not None:
            work.thread.join(max(0.0, until - time.monotonic()))
            if work.thread.is_alive():
                log.warning("the folder doesn't answer: the last change goes out next time")
                return
            work.finish()

    @staticmethod
    def _drop(source: int) -> int:
        if source:
            GLib.source_remove(source)
        return 0

    def _look_in(self, ms: int) -> None:
        if self._closing:
            return
        self._drop(self._soon)

        def due():
            self._soon = 0
            self._run(self._look)
            return GLib.SOURCE_REMOVE
        self._soon = GLib.timeout_add(ms, due)

    def _watch(self, folder: str) -> None:
        if folder == self._watched or self._closing:
            return
        if self._monitor is not None:
            self._monitor.cancel()
        self._monitor, self._watched, self._every = None, folder, self._drop(self._every)
        if not folder:
            self._soon = self._drop(self._soon)
            return

        def arrived(_monitor, file, other, _event):
            if any(f is not None and samefolder.FILE.match(f.get_basename() or "") for f in (file, other)):
                self._look_in(ARRIVED_MS)

        def every():
            self._run(self._look)
            return GLib.SOURCE_CONTINUE
        self._every = GLib.timeout_add_seconds(EVERY_S, every)
        try:
            self._monitor = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self._monitor.connect("changed", arrived)
        except GLib.Error as err:
            log.info("the folder can't be watched, so Elite looks every few minutes: %s", err.message)

    # ---------------------------------------------------------------- one thing at a time
    def _known(self) -> None:
        self._waits = False
        self._next()

    def _run(self, step, *, state: dict | None = None, first=None, then=None, after=None, decided=False) -> None:
        """step(session, desk) on the UI thread, between reading the folder and writing it, which a worker does. It
        returns what samesetup.look does. state: a computer that starts to follow. first(session): on the worker,
        before the step. then(): on the worker, once all is written. after(): on the UI thread, at the very end. decided: by
        you, so Elite doesn't close without having done it."""
        self._jobs.append((step, state, first, then, after, decided))
        self._next()

    def _next(self) -> None:
        if self._work is not None or not self._jobs:
            return
        at = 0
        if not self.b._known:                    # which modules are on goes into the shared setup: never a guess
            # To stop following needs none of that, and what was to be done before it is then for nothing.
            at = next((i for i, job in enumerate(self._jobs) if job[0] is self._stopped), -1)
        if at < 0:
            if not self._waits:
                self._waits = True
                self.b._when_known(self._known)
            return
        step, state, first, then, after, _decided = self._jobs.pop(at)

        def read():
            session = samefolder.Session(self.state_dir, state)
            if first is not None and session.state is not None:
                first(session)
            return session

        def write(session, save):
            session.close(save=save, elite=self.b._installed_version())
            if save and then is not None:
                then()
            if session.state is None:
                self._found = self._offers()

        def failed(err):
            if state is not None:                # a start: nothing follows, and what you were asked can be tried again
                samefolder.drop_state(self.state_dir)
                if self.info["mode"] == "asking":
                    self._asked, self._tried = samesetup.new_state(state["folder"], state["id"]), True
            self._ended(err)

        def stepped(session):
            if isinstance(session, BaseException):
                failed(session)
                return
            result, meant, told, self.own = None, self._meant, [], True
            try:
                if session.state is not None:
                    if self.b._glass_at_work():  # Elite closes, and the command doesn't end
                        raise TimeoutError("Everglass’s command is still at work.")
                    with self.b.at_once():
                        desk = self.desk(session.keep)
                        session.tell(self._turned)
                        result = step(session, desk)
                        told = list(self._turned)
            except Exception as err:  # noqa: BLE001 - said in the sheet
                log.exception("the shared setup")
                result = err
            finally:
                self.own = False
            error = result if isinstance(result, BaseException) else None

            def written(err):
                if err := error or err:          # nothing of it is saved, so the next look finds it all again
                    self._meant = True in (meant, self._meant) or meant | self._meant
                    failed(err)
                    return
                if told:
                    self._turned = [t for t in self._turned if t not in told]
                    samefolder.keep_turned(self.state_dir, self._turned)
                self._ended(None, session, result, after)
            self._work = _Work(lambda: write(session, error is None), written)
        # What Everglass's command writes is nobody's choice: each step comes after it.
        self._work = _Work(read, stepped, wait=lambda: self.b._glass_at_work() and not self._closing)

    def _ended(self, err, session=None, result=None, after=None) -> None:
        self._work = None
        if err is not None:
            log.warning("the shared setup: %s", err)
            self._say(busy=False, error=sentence(err))
        elif not self._closing:
            self._show(session, result)
            if after is not None:
                after()
        self._next()

    def _look(self, session, desk) -> dict:
        """What was changed here goes out, and what the others changed comes in, unless Elite closes."""
        meant, self._meant = self._meant, set()
        return samesetup.look(session.state, session.docs, desk, samefolder.now_ms(), meant=meant,
                              bring=not (self._closing or session.missing))

    def desk(self, keep=lambda: None) -> Desk:
        """keep(): called before anything is changed (samefolder.Session)."""
        b = self.b

        def status(mid):
            st = b._statuses.get(mid, {})
            # One that waits to take over from older extensions isn't here yet: off isn't what the person chose for it.
            return st.get("installed", False) and not st.get("offer"), st.get("on", False)

        def before_change():
            keep()
            if not b._demo and restorepoints.due_same(self.state_dir):
                b._keep_point("same", [])
        return Desk(b._models, b._values_soon, status=status, turn=b.setEnabled, written=b._written, before_change=before_change,
                    screens=bool(b._screens.connected))

    # ---------------------------------------------------------------- what you decide
    def suggest(self) -> None:
        """The sheet opened: folders to offer, or the newest state of things."""
        if self.on:
            self._run(self._look)
        elif self._asked is None:
            self.b._in_background(self._offers, lambda r: self._say(error="", suggestions=r if isinstance(r, list) else []))

    def _offers(self) -> list[dict]:
        return samewords.offers(samefolder.suggestions(self.home), self.home)

    def pick(self) -> None:
        def done(path, error):
            if error == NO_PORTAL and self.b._demo:
                path, error = str(self.home / "Nextcloud"), ""
            if error:
                self._say(error="Elite couldn’t open the file chooser." if error == NO_PORTAL else error)
            elif path:
                self.picked(path)
        self.b._file_chooser().folder("Pick a synced folder", done)

    def picked(self, path: str) -> None:
        def found():
            folder = samefolder.choose(path)
            docs, problems = samefolder.read_others(folder, "")
            if problems and not docs:
                # Starting here as if the folder were empty would make this computer's setup the newest for all.
                raise setupfile.SetupError(problems[0] if problems[0] != samefolder.UNREADABLE else
                                           "The setup in that folder can’t be read. Pick another folder, or remove the one "
                                           "named Elite there and start again.")
            return str(folder), docs, problems

        def done(result):
            if not self.b._known:                # the sheet says what would change: it can't yet
                self.b._when_known(lambda: done(result))
                return
            if isinstance(result, BaseException):
                self._say(busy=False, error=str(result) if isinstance(result, setupfile.SetupError) else sentence(result))
                return
            folder, docs, problems = result
            self._asked, self._tried = samesetup.new_state(folder), False
            if not docs:
                self.start("mine")               # the first computer here: its setup is the one they'll share
                return
            self._say(**samewords.words(self.b, self._asked, docs, problems, desk=self.desk()), mode="asking", busy=False)
        self._say(busy=True, error="")
        self.b._in_background(found, done)

    def start(self, keep: str) -> None:
        """Your answer: the setup of the others ("theirs") or of this computer ("mine") is the one they share."""
        state, self._asked = self._asked, None
        if state is None and self.info["mode"] != "asking":
            return
        lost, matched = self.info["why"] == "wiped", self.info["names"]
        self._say(busy=True, error="")
        if keep == "theirs" and not lost and not (state and self._tried):
            self.b._remember_setup()             # for Undo, before anything is changed

        def step(s, desk):
            out = samesetup.start(s.state, s.docs, desk, keep, samefolder.now_ms())
            if [setupfile.GLASS, samesetup.ON, False, True] in out["changes"] \
                    or (lost and keep == "theirs" and desk.on(setupfile.GLASS)):
                self.b.whole_glass_look()        # theirs, or the one that was lost, worked out for this desktop
            return out

        def after():
            if matched and not lost and self.info["mode"] == "on":
                self.b.sameStarted.emit(f"This computer now matches {matched}" if keep == "theirs" else
                                        f"This computer’s setup now goes to {matched}", keep == "theirs")
        self._run(step, state=state, then=lambda: self._units(True), after=after, decided=True)

    def cancel(self) -> None:
        """Another folder, or none: nothing was changed yet."""
        if self._asked is not None:
            self._asked = None
            self._say(**{**samewords.OFF, "suggestions": self.info["suggestions"]})

    def undo_start(self) -> None:
        """Undo for start("theirs"): this computer follows no longer, and its settings go back to what they were."""
        def after():
            if err := self.b.undoLoadSetup():
                self.b.problem.emit(err)
        self.stop(after=after)

    def answer(self, asked, yes: bool) -> None:
        """Changes with commands in them ("ask" of a card): use them here too, or leave this computer as it is."""
        def step(s, desk):
            samesetup.answer(s.state, asked, yes)
            return self._look(s, desk)
        if asked and all(any(a in h["ask"] for h in self.info["held"]) for a in asked):
            self._run(step, decided=True)

    def undo(self) -> None:
        def step(s, desk):
            out = samesetup.undo(s.state, s.docs, desk, samefolder.now_ms())
            self._switched(out["turned"])
            return out
        self._run(step, decided=True)

    def module(self, mid: str, same: bool) -> None:
        self._run(lambda s, desk: samesetup.set_apart(s.state, s.docs, desk, mid, not same, samefolder.now_ms()),
                  decided=True)

    def forget(self, other: str) -> None:
        def first(session):
            samefolder.forget(session.state, other)
            session.read()
        self._run(self._look, first=first, decided=True)

    def stop(self, after=None) -> None:
        """This computer follows no longer. Its settings stay as they are, and the others go on."""
        self._run(self._stopped, first=lambda s: s.stop(), then=lambda: self._units(False), after=after)

    @staticmethod
    def _stopped(_session, _desk) -> None:
        """stop()'s step: never called, because a computer that follows no longer has nothing to look at."""

    def _units(self, on: bool) -> None:
        if not self.b._demo:
            samefolder.units(on)

    # ---------------------------------------------------------------- what the screens show
    def _say(self, **new) -> None:
        info = {**self.info, **new}
        if info != self.info and not self._closing:
            self.info = info
            self.b.sameChanged.emit()

    def _show(self, session, result) -> None:
        state = session.state
        self._watch(state["folder"] if state else "")
        if state is None:
            self._turned = []
            self._say(**{**samewords.OFF, "suggestions": self._found})
            return
        self._say(**samewords.words(self.b, state, session.docs, session.problems, held=result["held"], desk=self.desk()),
                  mode="asking" if state["ask"] else "on", missing=session.missing, busy=False, error="")
        if result["changes"] and result["from"]:
            # What came in close together has one Undo, so the toast names all of it.
            last = state["last"] or result
            self.b.sameArrived.emit(samewords.arrived(self.b, last["changes"], samewords.who(last["from"], session.docs)),
                                    state["last"] is not None)
        for err in result["errors"]:
            self.b.problem.emit(err)
