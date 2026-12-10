"""User systemd services (Wheelguard's). Elite never touches system services."""

from __future__ import annotations

import os
import re
import subprocess

_UNIT_RE = re.compile(r"^[A-Za-z0-9:_.@-]+\.service$")
_SYSTEMCTL_CANDIDATES = ("/usr/bin/systemctl", "/bin/systemctl")


class ServiceError(Exception):
    pass


def _systemctl() -> str:
    for path in _SYSTEMCTL_CANDIDATES:
        if os.access(path, os.X_OK):
            return path
    raise ServiceError("systemctl is not installed")


class UserServices:
    """`systemctl --user`, with fixed arguments: unit names are validated, nothing goes through a shell."""

    def __init__(self, timeout: int = 30):
        self._timeout = timeout

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        for a in args:
            if a.endswith(".service") and not _UNIT_RE.match(a):
                raise ServiceError(f"not a unit name: {a!r}")
        try:
            res = subprocess.run([_systemctl(), "--user", *args], capture_output=True, text=True,
                                 timeout=self._timeout, stdin=subprocess.DEVNULL, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ServiceError(f"systemctl --user {' '.join(args)}: {e}") from e
        if check and res.returncode != 0:
            msg = (res.stderr or res.stdout).strip() or f"exit code {res.returncode}"
            raise ServiceError(f"systemctl --user {' '.join(args)}: {msg}")
        return res

    def is_active(self, unit: str) -> bool:
        return self._run("is-active", "--quiet", unit, check=False).returncode == 0

    def enabled_state(self, unit: str) -> str:
        """systemd's word for it: enabled, disabled, masked, static, not-found, …"""
        res = self._run("is-enabled", unit, check=False)
        return (res.stdout.strip() or "not-found").splitlines()[0]

    def enable(self, unit: str) -> None:
        if self.enabled_state(unit) == "masked":
            self._run("unmask", unit)
        self._run("enable", "--now", unit)

    def disable(self, unit: str) -> None:
        self._run("disable", "--now", unit)
