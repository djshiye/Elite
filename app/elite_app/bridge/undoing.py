"""The app's side of undoing a module's update (elite.undo does it): what can be undone for each module, the one
change under way, and how it went.

A look waits for the package manager, a change for the password dialog as well, so both run on a worker. As the app
starts, what Elite wrote down itself comes first: the page that a notification opens offers the version before right
away. What the package manager says of it takes its place a moment later.

The change is told the two versions that the question named, and does that or nothing. If something else was installed
in between, the question is asked anew. Only the change itself decides whether it worked: a look or a restore point
that fails afterwards doesn't.
"""

from __future__ import annotations

import logging
import math
import time

from gi.repository import GLib

from . import setupfile
from .modules import normalize_version, sentence

log = logging.getLogger("elite.undo")

STALE_S = 60            # Updates was opened: look again when the last look is older than this
# title and text: how it went, or (asked anew) why nothing was done. again: trying it again makes sense. login: GNOME
# starts the other version at the next login. note: something that didn't work beside it.
NOTHING = {"id": "", "newest": False, "title": "", "text": "", "detail": "", "again": False, "login": False, "note": ""}


class Undoing:
    def __init__(self, bridge):
        self.b = bridge
        self.facts: dict[str, dict] = {}    # {module id: what can be undone}, see _facts
        self.phase = ""                     # "" (the question), working, done, failed
        self.result = dict(NOTHING)
        self._seen = True                   # false: its sheet was closed while it was at work
        self._closing = False               # and so was the window
        self._waits: set[str] = set()       # changed here, and GNOME still runs the version from before
        self._looked_at = -math.inf
        self._turn = 0                      # looks and changes so far

    # ---------------------------------------------------------------- what can be undone
    def begin(self) -> None:
        """The app is up."""
        self._looked_at = time.monotonic()
        self._ask(self.look, quick=True)

    def look(self) -> None:
        self._looked_at = time.monotonic()
        self._ask()

    def look_if_stale(self) -> None:
        """An update from outside, such as dnf upgrade, may have come since."""
        if time.monotonic() - self._looked_at > STALE_S:
            self.look()

    def _ask(self, then=None, **how) -> None:
        if not hasattr(self.b.shell, "undo_list"):
            return
        self._turn += 1
        turn = self._turn

        def done(found):
            if isinstance(found, BaseException):
                log.warning("couldn't look at the modules' versions: %s", found)
            elif self.phase != "working" and turn == self._turn:            # else it is from before a change, or the next look
                self._take({u["id"]: self._facts(u) for u in found if u["id"] in self.b._by_id})
            if then:
                then()
        self.b._in_background(lambda: self.b.shell.undo_list(**how), done)

    def _take(self, facts: dict[str, dict]) -> None:
        if facts != self.facts:
            self.facts = facts
            self.b._undo_note()

    def _facts(self, u: dict) -> dict:
        def named(version):
            return normalize_version(version) if version else ""
        return {"now": u["now"], "target": u["target"], "installed": named(u["installed"]), "backTo": named(u["back_to"]),
                "canGoBack": bool(u["target"]), "from": named(u["updated_from"]), "when": self.day(u["updated_at"]),
                "recent": bool(u["recent"]), "skipping": bool(u["skipping"]), "skips": named(u["skips"]),
                "newer": named(u["newer"]), "password": bool(u["password"]), "waits": u["id"] in self._waits}

    def day(self, text: str) -> str:
        """The day of a moment in words: "today", "yesterday", "on 9 December"."""
        dt = setupfile.saved_at(text or "")
        return self.b.when(int(dt.timestamp())).split(" at ")[0] if dt else ""

    # ---------------------------------------------------------------- the change
    def start(self, mid: str, newest: bool, now: str, target: str) -> None:
        """Back to the version before the module's last update, or (newest) on to the newest one again. now and target:
        the installed version and the one to go back to, as the question named them (facts)."""
        if self.phase == "working" or mid not in self.b._by_id:
            return
        name = self.b._module_name(mid)
        self.phase, self._seen, self.result = "working", True, dict(NOTHING, id=mid, newest=newest)
        self.b._undo_note()
        # Its settings stay. A restore point costs nothing and is there if they don't; one is only kept once
        # something was changed, or a few cancelled tries would push out the others.
        version = self.facts.get(mid, {}).get("installed")
        keep = (lambda: "") if newest else self.b._point("back", [f"{name} {version}" if version else f"the update of {name}"])

        def work():
            answer = self.b.shell.undo_apply(mid, newest, now, target)
            try:
                found = self.b.shell.undo_list(quick=True, only=mid)
            except Exception as err:  # noqa: BLE001 - what was done is done
                log.warning("couldn't look at %s after the change: %s", mid, err)
                found = None
            return answer, found

        def done(result):
            self._turn += 1
            couldnt = f"{name} couldn’t be updated" if newest else f"{name} couldn’t go back"
            if isinstance(result, BaseException):
                self._end("failed", title=couldnt, text=sentence(result), detail=str(getattr(result, "detail", "") or ""),
                          again=True)
                return
            answer, found = result
            how = answer["outcome"]
            if how == "done":
                (self._waits.add if answer["login"] else self._waits.discard)(mid)
            if found is not None:
                self.facts = {**{k: u for k, u in self.facts.items() if k != mid}, **{u["id"]: self._facts(u) for u in found}}
            if how == "done":
                self._end("done", title=answer["title"], text=answer["text"], login=answer["login"], note=keep())
            elif how == "declined":         # back to the question, as if nothing had been pressed
                self._end("", text="" if self._seen else answer["text"])
            else:                           # "changed": the question again, or why there is none any more
                u = self.facts.get(mid, {})
                self._end("" if u.get("skipping" if newest else "canGoBack") else "failed", title=couldnt, text=answer["text"])
        self.b._in_background(work, done)

    def _end(self, phase: str, **said) -> None:
        """How it went: said by the sheet, by a line if that was closed meanwhile, by a notification if the window was."""
        self.phase, self.result = phase, {**self.result, **said}
        r = self.result
        if self._closing:
            if r["title"]:
                self.b.shell.undo_tell(r["id"], r["title"], r["text"])
        elif not self._seen:
            line = f"{r['title']}. {r['text']}" if r["title"] else r["text"]
            (self.b.message if phase == "done" else self.b.problem).emit(line)
            if r["note"]:
                self.b.problem.emit(r["note"])
            self.phase, self.result = "", dict(NOTHING)
        self.b._look_at_modules(changed=True)
        self.b._undo_note()
        if not self._closing:
            self.look()

    def see(self, seen: bool) -> None:
        """The sheet opened (True) or closed. Closing it doesn't stop a package manager at work: how that went is then
        said in a line."""
        if self.phase == "working":
            self._seen = seen
        elif not seen and self.result["id"]:
            self.phase, self.result = "", dict(NOTHING)
            self.b._undo_note()

    def finish(self) -> None:
        """The window is gone. A change under way goes on, its password dialog too, and a notification says how it went."""
        self._closing = True
        while self.phase == "working":
            GLib.MainContext.default().iteration(True)
