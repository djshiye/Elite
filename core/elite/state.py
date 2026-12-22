"""Elite's small per-user state: ~/.local/state/elite/state.json.

It holds only module ids, Elite versions, timestamps, the extension UUIDs Elite turned off, where
Elite moved separate copies of its extensions (takeover.py), whether the person answered the
reminder about the glass login screen (loginglass.py), and which version of each module was here
before its last update (undo.py). Written atomically, mode 0600 in a 0700
folder, under a lock so the app, `elite setup` and `elite takeover` can't race.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

STATE_VERSION = 1


def state_dir() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    base = Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "state"
    return base / "elite"


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _empty() -> dict:
    return {"state_version": STATE_VERSION, "set_up": {}, "failed": {}, "replaced": {}, "taken_over": {},
            "own_copy": {}, "login_glass": {}, "versions": {}}


class State:
    """Load, change, save. Use `with State.locked() as st:` for read-modify-write."""

    def __init__(self, path: Path | None = None):
        self.path = path or state_dir() / "state.json"
        self.data = _empty()

    def load(self) -> State:
        try:
            with self.path.open(encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            data = _empty()
        except (OSError, ValueError):
            # A damaged file must not stop the desktop from working; start over, keep the old one aside.
            with contextlib.suppress(OSError):
                self.path.replace(self.path.with_suffix(".json.damaged"))
            data = _empty()
        if not isinstance(data, dict) or data.get("state_version") != STATE_VERSION:
            data = _empty()
        for key in ("set_up", "failed", "replaced", "taken_over", "own_copy", "login_glass", "versions"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
        self.data = data
        return self

    def save(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".state-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2, sort_keys=True)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    @classmethod
    @contextlib.contextmanager
    def locked(cls, path: Path | None = None):
        st = cls(path)
        st.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = st.path.parent / "lock"
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            st.load()
            try:
                yield st
            finally:
                # Saved even when the caller fails half-way: the records describe changes already made.
                st.save()
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    # -- helpers ------------------------------------------------------------------------------------------
    @property
    def set_up(self) -> dict:
        return self.data["set_up"]

    @property
    def failed(self) -> dict:
        return self.data["failed"]

    @property
    def replaced(self) -> dict:
        return self.data["replaced"]

    @property
    def taken_over(self) -> dict:
        """module id -> separate copies Elite moved to its backup folder, oldest first (takeover.py)."""
        return self.data["taken_over"]

    @property
    def own_copy(self) -> dict:
        """module id -> the person's own copy, which they brought back: Elite leaves it alone."""
        return self.data["own_copy"]

    @property
    def login_glass(self) -> dict:
        """The reminder about the glass login screen after the switch on Arch (loginglass.py)."""
        return self.data["login_glass"]

    @property
    def versions(self) -> dict:
        """module id -> the version here now, since when, and the one before it (undo.py)."""
        return self.data["versions"]

    def add_replaced(self, module_id: str, uuid: str) -> None:
        lst = self.replaced.setdefault(module_id, [])
        if uuid not in lst:
            lst.append(uuid)

    def replaced_by_others(self, uuid: str, except_id: str) -> list[str]:
        return [mid for mid, lst in self.replaced.items() if mid != except_id and uuid in lst]
