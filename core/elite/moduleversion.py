"""The one step of Elite that runs as root: another version of one module's package.

`/usr/libexec/elite-module-version`, which the app and `elite undo` run through pkexec (your system
asks for the password each time):

    back MODULE VERSION    put this earlier version in place of the installed one, and skip the versions
                           after it, up to the installed one. A newer one than that comes as usual.
    newest MODULE          stop skipping, and install the newest version.
    tidy                   Arch only, run by pacman after an upgrade: stop skipping where a newer version
                           is out. (pacman can only skip a package by name; dnf and apt skip one version.)

Both are all or nothing: if a step fails, what is skipped stays as it was. It does little and trusts nobody:

* MODULE is one of the six packages below; VERSION has to look like one and be older than what is
  installed. It takes no option, file name or address from its caller.
* The system's own package manager does the work, from the module's own repository, and checks Dino's
  signature as it does for every update. It may not remove any other package.
* What is skipped is written where the package manager looks for it: dnf's versionlock.toml (by dnf
  itself), one file of Elite's for apt, or two lines in pacman.conf. The other parts of Elite only read
  that (`skipped()`), so there is no second list that could disagree.

It needs nothing but Python's standard library, and prints one line of JSON: {"ok", "installed", "skips"}
or {"ok": false, "code", "message", "detail"}. The codes are in the class Failed.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HELPER = "/usr/libexec/elite-module-version"
MODULES = ("clipperino", "fedora-glass", "soundmix", "spawn", "trayicons", "wheelguard")
# 1.4.1-1.fc45 (rpm), 2.0.4-1+gnome51 (deb), 1.4.1-1 (Arch): how the modules' packages are numbered.
_VERSION = re.compile(r"(\d{1,9}(?:\.\d{1,9}){0,5})-(\d{1,9})(?:\.[a-z0-9]{1,16}){0,3}(?:\+[a-z0-9.]{1,16})?")
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": "/root",
       "DEBIAN_FRONTEND": "noninteractive"}
QUERY_S = 120                 # a question to the package manager; a change to the system is never cut short
LOCK = "/run/elite-module-version.lock"

VERSIONLOCK = Path("/etc/dnf/versionlock.toml")
APT_PREF = Path("/etc/apt/preferences.d/00-elite-skip.pref")     # apt goes by the first file that names a version
PACMAN_CONF = Path("/etc/pacman.conf")
PACMAN_HOOK = Path("/etc/pacman.d/hooks/elite-skip.hook")


class Failed(Exception):
    """Why it didn't happen. code: "refused" (asked for something it doesn't do), "missing" (that version
    isn't there any more), "busy" (another install is running), "download" or "failed"."""

    def __init__(self, code: str, message: str, detail: str = ""):
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail


GONE = "That version isn’t there any more."


def order(version: str) -> tuple:
    """For comparing two versions of a module. Only versions numbered like the modules' own."""
    m = _VERSION.fullmatch(version)
    if m is None:
        raise ValueError(version)
    return tuple(int(n) for n in m.group(1).split(".")), int(m.group(2))


def is_version(version) -> bool:
    return isinstance(version, str) and _VERSION.fullmatch(version) is not None


def upstream(version: str) -> str:
    """1.4.1 from 1.4.1-1.fc45: the number people know."""
    return version.split(":", 1)[-1].rsplit("-", 1)[0] if "-" in version else version


def family(os_release: str = "/etc/os-release") -> str:
    """"fedora", "debian", "arch" or "" (as elite.updates sees it)."""
    fields = {}
    with contextlib.suppress(OSError):
        for line in Path(os_release).read_text(encoding="utf-8", errors="replace").splitlines():
            k, sep, v = line.partition("=")
            if sep:
                fields[k.strip()] = v.strip().strip("\"'")
    ids = [fields.get("ID", ""), *fields.get("ID_LIKE", "").split()]
    known = {"arch": ("arch",), "fedora": ("fedora", "rhel", "centos"), "debian": ("debian", "ubuntu")}
    return next((name for name, those in known.items() if any(i in those for i in ids)), "")


# -- what is skipped now (anyone can ask) ---------------------------------------------------------------

_APT_STANZA = re.compile(r"^Package: (\S+)\nPin: version (\S+)\nPin-Priority: -1$", re.M)
_ARCH_LINES = re.compile(r"^# Elite: skips (\S+) (\S+) until a newer version is out\.[^\n]*\nIgnorePkg = \1\n", re.M)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def skipped(fam: str | None = None) -> dict[str, list[str]]:
    """The versions of each module that the package manager is told to leave out, oldest first."""
    fam = family() if fam is None else fam
    pairs: list[tuple[str, str]] = []
    if fam == "fedora":
        try:
            packages = tomllib.loads(_read(VERSIONLOCK)).get("packages")
        except tomllib.TOMLDecodeError:
            packages = None
        for p in packages if isinstance(packages, list) else ():
            conditions = p.get("conditions") if isinstance(p, dict) else None
            for c in conditions if isinstance(conditions, list) else ():
                if isinstance(c, dict) and c.get("key") == "evr" and c.get("comparator") == "!=":
                    pairs.append((p.get("name"), str(c.get("value")).split(":", 1)[-1]))
    elif fam == "debian":
        pairs = _APT_STANZA.findall(_read(APT_PREF))
    elif fam == "arch":
        pairs = [(m, v) for m, vs in _ARCH_LINES.findall(_read(PACMAN_CONF)) for v in vs.split(",")]
    out: dict[str, list[str]] = {}
    for mid, version in pairs:
        if mid in MODULES and is_version(version):
            out.setdefault(mid, []).append(version)
    return {mid: sorted(set(vs), key=order) for mid, vs in out.items()}


# -- running the package manager ------------------------------------------------------------------------

_BUSY = re.compile(r"Could not get lock|unable to lock database|Failed to obtain (?:rpm transaction )?lock|"
                   r"can't create transaction lock", re.I)
_DOWNLOAD = re.compile(r"Failed to fetch|Unable to fetch|failed retrieving file|failed to retrieve some files|"
                       r"Failed to download|Curl error|Librepo error|Could not resolve", re.I)


def _run(argv: list[str], *, timeout: float | None = None) -> tuple[int, str]:
    """Exit code and output. In a session of its own, so Ctrl-C in a terminal doesn't reach it half-way."""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd="/",
                           env=ENV, timeout=timeout, check=False, start_new_session=True)
    except subprocess.TimeoutExpired:
        raise Failed("failed", "Your package manager didn’t answer.") from None
    except OSError as e:
        raise Failed("failed", "Your package manager couldn’t be started.", str(e)) from None
    return p.returncode, p.stdout.decode("utf-8", "replace")


def _ask(argv: list[str]) -> str:
    """The answer to a question, "" when there is none."""
    code, out = _run(argv, timeout=QUERY_S)
    return out if code == 0 else ""


def _why(out: str, message: str) -> Failed:
    """A package manager's output as a reason."""
    detail = out.strip()[-4000:]
    if _BUSY.search(out):
        return Failed("busy", "Your system is installing something else right now. Try again when it is done.", detail)
    if _DOWNLOAD.search(out):
        return Failed("download", "It couldn’t be downloaded. Check your connection and try again.", detail)
    return Failed("failed", message, detail)


def _write(path: Path, text: str) -> None:
    """Replace a small settings file in one step, keeping its mode. A link's target is what changes."""
    path = Path(os.path.realpath(path))
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    try:
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fchmod(fh.fileno(), mode)
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class Dnf:
    """Fedora. The module's own repository is the only one asked, so nothing else can come along."""

    family = "fedora"
    DNF = "/usr/bin/dnf5"

    @staticmethod
    def files() -> list[Path]:
        """Where it is told what to skip."""
        return [VERSIONLOCK]

    def _dnf(self, module: str, *args: str, timeout: float | None = None) -> tuple[int, str]:
        return _run([self.DNF, "-y", f"--repo={module}", "--setopt=exit_on_lock=True", *args], timeout=timeout)

    def installed(self, module: str) -> str:
        return _ask(["/usr/bin/rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}\\n", module]).strip()

    def refresh(self, module: str) -> None:
        pass                             # dnf looks for a newer index by itself (every 10 minutes for these)

    def available(self, module: str) -> list[str] | None:
        code, out = self._dnf(module, "-q", "repoquery", "--available", "--qf", "%{version}-%{release}\\n", module,
                              timeout=QUERY_S)
        return out.split() if code == 0 else []

    def install(self, module: str, version: str) -> None:
        code, out = self._dnf(module, "downgrade", f"{module}-{version}")
        if code != 0:
            raise _why(out, "Your package manager couldn’t put it back.")

    def upgrade(self, module: str) -> None:
        code, out = self._dnf(module, "upgrade", module)
        if code != 0:
            raise _why(out, "Your package manager couldn’t install it.")

    def skip(self, module: str, versions: list[str], back: str) -> None:
        code, out = self._dnf(module, "versionlock", "exclude", *(f"{module}-{v}" for v in versions), timeout=QUERY_S)
        if code != 0:
            raise _why(out, "dnf couldn’t note it.")

    def unskip(self, module: str) -> None:
        code, out = self._dnf(module, "versionlock", "delete", module, timeout=QUERY_S)
        if code != 0:
            raise _why(out, "dnf couldn’t stop skipping it.")


class Apt:
    """Ubuntu. A pin file of Elite's own keeps the skipped versions away from apt and everything on top of it."""

    family = "debian"
    HEAD = ("# Written by Elite. You went back from these versions, so apt leaves them out until a newer one is\n"
            "# out. Elite takes a module out of here when you choose to use its newest version again.\n")

    @staticmethod
    def files() -> list[Path]:
        return [APT_PREF]

    def installed(self, module: str) -> str:
        parts = _ask(["/usr/bin/dpkg-query", "-W", "-f=${db:Status-Status} ${Version}\\n", module]).split()
        return parts[1] if len(parts) == 2 and parts[0] == "installed" else ""

    @staticmethod
    def _source(module: str) -> Path:
        """The source its package brought: the module's own repository."""
        return Path(f"/etc/apt/sources.list.d/{module}.sources")

    def refresh(self, module: str) -> None:
        """Only this module's own index: quick, and offline it goes on with the one it has."""
        if self._source(module).is_file():
            _run(["/usr/bin/apt-get", "update", "-o", f"Dir::Etc::sourcelist={self._source(module)}",
                  "-o", "Dir::Etc::sourceparts=/dev/null", "-o", "APT::Get::List-Cleanup=0",
                  "-o", "DPkg::Lock::Timeout=60"], timeout=QUERY_S)

    def available(self, module: str) -> list[str] | None:
        """Only from its own repository: another one may have a package of the same name."""
        own = re.findall(r"^URIs:[ \t]*(https://\S+)", _read(self._source(module)), re.M)
        rows = (line.split("|") for line in _ask(["/usr/bin/apt-cache", "madison", module]).splitlines())
        return [r[1].strip() for r in rows if len(r) == 3 and r[0].strip() == module
                and any(r[2].strip().startswith(f"{uri.rstrip('/')} ") for uri in own)]

    def _get(self, *args: str) -> tuple[int, str]:
        # A settings file of the package that you changed stays as it is, without a question nobody could answer.
        return _run(["/usr/bin/apt-get", "-y", "--no-remove", "--no-install-recommends", "-o", "DPkg::Lock::Timeout=60",
                     "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold", *args])

    def install(self, module: str, version: str) -> None:
        code, out = self._get("--allow-downgrades", "install", f"{module}={version}")
        if code != 0:
            raise _why(out, "Your package manager couldn’t put it back.")

    def upgrade(self, module: str) -> None:
        code, out = self._get("--only-upgrade", "install", module)
        if code != 0:
            raise _why(out, "Your package manager couldn’t install it.")

    def _rewrite(self, module: str, versions: list[str]) -> None:
        now = {m: vs for m, vs in skipped("debian").items() if m != module}
        if versions:
            now[module] = versions
        if not now:
            with contextlib.suppress(FileNotFoundError):
                APT_PREF.unlink()
            return
        _write(APT_PREF, self.HEAD + "".join(f"\nPackage: {m}\nPin: version {v}\nPin-Priority: -1\n"
                                             for m, vs in sorted(now.items()) for v in vs))

    def skip(self, module: str, versions: list[str], back: str) -> None:
        self._rewrite(module, versions)

    def unskip(self, module: str) -> None:
        self._rewrite(module, [])


class Pacman:
    """Arch. Its index names only the newest version; the two before it stay on the module's site, each with
    its signature, and pacman takes the one in its own cache first. pacman skips a package by its name, so a
    hook of Elite's ends that as soon as a newer version is out."""

    family = "arch"
    PACMAN = "/usr/bin/pacman"
    HOOK = f"""# Written by Elite while it skips a version of a module, and taken away with the last one.
[Trigger]
Operation = Install
Operation = Upgrade
Type = Package
Target = *

[Action]
Description = Looking for newer versions of the modules Elite went back with...
When = PostTransaction
Exec = {HELPER} tidy
"""

    @staticmethod
    def files() -> list[Path]:
        return [PACMAN_HOOK, PACMAN_CONF]

    def installed(self, module: str) -> str:
        parts = _ask([self.PACMAN, "-Q", module]).split()
        return parts[1] if len(parts) == 2 and parts[0] == module else ""

    def refresh(self, module: str) -> None:
        pass                             # never "pacman -Sy" on its own: that is for a whole system upgrade

    def available(self, module: str) -> list[str] | None:
        return None                      # its index can't say: install() finds out

    def newest(self, module: str) -> str:
        """The newest version pacman knows of."""
        m = re.search(r"^Repository +: (\S+)$.*?^Version +: (\S+)$", _ask([self.PACMAN, "-Si", module]), re.M | re.S)
        return m.group(2) if m and is_version(m.group(2)) else ""

    def _address(self, module: str, version: str) -> str:
        """Where the module's own repository keeps this version: the newest one's file name, with its number."""
        server = _ask(["/usr/bin/pacman-conf", f"--repo={module}", "Server"]).split()
        name = _ask([self.PACMAN, "-Sddp", "--print-format", "%f", module]).split()
        tail = re.fullmatch(re.escape(module) + r"-.+-(any|x86_64|aarch64)(\.pkg\.tar\.(?:xz|zst))", "".join(name[-1:]))
        if not server or not server[0].startswith("https://") or tail is None:
            raise Failed("missing", "Its repository isn’t set up in pacman.conf.")
        return f"{server[0].rstrip('/')}/{module}-{version}-{tail.group(1)}{tail.group(2)}"

    def install(self, module: str, version: str) -> None:
        address = self._address(module, version)
        # pacman checks the signature of the file. That it is this package and version is checked here first.
        code, out = _run([self.PACMAN, "-Uddp", "--print-format", "%n %v", address], timeout=QUERY_S * 5)
        if code != 0:
            if "error: 404" in out:
                raise Failed("missing", GONE, out.strip()[-4000:])
            raise _why(out, "Your package manager couldn’t put it back.")
        if f"{module} {version}" not in out.splitlines():
            raise Failed("refused", "The module’s site gave another package than that one.", out.strip()[-4000:])
        code, out = _run([self.PACMAN, "-U", "--noconfirm", address])
        if code != 0:
            raise _why(out, "Your package manager couldn’t put it back.")

    def upgrade(self, module: str) -> None:
        code, out = _run([self.PACMAN, "-S", "--noconfirm", "--needed", module])
        if code != 0:
            raise _why(out, "Your package manager couldn’t install it.")

    def _without(self, text: str, module: str) -> str:
        return _ARCH_LINES.sub(lambda m: "" if m.group(1) == module else m.group(0), text)

    def skip(self, module: str, versions: list[str], back: str) -> None:
        text = self._without(PACMAN_CONF.read_text(encoding="utf-8"), module)
        lines = (f"# Elite: skips {module} {','.join(versions)} until a newer version is out. "
                 f"It takes these two lines away by itself.\nIgnorePkg = {module}\n")
        text, n = re.subn(r"^\[options\][ \t]*\n", lambda m: m.group(0) + lines, text, count=1, flags=re.M)
        if n != 1:
            raise Failed("failed", "pacman.conf has no [options].")
        PACMAN_HOOK.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        _write(PACMAN_HOOK, self.HOOK)          # first: a skip never stays without what ends it
        _write(PACMAN_CONF, text)

    def unskip(self, module: str) -> None:
        old = PACMAN_CONF.read_text(encoding="utf-8")
        text = self._without(old, module)
        if text != old:
            _write(PACMAN_CONF, text)
        if not skipped("arch"):
            with contextlib.suppress(FileNotFoundError):
                PACMAN_HOOK.unlink()

    def tidy(self) -> list[str]:
        out = []
        for module, versions in skipped("arch").items():
            newest, installed = self.newest(module), self.installed(module)
            last = order(versions[-1])
            if not installed or (is_version(installed) and order(installed) >= last):
                self.unskip(module)                     # gone, or past it already
            elif newest and order(newest) > last:
                self.unskip(module)
                out.append(f"{module} {newest} is out: your next pacman -Syu installs it.")
        return out


def manager(fam: str | None = None):
    fam = family() if fam is None else fam
    for cls in (Dnf, Apt, Pacman):
        if cls.family == fam:
            return cls()
    raise Failed("refused", "Elite can’t change a module’s version on this system.")


# -- the two things it does -----------------------------------------------------------------------------

def _module(module: str) -> str:
    if module not in MODULES:
        raise Failed("refused", "That isn’t one of the modules Elite installs.")
    return module


@contextlib.contextmanager
def _or_as_before(pm):
    """What is skipped goes back to how it was if anything in here fails."""
    before = {path: _read(path) for path in pm.files()}
    try:
        yield
    except BaseException:
        for path, text in before.items():
            if text != _read(path):
                if text:
                    _write(path, text)
                else:
                    path.unlink(missing_ok=True)
        raise


def back(pm, module: str, version: str) -> dict:
    """An earlier version in place of the installed one, which is skipped from now on."""
    _module(module)
    if not is_version(version):
        raise Failed("refused", "That isn’t a version.")
    pm.refresh(module)
    installed = pm.installed(module)
    if not is_version(installed):
        raise Failed("refused", "That module isn’t installed as a package.")
    before = skipped(pm.family).get(module, [])
    if order(version) > order(installed) or (version == installed and not before):
        raise Failed("refused", "That version isn’t older than the one you have.")
    listed = pm.available(module)
    if version != installed and listed is not None and version not in listed:
        raise Failed("missing", GONE)
    # Everything after it, up to the newest one that was turned down: that one, or one skipped already.
    last = max([order(installed), *map(order, before)])
    skip = {v for v in (listed or []) if is_version(v) and order(version) < order(v) <= last}
    skip |= {v for v in [installed, *before] if order(v) > order(version)}
    with _or_as_before(pm):
        pm.skip(module, sorted(skip, key=order), version)
        # dnf only leaves out versions its repository still has: one that is gone can't come back anyway.
        if missing := {v for v in skip if listed is None or v in listed} - set(skipped(pm.family).get(module, [])):
            raise Failed("failed", "Your package manager wouldn’t skip the newer version.",
                         "not skipped: " + ", ".join(sorted(missing)))
        if version != installed:
            pm.install(module, version)
            now = pm.installed(module)
            if now != version:
                raise Failed("failed", "Your package manager didn’t put it back.", f"asked for {version}, found {now}")
    return {"installed": version, "skips": sorted(skip, key=order)}


def newest(pm, module: str) -> dict:
    """No longer skipped, and the newest version installed."""
    _module(module)
    if not is_version(pm.installed(module)):
        raise Failed("refused", "That module isn’t installed as a package.")
    before = skipped(pm.family).get(module, [])
    pm.refresh(module)
    with _or_as_before(pm):
        if before:
            pm.unskip(module)
        pm.upgrade(module)
        now = pm.installed(module)
        if before and order(now) < order(before[-1]):      # nothing to install: its site didn't answer, or took it back
            raise Failed("download", "The newer version couldn’t be found. Check your connection and try again.",
                         f"still on {now}")
    return {"installed": now, "skips": []}


@contextlib.contextmanager
def _alone():
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError:
        raise Failed("busy", "Elite is changing a module’s version already.") from None
    finally:
        os.close(fd)


def main(argv: list[str]) -> int:
    args = argv[1:]
    if os.geteuid() != 0:
        print("This runs as root, through Elite: see `elite undo --help`.", file=sys.stderr)
        return 2
    os.umask(0o022)
    # Closing the app or the terminal doesn't stop a package manager half-way. (Not SIG_IGN: it would inherit that.)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: None)
    tidy = args == ["tidy"]
    try:
        pm = manager()
        with _alone():
            if tidy:
                for line in pm.tidy() if isinstance(pm, Pacman) else ():
                    print(line)
                return 0
            if len(args) == 3 and args[0] == "back":
                out = back(pm, args[1], args[2])
            elif len(args) == 2 and args[0] == "newest":
                out = newest(pm, args[1])
            else:
                raise Failed("refused", "usage: elite-module-version back MODULE VERSION | newest MODULE")
    except (Failed, OSError, ValueError) as e:
        if tidy:                         # inside pacman's own run, or Elite's: never a reason to complain there
            return 0
        f = e if isinstance(e, Failed) else Failed("failed", "Something went wrong while changing the version.", str(e))
        print(json.dumps({"ok": False, "code": f.code, "message": f.message, "detail": f.detail}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **out}, ensure_ascii=False))
    return 0
