"""Whose session this is. GDM's login screen is a GNOME session of its own: it starts the same user units and
the same autostart entries as a person's. Elite has nothing to set up there, so what runs at login asks first."""

from __future__ import annotations

import os
import pwd

# System accounts, and the ranges systemd's UID list gives to GDM's greeters (60578 to 60705), short-lived
# services and "nobody". People are 1000 to 60000, homed's 60001 to 60513, and a company directory's above 65535.
_SYSTEM = range(1, 1000)
_DYNAMIC = range(60514, 65536)


def is_login_screen(uid: int | None = None, environ=None) -> bool:
    """True in GDM's own session, or any other that isn't a person's. Root counts as a person here: it is
    someone running the command by hand."""
    env = os.environ if environ is None else environ
    uid = os.getuid() if uid is None else uid
    if env.get("XDG_SESSION_CLASS", "").startswith("greeter") or uid in _SYSTEM or uid in _DYNAMIC:
        return True
    try:
        return pwd.getpwuid(uid).pw_name in ("gdm", "gdm-greeter", "gnome-initial-setup")
    except KeyError:
        return False
