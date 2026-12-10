"""Apply and revert: runs target plans with a first-touch backup.

Backup lives in ~/.local/state/liquid-glass/backup. For every file or
gsettings key a target changes, the state from *before Fedora Glass ever
touched it* is recorded once, tagged with the target id. Reverting a target
puts exactly those things back; reverting everything restores the desktop
as it was before the first Apply. Shared lists (enabled extensions, Flatpak
overrides) are recorded item by item, so only our own items are undone.
"""

from __future__ import annotations

import ast
import configparser
import contextlib
import dataclasses
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from . import __version__, palette
from .env import Env, RunResult
from .i18n import _, N_, gettext as tr
from .settings import Settings, config_dir
from .targets import all_targets
from .render.glass import UUID as GLASS_UUID
from .targets.shell import USER_THEME, GlassEffects, extension_info, park_arcmenu, unpark_arcmenu
from .targets.base import Action, Command, Context, FlatpakOverride, GReset, GSet, ListEdit, Target, WriteFile
from .render.apps import ini_set
from .safefs import Box, LinkInside, box_root
from .unmerge import _ini_section, ini_del, ini_get, unmerge


@dataclass
class Result:
    target: str
    name: str
    status: str        # "applied", "info" (nothing to change, see notes), "skipped", "reverted", "failed"
    message: str = ""


# Shown for a Shell part that waits for the glass extension (see Engine._apply).
WAITING = N_("Finishes after you restart your PC. GNOME only starts the Fedora Glass extension when your PC starts, "
           "and this part needs the glass behind it.")


# Shown for a part none of whose settings this PC has (see Engine._run_actions).
SETTINGS_MISSING = N_("The settings of {name} couldn't be found (this version of {name} may be too new or too "
                      "old for Fedora Glass). Nothing was changed.")


# Shown for a part whose folder is a link Apply doesn't write through (see Backup.unsafe_link).
LINK_LEFT = N_("Left alone: {folder} is a link to a folder outside your home folder, or to one that isn't yours.")


# The name in the header of every file Apply generates. Files written before the rename
# carry the old name, and are still ours.
MARKERS = (b"Fedora Glass", b"Liquid Glass")


def _marked(head: bytes) -> bool:
    return any(m in head for m in MARKERS)


# Files earlier versions wrote under the old name ("Liquid Glass"), which now live under
# "Fedora Glass": the theme folders and theme files apps list by name. Apply takes the old
# ones away once the new ones are written (see Backup.retire).
LEGACY_NAMES = frozenset({"LiquidGlass", "Liquid Glass", "Liquid Glass.palette",
                          "liquid-glass.theme", "liquid-glass.micro"})


def is_legacy(path: Path) -> bool:
    return any(part in LEGACY_NAMES for part in path.parts)


def pending_path() -> Path:
    """Shell parts that wait for the glass extension, finished by `fedora-glass watch` at login."""
    return config_dir() / "pending-shell.json"


def read_upto(path: Path, limit: int) -> bytes:
    """A file of ours, read whole, or ValueError when it holds more than `limit` bytes: a
    file far bigger than any we write is damaged, and reading it all could take every byte
    of memory (MemoryError, the app gone) before the JSON could even say so."""
    with open(path, "rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"over {limit} bytes")
    return raw


def _read_pending_file() -> list:
    try:
        # A few part ids: anything near this size is not one of ours.
        data = json.loads(read_upto(pending_path(), 64 * 1024).decode("utf-8"))
    except (OSError, ValueError, RecursionError):   # nested thousands deep: damaged
        return []
    return data if isinstance(data, list) else []


def read_pending() -> set[str]:
    return {x for x in _read_pending_file() if isinstance(x, str)}


def read_pending_asked() -> set[str]:
    """The waiting parts the user's own Apply left waiting (not the watcher's): finished at
    login with the user's own rules, so an extension they asked for comes on then."""
    data, asked = _read_pending_file(), set()
    for x in data:
        if isinstance(x, dict) and isinstance(x.get("asked"), list):
            asked |= {i for i in x["asked"] if isinstance(i, str)}
    return asked & {x for x in data if isinstance(x, str)}


def _write_pending(ids: set[str], asked: set[str] | None = None) -> None:
    path = pending_path()
    if ids:
        # The marks ride along in the same list: older versions keep only its strings,
        # and drop the marks whenever they write it, as they drop the parts they finish.
        marks = [{"asked": sorted(m)}] if (m := (asked or set()) & ids) else []
        atomic_write(path, json.dumps(sorted(ids) + marks).encode())
    else:
        with contextlib.suppress(OSError):
            path.unlink()


def restored_path(env: Env) -> Path:
    """Written by Restore original, taken away by the next Apply: the user asked for their
    own look back, even if Restore couldn't put every last thing back (a folder kept for
    their files). The watcher and the upgrade step leave the desktop alone then."""
    return env.state / "liquid-glass/restored"


def _clear_restored(env: Env) -> None:
    """Take the Restore mark away at an Apply. Something else in its place (an empty folder
    by that name) goes too where it can, and never stops the Apply: left there it would
    read as "restored" for good, and the look would no longer follow dark/light or updates."""
    p = restored_path(env)
    try:
        p.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        with contextlib.suppress(OSError):
            p.rmdir()


def applied_version_path(env: Env) -> Path:
    """The app version of the last Apply, for `fedora-glass watch` after an upgrade (the
    glass extension's own version says the same, but only while the glass part is on)."""
    return env.state / "liquid-glass/applied-version"


def applied_style_path(env: Env) -> Path:
    """GNOME's style, dark or light, when the saved look was last put on: by the user's own
    Apply, or by `fedora-glass watch` at a dark/light switch. At login the watcher tells a
    switch it missed (another style than noted) from a look the user applied on purpose."""
    return env.state / "liquid-glass/applied-style"


def note_applied_style(env: Env) -> None:
    """Never stops an Apply: without the note the watcher catches up on nothing at login."""
    with contextlib.suppress(OSError):
        write_if_changed(applied_style_path(env), b"dark\n" if env.prefers_dark() else b"light\n", 0o600)


def read_applied_style(env: Env) -> bool | None:
    """True for dark, False for light, None when there is no note (or not one of ours)."""
    p = applied_style_path(env)
    try:
        if p.is_symlink() or p.stat().st_size > 16:
            return None
        return {"dark": True, "light": False}.get(p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def read_applied_version(env: Env) -> str | None:
    p = applied_version_path(env)
    try:
        if p.is_symlink() or p.stat().st_size > 64:
            return None
        v = p.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return v or None


def failed_parts_path(env: Env) -> Path:
    """The parts that failed in the last Apply of every part that did not stamp the version
    (see Engine._apply): a part that fails again in the next one doesn't hold the stamp back."""
    return env.state / "liquid-glass/applied-failed"


def _read_failed_parts(env: Env) -> set[str]:
    p = failed_parts_path(env)
    try:
        if p.is_symlink() or p.stat().st_size > 4096:
            return set()
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return set()
    # Noted by another version: its failures are no try of this one's.
    if not isinstance(data, dict) or data.get("version") != __version__ or not isinstance(data.get("failed"), list):
        return set()
    return {x for x in data["failed"] if isinstance(x, str)}


def read_failed_version(env: Env) -> str | None:
    """The version that noted failed parts (see failed_parts_path), or None."""
    p = failed_parts_path(env)
    try:
        if p.is_symlink() or p.stat().st_size > 4096:
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    v = data.get("version") if isinstance(data, dict) else None
    return v if isinstance(v, str) else None


def _kept_mode(path: Path, mode: int) -> int:
    """The mode for rewriting `path`: never more open than the file is now. An app's own
    settings file kept private (qBittorrent.conf holds its web password hash) stays so."""
    try:
        if path.is_file() and not path.is_symlink():
            return mode & path.stat().st_mode & 0o777
    except OSError:
        pass
    return mode


def atomic_write(path: Path, data: bytes, mode: int = 0o644, durable: bool = False) -> None:
    """Write via a fresh temp file in the same folder (O_EXCL, so a planted link can't redirect it).
    `durable`: also flush it to disk before and after the rename, so a power cut can't leave
    an empty or half-written file (the backup manifest; theme files are cheap to write again)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        path.unlink()       # never write through a link into someone else's file
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".lg-tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            if durable:
                f.flush()
                os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    if durable:
        # The rename itself lives in the folder: flush that too.
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)


def same_file(path: Path, data: bytes, mode: int) -> bool:
    """Whether `path` already is a plain file with exactly these bytes and this mode. Then
    writing it again changes nothing but wakes whatever watches it (the glass extension
    re-reads its settings and refreshes every part for each one)."""
    try:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o777 != mode or st.st_size != len(data):
            return False
        return path.read_bytes() == data
    except OSError:
        return False


def disk_version() -> str | None:
    """The Fedora Glass version on disk now. After `dnf upgrade` it differs from the version
    this process runs (the watcher, or an app left open across the update)."""
    import re
    try:
        text = (Path(__file__).resolve().parent / "__init__.py").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", text)
    return m.group(1) if m else None


def runs_installed_version() -> bool:
    """Whether this process runs the Fedora Glass that is installed. A process started before
    an update still holds the old version's code, while the files it reads (the glass
    extension, the templates) are the new version's: an Apply from it would write a mix of
    both, such as the new extension without the files only the new one has (1.7.2's
    gcsweep.js was missing that way, and GNOME stopped the glass at the next login)."""
    v = disk_version()
    return v is None or v == __version__


# An Apply asked of an app left open across an update (see runs_installed_version).
UPDATED_SINCE_OPENED = N_("Fedora Glass was updated while it was open. Close it and open it again, then press Apply.")


def write_if_changed(path: Path, data: bytes, mode: int = 0o644) -> None:
    if not same_file(path, data, mode):
        atomic_write(path, data, mode)


def _tilde(path: Path, home: Path) -> str:
    return "~/" + str(path.relative_to(home)) if path.is_relative_to(home) else str(path)


# Plain words for the errors a file or folder gives (see plain_error).
ERR_DISK_FULL = N_("Your disk is full. Free some space and try again.")
ERR_NOT_YOURS = N_("{path} isn't yours to change (it may have been made with sudo). To fix it, run: "
                   "sudo chown -R $USER {path}")
ERR_NOT_YOURS_OUTSIDE = N_("{path} can't be changed by you.")
ERR_READ_ONLY = N_("{path} is on a disk that can only be read.")
ERR_FILE_NOT_FOLDER = N_("{path} is a file where a folder should be. Move it away and try again.")
ERR_FOLDER_NOT_FILE = N_("{path} is a folder where a file should be. Move it away and try again.")
ERR_UNEXPECTED = N_("Fedora Glass ran into a problem it didn't expect. Try again; if it keeps happening, "
                    "please report it with these details: {details}")


def _culprit(path: Path, want_dir: bool) -> Path:
    """The thing on the way to `path` that is in the way: the first one that is a file
    where a folder is wanted, or `path` itself."""
    for p in [*reversed(path.parents), path]:
        try:
            if p.is_symlink() or not p.exists():
                continue
            if not p.is_dir() and (p != path or want_dir):
                return p
        except OSError:
            continue
    return path


def _not_writable(path: Path) -> Path:
    """What to hand to `chown` for a write refused at `path`: a temp file atomic_write was
    making (or a file not there yet) means its folder."""
    if path.name.endswith(".lg-tmp") or not (path.exists() or path.is_symlink()):
        return path.parent
    return path


def plain_error(e: BaseException, home: Path, path: Path | None = None) -> str:
    """An error said in plain words, with what to do about it, for the results sheet and
    the command line. The technical text goes to stderr (the journal, for the watcher), so
    a bug report still has it. `path`: the file it was about, when the error doesn't say."""
    import sys
    print(f"fedora-glass: {path}: {type(e).__name__}: {e}" if path else f"fedora-glass: {type(e).__name__}: {e}",
          file=sys.stderr)
    if not isinstance(e, OSError):
        return tr(ERR_UNEXPECTED).format(details=f"{type(e).__name__}: {e}")
    raw = e.filename if e.filename is not None else path
    where = Path(os.fsdecode(raw)) if isinstance(raw, (str, bytes, os.PathLike)) else None
    show = (lambda p: _tilde(p, home)) if where is not None else None
    n = e.errno
    if n in (errno.ENOSPC, errno.EDQUOT):
        return tr(ERR_DISK_FULL)
    if where is not None and n in (errno.EACCES, errno.EPERM):
        p = _not_writable(where)
        return tr(ERR_NOT_YOURS if p.is_relative_to(home) else ERR_NOT_YOURS_OUTSIDE).format(path=show(p))
    if where is not None and n == errno.EROFS:
        return tr(ERR_READ_ONLY).format(path=show(where))
    if where is not None and n in (errno.EEXIST, errno.ENOTDIR):
        return tr(ERR_FILE_NOT_FOLDER).format(path=show(_culprit(where, n == errno.EEXIST)))
    if where is not None and n == errno.EISDIR:
        return tr(ERR_FOLDER_NOT_FILE).format(path=show(where))
    reason = e.strerror or (e.args[0] if len(e.args) == 1 else str(e))
    return f"{show(where)}: {reason}" if where is not None else str(reason)


def _temp_of(n: str, names: set[str]) -> bool:
    """Whether `n` is the shape of a temp file atomic_write makes for one of `names`."""
    if not (n.endswith(".lg-tmp") and n.startswith(".")):
        return False
    stem, _dot, tail = n[1:-len(".lg-tmp")].rpartition(".")
    return stem in names and len(tail) == 8 and bool(re.fullmatch(r"[A-Za-z0-9_]+", tail))


def sweep_temps(paths: Iterable[str], home: Path | None = None) -> None:
    """Delete the temp files atomic_write leaves when the process is killed between creating
    one and the rename: `.{name}.XXXXXXXX.lg-tmp` next to each of `paths`. Only plain files
    with exactly that shape for one of these names (never a link, never another name), or
    they would keep the folders Apply made from going on Restore. Only ones a minute old or
    more: the app writes a few of these files outside an Apply, and a write that is under way
    right now must keep its temp file. `home`: folders below an app's own folder there are
    looked into without following a link (see safefs)."""
    old = time.time() - 60
    by_dir: dict[str, set[str]] = {}
    for p in paths:
        by_dir.setdefault(os.path.dirname(p), set()).add(os.path.basename(p))
    for folder, names in by_dir.items():
        root = box_root(Path(folder, next(iter(names))), home) if home is not None else None
        if root is not None:
            Box(root, home).sweep(Path(folder), lambda n, st: _temp_of(n, names) and st.st_mtime <= old)
            continue
        try:
            with os.scandir(folder) as it:
                found = [e.name for e in it if _temp_of(e.name, names)]
        except OSError:
            continue
        for n in found:
            with contextlib.suppress(OSError):
                st = os.lstat(os.path.join(folder, n))
                if stat.S_ISREG(st.st_mode) and st.st_mtime <= old:
                    os.unlink(os.path.join(folder, n))


def _remove_empty(dirs: set[str], home: Path | None = None) -> None:
    """Take away folders an Apply created, deepest first, and only while empty. `home`:
    one below an app's own folder there goes without following a link on the way."""
    for d in sorted(dirs, key=len, reverse=True):
        with contextlib.suppress(OSError):
            root = box_root(Path(d), home) if home is not None else None
            if root is None:
                os.rmdir(d)
            else:
                Box(root, home).rmdir(Path(d))


class _Plain:
    """Files in the person's own folders: the calls as they always were (links followed as
    the person set them up). Below an app's own folder a safefs.Box takes its place, with
    the same methods, so every decision about a file is made in one place for both."""

    is_dir = staticmethod(Path.is_dir)
    is_file = staticmethod(Path.is_file)
    is_symlink = staticmethod(Path.is_symlink)
    exists = staticmethod(Path.exists)

    @staticmethod
    def read_bytes(path: Path) -> bytes:
        return path.read_bytes()

    @staticmethod
    def read_text(path: Path) -> str:
        with open(path, encoding="utf-8", newline="") as f:     # a CRLF file keeps its CRLF
            return f.read()

    @staticmethod
    def head(path: Path, n: int) -> bytes:
        with open(path, "rb") as f:
            return f.read(n)

    @staticmethod
    def mode(path: Path) -> int:
        return path.stat().st_mode & 0o777

    @staticmethod
    def kept_mode(path: Path, mode: int) -> int:
        return _kept_mode(path, mode)

    @staticmethod
    def readlink(path: Path) -> str:
        return os.readlink(path)

    @staticmethod
    def copy(path: Path, dest: Path) -> int:
        shutil.copy2(path, dest)
        return path.stat().st_mode & 0o777

    @staticmethod
    def missing_dirs(path: Path) -> list[str]:
        new_dirs, d = [], path.parent
        while d != d.parent and not d.exists():
            new_dirs.append(str(d))
            d = d.parent
        return new_dirs

    @staticmethod
    def write(path: Path, data: bytes, mode: int = 0o644) -> None:
        atomic_write(path, data, mode)

    @staticmethod
    def write_if_changed(path: Path, data: bytes, mode: int = 0o644) -> None:
        write_if_changed(path, data, mode)

    same_file = staticmethod(same_file)

    @staticmethod
    def unlink(path: Path) -> None:
        path.unlink()

    @staticmethod
    def symlink(link: str, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(link)


PLAIN = _Plain()


# Items of a shared list (enabled-extensions) and the target that put them there, for
# records written before each item kept its own owner: then the whole list went with
# whichever target touched it first (1.5.2 and older).
LIST_OWNERS = {GLASS_UUID: "glass", USER_THEME: "shell"}


def list_owner(rec: dict, item: str) -> str:
    """The target that added or removed `item` in a shared gsettings list."""
    by = rec.get("by")
    if isinstance(by, dict) and isinstance(by.get(item), str):
        return by[item]
    return LIST_OWNERS.get(item, rec["target"])


def parse_strv(text: str | None) -> list[str]:
    """gsettings 'as' text ("['a', 'b']" or "@as []") to a list."""
    if not text:
        return []
    text = text.strip().removeprefix("@as").strip()
    try:
        v = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return []
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def format_strv(items: list[str]) -> str:
    if not items:
        return "@as []"
    return "[" + ", ".join("'" + i.replace("\\", "\\\\").replace("'", "\\'") + "'" for i in items) + "]"


class LockUnavailable(Exception):
    """Engine._locked can't open its lock file: Apply and Restore stop with this said."""


class BackupUnreadable(Exception):
    """The backup of the user's original look exists but can't be read. Apply and Restore
    stop instead of starting a new, empty backup over it."""


# Far more than any backup holds (a few hundred bytes for each file and setting).
MANIFEST_MAX = 64 * 1024 * 1024


class Backup:
    SECTIONS = ("files", "gsettings", "commands", "lists", "flatpak", "dirlinks")

    def __init__(self, env: Env):
        self.env = env
        self.root = env.state / "liquid-glass/backup"
        self.manifest_path = self.root / "manifest.json"
        # The manifest as the save before the last one left it, kept in case the manifest
        # itself is ever damaged (a disk error, a full disk, an editor).
        self.last_good_path = self.root / "manifest.json.bak"
        self.data: dict[str, dict] = {k: {} for k in self.SECTIONS}
        # Stored originals put back, deleted at the next save() once the manifest no longer
        # points at them: a Restore cut short (the app closed, the PC off) can run again.
        self._used_copies: list[str] = []
        # What manifest.json holds now, when it is good: a save with nothing new writes
        # nothing, and a good manifest becomes the last-good copy before it is replaced.
        self._on_disk: bytes | None = None
        # The same, as compact JSON (json.dumps without indent), once save() has seen that
        # it is: an Apply saves after every part and most saves have nothing new, and the
        # compact text is quick to make (JSON's C encoder), the indented one is not. Equal
        # compact text means equal indented text (same values, same order).
        self._on_disk_compact: str | None = None
        try:
            raw = read_upto(self.manifest_path, MANIFEST_MAX)
            self.data = self._parse(raw)
            self._on_disk = raw
            return
        except FileNotFoundError:
            # No manifest: the first Apply, nothing recorded yet. A last-good copy with no
            # manifest beside it is from an earlier time (the manifest was moved away by
            # hand) and is not followed.
            return
        except (OSError, ValueError) as err:
            problem = err
        try:
            self.data = self._parse(read_upto(self.last_good_path, MANIFEST_MAX))
        except (OSError, ValueError):
            raise BackupUnreadable(self._unreadable(problem)) from problem

    @classmethod
    def _parse(cls, raw: bytes) -> dict[str, dict]:
        try:
            loaded = json.loads(raw.decode("utf-8"))
        except RecursionError as err:
            # Nested thousands deep: unreadable like any other damaged file, not a crash.
            raise ValueError("not a Fedora Glass backup") from err
        if not isinstance(loaded, dict) or not all(isinstance(loaded.get(k, {}), dict) for k in cls.SECTIONS):
            raise ValueError("not a Fedora Glass backup")
        data = {k: dict(loaded.get(k, {})) for k in cls.SECTIONS}
        for section, entries in data.items():
            for key, e in entries.items():
                if not cls._entry_ok(section, key, e):
                    raise ValueError(f"damaged entry in {section}: {key}")
        return data

    @staticmethod
    def _entry_ok(section: str, key: str, e) -> bool:
        """Whether one entry has what Restore and the checks read from it (a hand edit or a
        disk error can leave a manifest that is valid JSON and still unusable)."""
        if not isinstance(e, dict) or not isinstance(e.get("target"), str):
            return False
        # Lists of strings, where a list is optional: Restore takes folders away by these
        # names and puts these items back, and a number or a word in their place would stop
        # it part way with a Python error instead of saying the backup is damaged.
        def strs(name: str, absolute: bool = False) -> bool:
            v = e.get(name, [])
            return isinstance(v, list) and all(isinstance(i, str) and (not absolute or os.path.isabs(i)) for i in v)
        if section == "files":
            mode = e.get("mode", 0o644)
            return e.get("kind") in ("file", "missing", "symlink") \
                and (e["kind"] != "file" or isinstance(e.get("copy"), str)) \
                and (e["kind"] != "symlink" or isinstance(e.get("link"), str)) \
                and type(mode) is int and 0 <= mode <= 0o7777 and strs("new_dirs", absolute=True) \
                and isinstance(e.get("wrote", ""), str)
        if section in ("gsettings", "lists") and key.count("|") != 2:
            return False
        if section == "gsettings":
            return isinstance(e.get("value"), str) and isinstance(e.get("ours", ""), str)
        if section == "lists":
            return isinstance(e.get("added"), list) and isinstance(e.get("removed"), list) \
                and strs("added") and strs("removed")
        if section == "commands":
            return isinstance(e.get("undo"), list) and bool(e["undo"]) and all(isinstance(a, str) for a in e["undo"])
        if section == "dirlinks":
            return isinstance(e.get("link"), str) and strs("made")
        if section == "flatpak":
            env = e.get("env", {})
            return strs("filesystems") and strs("new_dirs", absolute=True) and isinstance(env, dict) \
                and all(v is None or isinstance(v, str) for v in env.values())
        return True

    def _unreadable(self, err: Exception) -> str:
        return _("Fedora Glass can't read its backup of your original look ({path}: {error}). "
                 "Nothing was changed, so that backup stays as it is. If you don't need your original "
                 "look back, move that file somewhere else and try again.").format(path=self.manifest_path, error=err)

    def save(self) -> None:
        if self.env.dry_run:
            return
        compact = json.dumps(self.data)
        if compact != self._on_disk_compact:
            self._write_manifest(compact)
        still = {e.get("copy") for e in self.data["files"].values()}
        for copy in self._used_copies:
            if copy not in still:
                with contextlib.suppress(OSError):
                    os.unlink(copy)
        self._used_copies = []

    def _write_manifest(self, compact: str) -> None:
        text = json.dumps(self.data, indent=1).encode()
        if text != self._on_disk:
            self.root.mkdir(parents=True, exist_ok=True)
            os.chmod(self.root, 0o700)
            if self._on_disk is not None:
                atomic_write(self.last_good_path, self._on_disk, 0o600, durable=True)
            atomic_write(self.manifest_path, text, 0o600, durable=True)
            if self._on_disk is None:
                # A last-good copy older than this manifest's beginning must not come back
                # later as if it were the one before it.
                with contextlib.suppress(OSError):
                    self.last_good_path.unlink()
            self._on_disk = text
        self._on_disk_compact = compact

    # ---- recording ----------------------------------------------------------
    def files(self, path: Path) -> _Plain | Box:
        """How to read and change `path`: through safefs below an app's own folder (a
        Flatpak's, a Snap's, a vault), where the app can swap any folder for a link at
        any moment; as always everywhere else."""
        root = box_root(path, self.env.home)
        return PLAIN if root is None else Box(root, self.env.home)

    def linked_folder(self, path: Path) -> Path | None:
        """The first folder above `path` that is a symlink, looking only below the user's
        config, data and state folders (those roots may be links on purpose: dotfiles,
        Silverblue's /home). A theme installer often links ~/.config/gtk-4.0 into its own
        theme folder, and writing through that link would overwrite the theme."""
        # The deepest root `path` is in (the first one on a tie). An Apply asks this about
        # every file it writes, twice, so the roots are compared by their parts: the same
        # answer as Path.is_relative_to, without building every parent of `path` for each.
        parts, root = path.parts, None
        for r in (self.env.config, self.env.data, self.env.state):
            rp = r.parts
            inside = parts[:len(rp)] == rp if rp else path.is_relative_to(r)
            if inside and (root is None or len(rp) > len(root.parts)):
                root = r
        if root is None:
            return None
        n = len(root.parts)
        d = root
        for part in parts[n:-1] if 0 < n < len(parts) else path.parent.relative_to(root).parts:
            d = d / part
            if d.is_symlink():
                return d
        return None

    def swaps(self, folder: Path) -> bool:
        """Whether a linked `folder` is one of the theme folders a theme installer links into
        its own theme (gtk-3.0, gtk-4.0, Kvantum, themes), which Apply turns into a real folder
        (see unlink_folder). Any other linked folder is the user's own on purpose (a dotfiles
        tool linking ~/.config/btop, Code/User or micro): it stays a link (see unsafe_link)."""
        roots = (self.env.config / "gtk-3.0", self.env.config / "gtk-4.0", self.env.config / "Kvantum",
                 self.env.data / "themes")
        return any(folder == r or folder.is_relative_to(r) for r in roots)

    def unsafe_link(self, path: Path) -> Path | None:
        """The linked folder above `path` when writing through it isn't safe, else None. An
        app's own linked folder is written through when it leads to a folder of the user's
        inside their home folder; one that leads outside it, to someone else's folder, or
        nowhere, is left alone (the part says so). Theme folders are swapped instead."""
        folder = self.linked_folder(path)
        if folder is None or self.swaps(folder):
            return None
        try:
            home, uid = self.env.home.resolve(), os.getuid()
            real = folder.resolve(strict=True)
            # Deeper links count too: the folder the file lands in, once every link is followed.
            d = path.parent
            while not d.exists() and d != d.parent:
                d = d.parent
            lands = d.resolve(strict=True)
            for p in (real, lands):
                st = p.stat()
                if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid or not p.is_relative_to(home):
                    return folder
        except (OSError, RuntimeError):     # a link that leads nowhere, or round in a loop
            return folder
        return None

    def unlink_folder(self, target: str, folder: Path) -> None:
        """Turn a linked folder into a real one, so writes land in the user's own config.

        The new folder links back to every entry of the old target (assets, gtk-dark.css,
        ...), so whatever the theme provided keeps working. Files an earlier version wrote
        through the link are put back first, which repairs the theme folder."""
        key = str(folder)
        if self.env.dry_run:
            return
        if key in self.data["dirlinks"]:
            if not folder.is_symlink():
                return
            # Linked again since the last Apply (a theme installer, a dotfiles tool): the link
            # it holds now is the one Restore puts back, and writes must not go through it.
            del self.data["dirlinks"][key]
        new_dirs: set[str] = set()
        problems = []
        for k in [k for k in self.data["files"] if Path(k).is_relative_to(folder)]:
            e = self.data["files"][k]
            if self.is_ours(Path(k), e, self.files(Path(k))):
                if (problem := self._restore_file(k, e, new_dirs)):
                    problems.append(problem)
            else:
                # The theme has replaced that file since (an update, say): a repair would put
                # an old copy over a newer one, so the record goes and the theme's file stays.
                self._forget_file(k, e)
        _remove_empty(new_dirs, self.env.home)
        if problems:
            raise OSError("; ".join(problems))
        link = os.readlink(folder)
        real = folder.resolve()
        tmp = Path(tempfile.mkdtemp(dir=folder.parent, prefix=f".{folder.name}.", suffix=".lg-tmp"))
        made = []
        try:
            if real.is_dir():
                for entry in sorted(real.iterdir()):
                    (tmp / entry.name).symlink_to(entry)
                    made.append(entry.name)
            os.chmod(tmp, 0o755)
            # Record before swapping, so an interrupted Apply can still be reverted.
            self.data["dirlinks"][key] = {"target": target, "link": link, "made": made}
            self.save()
            folder.unlink()
            os.rename(tmp, folder)
        except BaseException:
            self.data["dirlinks"].pop(key, None)
            if not folder.exists() and not folder.is_symlink():
                folder.symlink_to(link)
            shutil.rmtree(tmp, ignore_errors=True)
            raise

    @staticmethod
    def is_ours(path: Path, e: dict, fs: _Plain | Box = PLAIN) -> bool:
        """Whether `path` still holds what Apply wrote there: the same bytes, or (for
        records older than that check) one of our generated files."""
        try:
            data = fs.read_bytes(path) if fs.is_file(path) else None
        except OSError:
            return False
        if data is None:
            return False
        if e.get("wrote"):
            return hashlib.sha256(data).hexdigest() == e["wrote"]
        return _marked(data[:512])

    @staticmethod
    def _has_header(path: Path, fs: _Plain | Box = PLAIN) -> bool:
        """A regular file (not a link) that one of our Applies wrote: covers an Apply killed
        after the write but before the manifest was saved, so its file never looks foreign."""
        try:
            if fs.is_symlink(path) or not fs.is_file(path):
                return False
            return _marked(fs.head(path, 512))
        except OSError:
            return False

    def _forget_file(self, key: str, e: dict) -> None:
        if e.get("kind") == "file":
            with contextlib.suppress(OSError):
                os.unlink(e["copy"])
        del self.data["files"][key]

    def tidy_folders(self) -> None:
        """Before an Apply: finish or clear a folder swap an earlier Apply was stopped in
        the middle of, and keep the links in each folder we made in step with the theme
        folder it stands in for (new theme files get a link, removed ones lose theirs)."""
        if self.env.dry_run:
            return
        sweep_temps(self.data["files"], self.env.home)
        for parent in {self.env.config} | {Path(k).parent for k in self.data["dirlinks"]}:
            if not parent.is_dir():
                continue
            for stray in parent.glob(".*.lg-tmp"):
                if not stray.is_dir() or stray.is_symlink():
                    continue            # atomic_write's temp files are files, and not ours to sweep
                base = parent / stray.name[1:-len(".lg-tmp")].rsplit(".", 1)[0]
                with contextlib.suppress(OSError):
                    if str(base) in self.data["dirlinks"] and not base.exists() and not base.is_symlink():
                        os.rename(stray, base)      # stopped between unlink and rename
                    else:
                        shutil.rmtree(stray)
        for key, e in self.data["dirlinks"].items():
            folder = Path(key)
            if folder.is_symlink() or not folder.is_dir():
                continue
            real = (folder.parent / e["link"]).resolve()
            made = e.setdefault("made", [])
            for name in list(made):
                q = folder / name
                if q.is_symlink() and not q.exists():           # the theme dropped that file
                    q.unlink()
                if not q.is_symlink() and not q.exists():
                    made.remove(name)
            if real.is_dir():
                for entry in sorted(real.iterdir()):
                    q = folder / entry.name
                    if not q.exists() and not q.is_symlink():
                        q.symlink_to(entry)
                        made.append(entry.name)
        self.save()

    def give_back(self, target: str, paths: list[Path]) -> None:
        """Before an Apply: take away the files an earlier version of `target` made in a
        place it uses no more (see Target.gives_back), so the target plans without them.
        One goes only when we made it (nothing was there before) and it still holds exactly
        what we wrote. Any other stays as it is, with its record: Restore original still
        takes our lines out of it."""
        if self.env.dry_run:
            return
        new_dirs: set[str] = set()
        for p in paths:
            e = self.data["files"].get(str(p))
            if e and e["target"] == target and e.get("kind") == "missing" and self.is_ours(p, e, self.files(p)):
                self._restore_file(str(p), e, new_dirs)
        _remove_empty(new_dirs, self.env.home)
        # A folder that file's write made, which other files of the part still share, stays
        # and goes with them on Restore original.
        for d in sorted(x for x in new_dirs if os.path.isdir(x)):
            for key, e in self.data["files"].items():
                if e["target"] == target and e.get("kind") == "missing" and Path(key).is_relative_to(d) \
                        and d not in e.setdefault("new_dirs", []):
                    e["new_dirs"].append(d)

    def retire(self, target: str, written: set[str]) -> None:
        """Take away the files `target` wrote under its old name, now that it has written
        the new ones: each goes back to what was there before (usually nothing). A file
        the user has changed since is theirs now, so it stays and only its record goes."""
        if self.env.dry_run:
            return
        new_dirs: set[str] = set()
        for key, e in list(self.data["files"].items()):
            if e["target"] != target or key in written or not is_legacy(Path(key)):
                continue
            if self.is_ours(Path(key), e, self.files(Path(key))):
                self._restore_file(key, e, new_dirs)
            else:
                self._forget_file(key, e)
        _remove_empty(new_dirs, self.env.home)
        # A folder an old write created that the new files now share (~/.local/share/themes,
        # say) stays, and goes with the new files on Restore original.
        for d in sorted(x for x in new_dirs if os.path.isdir(x)):
            for key in written:
                e = self.data["files"].get(key)
                if e and e.get("kind") == "missing" and Path(key).is_relative_to(d) \
                        and d not in e.setdefault("new_dirs", []):
                    e["new_dirs"].append(d)

    def overwritten(self) -> list[str]:
        """Targets whose files were replaced by something else since Apply (a theme
        update relinking gtk.css, for one), so their look is gone until the next Apply."""
        lost = set()
        for key, e in self.data["files"].items():
            # A file of ours with other settings in it (the live preview rewrites the glass
            # config while a slider moves) is not "replaced by something else".
            fs = self.files(Path(key))
            if e.get("wrote") and not self.is_ours(Path(key), e, fs) and not self._has_header(Path(key), fs):
                lost.add(e["target"])
        return sorted(lost)

    def record_file(self, target: str, path: Path, generated: bool = False) -> None:
        """Store what `path` holds before a write. `generated`: the write is a whole file of
        ours (not a few keys in an app's own settings file)."""
        if (folder := self.linked_folder(path)) is not None and self.swaps(folder):
            self.unlink_folder(target, folder)
        elif folder is not None and self.unsafe_link(path) is not None:
            # Engine._apply leaves such a part alone; never write through it all the same.
            raise PermissionError(tr(LINK_LEFT).format(folder=folder))
        key = str(path)
        if self.env.dry_run:
            return
        fs = self.files(path)
        if (old := self.data["files"].get(key)) is not None:
            if old.get("edits") and old.get("wrote") and old["kind"] in ("file", "missing") and \
                    fs.is_file(path) and not fs.is_symlink(path):
                # Another app's own settings file, where we only set a few keys. The app
                # rewrites it (qBittorrent on every exit, btop, VS Code): that is not a new
                # look to keep, and the copy from before the first Apply must stay the
                # original. Restore then takes only our keys out, so what changed in
                # between stays too.
                if not self.is_ours(path, old, fs):
                    old["changed"] = True
                return
            if not old.get("wrote") or self.is_ours(path, old, fs) or self._has_header(path, fs):
                return
            if not fs.exists(path) and not fs.is_symlink(path):
                # Gone (the user deleted our file): nothing else wrote there, so there is no
                # new look to keep. The stored original stays the one Restore puts back.
                return
            # Something else replaced what we wrote (a theme update relinking gtk.css):
            # that is the user's look now, so Revert should bring that back, not the old one.
            # The old copy goes only once the new original is safely stored (below).
        entry: dict = {"target": target}
        if fs.is_dir(path) and not fs.is_symlink(path):
            # A folder is never ours to replace (and revert must never delete it).
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(path))
        if fs.is_symlink(path):
            entry.update(kind="symlink", link=fs.readlink(path))
        elif old is None and (orphan := self._orphan_copy(key, path, fs)) is not None:
            # A stored original with no record: an Apply was stopped after storing it (by an
            # older version, or before a save the last-good manifest doesn't have). The file
            # holds our look now, so that copy is the user's original, not this file.
            entry.update(kind="file", copy=str(orphan), mode=orphan.stat().st_mode & 0o777)
        elif generated and self._has_header(path, fs):
            # Already one of our generated files, with no record of it: the backup was lost
            # (the state folder wiped, a home folder moved to a new PC). It is not the
            # user's look, so Restore takes it away instead of putting the glass back.
            new_dirs: list[str] = []
            entry.update(kind="missing", new_dirs=new_dirs)
        elif fs.is_file(path):
            copy = self._copy_path(key, path)
            copy.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(self.root, 0o700)
            fresh = copy.with_name(copy.name + ".new")
            mode = fs.copy(path, fresh)
            os.replace(fresh, copy)       # never a moment without a stored original
            entry.update(kind="file", copy=str(copy), mode=mode)
        else:
            # Folders this write will create, so revert can take them away again.
            entry.update(kind="missing", new_dirs=fs.missing_dirs(path))
        if old is not None and old.get("copy") and old["copy"] != entry.get("copy"):
            self._forget_file(key, old)
        self.data["files"][key] = entry

    def _copy_path(self, key: str, path: Path) -> Path:
        digest = hashlib.sha256(key.encode()).hexdigest()[:16]
        return self.root / "files" / f"{digest}-{path.name}"

    def _orphan_copy(self, key: str, path: Path, fs: _Plain | Box = PLAIN) -> Path | None:
        """A stored original for `path` that the manifest doesn't point at, when `path` now
        holds one of our files (and the copy doesn't)."""
        copy = self._copy_path(key, path)
        if not self._has_header(path, fs) or copy.is_symlink() or not copy.is_file():
            return None
        try:
            with open(copy, "rb") as f:
                return None if _marked(f.read(512)) else copy
        except OSError:
            return None

    def record_gsetting(self, target: str, env: Env, g: GSet) -> bool:
        key = f"{g.schema}|{g.path or ''}|{g.key}"
        if key in self.data["gsettings"]:
            return True
        old = env.gsettings_get(g.schema, g.key, g.path)
        if old is None:
            return False
        self.data["gsettings"][key] = {"target": target, "value": old}
        return True

    def reset_gsetting(self, target: str, env: Env, g: GReset) -> str | None:
        """Undo this target's change to one key. Returns a problem, or None."""
        key = f"{g.schema}|{g.path or ''}|{g.key}"
        e = self.data["gsettings"].get(key)
        if not e or e["target"] != target:
            return None
        if self.changed_since(env, key, e):
            del self.data["gsettings"][key]     # the user's own choice now; leave it
            return None
        r = _put_back(env, g.schema, g.key, g.path, e)
        if not r.ok and _setting_gone(env, g.schema, g.key, g.path):
            del self.data["gsettings"][key]     # the app is gone: nothing left to put back
            return None
        if not r.ok:
            return f"{g.schema} {g.key}: {r.err.strip()}"
        if not env.dry_run:
            del self.data["gsettings"][key]
        return None

    @staticmethod
    def changed_since(env: Env, key: str, e: dict) -> bool:
        """Whether the user changed a key we marked as theirs to keep after we set it."""
        if "ours" not in e:
            return False
        schema, path, k = key.split("|", 2)
        return env.gsettings_get(schema, k, path or None) != e["ours"]

    def record_command(self, target: str, c: Command) -> None:
        if c.undo:
            self.data["commands"][" ".join(c.argv)] = {"target": target, "undo": list(c.undo)}

    # ---- restoring ------------------------------------------------------------
    def restore(self, target: str | None = None) -> list[str]:
        """Restore one target (or all). Returns problems, empty if clean."""
        problems: list[str] = []
        mine = lambda e: not target or e["target"] == target  # noqa: E731
        new_dirs: set[str] = set()
        if not self.env.dry_run:
            sweep_temps((k for k, e in self.data["files"].items() if mine(e)), self.env.home)
        for key, e in list(self.data["files"].items()):
            if mine(e) and (problem := self._restore_file(key, e, new_dirs)):
                problems.append(problem)
        _remove_empty(new_dirs, self.env.home)
        # A folder this part's write made that another part's files still share (two apps'
        # files in ~/.local/share/liquid-glass) stays, and goes with those files when they
        # go: without this, Restore original would leave it behind, empty, for good.
        for d in sorted(x for x in new_dirs if os.path.isdir(x)):
            for key, e in self.data["files"].items():
                if e.get("kind") == "missing" and Path(key).is_relative_to(d) \
                        and d not in e.setdefault("new_dirs", []):
                    e["new_dirs"].append(d)
        for key, e in list(self.data["dirlinks"].items()):
            if mine(e) and (problem := self._restore_folder(key, e)):
                problems.append(problem)
        # The settings go out together, one change per schema (Env.gsettings_batch), before
        # the extension list: changing that list restarts extensions in the Shell, and no
        # setting of ours should arrive while their old settings are being freed (see gcsweep.js).
        with self.env.gsettings_batch():
            for key, e in list(self.data["gsettings"].items()):
                if not mine(e):
                    continue
                schema, path, k = key.split("|", 2)
                if self.changed_since(self.env, key, e):
                    del self.data["gsettings"][key]
                    continue
                r = _put_back(self.env, schema, k, path or None, e)
                if r.ok or _setting_gone(self.env, schema, k, path or None):
                    # Gone: the app (Spawn, ArcMenu, ...) was removed after Apply and took its
                    # settings with it. Keeping the record would fail every Restore for good and
                    # leave the look "applied", so the watcher would bring it back.
                    del self.data["gsettings"][key]
                else:
                    problems.append(f"{schema} {k}: {r.err.strip()}")
        for key, e in list(self.data["lists"].items()):
            # Several targets share one list (the Shell theme and the glass both add an
            # extension to enabled-extensions): only this target's own items go back.
            ours = lambda i: not target or list_owner(e, i) == target  # noqa: E731
            added = [i for i in e["added"] if ours(i)]
            removed = [i for i in e["removed"] if ours(i)]
            if not added and not removed:
                continue
            schema, path, k = key.split("|", 2)
            items = parse_strv(self.env.gsettings_get(schema, k, path or None))
            items = [i for i in items if i not in added]
            items += [i for i in removed if i not in items]
            r = self.env.gsettings_set(schema, k, format_strv(items), path or None)
            if not r.ok:
                problems.append(f"{schema} {k}: {r.err.strip()}")
                continue
            e["added"] = [i for i in e["added"] if i not in added]
            e["removed"] = [i for i in e["removed"] if i not in removed]
            left = e["added"] + e["removed"]
            if not left:
                del self.data["lists"][key]
            else:
                # Keep owners explicit for what stays, then the record's own target is theirs.
                e["by"] = {i: list_owner(e, i) for i in left}
                e["target"] = e["by"][left[0]]
        for tid, e in list(self.data["flatpak"].items()):
            if not mine(e):
                continue
            try:
                _flatpak_undo(self.env, e)
                del self.data["flatpak"][tid]
            except (OSError, ValueError, configparser.Error) as err:
                problems.append(_("Flatpak overrides: {error}").format(error=err))
        for key, e in list(self.data["commands"].items()):
            if not mine(e):
                continue
            if (not self.env.which(e["undo"][0])
                    or (e["undo"][:2] == ["flatpak", "run"] and len(e["undo"]) > 2
                        and not self.env.flatpak_installed(e["undo"][2]))):
                # The app is gone (VS Code removed): nothing of ours is left to undo, and a
                # record kept for it would count as "still applied" for ever.
                del self.data["commands"][key]
                continue
            r = self.env.run(e["undo"])
            if r.ok:
                del self.data["commands"][key]
            else:
                problems.append(f"{' '.join(e['undo'])}: {r.err.strip()}")
        try:
            self.save()
        except OSError as err:
            # A full disk: what was put back stays so, and the stored originals stay too
            # (only a saved manifest lets them go), so the next Restore can finish.
            problems.append(plain_error(err, self.env.home, self.manifest_path))
        return problems

    def _restore_file(self, key: str, e: dict, new_dirs: set[str]) -> str | None:
        """Put one recorded file back. Returns a problem, or None. A link in the way below
        an app's own folder writes nothing and keeps the record and the stored original:
        once the link is gone, the next Restore finishes the job."""
        p = Path(key)
        fs = self.files(p)
        try:
            if fs.is_dir(p) and not fs.is_symlink(p):
                # Not something we wrote: never delete a folder the user made there.
                if e["kind"] != "missing":
                    raise IsADirectoryError(_("is now a folder, left as it is"))
                del self.data["files"][key]
                return None
            # Read the copy first, so a lost backup never costs the current file.
            try:
                original = Path(e["copy"]).read_bytes() if e["kind"] == "file" else None
            except FileNotFoundError:
                # The stored original is gone (deleted by hand, a cleaner app). Nothing can
                # bring it back, so the record goes too: kept, it would fail every Restore
                # for good. The file stays as it is.
                del self.data["files"][key]
                return _("{path}: the saved copy of your original was lost, so this file was left "
                         "as it is (it may still have the Fedora Glass look)").format(path=p)
            if e.get("edits") and e.get("wrote") and e["kind"] in ("file", "missing") and \
                    fs.is_file(p) and not fs.is_symlink(p) and \
                    (e.get("changed") or not self.is_ours(p, e, fs)):
                # Another app's settings, changed since the first Apply: take only our
                # keys out.
                return self._unmerge_file(key, p, e, original, fs)
            if e.get("wrote") and (fs.exists(p) or fs.is_symlink(p)) and \
                    not self.is_ours(p, e, fs) and not self._has_header(p, fs):
                # Something else replaced what we wrote since Apply (a theme installer
                # writing its own gtk.css, a link to its folder): that is the user's look
                # now, as at the next Apply (see record_file). Deleting it, or putting the
                # older original over it, would lose it. A link planted in a shared folder
                # (an Obsidian vault) is never followed into someone else's file either.
                if e.get("copy"):
                    self._used_copies.append(e["copy"])
                del self.data["files"][key]
                return None
            if e.get("wrote") and e.get("edits") and e["kind"] in ("file", "symlink") \
                    and not (fs.exists(p) or fs.is_symlink(p)):
                # The app is gone, and its settings with it (the user removed it after Apply):
                # a file of an app's own, where we only set a few keys, is not ours to bring
                # back. (A whole file of ours that replaced the user's still goes back.)
                if e.get("copy"):
                    self._used_copies.append(e["copy"])
                del self.data["files"][key]
                return None
            if fs.is_symlink(p) or (fs.exists(p) and original is None):
                # A stored copy is written over the file in one step (atomic_write), so a kill
                # in between never leaves the user's file missing; only a link, or a file
                # that was not there before, has to go first.
                fs.unlink(p)
            if e["kind"] == "symlink":
                fs.symlink(e["link"], p)
            elif original is not None:
                fs.write(p, original, e.get("mode", 0o644))
                self._used_copies.append(e["copy"])
            new_dirs.update(e.get("new_dirs", []))
            del self.data["files"][key]
        except LinkInside as err:
            return str(err)
        except OSError as err:
            return plain_error(err, self.env.home, p)
        return None

    def _unmerge_file(self, key: str, p: Path, e: dict, original: bytes | None,
                      fs: _Plain | Box = PLAIN) -> str | None:
        try:
            current = fs.read_text(p)       # a CRLF file keeps its CRLF
            before = original.decode("utf-8") if original is not None else None
        except LinkInside:
            raise                           # nothing read through it: the record stays
        except (OSError, UnicodeDecodeError):
            current = before = None
        out = unmerge(current, before, e["edits"]) if current is not None else None
        if out is not None and out != current:
            # Written before the record goes: a write that fails (a full disk) keeps the
            # record and the stored original, so the next Restore can finish the job.
            fs.write(p, out.encode("utf-8"), fs.mode(p))
        if e.get("copy"):
            self._used_copies.append(e["copy"])
        del self.data["files"][key]
        if out is None:
            # Can't read it any more (VS Code allows comments): leave the user's file as
            # it is rather than wipe what they changed since.
            return _("{path}: changed since Apply and can't be read, so it was left as it is").format(path=p)
        return None

    def _restore_folder(self, key: str, e: dict) -> str | None:
        """Turn a folder we made back into the link it was. Anything the user has since
        put in it stays, and then so does the folder."""
        p = Path(key)
        try:
            if p.is_symlink():
                del self.data["dirlinks"][key]      # already a link again
                return None
            if p.is_dir():
                made = set(e.get("made", []))
                yours = sorted(q.name for q in p.iterdir() if q.name not in made or not q.is_symlink())
                if yours:
                    # The user's own files are in it, so the folder stays. Its links to the
                    # theme stay too: without them GTK would lose the theme's gtk.css and
                    # assets. 1.5.7 took them away and kept only the user's files, so the
                    # ones missing are made again (never over a file of the user's).
                    real = (p.parent / e["link"]).resolve()
                    for name in sorted(made):
                        q, src = p / name, real / name
                        if not q.exists() and not q.is_symlink() and (src.exists() or src.is_symlink()):
                            q.symlink_to(src)
                    owner = Path(e["link"]).parent.name or e["link"]
                    files = ", ".join(yours[:3]) + (", ..." if len(yours) > 3 else "")
                    return _("Kept your {folder} folder because it has files you added "
                             "({files}). It still uses {owner}. To get your link to {owner} back, "
                             "move those files out and press Restore original again.").format(
                                 folder=p.name, files=files, owner=owner)
                for name in made:
                    (p / name).unlink()
                p.rmdir()
            p.symlink_to(e["link"])
            del self.data["dirlinks"][key]
        except OSError as err:
            owner = Path(e["link"]).parent.name or e["link"]
            if err.errno in (errno.ENOTEMPTY, errno.EEXIST):
                return _("Kept your {folder} folder because it has files you added. "
                         "Your link to {owner} was not restored.").format(folder=p.name, owner=owner)
            return _("Couldn't restore your {folder} link to {owner}: {reason}.").format(
                folder=p.name, owner=owner, reason=err.strerror or err)
        return None

    def only_folders_left(self) -> bool:
        """Whether all that is left is folders kept for the user's own files. A full Restore
        leaves just that, also from 1.5.7, which wrote no 'restored' mark: every file and
        setting of ours went back, so the look is off. An Apply always leaves more."""
        return bool(self.data["dirlinks"]) and not any(
            self.data[k] for k in self.SECTIONS if k not in ("dirlinks", "lists")) and not any(
            e.get("added") or e.get("removed") for e in self.data["lists"].values())

    def targets_with_changes(self) -> set[str]:
        out = set()
        for name, section in self.data.items():
            for e in section.values():
                if name == "lists":
                    # An emptied record holds nothing of ours.
                    out |= {list_owner(e, i) for i in e.get("added", []) + e.get("removed", [])}
                else:
                    out.add(e["target"])
        return out


def _setting_gone(env: Env, schema: str, key: str, path: str | None) -> bool:
    """Whether a key no longer exists at all (its app and schema were removed). Asked only
    after a put-back failed, so a passing hiccup never costs the record."""
    return key not in env.gsettings_keys(schema, path)


def _put_back(env: Env, schema: str, key: str, path: str | None, e: dict):
    """Give a key back the value it had before Apply. When that was the key's default, reset
    it, so it follows its default again instead of pinning today's default as the user's own
    value (an app update can then still change it)."""
    if env.gsettings_is_default(schema, key, e["value"], path):
        return env.gsettings_reset(schema, key, path)
    return env.gsettings_set(schema, key, e["value"], path)


# ---- Flatpak global override (a GLib keyfile flatpak itself reads) ---------------
def _flatpak_file(env: Env) -> Path:
    return env.data / "flatpak/overrides/global"


def _flatpak_read(path: Path) -> configparser.RawConfigParser:
    cp = configparser.RawConfigParser(delimiters=("=",), comment_prefixes=("#",), strict=False)
    cp.optionxform = str  # keys are case-sensitive
    if path.is_file():
        # Bytes that aren't UTF-8 (a hand edit in another encoding) are carried through as
        # they are: Restore must still take our own entries out of the file.
        cp.read_string(path.read_text(encoding="utf-8", errors="surrogateescape"))
    return cp


def _drop_if_empty(text: str, section: str) -> str:
    """`text` without [section] when nothing but blank lines is left in it (the section our
    own key was in alone; Apply put it there, with a blank line before it)."""
    lines, start, end = _ini_section(text, section)
    if start is None or any(ln.strip() for ln in lines[start + 1:end]):
        return text
    del lines[start:end]
    if start == len(lines) and start and not lines[-1].strip():
        del lines[-1]
    return "".join(lines)


def _flatpak_write(path: Path, cp: configparser.RawConfigParser, keys: list[tuple[str, str]]) -> None:
    """Make the file say what `cp` says for `keys` (ours) and leave every other byte as it
    is: the user's comments, order and blank lines, and the file's own mode."""
    try:
        text = path.read_bytes().decode("utf-8", "surrogateescape") if path.is_file() else ""
    except OSError:
        text = ""
    new = text
    for sec, key in keys:
        if cp.has_option(sec, key):
            new = ini_set(new, sec, {key: cp.get(sec, key)})
        elif ini_get(new, sec, key) is not None:
            new = _drop_if_empty(ini_del(new, sec, key), sec)
    # Unchanged (every Apply after the first): Flatpak and whatever watches the file are
    # not woken for nothing.
    write_if_changed(path, new.encode("utf-8", "surrogateescape"), _kept_mode(path, 0o644))


def _fs_list(cp: configparser.RawConfigParser) -> list[str]:
    raw = cp.get("Context", "filesystems", fallback="")
    return [x for x in raw.split(";") if x]


def _set_fs(cp: configparser.RawConfigParser, items: list[str]) -> None:
    if items:
        if not cp.has_section("Context"):
            cp.add_section("Context")
        cp.set("Context", "filesystems", ";".join(items) + ";")
    elif cp.has_option("Context", "filesystems"):
        cp.remove_option("Context", "filesystems")


# Spellings Flatpak takes for the same folders (see flatpak_context_parse_filesystem).
_FS_SPELLINGS = (("~/.config", "xdg-config"), ("~", "home"))
# Grants that hold the whole home folder, so everything below xdg-config too.
_FS_WHOLE = ("host", "home")


def _fs_entry(item: str) -> tuple[str, str, bool]:
    """One `filesystems=` entry as (folder, mode, blocked): '!xdg-config/gtk-4.0' is
    ('xdg-config/gtk-4.0', 'rw', True), '~/.config/gtk-4.0:ro' ('xdg-config/gtk-4.0', 'ro',
    False). A plain grant is read-write, as Flatpak takes it."""
    blocked = item.startswith("!")
    s, mode = (item[1:] if blocked else item), "rw"
    for suffix in (":ro", ":rw", ":create"):
        if s.endswith(suffix):
            s, mode = s[:-len(suffix)], suffix[1:]
            break
    s = s.rstrip("/") or s
    for spelt, name in _FS_SPELLINGS:
        if s == spelt or s.startswith(spelt + "/"):
            s = name + s[len(spelt):]
            break
    return s, mode, blocked


def _fs_covers(outer: str, inner: str) -> bool:
    """Whether a rule for folder `outer` also holds for `inner` (the same folder or one in it)."""
    return outer == inner or inner.startswith(outer + "/") or \
        (outer in _FS_WHOLE and inner.split("/", 1)[0] in ("home", "xdg-config"))


def _users_rule(own: list[str], grant: str) -> str | None:
    """What the user's own entries (`own`, Fedora Glass's taken out) already say about the
    folder of our read-only `grant`: 'blocked' when they keep apps away from it, 'open'
    when apps can already read it (or write it), None when they say nothing. Flatpak takes
    the last entry for a folder; one for the folder itself counts before one for a folder
    above it. A read-only grant of ours added after theirs would replace their rule: a
    block would become a read grant, a write grant read-only."""
    folder = _fs_entry(grant)[0]
    same = [e for e in map(_fs_entry, own) if e[0] == folder]
    if same:
        return "blocked" if same[-1][2] else "open"
    above = [e for e in map(_fs_entry, own) if _fs_covers(e[0], folder)]
    # `!home` / `!host` (what hardening guides and Flatseal's "no home" write) drop only that
    # whole-home grant: Flatpak keys each entry on its own, so a narrower grant such as ours
    # is still given. They say nothing about our folder. A block on a nearer folder above it
    # (`!xdg-config`) is taken as the user's wish to keep apps out of it.
    if any(blocked and f not in _FS_WHOLE for f, _m, blocked in above):
        return "blocked"
    return "open" if any(not blocked for _f, _m, blocked in above) else None


FLATPAK_KEPT = N_("Your own Flatpak settings keep apps away from {folder}, so Flatpak apps keep "
                  "their own look there. Left as you set it.")


def _fs_folder(grant: str) -> str:
    folder = _fs_entry(grant)[0]
    if folder == "xdg-config" or folder.startswith("xdg-config/"):
        return "~/.config" + folder[len("xdg-config"):]
    return "~" + folder[len("home"):] if folder.split("/", 1)[0] == "home" else folder


def _flatpak_apply(env: Env, target: str, a: FlatpakOverride, backup: Backup) -> list[str]:
    """Add the grants of `a` to the user's global Flatpak override. Returns notes for the
    results: the folders the user's own rules keep apps away from, left so."""
    path = _flatpak_file(env)
    cp = _flatpak_read(path)
    if target not in backup.data["flatpak"]:
        # Whether the file was ours to make (nothing there before, or only what another part of
        # ours made), and the folders that makes: Restore then takes them away again instead
        # of leaving an empty file.
        before = next((r for r in backup.data["flatpak"].values() if r.get("absent")), None)
        made: list[str] = []
        if before is not None:
            made = list(before.get("new_dirs", []))
        elif not path.exists() and not path.is_symlink():
            d = path.parent
            while d != d.parent and not d.exists():
                made.append(str(d))
                d = d.parent
        backup.data["flatpak"][target] = {"target": target, "filesystems": [], "env": {},
                                          "absent": before is not None or not (path.exists() or path.is_symlink()),
                                          "new_dirs": made}
    rec = backup.data["flatpak"][target]
    fs = _fs_list(cp)
    notes: list[str] = []
    for f in a.filesystems:
        # The user's own rule for that folder stays as it is: never weakened (their write
        # grant made read-only), never widened (their block opened). A grant of ours from an
        # earlier Apply that now stands against their rule is taken back.
        ours = set(rec["filesystems"])
        if (rule := _users_rule([x for x in fs if x not in ours], f)) is not None:
            if f in rec["filesystems"]:
                rec["filesystems"].remove(f)
                fs = [x for x in fs if x != f]
            if rule == "blocked":
                notes.append(tr(FLATPAK_KEPT).format(folder=_fs_folder(f)))
            continue
        if f not in fs:
            fs.append(f)
            if f not in rec["filesystems"]:
                rec["filesystems"].append(f)
    for f in a.drop:
        if f in rec["filesystems"]:     # only a grant Fedora Glass added, never the user's own
            rec["filesystems"].remove(f)
            if f in fs:
                fs.remove(f)
    _set_fs(cp, fs)
    for k, v in a.env:
        if not cp.has_section("Environment"):
            cp.add_section("Environment")
        if k not in rec["env"]:
            rec["env"][k] = cp.get("Environment", k, fallback=None)  # None: wasn't set
        cp.set("Environment", k, v)
    if not env.dry_run:
        backup.save()       # what was there before is on record before the file changes
        _flatpak_write(path, cp, [("Context", "filesystems"), *(("Environment", k) for k, _v in a.env)])
    return notes


def _flatpak_undo(env: Env, rec: dict) -> None:
    path = _flatpak_file(env)
    if not path.is_file():
        return
    cp = _flatpak_read(path)
    _set_fs(cp, [f for f in _fs_list(cp) if f not in rec.get("filesystems", [])])
    for k, old in rec.get("env", {}).items():
        if old is None:
            if cp.has_option("Environment", k):
                cp.remove_option("Environment", k)
        else:
            cp.set("Environment", k, old)
    _flatpak_write(path, cp, [("Context", "filesystems"), *(("Environment", k) for k in rec.get("env", {}))])
    if rec.get("absent") is True:
        # No file before Apply, and nothing left in it now: take it away rather than leave 0 bytes.
        try:
            empty = path.is_file() and not path.is_symlink() and not path.read_bytes().strip()
        except OSError:
            empty = False
        if empty:
            path.unlink()
            _remove_empty({d for d in rec.get("new_dirs", []) if isinstance(d, str)})


def _open_lock(path: Path):
    """The lock file, opened without following a link and without emptying it. A link in
    its place (a dotfiles tool, a sync app) is never the lock: opened for writing, it would
    empty whatever file it leads to, or make one somewhere else. It goes, and a file of our
    own takes its place."""
    def nofollow(p, flags):
        return os.open(p, flags | os.O_NOFOLLOW, 0o600)
    try:
        return open(path, "a", opener=nofollow)
    except OSError as e:
        if e.errno != errno.ELOOP:
            raise
    path.unlink()
    return open(path, "a", opener=nofollow)


# Told as each part of an Apply starts: (index from 0, number of parts, the part's name).
Progress = Callable[[int, int, str], None]


class Engine:
    def __init__(self, env: Env | None = None, targets: list[Target] | None = None):
        self.env = env or Env()
        self._targets = targets
        self._notes: list[str] = []
        self._settings_missing = False

    @property
    def targets(self) -> list[Target]:
        # The parts' modules are loaded when the parts are first needed, not with the
        # Engine: the step before login (fedora-glass before-login, at every login) almost
        # always finds the glass up to date and needs none of them.
        if self._targets is None:
            self._targets = all_targets()
        return self._targets

    @targets.setter
    def targets(self, targets: list[Target]) -> None:
        self._targets = targets

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        """One Apply/Revert at a time (the app and the dark/light watcher may race)."""
        d = self.env.state / "liquid-glass"
        try:
            d.mkdir(parents=True, exist_ok=True)
            f = _open_lock(d / "lock")
        except OSError as e:
            # A folder or lock that isn't ours to write (left by a run as root, say).
            raise LockUnavailable(_("Fedora Glass can't use its folder {folder} ({error}). Nothing was changed. "
                                    "Check that the folder belongs to you.").format(folder=d, error=e.strerror or e)) from e
        with f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.env.forget_cache()     # extensions may have come or gone since last time
            self.env._keep_appimages = True
            try:
                yield
            finally:
                self.env._keep_appimages = False
                self.env._appimages = None
                fcntl.flock(f, fcntl.LOCK_UN)

    def glass_running(self, settings: Settings) -> bool:
        """False only when our glass is wanted but GNOME Shell isn't running it yet."""
        glass = next((t for t in self.targets if isinstance(t, GlassEffects)), None)
        if glass is None or not settings.target_enabled(glass.id) or not glass.detect(self.env).available:
            return True
        return GlassEffects.running(self.env)

    def context(self, settings: Settings, check_glass: bool = False) -> Context:
        high_contrast = self.env.high_contrast()
        if high_contrast and not settings.reduce_transparency:
            # High Contrast asks for solid surfaces: no see-through glass anywhere, for
            # as long as it is on. The user's own setting is left as it is.
            settings = dataclasses.replace(settings, reduce_transparency=True)
        accent = self.env.system_accent()
        dark = palette.build(settings, dark=True, system_accent=accent)
        light = palette.build(settings, dark=False, system_accent=accent)
        if settings.scheme == "auto":
            use_dark = self.env.prefers_dark()
        else:
            use_dark = settings.scheme == "dark"
        return Context(settings=settings, tokens=dark if use_dark else light,
                       dark=dark, light=light, env=self.env,
                       glass_running=self.glass_running(settings) if check_glass else True,
                       high_contrast=high_contrast)

    def plan(self, settings: Settings) -> dict[str, list[Action]]:
        ctx = self.context(settings)
        out: dict[str, list[Action]] = {}
        for t in self.targets:
            if settings.target_enabled(t.id) and t.detect(self.env).available:
                out[t.id] = t.plan(ctx)
        return out

    def is_applied(self) -> bool:
        """True while anything Fedora Glass changed is still in place."""
        try:
            return bool(Backup(self.env).targets_with_changes())
        except BackupUnreadable:
            return True     # a backup is there, just damaged: Restore says so

    def look_on(self) -> bool:
        """True while the glass look is wanted: applied, and not taken away by Restore
        original since. What the watcher and the upgrade step follow (is_applied alone
        stays true when Restore had to leave something behind)."""
        try:
            backup = Backup(self.env)
        except BackupUnreadable:
            return False    # the watcher stays out of the way until the user sees why
        return bool(backup.targets_with_changes()) and not backup.only_folders_left() \
            and not restored_path(self.env).exists()

    def apply(self, settings: Settings, only: set[str] | None = None, if_applied: bool = False,
              applied_only: bool = False, progress: Progress | None = None) -> list[Result]:
        try:
            return self._apply_locked(settings, only, if_applied, applied_only, progress)
        except LockUnavailable as e:
            return [Result("backup", _("Backup"), "failed", str(e))]

    def _apply_locked(self, settings: Settings, only: set[str] | None, if_applied: bool,
                      applied_only: bool, progress: Progress | None) -> list[Result]:
        """`if_applied`: only while the look is on (see look_on), checked once the lock is
        held (the dark/light watcher can wait on a Restore or `dnf remove` and must not
        re-apply after). Without it, this is the user's own Apply, which turns the look on.
        `applied_only`: only the targets that are applied now (the watcher: a part the user
        never applied, or restored on its own, stays as it is).
        `progress(index, total, name)`: told as each part starts (the app shows it), so one
        call does every part: one lock, one read of the extensions' schemas."""
        with self._locked():
            if if_applied and not self.look_on():
                return []
            if not runs_installed_version():
                # The new version takes over: the watcher restarts as it within a minute
                # (Watcher.poll), and an app left open asks to be opened again.
                return [] if if_applied else [Result("apply", _("Apply"), "failed", tr(UPDATED_SINCE_OPENED))]
            try:
                have = Backup(self.env).targets_with_changes()
            except BackupUnreadable as e:
                # Changing anything now would record today's look as the "original".
                return [Result("backup", _("Backup"), "failed", str(e))]
            # Only an Apply of every part says the look is this version's (see _apply).
            full = only is None
            if applied_only:
                only = have if only is None else only & have
                if not only:
                    return []
            if not if_applied and not self.env.dry_run:
                _clear_restored(self.env)
                note_applied_style(self.env)
            return self._apply(settings, only, full=full, progress=progress, auto=if_applied)

    def _apply(self, settings: Settings, only: set[str] | None, full: bool = False,
               progress: Progress | None = None, auto: bool = False) -> list[Result]:
        """`auto`: Fedora Glass applies by itself (the watcher, the update steps), so an
        extension the user switched off since stays off (see _run_actions), except in a
        part the user's own Apply left waiting for the glass (read_pending_asked)."""
        try:
            ctx = self.context(settings, check_glass=True)
            backup = Backup(self.env)
            backup.tidy_folders()
        except OSError as e:
            # A full disk, a folder that can't be read: say so like any failed part. Raised,
            # it would end the watcher, and its user service would start it again and again.
            return [Result("apply", _("Apply"), "failed", _("Couldn't start: {error}").format(
                error=plain_error(e, self.env.home)))]
        results: list[Result] = []
        pending, asked = read_pending(), read_pending_asked()
        waiting, held = set(pending), set()
        todo = [t for t in self.targets if not only or t.id in only]
        for i, t in enumerate(todo):
            if progress is not None:
                with contextlib.suppress(Exception):    # the app's progress line never stops an Apply
                    progress(i, len(todo), tr(t.name))
            if not settings.target_enabled(t.id):
                waiting.discard(t.id)           # turned off: nothing left to finish at login
                if t.id in backup.targets_with_changes():
                    # Turning the glass off takes the extension off GNOME's list, which
                    # restarts the extensions after it: ArcMenu is set aside for that
                    # moment, as in Restore original (see park_arcmenu).
                    parked = isinstance(t, GlassEffects) and not self.env.dry_run and park_arcmenu(self.env)
                    try:
                        probs = backup.restore(t.id)
                    finally:
                        if parked:
                            unpark_arcmenu(self.env)
                    results.append(Result(t.id, tr(t.name), "failed" if probs else "reverted", "; ".join(probs)))
                continue
            det = t.detect(self.env)
            if not det.available:
                waiting.discard(t.id)
                results.append(Result(t.id, tr(t.name), "skipped", det.detail))
                continue
            # A see-through panel or menu with no glass behind it looks broken, and changing
            # Dash to Panel and ArcMenu mid-session for nothing only risks them. So Shell parts
            # wait until the glass extension runs (after the next login), and the watcher
            # (`fedora-glass watch`) finishes them then.
            if t.waits_for_glass and not ctx.glass_running:
                waiting.add(t.id)
                held.add(t.id)
                results.append(Result(t.id, tr(t.name), "info", tr(WAITING)))
                continue
            waiting.discard(t.id)
            actions: list[Action] = []
            self._notes = []        # what _run_actions has to say about this part
            self._settings_missing = False
            try:
                backup.give_back(t.id, t.gives_back(self.env))
                actions = t.plan(ctx)
                left = self._unsafe_links(actions, backup)
                inside = self._links_inside(actions, backup)
                if left or inside:
                    results.append(Result(t.id, tr(t.name), "skipped", " ".join(
                        [tr(LINK_LEFT).format(folder=_tilde(f, self.env.home)) for f in left]
                        + [str(LinkInside(f, self.env.home)) for f in inside])))
                    continue
                # A part the user's own Apply left waiting is finished as they asked.
                errs = self._run(t.id, actions, backup, auto and t.id not in asked)
                if not errs:
                    backup.retire(t.id, {str(a.path) for a in actions if isinstance(a, WriteFile)})
            except LinkInside as e:
                # The app put a link in its own folder after the plan: nothing went through it.
                errs = [str(e)]
            except Exception as e:  # a broken target must not stop the others
                errs = [plain_error(e, self.env.home)]
            try:
                backup.save()
            except OSError as e:
                # A full disk: this part failed, said once (its own save above may have said it).
                if (msg := plain_error(e, self.env.home, backup.manifest_path)) not in errs:
                    errs.append(msg)
            if errs:
                results.append(Result(t.id, tr(t.name), "failed", "; ".join(errs)))
            elif not actions:
                results.append(Result(t.id, tr(t.name), "info", " ".join(tr(n) for n in t.live_notes(ctx)) or tr(t.summary)))
            elif self._settings_missing:
                # Not one of its settings is there: "applied" would be untrue.
                results.append(Result(t.id, tr(t.name), "skipped", tr(SETTINGS_MISSING).format(name=tr(t.name))))
            elif self._notes:
                results.append(Result(t.id, tr(t.name), "info", " ".join(self._notes)))
            elif (step := getattr(t, "manual_step", lambda _env: None)(self.env)):
                # Our colour file is in, but the user's own settings file was not changed.
                results.append(Result(t.id, tr(t.name), "info", step))
            else:
                results.append(Result(t.id, tr(t.name), "applied"))
        try:
            marked = (asked if auto else asked | held) & waiting
            if (waiting != pending or marked != asked) and not self.env.dry_run:
                _write_pending(waiting, marked)
            self._write_tokens(ctx)
        except OSError as e:
            results.append(Result("tokens", _("Colours for other apps"), "failed", plain_error(e, self.env.home)))
        # This Apply switched the glass extension back on (after Restore original, or after
        # turning "Fedora Glass effects" off and on): GNOME Shell already knows it and starts
        # it right away, so the parts that wait for the glass are finished now, not after a
        # restart. A brand-new extension still waits for the next login.
        glass_on = any(r.target == GlassEffects.id and r.status == "applied" for r in results) \
            and (not auto or self.env.extension_on(GLASS_UUID))     # left off: it won't start
        if waiting and glass_on and not ctx.glass_running and not self.env.dry_run and self._glass_starts():
            later = self._apply(settings, set(waiting), auto=auto)
            done = {r.target for r in later}
            results = [r for r in results if r.target not in done] + later
        if full and not self.env.dry_run:
            self._stamp(results)
        return results

    def _stamp(self, results: list[Result]) -> None:
        """After an Apply of every part: say the look is this version's, so the upgrade step
        (update_after_upgrade) leaves it alone from now on. Not after `--only gtk4`: the
        other parts must still be updated. A part that fails gets one more try: the first
        time it fails the stamp waits, and the parts that failed are noted; once a full
        Apply fails only on parts noted so (they failed both times), the stamp is written
        anyway. Otherwise one part that always fails (a broken theme folder, a file the
        user locked) would have every login apply everything again, for nothing."""
        failed = {r.target for r in results if r.status == "failed"}
        note = failed_parts_path(self.env)
        with contextlib.suppress(OSError):
            if failed and not failed <= _read_failed_parts(self.env):
                atomic_write(note, json.dumps({"version": __version__, "failed": sorted(failed)}).encode(), 0o600)
                return
            write_if_changed(applied_version_path(self.env), f"{__version__}\n".encode(), 0o600)
            note.unlink(missing_ok=True)

    # Extension states (GNOME's ExtensionState): 1 running, 3 error, 4 out of date.
    _GLASS_STARTING = (2.0, 6.0, 7.0, 8.0)

    def _glass_starts(self, wait_s: float = 6.0, step_s: float = 0.25) -> bool:
        """Whether GNOME Shell starts the glass extension now that Apply switched it on.
        False at once when the Shell doesn't know it yet (it only finds new ones at login)."""
        waited = 0.0
        while True:
            state, _err = extension_info(self.env, GLASS_UUID)
            if state == 1.0:
                return True
            if state not in self._GLASS_STARTING or waited >= wait_s:
                return False
            self.env.sleep(step_s)
            waited += step_s

    def revert(self, target: str | None = None) -> list[str]:
        try:
            return self._revert_locked(target)
        except LockUnavailable as e:
            return [str(e)]

    def _revert_locked(self, target: str | None) -> list[str]:
        with self._locked():
            try:
                backup = Backup(self.env)
            except BackupUnreadable as e:
                return [str(e)]     # nothing to restore from: change nothing, say why
            parked = not self.env.dry_run and target in (None, "glass") and park_arcmenu(self.env)
            try:
                problems = backup.restore(target)
            finally:
                if parked:
                    unpark_arcmenu(self.env)
            if not self.env.dry_run:
                _write_pending(set() if target is None else read_pending() - {target}, read_pending_asked())
                if target is None:
                    with contextlib.suppress(OSError):
                        atomic_write(restored_path(self.env), b"", 0o600)
            if target is None and not problems and not self.env.dry_run:
                for name in ("tokens.json", "tokens-dark.json", "tokens-light.json"):
                    with contextlib.suppress(OSError):
                        (config_dir() / name).unlink()   # apps that read them go back to their own look
                with contextlib.suppress(OSError):
                    applied_version_path(self.env).unlink()
                with contextlib.suppress(OSError):
                    failed_parts_path(self.env).unlink()
                with contextlib.suppress(OSError):
                    applied_style_path(self.env).unlink()
            return problems

    # ---- internals ------------------------------------------------------------
    @staticmethod
    def _unsafe_links(actions: list[Action], backup: Backup) -> list[Path]:
        """The linked folders these actions would write through that aren't safe to."""
        paths = [a.path for a in actions if isinstance(a, WriteFile)]
        paths += [p for a in actions if isinstance(a, Command) for p in a.touches]
        return sorted({f for p in paths if (f := backup.unsafe_link(p)) is not None})

    @staticmethod
    def _links_inside(actions: list[Action], backup: Backup) -> list[Path]:
        """The links on the way to these actions' files below an app's own folder: the part
        is left alone, and says why (the writes would refuse them anyway, see safefs)."""
        paths = [a.path for a in actions if isinstance(a, WriteFile)]
        paths += [p for a in actions if isinstance(a, Command) for p in a.touches]
        found = set()
        for p in paths:
            if (fs := backup.files(p)) is PLAIN:
                continue
            try:
                fs.lstat(p)
            except LinkInside as e:
                found.add(e.folder)
            except OSError:
                pass                # anything else in the way: the write says what
        return sorted(found)

    def _record_originals(self, tid: str, actions: list[Action], backup: Backup) -> None:
        """Record what every file and setting of this target holds now, and save that,
        before the first change. An Apply stopped half way (the app killed, the PC off)
        then still has the originals: the next Apply must never take the glass it left
        behind for the user's own look. A save with nothing new writes nothing."""
        for a in actions:
            if isinstance(a, WriteFile):
                backup.record_file(tid, a.path, generated=not a.edits)
            elif isinstance(a, GSet):
                if a.key in self.env.gsettings_keys(a.schema, a.path):
                    backup.record_gsetting(tid, self.env, a)
            elif isinstance(a, Command) and self.env.which(a.argv[0]):
                for p in a.touches:
                    backup.record_file(tid, p)
                backup.record_command(tid, a)
        backup.save()

    def _run(self, tid: str, actions: list[Action], backup: Backup, auto: bool = False) -> list[str]:
        # This part's settings go out together at its end, one change per schema, written
        # in this process (see Env.gsettings_batch).
        with self.env.gsettings_batch():
            return self._run_actions(tid, actions, backup, auto)

    def _run_actions(self, tid: str, actions: list[Action], backup: Backup, auto: bool = False) -> list[str]:
        """Carry out one part's actions. Returns its errors; what it has to tell the user
        otherwise goes into self._notes."""
        errs: list[str] = []
        self._notes = []
        self._record_originals(tid, actions, backup)
        # Settings this part relies on that this PC doesn't have (an extension's schema not
        # found, keys renamed by its update), and whether anything else of it went through.
        wanted = missing = 0
        other = False
        for a in actions:
            if isinstance(a, (GSet, ListEdit)):
                wanted += 1
                if a.key not in self.env.gsettings_keys(a.schema, a.path):
                    missing += 1
            elif isinstance(a, (WriteFile, FlatpakOverride)) or \
                    (isinstance(a, Command) and self.env.which(a.argv[0])):
                other = True
        self._settings_missing = bool(wanted) and missing == wanted and not other
        for a in actions:
            if isinstance(a, WriteFile):
                if not self.env.dry_run:
                    data = a.content.encode() if isinstance(a.content, str) else a.content
                    fs = backup.files(a.path)
                    fs.write_if_changed(a.path, data, fs.kept_mode(a.path, a.mode))
                    if (rec := backup.data["files"].get(str(a.path))) is not None:
                        rec["wrote"] = hashlib.sha256(data).hexdigest()
                        if a.edits:
                            rec["edits"] = json.loads(json.dumps(a.edits))
                        else:
                            rec.pop("edits", None)
            elif isinstance(a, GSet):
                if a.key not in self.env.gsettings_keys(a.schema, a.path):
                    if not a.optional:
                        errs.append(_("missing setting {schema} {key}").format(schema=a.schema, key=a.key))
                    continue
                gkey = f"{a.schema}|{a.path or ''}|{a.key}"
                fresh = gkey not in backup.data["gsettings"]
                if not backup.record_gsetting(tid, self.env, a):
                    continue
                if fresh:
                    backup.save()   # recorded only now (a GReset before it took the record)
                rec = backup.data["gsettings"][gkey]
                if a.keep_user_change and backup.changed_since(self.env, gkey, rec):
                    if a.own_apply_only and auto:
                        continue    # only the user's own Apply sets it again
                    if not a.picked or (a.value == rec["ours"] and not a.own_apply_only):
                        continue    # the user picked their own value after ours: it stays, as on Restore
                    # A new pick in Fedora Glass after one made elsewhere (a pointer from
                    # Tweaks): it is set, and Restore gives back that latest choice of theirs.
                    if not self.env.dry_run and (now := self.env.gsettings_get(a.schema, a.key, a.path)) is not None:
                        rec["value"] = now
                        backup.save()
                if self.env.gsettings_get(a.schema, a.key, a.path) == a.value:
                    # Already so: setting it again would still tell every listener (Dash to
                    # Panel rebuilds its panels for some keys) on each Apply and dark/light switch.
                    r = RunResult(0, "", "")
                else:
                    r = self.env.gsettings_set(a.schema, a.key, a.value, a.path)
                if not r.ok:
                    errs.append(f"{a.schema} {a.key}: {r.err.strip()}")
                elif a.keep_user_change and not self.env.dry_run:
                    rec["ours"] = a.value
            elif isinstance(a, GReset):
                if (err := backup.reset_gsetting(tid, self.env, a)):
                    errs.append(err)
            elif isinstance(a, ListEdit):
                if a.key not in self.env.gsettings_keys(a.schema, a.path):
                    continue
                items = parse_strv(self.env.gsettings_get(a.schema, a.key, a.path))
                key = f"{a.schema}|{a.path or ''}|{a.key}"
                rec = backup.data["lists"].get(key, {"target": tid, "added": [], "removed": []})
                # Each item remembers its own target, so turning one target off undoes only its items.
                by = {i: list_owner(rec, i) for i in rec["added"] + rec["removed"]}
                add, remove = a.add, a.remove
                if auto:
                    # Applied by itself (the watcher, an update): what the user switched off
                    # since stays off, in GNOME's Extensions app say. Switched off is gone
                    # after we added it, or on the list of switched-off ones. That list counts
                    # for one that was on before the first Apply, so never added by us. Only
                    # the user's own Apply switches it on again.
                    off = parse_strv(self.env.gsettings_get(a.schema, a.off_key, a.path)) if a.off_key else []
                    add = tuple(i for i in add if i in items or (i not in rec["added"] and i not in off))
                    remove = ()
                changed = False
                for i in add:
                    if i not in items:
                        items.append(i)
                        changed = True
                        if i not in rec["added"]:
                            rec["added"].append(i)
                            by[i] = tid
                for i in remove:
                    if i in items:
                        items.remove(i)
                        changed = True
                        if i not in rec["removed"]:
                            rec["removed"].append(i)
                            by[i] = tid
                if changed:
                    # Only a real change is recorded, so an untouched list doesn't count as applied.
                    rec["by"] = by
                    backup.data["lists"][key] = rec
                    backup.save()   # our items are on record before the list changes
                    r = self.env.gsettings_set(a.schema, a.key, format_strv(items), a.path)
                    if not r.ok:
                        errs.append(f"{a.schema} {a.key}: {r.err.strip()}")
            elif isinstance(a, FlatpakOverride):
                self._notes += _flatpak_apply(self.env, tid, a, backup)
            elif isinstance(a, Command):
                if not self.env.which(a.argv[0]):
                    continue
                if self.env.dry_run:
                    continue
                r = self.env.run(list(a.argv), timeout=120)
                if not r.ok:
                    errs.append(f"{a.argv[0]}: {r.err.strip()[:200]}")
        return errs

    def _write_tokens(self, ctx: Context) -> None:
        if self.env.dry_run:
            return
        d = config_dir()
        write_if_changed(d / "tokens-dark.json", ctx.dark.to_json().encode())
        write_if_changed(d / "tokens-light.json", ctx.light.to_json().encode())
        write_if_changed(d / "tokens.json", ctx.tokens.to_json().encode())
