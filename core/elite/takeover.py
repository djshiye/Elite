"""Elite takes over separate copies of its extensions: `elite takeover`.

GNOME Shell loads an extension from the home folder (~/.local/share/gnome-shell/extensions/<uuid>)
in preference to the system-wide copy Elite installs under the same UUID. A copy someone installed
before Elite (from extensions.gnome.org, a project's own install script, or by hand) would keep
running instead of Elite's and never get Elite's updates. Elite never leaves such a duplicate: at
every login, before GNOME Shell starts (elite-takeover.service, ordered before
gnome-session-pre.target), `elite takeover --login` moves each one into a backup folder, so only
Elite's copy loads. Copies installed as packages are replaced by the package manager when Elite is
installed (the packages say so), so the home folder is the only place left to look.

Nothing else changes. Settings live in GNOME's settings database and in ~/.config, not in the
extension folder, so they carry over. Which extensions are on or off carries over too: the UUIDs
are the same, and `elite setup` keeps a module as the person had it (see setup.py).

Left alone:
  - a module whose own app puts its extension in the home folder (Everglass): that copy is how
    it works, and `elite setup` has the app refresh it from Elite's version;
  - third-party modules, of which Elite has none now: `elite setup` installs them in the home folder
    from extensions.gnome.org, so that copy is Elite's (the four it had until Everbar took over from
    them are succession.py's);
  - a module whose own copy the person brought back (`elite takeover --restore`), until they switch
    back (`elite takeover --use-elite`);
  - a copy for which Elite has no installed copy of its own, since moving it would leave nothing.

The other way round, `bring_back` returns a third-party copy an older Elite took over: Elite 0.1 moved
it aside for its own copy, and the upgrade to 0.2.0 took that one away. The same login step puts the
person's copy back before GNOME Shell starts, so an upgrade never costs anyone their taskbar, with no
download and no question. GNOME keeps the copy up to date from then on.

Backups go to ~/.local/share/elite/backup/<time>/<uuid>. Elite's state records where each came
from and its version, so the person is told once what happened (a desktop notification from
`elite setup` at login, then a note in the Elite app) and can put any copy back.
"""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import registry as _registry
from .shell import read_metadata, system_extension_dir, user_extension_dir, version_label
from .state import State, now_iso

APP_ID = "io.github.djshiye.Elite"    # the Elite app: the login notification is sent as it, and opens it


class TakeoverError(Exception):
    pass


def backup_root() -> Path:
    v = os.environ.get("XDG_DATA_HOME")
    base = Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "share"
    return base / "elite" / "backup"


@dataclass
class Moved:
    module_id: str
    name: str
    uuid: str
    source: str
    backup: str
    version: str | None          # the version of the copy that was moved aside
    elite_version: str | None    # the version of Elite's copy, which is used from now on


@dataclass
class TakeoverReport:
    moved: list[Moved] = field(default_factory=list)
    left: list[dict] = field(default_factory=list)      # {"module_id", "reason"}: seen, not moved
    errors: list[dict] = field(default_factory=list)    # {"module_id", "error"}
    brought_back: list[dict] = field(default_factory=list)   # {"module_id", "name", "version"}: bring_back

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def needs_relogin(self) -> bool:
        return bool(self.moved or self.brought_back)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "needs_relogin": self.needs_relogin,
                "moved": [asdict(m) for m in self.moved], "left": self.left, "errors": self.errors,
                "brought_back": self.brought_back}


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


def _exists(p: Path) -> bool:
    """True for anything at that path, a dangling link included (never follows the link)."""
    return os.path.lexists(p)


def _move(src: Path, dest: Path) -> None:
    """Move a folder (or a link to one) without following links. Same disk: one rename."""
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if _exists(dest):
        raise TakeoverError(f"{dest} is already there")
    try:
        os.rename(src, dest)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
    # Another disk: copy (links stay links), then remove the original.
    if src.is_symlink():
        os.symlink(os.readlink(src), dest)
        os.unlink(src)
    elif src.is_dir():
        shutil.copytree(src, dest, symlinks=True)
        shutil.rmtree(src)
    else:
        shutil.copy2(src, dest, follow_symlinks=False)
        os.unlink(src)


def _backup_dest(stamp: str, uuid: str) -> Path:
    """A free place for one copy: <backup>/<time>/<uuid>, or <time>-2, -3 ... when that is taken."""
    root = backup_root()
    dest, n = root / stamp / uuid, 1
    while _exists(dest):
        n += 1
        dest = root / f"{stamp}-{n}" / uuid
    return dest


def _candidates(reg: _registry.Registry, only: list[str] | None = None) -> list[_registry.Module]:
    return [m for m in reg.modules
            if m.extension and not m.per_user and (not only or m.id in only)]


def separate_copies(reg: _registry.Registry | None = None, *, state_path: Path | None = None) -> list[dict]:
    """The separate copies `take_over` would move now (for the app and `elite takeover --check`)."""
    reg = reg if reg is not None else _registry.load()
    st = State(state_path).load()
    found = []
    for m in _candidates(reg):
        uuid = m.extension.uuid
        src = user_extension_dir(uuid)
        if not _exists(src) or m.id in st.own_copy:
            continue
        found.append({"module_id": m.id, "name": m.name, "uuid": uuid, "path": str(src),
                      "version": version_label(read_metadata(src)),
                      "elite_has_copy": system_extension_dir(uuid) is not None})
    return found


def take_over(reg: _registry.Registry | None = None, *, only: list[str] | None = None,
              state_path: Path | None = None, seen: bool = False) -> TakeoverReport:
    """Move every separate home-folder copy of an Elite extension into the backup folder.

    seen=True when the person asked for it themselves, so there is nothing to tell them later."""
    reg = reg if reg is not None else _registry.load()
    report = TakeoverReport()
    stamp = _stamp()
    with State.locked(state_path) as st:
        for m in _candidates(reg, only):
            uuid = m.extension.uuid
            src = user_extension_dir(uuid)
            if not _exists(src):
                continue
            if m.id in st.own_copy:
                report.left.append({"module_id": m.id, "reason": "own-copy"})
                continue
            elite_dir = system_extension_dir(uuid)
            if elite_dir is None:
                report.left.append({"module_id": m.id, "reason": "no-elite-copy"})
                continue
            dest = _backup_dest(stamp, uuid)
            version = version_label(read_metadata(src))
            try:
                _move(src, dest)
            except (OSError, TakeoverError) as e:
                report.errors.append({"module_id": m.id, "error": f"{src} could not be moved: {e}"})
                continue
            moved = Moved(m.id, m.name, uuid, str(src), str(dest), version,
                          version_label(read_metadata(elite_dir)))
            report.moved.append(moved)
            st.taken_over.setdefault(m.id, []).append(
                {"uuid": uuid, "from": moved.source, "backup": moved.backup, "version": version,
                 "elite_version": moved.elite_version, "at": now_iso(), "seen": seen})
    return report


def bring_back(reg: _registry.Registry | None = None, *, state_path: Path | None = None) -> TakeoverReport:
    """Put back the third-party copies an Elite older than 0.2.0 took over, where nothing is installed now.

    Left alone: one the person said no to installing, one set up since 0.2.0 (they removed it
    themselves), and a copy made for another GNOME version (`elite setup` installs a current one)."""
    from .setup import set_up_before_ego
    reg = reg if reg is not None else _registry.load()
    report = TakeoverReport()
    with State.locked(state_path) as st:
        for m in reg.modules:
            if not m.from_ego:
                continue
            dest = user_extension_dir(m.extension.uuid)
            if _exists(dest) or system_extension_dir(m.extension.uuid) is not None:
                continue
            if m.id in st.set_up and not set_up_before_ego(st.set_up[m.id]):
                continue
            if (st.failed.get(m.id) or {}).get("declined"):
                continue
            entry = _latest_backup(st.taken_over.get(m.id, []))
            if entry is None:
                continue
            meta = read_metadata(Path(entry["backup"]))
            shells = meta.get("shell-version")
            majors = {str(v).split(".")[0] for v in shells} if isinstance(shells, list) else set()
            if meta.get("uuid") != m.extension.uuid or reg.shell_major not in majors:
                continue
            try:
                _move(Path(entry["backup"]), dest)
            except (OSError, TakeoverError) as e:
                report.errors.append({"module_id": m.id, "error": f"{m.name} could not be put back: {e}"})
                continue
            entry["restored_at"] = now_iso()
            entry["seen"] = True
            report.brought_back.append({"module_id": m.id, "name": m.name, "version": entry.get("version")})
            with contextlib.suppress(OSError):
                Path(entry["backup"]).parent.rmdir()
    return report


def records(*, state_path: Path | None = None) -> dict[str, list[dict]]:
    return State(state_path).load().taken_over


def unseen(*, state_path: Path | None = None) -> list[dict]:
    """Takeovers the person hasn't looked at yet: the latest for each module, oldest first, with its module id."""
    latest = {}
    for mid, entries in records(state_path=state_path).items():
        for e in entries:                       # in the order they happened: the last one counts
            if not e.get("seen") and not e.get("restored_at"):
                latest[mid] = dict(e, module_id=mid)
    return sorted(latest.values(), key=lambda e: e.get("at") or "")


def restorable(*, state_path: Path | None = None) -> list[dict]:
    """For each module, the latest copy Elite took over that can still be put back, oldest first."""
    st = State(state_path).load()
    out = []
    for mid, entries in st.taken_over.items():
        e = None if mid in st.own_copy else _latest_backup(entries)
        if e is not None:
            out.append(dict(e, module_id=mid))
    return sorted(out, key=lambda e: e.get("at") or "")


# The app page each note opens when clicked (the app's "show-page" action): the takeover sheet, or
# the overview, where the login-glass reminder waits with its Turn On button.
NOTE_PAGES = {"takeover": "takeover", "login-glass": "overview"}


def _send_notification(summary: str, body: str, note_id: str = "takeover", page: str = "") -> bool:
    """A desktop notification from the Elite app. False when nothing could show it. note_id keeps
    different notes apart (a newer one with the same id replaces the older one); page: what a click opens.

    Sent as the app (org.gtk.Notifications, what GApplication uses), so it stays in the notification
    list after this short-lived command ends, shows Elite's name and icon, and, when clicked, starts
    the app if needed (it is D-Bus activatable) and opens the note's page (NOTE_PAGES). GNOME Shell
    drops a freedesktop notification tied to an app as soon as its sender exits, so that one is only
    the fallback, without the app link."""
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        return False
    note = {"title": GLib.Variant("s", summary), "body": GLib.Variant("s", body),
            "priority": GLib.Variant("s", "normal"),
            "default-action": GLib.Variant("s", "app.show-page"),
            "default-action-target": GLib.Variant("v", GLib.Variant(
                "s", page or NOTE_PAGES.get(note_id, "overview")))}
    try:
        bus.call_sync("org.gtk.Notifications", "/org/gtk/Notifications", "org.gtk.Notifications",
                      "AddNotification", GLib.Variant("(ssa{sv})", (APP_ID, note_id, note)),
                      None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
        return True
    except GLib.Error:
        pass
    try:
        bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify",
                      GLib.Variant("(susssasa{sv}i)", ("Elite", 0, APP_ID, summary, body, [], {}, -1)),
                      GLib.VariantType("(u)"), Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
        return True
    except GLib.Error:
        return False


def _withdraw_notification(note_id: str) -> None:
    """Take a note out of GNOME's list (it stays there over logins), when what it says is no longer so."""
    from gi.repository import Gio, GLib
    with contextlib.suppress(GLib.Error):
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
            "org.gtk.Notifications", "/org/gtk/Notifications", "org.gtk.Notifications", "RemoveNotification",
            GLib.Variant("(ss)", (APP_ID, note_id)), None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None)


def notify(reg: _registry.Registry | None = None, *, state_path: Path | None = None, send=None) -> bool:
    """Tell the person once, at login, that Elite took over copies they had (run by `elite setup`).

    Clicking the notification opens the Elite app, which shows the details and can put a copy back.
    Each takeover is announced once; if no notification could be shown, the next login tries again.
    True when a notification went out."""
    with State.locked(state_path) as st:
        fresh = {mid: [e for e in entries if not (e.get("seen") or e.get("restored_at") or e.get("notified"))]
                 for mid, entries in st.taken_over.items()}
        fresh = {mid: entries for mid, entries in fresh.items() if entries}
        if not fresh:
            return False
        if len(fresh) == 1:
            mid = next(iter(fresh))
            try:
                name = (reg if reg is not None else _registry.load()).get(mid).name
            except (KeyError, OSError, ValueError, _registry.RegistryError):
                name = mid
            summary = f"Elite took over {name}"
        else:
            summary = f"Elite took over {len(fresh)} extensions you already had"
        body = "Everything stays set up as before. Click for details."
        if not (send or _send_notification)(summary, body):
            return False
        for entries in fresh.values():
            for e in entries:
                e["notified"] = True
    return True


def mark_seen(*, state_path: Path | None = None) -> None:
    with State.locked(state_path) as st:
        for entries in st.taken_over.values():
            for e in entries:
                e["seen"] = True


def _latest_backup(entries: list[dict]) -> dict | None:
    for e in reversed(entries):
        if not e.get("restored_at") and _exists(Path(e.get("backup", ""))):
            return e
    return None


def restore(module_id: str, reg: _registry.Registry | None = None, *,
            state_path: Path | None = None) -> list[str]:
    """Put the most recent separate copy of a module back, and stop taking it over. Needs a new login."""
    reg = reg if reg is not None else _registry.load()
    if reg.predecessor(module_id):
        from . import succession
        return succession.restore(module_id, reg, state_path=state_path)
    try:
        m = reg.get(module_id)
    except KeyError:
        raise TakeoverError(f"There is no module called “{module_id}”.") from None
    if not m.extension:
        raise TakeoverError(f"{m.name} has no extension.")
    with State.locked(state_path) as st:
        entry = _latest_backup(st.taken_over.get(module_id, []))
        if entry is None:
            raise TakeoverError(f"There is no saved copy of {m.name} to bring back.")
        dest = user_extension_dir(m.extension.uuid)
        if _exists(dest):
            raise TakeoverError(f"There is already a copy of {m.name} in {dest}.")
        try:
            _move(Path(entry["backup"]), dest)
        except OSError as e:
            raise TakeoverError(f"The saved copy of {m.name} could not be put back: {e}") from e
        entry["restored_at"] = now_iso()
        entry["seen"] = True
        st.own_copy[module_id] = {"uuid": m.extension.uuid, "version": entry.get("version"), "at": now_iso()}
        # The backup folder of that login is removed once nothing is left in it.
        with contextlib.suppress(OSError):
            Path(entry["backup"]).parent.rmdir()
    version = f" {entry['version']}" if entry.get("version") else ""
    return [f"Your own copy of {m.name}{version} is back, and Elite leaves it alone. "
            "Log out and back in to use it."]


def use_elite(module_id: str, reg: _registry.Registry | None = None, *,
              state_path: Path | None = None) -> list[str]:
    """Go back to Elite's copy: the separate copy is moved aside at the next login."""
    reg = reg if reg is not None else _registry.load()
    if reg.predecessor(module_id):
        from . import succession
        return succession.use_successor(module_id, reg, state_path=state_path)
    try:
        m = reg.get(module_id)
    except KeyError:
        raise TakeoverError(f"There is no module called “{module_id}”.") from None
    with State.locked(state_path) as st:
        was = st.own_copy.pop(module_id, None)
    has_copy = bool(m.extension) and _exists(user_extension_dir(m.extension.uuid))
    if was is None and not has_copy:
        return [f"{m.name} already uses Elite's copy."]
    return [f"{m.name} uses Elite's copy from your next login. Your own copy is kept in the backup folder."]
