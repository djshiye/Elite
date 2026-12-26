"""Restore points: your settings, kept by Elite before each update.

A restore point is a setup file (setupfile.py) in Elite's own state folder, with a little more in it:
when and why it was made, the version of each module then, and Everbar's per-screen settings as
they were on every screen. Going back to one works as loading a setup does: it says what will change
first, and Undo puts everything back. It brings settings and on/off back, never older versions.

Updates reach a computer in three ways, and each has its moment here:

* Elite's own Update now: a point is made right before it installs.
* ``dnf``, ``apt``, ``pacman`` or GNOME Software, at any time: the new files wait on disk, and
  nothing of a new version has touched a setting until GNOME loads it at the next login. The login
  step (``elite-app --restore-point``, before GNOME Shell starts) sees that versions moved since the
  last point and makes one then.
* GNOME updating an extensions.gnome.org extension: it waits in ``extension-updates`` until GNOME
  Shell starts, so the login step sees it too.

No Qt here: the login step runs without a display.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import setupfile

log = logging.getLogger("elite.restore")

KEEP = 10
KEEP_SAME = 3           # of the points made before other computers' changes came in, one a day at most
SAME_EVERY = timedelta(days=1)
FOLDER = "restore-points"
NAME = re.compile(r"point-\d{8}T\d{6}Z(-\d{1,3})?\.elite")
REASONS = ("update", "asked", "first", "same", "back")
MAX_SCREENS_TEXT = 64 * 1024


def default_state_dir() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return (Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "state") / "elite"


def folder(state_dir: Path) -> Path:
    return state_dir / FOLDER


# ---------------------------------------------------------------- what is changed
def same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        try:
            return abs(a - b) < 1e-9
        except OverflowError:       # a number no setting can hold
            return False
    return a == b


def changed_keys(model, values: dict) -> list[str]:
    """The rows whose value isn't Elite's default."""
    return [r["key"] for r in model.rows if not same(values.get(r["key"]), r.get("default"))]


def capture(models: dict, values: dict, on: dict[str, bool]) -> dict[str, dict]:
    """{id: {"on", "settings", "screens"}} of every module whose settings can be read now. One that can't
    (not installed) is left out: going back must not take that for "everything at its default". Nor
    one that hasn't brought its old settings over yet."""
    out = {}
    for mid, model in models.items():
        if not getattr(model.store, "available", False) or model.waits_for_old_settings():
            continue
        vals = values.get(mid) or {}
        screens = {key: raw for key, ad in model.adapters.items()
                   if (raw := ad.raw()) and not setupfile.is_state(mid, key)}
        out[mid] = {"on": bool(on.get(mid)), "screens": screens,
                    "settings": {k: vals.get(k) for k in changed_keys(model, vals)
                                 if k not in screens and not setupfile.is_state(mid, k)}}
    return out


def build(mods: dict[str, dict], *, reason: str, versions: dict[str, str], updates: list[str], elite: str,
          now: datetime | None = None) -> dict:
    doc = setupfile.build(mods, saved=now, elite=elite)
    for mid, m in mods.items():
        if m.get("screens"):
            doc["modules"][mid]["screens"] = m["screens"]
    doc["restore_point"] = {"reason": reason if reason in REASONS else "asked",
                            "versions": {str(k): str(v) for k, v in versions.items()},
                            "updates": [str(u)[:80] for u in updates][:20]}
    return doc


def parse(data: bytes) -> dict:
    """A restore point's bytes as setupfile.parse gives them, plus "reason", "versions", "updates" and each
    module's "screens". Read as untrusted data, like any setup file. Raises SetupError."""
    doc = setupfile.parse(data)
    raw = json.loads(data.decode("utf-8"))
    rp = raw.get("restore_point")
    if not isinstance(rp, dict):
        raise setupfile.SetupError("That file isn’t one of Elite’s restore points.")
    versions, updates = rp.get("versions"), rp.get("updates")
    doc["reason"] = rp.get("reason") if rp.get("reason") in REASONS else "asked"
    doc["versions"] = {k: v[:80] for k, v in versions.items() if isinstance(k, str) and isinstance(v, str)} \
        if isinstance(versions, dict) else {}
    doc["updates"] = [t for u in updates[:20] if (t := setupfile._text(u, 80))] if isinstance(updates, list) else []
    for m in doc["modules"].values():
        m["screens"] = {}
    for old, given in raw["modules"].items():
        mid = setupfile.new_name(old, "")[0]
        if mid != old and mid in raw["modules"]:
            continue
        m, screens = doc["modules"][mid], given.get("screens")
        for key, pair in (screens.items() if isinstance(screens, dict) else ()):
            if not setupfile.NAME.fullmatch(key) or not isinstance(pair, dict) or not all(
                    isinstance(k, str) and isinstance(v, (str, int)) and not isinstance(v, bool)
                    and len(str(v)) <= MAX_SCREENS_TEXT for k, v in pair.items()):
                raise setupfile.SetupError("That restore point is damaged: a screen’s setting can’t be read.")
            m["screens"][key] = pair
    return doc


# ---------------------------------------------------------------- the folder
def _read(path: Path) -> dict | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            return parse(f.read(setupfile.MAX_BYTES + 1))
    except (OSError, setupfile.SetupError) as err:
        log.info("%s isn't a restore point Elite can use: %s", path.name, err)
        return None


def points(state_dir: Path) -> list[tuple[str, dict]]:
    """(file name, content) of each restore point, newest first."""
    try:
        names = [n for n in os.listdir(folder(state_dir)) if NAME.fullmatch(n)]
    except OSError:
        return []
    out = [(n, _read(folder(state_dir) / n)) for n in names]
    # By when it was made: the name carries it to the second, then a number for the next in that second.
    return sorted(((n, d) for n, d in out if d is not None), key=lambda x: _order(x[0]), reverse=True)


def _order(name: str) -> tuple[str, int]:
    stamp, _, n = name[len("point-"):-len(setupfile.SUFFIX)].partition("-")
    return stamp, int(n or 1)


def write(path: Path, doc: dict, mode: int = 0o644) -> None:
    """Written whole or not at all; never through a link the file name points at."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(setupfile.dumps(doc))
            f.flush()
            os.fsync(f.fileno())
        if path.is_symlink():
            raise OSError("That name is a link to another file. Pick another name.")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save(state_dir: Path, doc: dict, *, now: datetime | None = None) -> str:
    """Keep doc as the newest point and drop the oldest past KEEP, or past KEEP_SAME of the ones made for other
    computers' changes: those never push out a point from before an update. Returns its file name."""
    d = folder(state_dir)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    name, n = f"point-{stamp}.elite", 1
    while os.path.lexists(d / name):
        n += 1
        name = f"point-{stamp}-{n}.elite"
    write(d / name, doc, 0o600)
    names = sorted((x for x in os.listdir(d) if NAME.fullmatch(x)), key=_order)
    same_ = [x for x in names if (p := _read(d / x)) is not None and p["reason"] == "same"]
    for old in same_[:-KEEP_SAME] + [x for x in names if x not in same_][:-KEEP]:
        (d / old).unlink(missing_ok=True)
    return name


def due_same(state_dir: Path, now: datetime | None = None) -> bool:
    """Whether to make a point before another computer's changes come in: once a day is enough."""
    newest = next((d for _, d in points(state_dir) if d["reason"] == "same"), None)
    made = setupfile.saved_at(newest["saved"]) if newest else None
    return made is None or not timedelta(0) <= (now or datetime.now(UTC)) - made < SAME_EVERY


def _lower(a: str, b: str) -> bool:
    """Whether version a comes before b. False when they aren't plain numbers."""
    if not all(re.fullmatch(r"\d{1,9}(\.\d{1,9}){0,7}", v) for v in (a, b)):
        return False
    return [int(n) for n in a.split(".")] < [int(n) for n in b.split(".")]


def moved(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The modules that were updated. One that came or went wasn't, nor one you went back with (elite.undo)."""
    return [mid for mid, v in after.items()
            if v and before.get(mid) and before[mid] != v and not _lower(v, before[mid])]


def at_login(state_dir: Path, mods: dict[str, dict], versions: dict[str, str], names: dict[str, str], elite: str,
             now: datetime | None = None) -> str:
    """The login step: a point when something was updated since the newest one. Returns the file name, or ""."""
    have = for_updates(state_dir)
    if not have:
        return save(state_dir, build(mods, reason="first", versions=versions, updates=[], elite=elite, now=now), now=now)
    name, newest = have[0]
    ids = moved(newest["versions"], versions)
    if not ids:
        if newest["versions"] != versions:      # a module came, went or went back: remember what is there now
            _remember(state_dir, name, versions)
        return ""
    # Elite's own Update now made its point right before installing, with these same settings: that one is it.
    if newest["reason"] == "update" and _content(newest) == _content(
            parse(setupfile.dumps(build(mods, reason="update", versions=versions, updates=[], elite=elite)).encode())):
        _remember(state_dir, name, versions)
        return ""
    updates = [f"{names.get(mid, mid)} {versions[mid]}" for mid in ids]
    return save(state_dir, build(mods, reason="update", versions=versions, updates=updates, elite=elite, now=now), now=now)


def for_updates(state_dir: Path) -> list[tuple[str, dict]]:
    """points, without those made for other computers' changes: they say nothing of when an update came."""
    return [(name, d) for name, d in points(state_dir) if d["reason"] != "same"]


def _content(doc: dict) -> dict:
    return {mid: (m["on"], m["settings"], m["screens"]) for mid, m in doc["modules"].items()}


def _remember(state_dir: Path, name: str, versions: dict[str, str]) -> None:
    """The versions on this computer now, in the newest point: what the next login compares with."""
    path = folder(state_dir) / name
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["restore_point"]["versions"] = versions
    write(path, doc, 0o600)


# ---------------------------------------------------------------- the login step, without a window
def _meta_version(folder_: Path) -> str:
    """The version an extension's own metadata names; "" when there is none. An earlier one that Elite put back
    names itself in "elite-version" (elite.undo)."""
    try:
        meta = json.loads((folder_ / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(meta.get("version-name") or meta.get("elite-version") or meta.get("version") or "")[:80] \
        if isinstance(meta, dict) else ""


def _shell_data() -> Path:
    v = os.environ.get("XDG_DATA_HOME")
    return (Path(v) if v and os.path.isabs(v) else Path.home() / ".local/share") / "gnome-shell"


def versions_now(modules, statuses: dict, elite: str, *, pending: bool = True) -> dict[str, str]:
    """Each installed module's version, to tell one login's from the next. An extensions.gnome.org extension
    goes by its metadata, and with pending by the copy GNOME has downloaded and puts in place as GNOME Shell
    starts; Dino's own modules go by their package's version."""
    out = {"elite": elite}
    for m in modules:
        st = statuses.get(m.id)
        if st is None or not st.installed:
            continue
        v = ""
        if m.uuid and m.origin == "third-party":
            v = (pending and _meta_version(_shell_data() / "extension-updates" / m.uuid)) or \
                _meta_version(_shell_data() / "extensions" / m.uuid)
        v = v or st.version or (_meta_version(Path("/usr/share/gnome-shell/extensions") / m.uuid) if m.uuid else "")
        if v:
            out[m.id] = v
    return out


def main(state_dir: Path | None = None) -> int:
    """``elite-app --restore-point``: run at login, before GNOME Shell. Never stops a login: whatever goes
    wrong is one line in the log."""
    state_dir = state_dir or default_state_dir()
    try:
        from .headless import Computer
        here = Computer()
        if here.is_login_screen():
            return 0                             # GDM's own session has no settings to keep
        versions, have = here.versions(), for_updates(state_dir)
        if have and have[0][1]["versions"] == versions:
            return 0                             # nothing was updated: the usual login ends here
        mods = here.snapshot()
        name = at_login(state_dir, mods, versions, {"elite": "Elite", **{m.id: m.name for m in here.modules}}, here.elite)
        if name:
            print(f"elite: kept a restore point ({name})")
    except Exception as err:  # noqa: BLE001
        log.warning("no restore point: %s", err)
    return 0
