"""The folder that keeps your computers the same: picking it, the files in it, and what this computer remembers.

What comes in and what goes out is decided in samesetup.py. Here:

* `choose` checks the folder you picked and makes one named Elite in it. Elite sends nothing anywhere itself: the
  folder, what syncs it and who can write to it are yours.
* `Session` is one look at the folder, alone: a lock keeps the app and the step below from looking at the same time.
* ``elite-app --same-setup`` is that step, while the app is closed. systemd runs it when the folder changes
  (elite-same-setup.path), and at login and every half hour (elite-same-setup.timer) for what you changed in a
  module's own settings. Both units rest while this computer follows no folder.

Every file read here is untrusted data: never through a link, never a pipe, size-capped. No Qt.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import secrets
import stat
import time
from pathlib import Path

from . import restorepoints, samesetup, setupfile

log = logging.getLogger("elite.same")

FILE = re.compile(r"^elite-([0-9a-f]{12})\.json$")
UNNAMED = re.compile(r"^(fedora|ubuntu|archlinux|localhost.*)$")
MACHINE, CHASSIS = Path("/etc/machine-info"), Path("/sys/class/dmi/id/chassis_type")
SUBFOLDER = "Elite"
STATE = "same-setup.json"
LINK = "same-setup"             # beside it: a link to the folder, for elite-same-setup.path to watch
TURNED = "same-setup-turned.json"    # the modules you switched, until STATE has them too
LOCK = "same-setup.lock"
UNITS = ("elite-same-setup.path", "elite-same-setup.timer")
MAX_COMPUTERS = 32
FILE_BYTES = 512 * 1024         # one computer's: one that states every setting there is has 60 kB
ALL_BYTES = 4 * 1024 * 1024     # all of them together: reading a file takes 25 times its size in memory
STATE_BYTES = 16 * 1024 * 1024  # this computer's own: whatever it took in can be read again
JUST_NOW_MS = 60_000
LOCK_WAIT_S = 20
QUIET_S = 2                     # a sync app often brings several files: look once they are all here
UNREADABLE = "One computer’s file can’t be read, so it is left out."


def now_ms() -> int:
    return int(time.time() * 1000)


def file_name(own_id: str) -> str:
    return f"elite-{own_id}.json"


def computer_name() -> str:
    """This computer's name as GNOME's settings show it, else its host name. The name a distribution gives every
    computer says nothing by itself: "fedora laptop"."""
    try:
        for line in MACHINE.read_text(encoding="utf-8").splitlines():
            if line.startswith("PRETTY_HOSTNAME="):
                if name := setupfile._text(line.partition("=")[2].strip().strip("\"'"), 64).strip():
                    return name
    except (OSError, ValueError):
        pass
    name = setupfile._text(os.uname().nodename.partition(".")[0], 64)
    return f"{name} {kind}" if UNNAMED.match(name) and (kind := _chassis()) else name


def _chassis() -> str:
    try:
        n = int(CHASSIS.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return ""
    return "laptop" if n in (8, 9, 10, 14, 31, 32) else "desktop" if n in (3, 4, 5, 6, 7, 13, 15, 16, 35) else ""


# ---------------------------------------------------------------- picking the folder
def choose(picked: str) -> Path:
    """The folder Elite uses in the one you picked: that one when Elite's files are in it, else one named Elite in it.
    Checks that files can be kept there. Raises SetupError with a sentence."""
    try:
        folder = Path(os.path.realpath(picked, strict=True))
        if folder.name != SUBFOLDER and not any(FILE.match(n) for n in os.listdir(folder)):
            folder = folder / SUBFOLDER
            folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or not folder.is_dir():
            raise setupfile.SetupError("Something named Elite is in the way in that folder. Pick another one.")
        around = folder.parent.stat().st_mode    # in a folder like /tmp nobody can put another one in its place
        if folder.stat().st_mode & stat.S_IWOTH or (around & stat.S_IWOTH and not around & stat.S_ISVTX):
            raise setupfile.SetupError("Anyone on this computer can change files in that folder. Pick one that only you can write to.")
        # Some places take a file but show it under another name (a cloud drive opened in Files).
        probe = folder / f".elite-{secrets.token_hex(6)}.tmp"
        restorepoints.write(probe, {}, 0o600)
        try:
            if probe.name not in os.listdir(folder):
                raise setupfile.SetupError("Files don’t keep their names in that folder, so Elite can’t use it. Pick one on "
                                           "this computer that a sync app keeps the same.")
        finally:
            probe.unlink(missing_ok=True)
    except OSError as err:
        log.info("%s can't be used: %s", picked, err)
        raise setupfile.SetupError("Elite can’t keep files in that folder. Pick another one.") from None
    return folder


def suggestions(home: Path | None = None) -> list[dict]:
    """Folders in your home folder that a sync app keeps, to offer first: [{"name", "path"}]."""
    home, out = home or Path.home(), []
    for name, folder in (("Nextcloud", "Nextcloud"), ("ownCloud", "ownCloud"), ("Dropbox", "Dropbox"), ("OneDrive", "OneDrive")):
        if (home / folder).is_dir() and os.access(home / folder, os.W_OK):
            out.append({"name": name, "path": str(home / folder)})
    try:
        # Syncthing marks each folder it keeps.
        out += [{"name": f"{p.name} (Syncthing)", "path": str(p)} for p in sorted(home.iterdir())
                if not p.name.startswith(".") and (p / ".stfolder").exists() and str(p) not in {o["path"] for o in out}]
    except OSError:
        pass
    return out[:3]


# ---------------------------------------------------------------- the files in it
def _read(path: Path, limit: int = FILE_BYTES) -> bytes:
    """What is in a file, or a little more than `limit`. Never through a link, nor from a pipe or a folder."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"{path.name} isn't a file")
        with os.fdopen(fd, "rb", closefd=False) as f:
            return f.read(limit + 1)
    finally:
        os.close(fd)


def read_others(folder: Path, own_id: str) -> tuple[list[dict], list[str]]:
    """The other computers' files, and a sentence for each that can't be used. Raises OSError without the folder."""
    docs, problems, now, room = [], [], now_ms(), ALL_BYTES
    for name in sorted(n for n in os.listdir(folder) if FILE.match(n) and n != file_name(own_id))[:MAX_COMPUTERS]:
        try:
            data = _read(folder / name)
            room -= len(data)
            doc = samesetup.parse(data, limit=FILE_BYTES if room >= 0 else 0)
            if file_name(doc["id"]) != name:
                raise setupfile.SetupError("That setup file is a copy of another one.")
            if samesetup.out_of_time(doc["entries"], now):
                raise samesetup.Reason(f"The dates on this computer and on {doc['computer'] or 'another one'} are more than "
                                       "a year apart. Set the wrong one right, and they go on.")
            docs.append(doc)
        except Exception as err:  # noqa: BLE001 - whatever is in it: the other files still count
            log.info("%s is left out: %s", name, err)
            problems.append(str(err) if isinstance(err, samesetup.Reason) else UNREADABLE)
    return docs, list(dict.fromkeys(problems))


def to_send(state: dict, *, computer: str, elite: str) -> dict | None:
    """What this computer's file has to say now, or None when it says that already: every write is one more for the sync
    app. When someone else wrote it since (`sent`), another computer has the same id: a home folder that was copied
    over. This one then takes a new id and leaves the file to it."""
    try:
        there = samesetup.parse(_read(Path(state["folder"]) / file_name(state["id"])))
    except (OSError, setupfile.SetupError):
        there = None
    if there and there["at"] != state["sent"] and (there["computer"] != computer or any(
            samesetup.is_newer(e, state["mine"].get(where)) for where, e in there["entries"].items())):
        log.warning("another computer uses this one's file: taking a new id")
        state["id"], there = samesetup.new_id(), None
    says = {"entries": state["mine"], "group": state["group"], "computer": computer, "elite": elite}
    if there and all(there[k] == v for k, v in says.items()):
        return None
    state["sent"] = max(now_ms(), state["sent"] + 1)
    return samesetup.build(state["id"], state["mine"], group=state["group"], computer=computer, elite=elite, at=state["sent"])


def forget(state: dict, other_id: str) -> None:
    """Take a computer you no longer use out of the folder. One that still runs Elite writes its file again."""
    if samesetup.ID.match(other_id) and other_id != state["id"]:
        (Path(state["folder"]) / file_name(other_id)).unlink(missing_ok=True)


# ---------------------------------------------------------------- what this computer remembers
def load_state(state_dir: Path) -> dict | None:
    """samesetup.new_state's dictionary as it was kept, or None when this computer follows no folder."""
    try:
        raw = json.loads(_read(state_dir / STATE, STATE_BYTES))
        own, taking = (samesetup.parse(json.dumps(raw[k]).encode(), limit=STATE_BYTES) for k in ("own", "taking"))
        if not isinstance(raw["folder"], str) or not os.path.isabs(raw["folder"]):
            raise ValueError("no folder in it")
        state = samesetup.new_state(raw["folder"], own["id"])
        state.update(mine=own["entries"], taking=taking["entries"], group=own["group"], sent=own["at"],
                     others=[{"id": i, "computer": name, "at": at, "group": tuple(group)} for i, name, at, group in raw["others"]],
                     last=raw["last"], ask=str(raw["ask"]), apart={setupfile.new_name(m, "")[0] for m in raw["apart"]},
                     **{k: {tuple(v) for v in raw[k]} for k in ("yes", "no", "kept")},
                     **{k: {(mid, key): v for mid, key, v in raw[k]} for k in ("raw", "left")})
        for where in samesetup.out_of_time(state["mine"], now_ms()):
            del state["mine"][where]             # the clock here was wrong: changed now, then
        return state
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as err:
        log.warning("what this computer remembers of the shared setup can't be read: %s", err)
        return None


def load_turned(state_dir: Path) -> list[dict]:
    """The modules you switched in Elite that STATE doesn't have yet, as keep_turned was given them."""
    try:
        return [{"id": str(t["id"]), "on": t["on"] is True, "at": int(t["at"]), "left": {(mid, key): v for mid, key, v in t["left"]}}
                for t in json.loads(_read(state_dir / TURNED))]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as err:
        log.warning("the modules you switched last can't be read: %s", err)
        return []


def keep_turned(state_dir: Path, turned: list[dict]) -> None:
    """Write down, at once, the modules you switched in Elite: [{"id", "on", "at": when, "left": as in samesetup.turned}].
    A setting that you changed shows by itself at the next look, but not a switch: GNOME may have turned the module off.
    So it mustn't get lost when a look can't be saved, or when Elite ends before the folder has answered. Called on the
    UI thread, so it doesn't wait until the disk has it."""
    try:
        if turned:
            tmp, doc = state_dir / f".{TURNED}.tmp", [{**t, "left": [[*where, v] for where, v in t["left"].items()]} for t in turned]
            tmp.write_text(json.dumps(doc), encoding="utf-8")
            tmp.replace(state_dir / TURNED)
        else:
            (state_dir / TURNED).unlink(missing_ok=True)
    except OSError as err:
        log.warning("the module you switched can't be written down: %s", err)


def _saved(state: dict) -> dict:
    return {"folder": state["folder"], "last": state["last"], "ask": state["ask"],
            "others": [[o["id"], o["computer"], o["at"], list(o["group"])] for o in state["others"]],
            **{k: sorted(state[k]) for k in ("yes", "no", "kept", "apart")},
            **{k: [[*where, v] for where, v in sorted(state[k].items())] for k in ("raw", "left")},
            "own": samesetup.build(state["id"], state["mine"], group=state["group"], at=state["sent"]),
            "taking": samesetup.build(state["id"], state["taking"])}


def drop_state(state_dir: Path) -> None:
    for name in (LINK, STATE, TURNED):
        (state_dir / name).unlink(missing_ok=True)


def _link(state_dir: Path, folder: str) -> None:
    tmp = state_dir / f".{LINK}.{os.getpid()}.tmp"
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(folder)
    os.replace(tmp, state_dir / LINK)


class Session:
    """One look at the folder, alone. state: for a computer that starts to follow now; else what this one remembers,
    None when it follows no folder. Then docs, problems, and missing: the folder isn't there now. Use it, change
    `state`, call keep() before anything on this computer is changed, then close(save=True)."""

    def __init__(self, state_dir: Path, state: dict | None = None):
        self.state_dir, self.docs, self.problems, self.missing, self.mark = state_dir, [], [], False, ()
        state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = os.open(state_dir / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            self._wait()
            self.state = state or load_state(state_dir)
            self._was = json.dumps(_saved(self.state)) if self.state is not None and state is None else ""
            if self.state is not None:
                self.read()
        except BaseException:
            os.close(self._lock)
            raise

    def _wait(self) -> None:
        end = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() > end:
                    raise TimeoutError("Elite is still busy with your other computers’ changes.") from None
                time.sleep(0.05)

    def read(self) -> None:
        folder = Path(self.state["folder"])
        try:
            self.mark = _mark(folder)
            self.docs, self.problems = read_others(folder, self.state["id"])
            self.state["others"] = [{k: d[k] for k in ("id", "computer", "at", "group")} for d in self.docs]
            self.missing = False
        except OSError as err:
            log.info("the folder isn't there: %s", err)
            self.docs, self.problems, self.missing, self.mark = [], [], True, ()

    def tell(self, turned: list[dict]) -> None:
        """The modules you switched in Elite, before anything else is done with `state`. One from just now is the latest
        there is; one that was left over counts from when it was, and another computer may have switched it since."""
        for t in turned:
            fresh = 0 <= now_ms() - t["at"] < JUST_NOW_MS
            samesetup.turned(self.state, self.docs if fresh else [], t["id"], t["on"], now_ms() if fresh else t["at"], t["left"])

    def moved(self) -> bool:
        """Whether something else arrived in the folder since it was read."""
        try:
            return _mark(Path(self.state["folder"]), but=file_name(self.state["id"])) != tuple(
                m for m in self.mark if m[0] != file_name(self.state["id"]))
        except OSError:
            return False

    def keep(self) -> None:
        """Write down what this computer remembers: `taking` too, so that a change which comes in now never passes for
        one that was made here, should Elite end half-way."""
        doc = _saved(self.state)
        if (text := json.dumps(doc)) != self._was:
            restorepoints.write(self.state_dir / STATE, doc, 0o600)
            if not self._was:
                _link(self.state_dir, self.state["folder"])
            self._was = text

    def close(self, *, save: bool, elite: str = "") -> None:
        """What this computer remembers first, then what it says to the others: never something it then forgets."""
        try:
            if save and self.state is not None:
                doc = None
                if not self.missing and not self.state["ask"]:
                    doc = to_send(self.state, computer=samesetup.plain_name(computer_name()), elite=elite)
                self.keep()
                if doc is not None:
                    if len(setupfile.dumps(doc).encode()) > FILE_BYTES:
                        raise setupfile.SetupError("The settings on this computer take too much room to be shared.")
                    restorepoints.write(Path(self.state["folder"]) / file_name(self.state["id"]), doc, 0o600)
        finally:
            os.close(self._lock)

    def stop(self) -> None:
        """This computer follows no longer: its file leaves the folder, its settings stay as they are."""
        try:
            if self.state is not None and not self.missing:
                (Path(self.state["folder"]) / file_name(self.state["id"])).unlink(missing_ok=True)
        except OSError as err:
            log.info("this computer's file stays in the folder: %s", err)
        drop_state(self.state_dir)
        self.state = None


def _mark(folder: Path, but: str = "") -> tuple:
    """What is in the folder now, by each file's name, size and time."""
    out = []
    for n in sorted(os.listdir(folder)):
        if FILE.match(n) and n != but:
            st = os.lstat(folder / n)
            out.append((n, st.st_size, st.st_mtime_ns))
    return tuple(out)


def units(on: bool) -> None:
    """Let systemd watch the folder while the app is closed, or stop that. Waits for systemctl."""
    from gi.repository import Gio, GLib
    try:
        for verb in ("restart",) if on else ("stop",):
            p = Gio.Subprocess.new(["systemctl", "--user", verb, *UNITS],
                                   Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE)
            _ok, _out, err = p.communicate_utf8(None, None)
            if p.get_exit_status() != 0:
                log.info("systemctl %s: %s", verb, (err or "").strip())
    except GLib.Error as err:
        log.info("no systemd here: %s", err.message)


# ---------------------------------------------------------------- while the app is closed
def _bus():
    from gi.repository import Gio, GLib
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        return None


def _app_is_open(bus) -> bool:
    from gi.repository import Gio, GLib

    from .. import APP_ID
    try:
        return bus is not None and bus.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (APP_ID,)),
            None, Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
    except GLib.Error:
        return False


def main(state_dir: Path | None = None) -> int:
    """``elite-app --same-setup``. Whatever goes wrong is one line in the log: the next look tries again."""
    state_dir = state_dir or restorepoints.default_state_dir()
    try:
        if not (state_dir / STATE).is_file():
            return 0
        bus = _bus()
        if _app_is_open(bus):
            return 0                             # it looks at the folder itself
        time.sleep(QUIET_S)
        from . import headless, samewords
        here = headless.Computer(bus, state_dir)
        if not here.settings_are_kept():
            log.warning("GNOME's settings can't be reached from here, so nothing is compared")
            return 1
        for _ in range(5):
            session = Session(state_dir)
            done, turned = False, load_turned(state_dir)
            try:
                if session.state is not None and not _app_is_open(bus):
                    session.tell(turned)
                    r = samesetup.look(session.state, session.docs, here.desk(session.keep), now_ms(), bring=not session.missing)
                    here.finish()
                    done = True
                    if n := len(r["changes"]):
                        print(f"elite: {n} setting{'s now match' if n > 1 else ' now matches'} "
                              f"{samewords.who(r['from'], session.docs)}")
            finally:
                session.close(save=done, elite=here.elite)
            if done and turned:
                keep_turned(state_dir, [])
            if not done or not session.moved():
                break
            time.sleep(QUIET_S)
    except Exception as err:  # noqa: BLE001
        log.warning("couldn't look at the shared setup: %s", err)
        return 1
    return 0
