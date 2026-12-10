"""A bug report that is safe to paste into a public issue: `fedora-glass report`.

It says what a helper needs (versions, session, extensions, a summary of the settings, the
last lines Fedora Glass wrote to the log) and nothing that names the person: the user name,
the host name, e-mail addresses, the home folder (written as ~) and the wallpaper's path are
taken out of everything it prints, whatever the log happens to contain. Read-only; every
outside command has a time limit and may fail without spoiling the rest.
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
import re
import socket
from pathlib import Path

from . import __version__

LOG_LINES = 50
# What marks a log line as ours: our names, and the UUID the Shell logs the extension under.
LOG_PATTERN = re.compile(r"fedora[-_ ]?glass|liquid[-_ ]?glass|fedoraglass", re.I)
# The only text settings that go in: fixed choices, never anything the person typed.
_CHOICES = ("scheme", "glass_quality", "panel_style", "lock_clock", "lock_clock_position", "lock_slide",
            "lock_widget_style", "login_clock", "login_picture", "cursor_theme")
_WALLPAPER_KEYS = ("picture-uri", "picture-uri-dark")
_IMAGE_PATH = re.compile(r"(?:file://)?/[^\s'\"<>]*\.(?:jpe?g|png|webp|bmp|gif|svg|tiff?|jxl|avif|heic|xml)\b", re.I)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class Scrubber:
    """Takes the person out of a text."""

    def __init__(self, home: Path, user: str | None = None, host: str | None = None, wallpapers: list[str] = (), keep: list[str] = ()):
        self.home = str(home).rstrip("/")
        self.user = user
        self.hosts = {h for h in {host, (host or "").split(".")[0]} if h and len(h) > 1}
        # Extension UUIDs look like e-mail addresses (name@author.github.io) and are no secret,
        # so they are kept whole, except a user or host name inside one (a home-made
        # extension such as clock@dino-pc).
        self.keep = sorted({k for k in keep if k}, key=len, reverse=True)
        self.kept = [self._names(k) for k in self.keep]
        self.wallpapers = sorted({w for w in wallpapers if w and len(w) > 1}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for n, k in enumerate(self.keep):
            text = text.replace(k, f"\x00{n}\x00")
        text = self._scrub(text)
        for n, k in enumerate(self.kept):
            text = text.replace(f"\x00{n}\x00", k)
        return text

    def _names(self, text: str) -> str:
        """The user and host names taken out of `text`, wherever they stand in it."""
        if self.user and len(self.user) > 1 and self.user != "root":
            text = re.sub(re.escape(self.user), "<user>", text, flags=re.I)
        for h in sorted(self.hosts, key=len, reverse=True):
            text = re.sub(re.escape(h), "<host>", text, flags=re.I)
        return text

    def _scrub(self, text: str) -> str:
        for w in self.wallpapers:
            text = text.replace(w, "<wallpaper>")
        text = _IMAGE_PATH.sub(lambda m: "<picture>" if not m.group(0).lower().endswith(".xml") else m.group(0), text)
        text = _EMAIL.sub("<email>", text)
        if self.home and self.home != "/":
            text = re.sub(re.escape(self.home) + r"(?![\w.-])", "~", text)
        text = re.sub(r"/run/user/\d+", "/run/user/UID", text)
        text = re.sub(r"/home/[^/\s'\"]+", "~", text)
        if self.user and len(self.user) > 1 and self.user not in ("root",):
            text = re.sub(rf"(?<![\w.-]){re.escape(self.user)}(?![\w.-])", "<user>", text)
        for h in sorted(self.hosts, key=len, reverse=True):
            text = re.sub(rf"(?<![\w.-]){re.escape(h)}(?![\w-])", "<host>", text)
        return text


def _user_name() -> str | None:
    try:
        import getpass
        return getpass.getuser()
    except Exception:
        return os.environ.get("USER") or os.environ.get("LOGNAME")


def _os_release() -> str:
    for p in (Path("/etc/os-release"), Path("/usr/lib/os-release")):
        try:
            for line in p.read_text().splitlines():
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            continue
    return "unknown"


def _first_line(r) -> str:
    return (r.out.strip().splitlines() or ["unknown"])[0] if r.ok else "unknown"


def _scales(env) -> str:
    """The scale of each monitor, from Mutter's display settings (as the numbers only)."""
    r = env.run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.DisplayConfig",
                 "--object-path", "/org/gnome/Mutter/DisplayConfig",
                 "--method", "org.gnome.Mutter.DisplayConfig.GetCurrentState"], timeout=5)
    if not r.ok:
        return "unknown"
    # Logical monitors look like: (0, 0, 1.25, uint32 0, true, [...monitors...], {...})
    found = re.findall(r"\(-?\d+, -?\d+, ([0-9.]+), uint32 \d+, (?:true|false), \[", r.out)
    return ", ".join(found) if found else "unknown"


def _extensions(env) -> list[str]:
    v = env.gsettings_get("org.gnome.shell", "enabled-extensions") or ""
    return sorted(set(re.findall(r"'([^']+)'", v)))


def _settings_summary(path: Path | None = None) -> list[str]:
    from . import settings as settings_mod
    try:
        s = settings_mod.load(path, fix=False) if path else settings_mod.load(fix=False)
    except Exception as e:
        return [f"(could not read the settings: {type(e).__name__})"]
    default = settings_mod.Settings()
    out = []
    for f in dataclasses.fields(s):
        v, d = getattr(s, f.name), getattr(default, f.name)
        if isinstance(v, bool) or isinstance(v, (int, float)) or f.name in _CHOICES:
            if v != d:
                out.append(f"{f.name} = {v!r}   (default {d!r})")
        elif isinstance(v, (dict, list)) and v != d:
            out.append(f"{f.name}: {len(v)} entries")
    return out or ["all at their defaults"]


def _wallpaper_paths(env) -> list[str]:
    out = []
    for schema in ("org.gnome.desktop.background", "org.gnome.desktop.screensaver"):
        for key in _WALLPAPER_KEYS:
            v = env.gsettings_get(schema, key)
            if v:
                v = v.strip().strip("'\"")
                out.append(v)
                if v.startswith("file://"):
                    out.append(v[len("file://"):])
    return out


def _log_lines(env, limit: int = LOG_LINES) -> list[str]:
    """The last lines of this boot's user journal that are Fedora Glass's own, or GNOME Shell's
    about the extension; no host name or process id, only time, program and message."""
    if not env.which("journalctl"):
        return ["(journalctl is not available here)"]
    base = ["journalctl", "--user", "-b", "--no-pager", "-o", "json"]
    r = env.run(base + ["-g", "fedora-glass|liquid-glass|fedoraglass|Fedora Glass", "-n", "400"], timeout=20)
    if not r.ok or not r.out.strip():
        r = env.run(base + ["-n", "20000"], timeout=20)
    if not r.ok:
        return ["(the journal could not be read here)"]
    lines = []
    for raw in r.out.splitlines():
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        msg = e.get("MESSAGE")
        if not isinstance(msg, str) or not LOG_PATTERN.search(msg + " " + str(e.get("SYSLOG_IDENTIFIER", ""))):
            continue
        try:
            import time
            when = time.strftime("%m-%d %H:%M:%S", time.localtime(int(e["__REALTIME_TIMESTAMP"]) / 1e6))
        except (KeyError, ValueError, OverflowError):
            when = "--"
        lines.append(f"{when} {e.get('SYSLOG_IDENTIFIER', '?')}: {msg}")
    return lines[-limit:] or ["(nothing from Fedora Glass in this boot's log)"]


def build(env=None, settings_path: Path | None = None) -> str:
    """The whole report as text, with the person taken out."""
    from .env import Env
    from .render.glass import UUID
    env = env or Env()
    shell = _first_line(env.run(["gnome-shell", "--version"], timeout=5))
    lines = [
        "Fedora Glass bug report",
        f"Fedora Glass: {__version__}",
        f"System: {_os_release()} ({platform.machine()})",
        f"GNOME Shell: {shell.replace('GNOME Shell', '').strip() or shell}",
        f"Session: {os.environ.get('XDG_SESSION_TYPE', 'unknown')} / {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')}",
        f"Monitor scales: {_scales(env)}",
        f"Glass extension: {'on' if env.extension_on(UUID) else 'off or not installed'}",
        "",
        "Enabled extensions:",
        *[f"  {u}" for u in _extensions(env) or ["(none)"]],
        "",
        "Settings that differ from the defaults:",
        *[f"  {l}" for l in _settings_summary(settings_path)],
        "",
        f"Last Fedora Glass lines in the log of this session ({LOG_LINES} at most):",
        *[f"  {l}" for l in _log_lines(env)],
    ]
    scrub = Scrubber(env.home, _user_name(), socket.gethostname(), _wallpaper_paths(env),
                     keep=[*_extensions(env), UUID])
    return scrub("\n".join(lines)) + "\n"
