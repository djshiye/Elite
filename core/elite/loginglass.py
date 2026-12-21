"""The glass login screen: it works out of the box, and Elite says so when it is off.

A first install of Elite turns it on as root, with nothing to click (packaging/login-glass-first-install.sh).
After that Elite speaks up in three cases, each once, with a notification at login and a card in the app
that turns the glass on in one click (`due`):

* Fedora Glass's safety check turned it off (the login screen crashed, say). It never comes back by itself:
  the person decides. That check can't tell a crash from a power button held down.
* Switching to Elite on Arch turned it off (`pending`, below).
* It is off here and Elite never asked: PCs that had Elite before it was on out of the box.

The switch to Elite on Arch Linux
---------------------------------

On Arch, pacman removes the standalone fedora-glass package before Elite goes in (Elite replaces
it), and that package's removal script turns Fedora Glass's glass login screen off: it can't know
that Fedora Glass stays, inside Elite. Nothing records whether it was on. Fedora and Ubuntu keep it
on through the switch: there, Elite's files land before the old package's removal script runs, so
the guard Elite 0.1 put in front of Fedora Glass's helpers skipped the undo. They have no
pacman log either, so nothing here ever fires on them.

So when pacman's log shows that the transaction which installed Elite also removed fedora-glass,
and Fedora Glass's helper says the glass login screen is off and can be turned on, Elite says so
once: a notification at login (from `elite setup`) and a card in the app, until the person answers
it. Turning it on runs Fedora Glass's own code (glass_login_on.py): the same look, copy of the
wallpaper, password prompt and trial as Fedora Glass's own button, in one click.

Everything here reads only what any user may read: pacman's log and package list, and the helper's
`status`. The answer is kept in state.json (login_glass), so a person who turns the glass off on
purpose later is never asked again.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import stat
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .state import State, now_iso

PACMAN_LOG = Path("/var/log/pacman.log")
PACMAN_DB = Path("/var/lib/pacman/local")
HELPER = Path("/usr/libexec/fedora-glass-login")       # Fedora Glass's root helper; `status` needs no root
FEDORA_GLASS_CODE = Path("/usr/share/fedora-glass")
FEDORA_GLASS = Path("/usr/bin/fedora-glass")
TURN_ON = Path(__file__).resolve().with_name("glass_login_on.py")
PYTHON = "/usr/bin/python3"
PACKAGE = "elite"
STANDALONE = "fedora-glass"         # the package whose removal turns the glass login screen off
LOG_TAIL = 32 << 20                 # bytes: of a longer log only the end is read (Elite's install is recent)
SWITCH_WINDOW = timedelta(days=1)   # fedora-glass removed by hand this shortly before Elite went in: a switch
STATUS_TIMEOUT = 10                 # s: the helper's status answers at once
TURN_ON_TIMEOUT = 30 * 60 + 60      # s: the password prompt waits for the person (glass_login_on.WAIT)
ON = ("trial", "on", "behind")      # Fedora Glass's states in which the glass is on
NOTE_ID = "login-glass"

TITLE = "Turn the glass login screen back on?"
WHY = "If you had it on, switching to Elite turned it off."
STOPPED_TITLE = "The glass login screen turned itself off"
STOPPED_WHY = {                     # by Fedora Glass's own word for the reason
    "crash": "The login screen stopped before it was ready, or the PC was powered off while it started.",
    "no-login": "Nobody logged in through it after it was turned on.",
    "silent": "The login screen didn’t show it the last few times.",
    "error": "Something went wrong with it when the PC started.",
}
OWN_CHOICE = ("kernel-arg",)        # switched off by hand as the PC started
OFFER_TITLE = "Turn on the glass login screen?"
OFFER_WHY = "It matches your lock screen, and it stays on through updates."
OPEN_IN_FEDORA_GLASS = "In Fedora Glass, open the Lock page and click Turn on glass login screen."


# -- what pacman did ---------------------------------------------------------------------------------------

def _when(stamp: str) -> datetime | None:
    """A time as pacman writes it in its log (pacman 5.1 and later; older ones without a zone)."""
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M"):
        with contextlib.suppress(ValueError):
            return datetime.strptime(stamp, fmt)
    return None


def _soon_before(earlier: str, later: str) -> bool:
    a, b = _when(earlier), _when(later)
    if a is None or b is None or (a.tzinfo is None) != (b.tzinfo is None):
        return False
    return timedelta(0) <= b - a <= SWITCH_WINDOW


def last_switch(log: Path | None = None) -> str | None:
    """When pacman last installed Elite, if that swapped out the standalone fedora-glass package: the
    time of Elite's install, as pacman wrote it. None otherwise, or when there is no log.

    A swap is fedora-glass removed in the same transaction (pacman -Syu, or a yes to pacman's conflict
    question), or removed by hand shortly before (a no to that question, then pacman -R fedora-glass)."""
    try:
        with (log or PACMAN_LOG).open("rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            if size > LOG_TAIL:
                fh.seek(size - LOG_TAIL)
                fh.readline()                       # the rest of a cut line
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    found = None
    removed_at = None                               # fedora-glass's last removal before this transaction
    txn = None                                      # the transaction being read

    def close(t: dict) -> None:
        nonlocal found, removed_at
        if t["elite"]:
            swapped = t["removed"] or (removed_at is not None and _soon_before(removed_at, t["when"]))
            found = t["when"] if swapped else None
        if t["removed"]:
            removed_at = t["when"]
        elif t["back"] or t["gone"]:                # fedora-glass is back, or that Elite is gone again
            removed_at = None

    for line in text.splitlines():
        when, sep, what = line.partition("] [ALPM] ")
        if not sep or not when.startswith("["):
            continue
        if what == "transaction started" or txn is None:    # or the part read starts inside one
            txn = {"when": when[1:], "removed": False, "back": False, "elite": False, "gone": False}
            if what == "transaction started":
                continue
        words = what.split(" ", 2)
        if len(words) == 3 and words[1] == STANDALONE:
            txn["removed" if words[0] == "removed" else "back"] = True
        elif len(words) == 3 and words[1] == PACKAGE and words[0] in ("installed", "removed"):
            txn["elite" if words[0] == "installed" else "gone"] = True
        elif words[0] == "transaction":             # completed, failed or interrupted
            close(txn)
            txn = None
    if txn is not None:                             # the log ends inside it (still running)
        close(txn)
    return found


def _install_key(db: Path | None = None) -> str | None:
    """Elite's install date in pacman's own package list (it changes with each install or update), or
    None when pacman didn't install Elite: not Arch, or Elite from somewhere else."""
    try:
        entries = sorted((db or PACMAN_DB).glob(PACKAGE + "-*"))
    except OSError:
        return None
    for d in entries:
        try:
            with (d / "desc").open("rb") as fh:
                desc = fh.read(65536).decode("utf-8", "replace")
        except OSError:
            continue
        fields = {}
        for block in desc.split("\n\n"):
            key, _, value = block.strip().partition("\n")
            fields[key] = value.strip()
        if fields.get("%NAME%") == PACKAGE:
            return fields.get("%INSTALLDATE%") or fields.get("%VERSION%") or d.name
    return None


# -- what Fedora Glass says ----------------------------------------------------------------------------------

def _root_owned(path: Path) -> bool:
    """Only a helper that root owns and nobody else can change is run (as Fedora Glass's app does)."""
    try:
        st = path.stat()
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022


def helper_status(helper: Path | None = None) -> dict | None:
    """The glass login screen as Fedora Glass's helper sees it, checked: {state, available, leaving,
    stopped}. None when there is no such helper here, or no answer from it."""
    helper = helper or HELPER
    if not _root_owned(helper):
        return None
    try:
        out = subprocess.run([str(helper), "status"], stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=STATUS_TIMEOUT, check=False)
        s = json.loads(out.stdout[:65536]) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not (isinstance(s, dict) and s.get("state") in ("off", "trial", "on")
            and isinstance(s.get("available"), bool) and isinstance(s.get("leaving", False), bool)):
        return None
    stopped = s.get("stopped")
    return {"state": s["state"], "available": s["available"], "leaving": s.get("leaving", False),
            "stopped": stopped if isinstance(stopped, str) else ""}


# -- the reminder ------------------------------------------------------------------------------------------------

@dataclass
class Reminder:
    switched_at: str        # when pacman swapped the fedora-glass package for Elite ("" in the other cases)
    notified: bool          # the login notification went out already
    kind: str = "switched"  # switched, stopped (its safety check turned it off) or offer (never asked)
    title: str = TITLE
    why: str = WHY

    def to_dict(self) -> dict:
        return {"switched_at": self.switched_at, "notified": self.notified, "kind": self.kind,
                "title": self.title, "why": self.why}


def pending(*, state_path: Path | None = None, log: Path | None = None, db: Path | None = None,
            status=None) -> Reminder | None:
    """The reminder while it is due: pacman swapped the fedora-glass package for Elite, the glass
    login screen is off and can be turned on here, and the person hasn't answered yet.

    The log is read once per install or update of Elite. Finding the glass on (turned on in Fedora
    Glass, say) counts as an answer: a person who turns it off later on purpose is never asked."""
    key = _install_key(db)
    if key is None:
        return None
    with State.locked(state_path) as st:
        rec = st.login_glass
        if rec.get("key") != key:
            switched = last_switch(log)
            if "switched" in rec and switched != rec["switched"]:
                rec.clear()                         # another switch (or none): a new question
            rec["switched"] = switched
            rec["key"] = key
        if not rec.get("switched") or rec.get("done"):
            return None
        reminder = Reminder(rec["switched"], bool(rec.get("notified")))
    s = (status or helper_status)()
    if s is None or not s["available"] or s["leaving"] or s["stopped"]:
        return None                                 # nothing to offer here (Fedora Glass's app says why)
    if s["state"] != "off":
        _answer("found-on", state_path)
        return None
    return reminder


def due(*, state_path: Path | None = None, status=None, **kw) -> Reminder | None:
    """What to say about the glass login screen now, if anything (see the top of this file)."""
    s = (status or helper_status)()
    if s is None:
        return None
    switched = pending(state_path=state_path, status=lambda: s, **kw)
    if s["state"] == "off" and (not s["available"] or s["leaving"]):
        return None
    with State.locked(state_path) as st:
        rec = st.login_glass
        if s["state"] != "off":
            rec.pop("stopped", None)                # on (again): the next stop is a new one
            rec["offer"] = {"done": "found-on"}
            return None
        if s["stopped"]:
            said = rec.get("stopped")
            if not isinstance(said, dict) or said.get("reason") != s["stopped"]:
                said = rec["stopped"] = {"reason": s["stopped"]}
            if said.get("done") or s["stopped"] in OWN_CHOICE:
                return None
            why = STOPPED_WHY.get(s["stopped"], STOPPED_WHY["error"])
            return Reminder("", bool(said.get("notified")), "stopped", STOPPED_TITLE, why)
        if switched is not None:
            return switched
        offer = rec.get("offer")
        offer = offer if isinstance(offer, dict) else {}
        if offer.get("done") or rec.get("done"):
            return None
        return Reminder("", bool(offer.get("notified")), "offer", OFFER_TITLE, OFFER_WHY)


def _answer(how: str, state_path: Path | None) -> None:
    """The person's answer, to whichever of the three it was."""
    with State.locked(state_path) as st:
        rec = st.login_glass
        rec["done"] = how
        rec["done_at"] = now_iso()
        rec["offer"] = {"done": how}
        if how != "dismissed":
            rec.pop("stopped", None)
        elif isinstance(rec.get("stopped"), dict):
            rec["stopped"]["done"] = how


def dismiss(*, state_path: Path | None = None) -> None:
    """The person said no thanks: the reminder never shows again."""
    _answer("dismissed", state_path)


def notify(*, state_path: Path | None = None, send=None, **kw) -> bool:
    """At login (`elite setup`): the notification, once. Clicking it opens the Elite app, which shows
    the reminder with its Turn On button. If it can't be shown, the next login tries again."""
    r = due(state_path=state_path, **kw)
    if r is None or r.notified:
        return False
    if send is None:
        from .takeover import _send_notification

        def send(title, body):
            return _send_notification(title, body, NOTE_ID)
    if not send(r.title, r.why):
        return False
    with State.locked(state_path) as st:
        rec = st.login_glass if r.kind == "switched" else st.login_glass.setdefault(r.kind, {})
        rec["notified"] = now_iso()
    return True


# -- turning it on ------------------------------------------------------------------------------------------------

@dataclass
class TurnOnResult:
    ok: bool                # the glass login screen is on (on trial until the person logs in once)
    state: str              # Fedora Glass's own word for it: trial, on, off, stopped, unavailable, ...
    message: str            # Fedora Glass's own sentence about what happened, or Elite's
    fallback: bool = False  # Fedora Glass's code couldn't run from here: open its app instead
    failed: bool = False    # it went wrong (a password prompt that was closed doesn't count)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "state": self.state, "message": self.message, "fallback": self.fallback,
                "failed": self.failed}


def _last_json(out: bytes) -> dict | None:
    for line in reversed(out.decode("utf-8", "replace").splitlines()):
        with contextlib.suppress(ValueError):
            obj = json.loads(line)
            if isinstance(obj, dict):
                return obj
    return None


def turn_on(*, state_path: Path | None = None, code: Path | None = None, python: str | None = None,
            timeout: float = TURN_ON_TIMEOUT) -> TurnOnResult:
    """Turn the glass login screen on with Fedora Glass's own code (glass_login_on.py), as the person.
    Waits for the password prompt to be answered, so call it off the UI thread."""
    cmd = [python or PYTHON, "-I", "-B", str(TURN_ON), str(code or FEDORA_GLASS_CODE)]
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return TurnOnResult(False, "", "Fedora Glass couldn't do it from here. " + OPEN_IN_FEDORA_GLASS, True, True)
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.send_signal(signal.SIGTERM)
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.communicate(timeout=5)
        if p.poll() is None:
            p.kill()
            p.communicate()
        return TurnOnResult(False, "", "Nothing was changed: nobody answered the password prompt.")
    # Its answer counts, not how it ended: it leaves right after giving one (see glass_login_on.py).
    answer = _last_json(out)
    if answer is None or "error" in answer or not isinstance(answer.get("ran"), bool):
        return TurnOnResult(False, "", "Fedora Glass couldn't do it from here. " + OPEN_IN_FEDORA_GLASS, True, True)
    ran = answer["ran"]
    state = str(answer.get("state") or "")
    note = str(answer.get("note") or "")
    if state in ON:
        _answer("turned-on" if ran else "found-on", state_path)
        if not ran:
            note = "The glass login screen is already on."
        return TurnOnResult(True, state, note or "The glass login screen is on.")
    return TurnOnResult(False, state, note or "The glass login screen was not turned on.",
                        failed=not ran or bool(answer.get("failed")))


def open_fedora_glass() -> None:
    """Fedora Glass's own app on its Lock page, where its Turn on glass login screen button is."""
    from gi.repository import Gio
    app = Gio.AppInfo.create_from_commandline(f"{FEDORA_GLASS} gui --page lock", "Fedora Glass",
                                              Gio.AppInfoCreateFlags.NONE)
    app.launch([], None)
