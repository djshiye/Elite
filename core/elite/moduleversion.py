"""The one step of Elite that runs as root: another version of one module's package.

`/usr/libexec/elite-module-version`, which the app and `elite undo` run through pkexec (your system
asks for the password each time, and names the module):

    MODULE back FROM TO    put the earlier version TO in place of FROM, the installed one, and skip the
                           versions after TO, up to FROM. A newer one than that comes as usual.
    MODULE newest          stop skipping, and install the newest version.

and for the package manager itself:

    tidy                   Arch, after an upgrade: stop skipping where a newer version is out. (pacman can
                           only skip a package by its name; dnf and apt skip versions.)
    forget                 as Elite is removed: nothing is skipped any more.

Going back and forth is all or nothing: if a step fails, what is skipped stays as it was. What counts is the
version that is installed at the end, not whether the package manager complained. It does little and trusts nobody:

* MODULE is one of the modules below. FROM must be what is installed, so what you agreed to is what
  happens, and TO must be older. It takes no option, file name or address from its caller.
* The system's own package manager does the work, from the module's own repository, and checks Dino's
  signature as it does for every update. It may not remove any other package.
* What is skipped is written where the package manager looks for it: entries in dnf's versionlock.toml, one
  file of Elite's for apt, or two lines in pacman.conf. Rules of your own stay as they are; if one of them
  gets in the way, nothing happens. The other parts of Elite only read that (`skipped()`), so there is no
  second list that could disagree.

It needs nothing but Python's standard library, and prints one line of JSON: {"ok", "installed", "skips"}
or {"ok": false, "code", "message", "detail"}. The codes are in the class Failed.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import re
import resource
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

HELPER = "/usr/libexec/elite-module-version"
# The oldest version of each that Elite's package takes (the same numbers as in packaging/): no going back past it.
MINIMUM = {"clipperino": "2.1.0", "everbar": "1.0.0", "fedora-glass": "1.7.20", "soundmix": "0.1.2", "spawn": "1.10.1",
           "trayicons": "1.4.1", "wheelguard": "1.15.1"}
MODULES = tuple(MINIMUM)
# A module's package can get another name while the module keeps its id, by which everything of Elite's knows it: the
# new name, and the first version under it. No going back past that one: the versions before it are another package.
RENAMED = {"fedora-glass": ("everglass", "2.0.0")}
# 1.4.1-1.fc45 (rpm), 2.0.4-1+gnome51 (deb), 1.4.1-1 (Arch): how the modules' packages are numbered.
_VERSION = re.compile(r"(\d{1,9}(?:\.\d{1,9}){0,5})-(\d{1,9})(?:\.[a-z0-9]{1,16}){0,3}(?:\+[a-z0-9.]{1,16})?", re.ASCII)
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": "/root",
       "DEBIAN_FRONTEND": "noninteractive"}
QUERY_S = 120                 # a question to the package manager; a change to the system is never cut short
FORGET_S = 30                 # how long removing Elite waits for a change of Elite's that is still under way
RUN = "/run"
LOCK = f"{RUN}/elite-module-version.lock"

VERSIONLOCK = Path("/etc/dnf/versionlock.toml")
APT_PREF = Path("/etc/apt/preferences.d/00-elite-skip.pref")     # apt goes by the first file that names a version
PACMAN_CONF = Path("/etc/pacman.conf")
PACMAN_HOOKS, HOOK_NAME = Path("/etc/pacman.d/hooks"), "elite-skip.hook"


class Failed(Exception):
    """Why it didn't happen. code: "refused" (asked for something it doesn't do), "changed" (another version is
    installed by now), "missing" (that version isn't there any more), "own-rule" (a rule of the person's own is in
    the way), "busy" (another install is running), "download", "disk" (it is full) or "failed"."""

    def __init__(self, code: str, message: str, detail: str = ""):
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail


GONE = "That version isn’t there any more."
FULL = "There’s no space left on your disk."


def order(version: str) -> tuple:
    """For comparing two versions of a module. Only versions numbered like the modules' own."""
    m = _VERSION.fullmatch(version)
    if m is None:
        raise ValueError(version)
    return tuple(int(n) for n in m.group(1).split(".")), int(m.group(2))


def is_version(version) -> bool:
    return isinstance(version, str) and _VERSION.fullmatch(version) is not None


def packages(module: str) -> tuple[str, ...]:
    """The names a module's package can have, the newest first. Both can be installed at once: then the one with the
    old name is empty and only brings the other."""
    return (RENAMED[module][0], module) if module in RENAMED else (module,)


def module_of(package: str) -> str:
    """The module a package belongs to. Any other package is itself."""
    return next((m for m, (name, _) in RENAMED.items() if name == package), package)


def allowed(package: str, version: str) -> bool:
    """Whether Elite's package takes this version. The package manager refuses an older one."""
    module = module_of(package)
    oldest = MINIMUM[module] if package == module else RENAMED[module][1]
    return order(version) >= order(f"{oldest}-1")      # (2.0.0-0 was the last one of the package before its new name)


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

_DNF_COMMENT = "Elite: skips "                   # how the comment of Elite's entries in dnf's list begins
_APT_STANZA = re.compile(r"^Package: (\S+)\nPin: version (\S+)\nPin-Priority: -1$", re.M)
_ARCH_LINES = re.compile(r"^# Elite: skips (\S+) (\S+) until a newer version is out\.[^\n]*\nIgnorePkg = \1\r?\n", re.M)


def _read(path: Path) -> str:
    """A file that isn't only Elite's: whatever is in it can be written back as it was (_write), its line ends too."""
    try:
        return path.read_bytes().decode("utf-8", "surrogateescape")
    except FileNotFoundError:            # any other error isn't "empty": that would be written back, over what is there
        return ""


def _locks(text: str) -> list[dict]:
    """The entries of dnf's versionlock.toml. ValueError where dnf couldn't read it either."""
    packages = tomllib.loads(text).get("packages", [])
    if not isinstance(packages, list) or not all(isinstance(e, dict) for e in packages):
        raise ValueError("packages isn't a list of tables")
    return packages


def _blocks(text: str) -> list[str]:
    """The same text in parts: what comes before the first entry, and each entry with the empty line above it."""
    parts = [""]
    for line in text.splitlines(keepends=True):
        if re.match(r"[ \t]*\[\[[ \t]*packages[ \t]*\]\]", line):
            gap = parts[-1].endswith("\n\n")
            parts[-1] = parts[-1][:-1] if gap else parts[-1]
            parts.append("\n" if gap else "")
        parts[-1] += line
    return parts


def _entry_and_rest(block: str) -> tuple[str, str]:
    """An entry, and what follows its last line: empty lines and comments, which are somebody else's."""
    lines, n = block.splitlines(keepends=True), 0
    while n < len(lines) and lines[-n - 1].strip()[:1] in ("", "#"):
        n += 1
    return "".join(lines[:len(lines) - n]), "".join(lines[len(lines) - n:])


def _skips(entry: dict) -> list[str]:
    """The versions an entry of dnf's list skips for Elite; [] when it is anybody else's."""
    comment = entry.get("comment")
    mine = isinstance(comment, str) and comment.startswith(_DNF_COMMENT)
    return comment.removeprefix(_DNF_COMMENT).split(",") if mine else []


def _skipped(fam: str) -> dict[str, list[str]]:
    """The versions of each package that the package manager is told to leave out, oldest first."""
    pairs: list[tuple[str, str]] = []
    with contextlib.suppress(OSError, ValueError):
        if fam == "fedora":
            pairs = [(e.get("name"), v) for e in _locks(_read(VERSIONLOCK)) for v in _skips(e)]
        elif fam == "debian":
            pairs = _APT_STANZA.findall(_read(APT_PREF))
        elif fam == "arch":
            pairs = [(m, v) for m, vs in _ARCH_LINES.findall(_read(PACMAN_CONF)) for v in vs.split(",")]
    out: dict[str, list[str]] = {}
    for package, version in pairs:
        if module_of(package) in MODULES and is_version(version):
            out.setdefault(package, []).append(version)
    return {package: sorted(set(vs), key=order) for package, vs in out.items()}


def skipped(fam: str | None = None) -> dict[str, list[str]]:
    """The same for each module, whatever its package is called."""
    out: dict[str, set[str]] = {}
    for package, versions in _skipped(family() if fam is None else fam).items():
        out.setdefault(module_of(package), set()).update(versions)
    return {module: sorted(versions, key=order) for module, versions in out.items()}


# -- running the package manager ------------------------------------------------------------------------

_BUSY = re.compile(r"Could not get lock|unable to lock database|Failed to obtain (?:rpm transaction )?lock|"
                   r"can't create transaction lock", re.I)
_DOWNLOAD = re.compile(r"Failed to fetch|Unable to fetch|failed retrieving file|failed to retrieve some files|"
                       r"Failed to download|Curl error|Librepo error|Could not resolve", re.I)
_FULL = re.compile(r"No space left on device|enough free (?:disk )?space|too full:|more space (?:needed )?on the|"
                   r"needs an additional .* on the", re.I)


def _run(argv: list[str], *, timeout: float | None = None, errors: int = subprocess.STDOUT) -> tuple[int, str]:
    """Exit code and output. In a session of its own, so Ctrl-C in a terminal doesn't reach it half-way."""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, cwd="/",
                           env=ENV, timeout=timeout, check=False, start_new_session=True)
    except subprocess.TimeoutExpired:
        raise Failed("failed", "Your package manager didn’t answer.") from None
    except OSError as e:
        raise Failed("failed", "Your package manager couldn’t be started.", str(e)) from None
    return p.returncode, p.stdout.decode("utf-8", "replace")


def _ask(argv: list[str]) -> str:
    """The answer to a question, "" when there is none. Without what it says besides: a warning about an outdated line
    in pacman.conf, or in one of rpm's macros, is no part of the answer."""
    code, out = _run(argv, timeout=QUERY_S, errors=subprocess.DEVNULL)
    return out if code == 0 else ""


def _own_limits() -> None:
    """The caller's limits would hold for the package manager as well: `ulimit -f` cuts off the files it writes."""
    for what in (resource.RLIMIT_FSIZE, resource.RLIMIT_CPU, resource.RLIMIT_AS, resource.RLIMIT_DATA):
        with contextlib.suppress(OSError, ValueError):
            resource.setrlimit(what, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
    with contextlib.suppress(OSError, ValueError):
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft < 1024:
            resource.setrlimit(resource.RLIMIT_NOFILE, (1024, max(hard, 1024)))


def _own_pace() -> None:
    """The caller's place in the queue would hold as well: with the lowest priority, on a processor that it keeps busy,
    the package manager gets nowhere and holds its lock all the while."""
    with contextlib.suppress(OSError):
        os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0))
    with contextlib.suppress(OSError):
        os.setpriority(os.PRIO_PROCESS, 0, 0)
    with contextlib.suppress(OSError):
        os.sched_setaffinity(0, range(os.cpu_count() or 1))
    with contextlib.suppress(OSError):
        Path("/proc/self/oom_score_adj").write_text("0", encoding="ascii")


def _software_reads_again() -> None:
    """Has PackageKit, which GNOME's Software and Elite's own Updates page ask, read what is installed and what is
    skipped anew. dnf tells it about every change by itself, but on Fedora it ignores that within five seconds of the
    last one and never makes up for it: it would go on offering the version that was just undone. A refresh always
    counts. One that isn't running reads everything as it starts, and apt's side of it does so each time.
    Nobody waits for it, and it doesn't matter for what was done whether it works."""
    with contextlib.suppress(Failed, OSError):
        _, out = _run(["/usr/bin/gdbus", "call", "--system", "--timeout", "5", "--dest", "org.freedesktop.DBus",
                       "--object-path", "/org/freedesktop/DBus", "--method", "org.freedesktop.DBus.NameHasOwner",
                       "org.freedesktop.PackageKit"], timeout=10, errors=subprocess.DEVNULL)
        if out.strip() == "(true,)":
            subprocess.Popen(["/usr/bin/timeout", "300", "/usr/bin/pkcon", "--plain", "--noninteractive", "refresh"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd="/",
                             env=ENV, start_new_session=True)


def _why(out: str, message: str) -> Failed:
    """A package manager's output as a reason."""
    detail = out.strip()[-4000:]
    if _BUSY.search(out):
        return Failed("busy", "Your system is installing something else right now. Try again when it is done.", detail)
    if _FULL.search(out):
        return Failed("disk", FULL, detail)
    if _DOWNLOAD.search(out):
        return Failed("download", "It couldn’t be downloaded. Check your connection and try again.", detail)
    return Failed("failed", message, detail)


def _beside(path: Path, text: str) -> str:
    """The text in a new file next to path, on the disk and with path's mode and owner, ready to take its place."""
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    try:
        was = path.stat()
        mode, owner = was.st_mode & 0o777, (was.st_uid, was.st_gid)
    except FileNotFoundError:
        mode, owner = 0o644, (-1, -1)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-8", "surrogateescape"))
            fh.flush()
            os.fchown(fh.fileno(), *owner)
            os.fchmod(fh.fileno(), mode)
            os.fsync(fh.fileno())
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return tmp


def _real(path: Path) -> Path:
    """Where a link leads, step by step. Only by folders that nobody but root can change: in any other, somebody could
    put a link to another folder in the way, between two looks, and have root write there what stands in their file."""
    todo, at, links, own = [*reversed(path.parts[1:])], Path("/"), 0, (0, os.geteuid())
    while todo:
        name = todo.pop()
        if name == "..":
            at = at.parent
            continue
        with contextlib.suppress(FileNotFoundError):                 # one that isn't there yet is root's to make
            folder, entry = at.stat(), at / name
            if folder.st_uid not in own or (folder.st_mode & 0o022 and not (
                    folder.st_mode & stat.S_ISVTX and entry.lstat().st_uid in own)):
                raise Failed("own-rule", f"{path} leads through {at}, where others than root can change things, so "
                                         "Elite doesn’t write there. Put the file itself in the link’s place first.")
        if (at / name).is_symlink():
            links += 1
            if links > 40:
                raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), str(path))
            to = Path(os.readlink(at / name))
            at = Path("/") if to.is_absolute() else at
            todo += reversed(to.parts[1:] if to.is_absolute() else to.parts)
        else:
            at /= name
    return at


def _write(path: Path, text: str) -> None:
    """Replace a small settings file in one step, keeping its mode. A link's target is what changes."""
    real = _real(path)
    tmp = _beside(real, text)
    try:
        os.replace(tmp, real)
    except OSError:
        os.unlink(tmp)
        raise
    _written[path] = text


_written: dict[Path, str] = {}   # what Elite made of each file last: anything else in it now is somebody else's change


class Dnf:
    """Fedora. The module's own repository is the only one asked, so nothing else can come along."""

    family = "fedora"
    DNF, RPM = "/usr/bin/dnf5", "/usr/bin/rpm"

    @staticmethod
    def files() -> list[Path]:
        """Where it is told what to skip."""
        return [VERSIONLOCK]

    def _dnf(self, module: str, *args: str, timeout: float | None = None) -> tuple[int, str]:
        # Its repository's own file tells dnf to go on without it when it can't be reached. That would look as if
        # the repository had nothing. The file, or an override of it, may also say that no signature is needed.
        return _run([self.DNF, "-y", f"--repo={module}", f"--setopt={module}.skip_if_unavailable=False",
                     "--setopt=exit_on_lock=True", f"--setopt={module}.gpgcheck=True",
                     f"--setopt={module}.repo_gpgcheck=True", *args], timeout=timeout)

    def _listed(self, module: str) -> list[str]:
        return _ask([self.RPM, "-q", "--qf", "%{VERSION}-%{RELEASE}\\n", module]).split()

    def installed(self, module: str) -> str:
        found = self._listed(module)
        if len(found) > 1:
            raise Failed("failed", f"Your system lists two versions of it at once, {' and '.join(found)}. "
                                   "Take one of them away with rpm first.")
        return "".join(found)

    def refresh(self, module: str) -> None:
        pass                             # dnf fetches a newer index by itself, when the one it has is an hour old

    def available(self, module: str) -> list[str] | None:
        code, out = self._dnf(module, "-q", "repoquery", "--available", "--qf", "%{version}-%{release}\\n", module,
                              timeout=QUERY_S)
        if code != 0:
            raise _why(out, "Its repository couldn’t be read.")
        found = [v for v in out.split() if is_version(v)]         # between them, a warning of rpm's or dnf's
        if not found:
            raise Failed("missing", "dnf sees no version of it at all. A rule of your own, like excludepkgs, may hide "
                                    "them, and Elite leaves that alone.", out.strip()[-4000:])
        return found

    def _change(self, module: str, *args: str, message: str) -> None:
        code, out = self._dnf(module, *args)
        if code == 0:
            return
        # A version whose own removal script fails stays in rpm's list, beside the one that took its place. A bad
        # update may well bring a bad script: it goes without it.
        found = sorted((v for v in self._listed(module) if is_version(v)), key=order)
        if len(found) == 2:
            replaced = found[1] if args[0] == "downgrade" else found[0]
            _run([self.RPM, "-e", "--noscripts", f"{module}-{replaced}"])
        raise _why(out, message)

    def install(self, module: str, version: str) -> None:
        self._change(module, "downgrade", f"{module}-{version}", message="Your package manager couldn’t put it back.")

    def upgrade(self, module: str, version: str) -> None:
        self._change(module, "upgrade", f"{module}-{version}", message="Your package manager couldn’t install it.")

    @staticmethod
    def _entry(module: str, versions: list[str], comparator: str, version: str) -> str:
        return (f'\n[[packages]]\nname = "{module}"\ncomment = "{_DNF_COMMENT}{",".join(versions)}"\n'
                f'[[packages.conditions]]\nkey = "evr"\ncomparator = "{comparator}"\nvalue = "{version}"\n')

    def _rewrite(self, module: str, add: str) -> None:
        """Elite's entries for the module out of dnf's list and add in. All others stay as they are, to the letter
        (`dnf versionlock` writes the whole file anew, and in place)."""
        text = _read(VERSIONLOCK)
        try:
            entries = _locks(text)
            head, *blocks = _blocks(text)
            if len(blocks) != len(entries):
                raise ValueError("its entries aren't written as [[packages]]")
            mine = [e.get("name") == module and bool(_skips(e)) for e in entries]
            others = [e for e, out in zip(entries, mine, strict=True) if not out]
            if "version" not in tomllib.loads(text):
                head = f'{head}version = "1.0"\n'
            new = "".join([head, *(_entry_and_rest(b)[1] if out else b for b, out in zip(blocks, mine, strict=True))])
            if add:
                new += ("" if new.endswith("\n") else "\n") + add
            if _locks(new) != others + _locks(add):
                raise ValueError("Elite's entries don't fit in")
        except ValueError as e:
            raise Failed("failed", f"dnf’s list of version locks, {VERSIONLOCK}, is damaged.", str(e)) from None
        if new != text:
            _write(VERSIONLOCK, new)

    def put_back(self, module: str, before: dict[Path, str]) -> None:
        """Elite's own entries for the module as they were, in a list that somebody else has changed since."""
        text = before[VERSIONLOCK]
        entries = zip(_blocks(text)[1:], _locks(text), strict=True)
        self._rewrite(module, "".join(_entry_and_rest(block)[0] for block, e in entries
                                      if e.get("name") == module and _skips(e)))

    def skip(self, module: str, versions: list[str], back: str) -> None:
        # Everything after the version to go back to, up to the last one turned down, for whichever Fedora it was
        # built (1.4.1-1.fc45 and .fc46 are the same release). dnf takes what any one of the entries allows.
        def past(version: str) -> str:
            m = _VERSION.fullmatch(version)
            return f"{m.group(1)}-{int(m.group(2)) + 1}"
        self._rewrite(module, self._entry(module, versions, "<", past(back))
                      + self._entry(module, versions, ">=", past(versions[-1])))

    def unskip(self, module: str) -> None:
        self._rewrite(module, "")

    def in_the_way(self, module: str, skip: set[str]) -> str:
        """A lock of the person's own for the module: dnf would go by that one as well."""
        if any(e.get("name") == module and not _skips(e) for e in _locks(_read(VERSIONLOCK))):
            return ("You have a version lock of your own for it, and Elite leaves that alone. Take it away first: "
                    f"sudo dnf versionlock delete {module}")
        return ""


class Apt:
    """Ubuntu. A pin file of Elite's own keeps the skipped versions away from apt and everything on top of it."""

    family = "debian"
    HEAD = ("# Written by Elite. You went back from these versions of its modules, so apt leaves them out. Newer ones\n"
            "# come as usual. Elite takes a module out of here when you choose to use its newest version again.\n")
    # Whatever apt.conf allows: only a package that a signed index names.
    SIGNED = tuple(arg for name in ("APT::Get::AllowUnauthenticated", "Acquire::AllowInsecureRepositories",
                                    "Acquire::AllowWeakRepositories", "Acquire::AllowDowngradeToInsecureRepositories")
                   for arg in ("-o", f"{name}=false"))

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
        source = self._source(module)
        if re.search(r"^Trusted[ \t]*:(?![ \t]*no[ \t]*$)", _read(source), re.M | re.I):       # no option undoes that
            raise Failed("own-rule", f"{source} tells apt to trust its packages without a signature. Elite installs "
                                     "none that way: take the line that begins with Trusted away first.")
        if source.is_file():
            _, out = _run(["/usr/bin/apt-get", "update", "-o", f"Dir::Etc::sourcelist={source}",
                           "-o", "Dir::Etc::sourceparts=/dev/null", "-o", "APT::Get::List-Cleanup=0",
                           "-o", "DPkg::Lock::Timeout=60", *self.SIGNED], timeout=QUERY_S)
            if _FULL.search(out):
                raise _why(out, FULL)

    def listed(self, modules) -> dict[str, list[str]]:
        """The versions of each module that its own repository has: another one may have a package of the same name.
        (Everglass's source names a list of its two addresses, which its package brought, instead of one address.)"""
        own = {m: re.findall(r"^URIs:[ \t]*(https://\S+|mirror\+file:/usr/share/\S+)", _read(self._source(m)), re.M)
               for m in modules}
        out: dict[str, list[str]] = {}
        for line in _ask(["/usr/bin/apt-cache", "madison", *modules]).splitlines():
            row = [part.strip() for part in line.split("|")]
            if len(row) == 3 and any(row[2].startswith(f"{uri.rstrip('/')} ") for uri in own.get(row[0], ())):
                out.setdefault(row[0], []).append(row[1])
        return out

    def available(self, module: str) -> list[str] | None:
        found = self.listed([module]).get(module)
        if not found:
            _, out = _run(["/usr/bin/apt-cache", "madison", module], timeout=QUERY_S)     # now with its complaints
            if _FULL.search(out):
                raise _why(out, FULL)
            raise Failed("download", "Its repository couldn’t be read. Check your connection and try again.")
        return found

    def _change(self, module: str, *args: str, message: str) -> None:
        # A settings file of the package that you changed stays as it is, without a question nobody could answer.
        code, out = _run(["/usr/bin/apt-get", "-y", "--no-remove", "--no-install-recommends",
                          "-o", "DPkg::Lock::Timeout=60", "-o", "Dpkg::Options::=--force-confdef",
                          "-o", "Dpkg::Options::=--force-confold", *self.SIGNED, *args])
        if code != 0 and "Held packages were changed" in out:
            raise Failed("own-rule", "You told apt to keep the version you have, and Elite leaves that alone. Take it "
                                     f"back first: sudo apt-mark unhold {module}", out.strip()[-4000:])
        if code != 0:
            raise _why(out, message)

    def install(self, module: str, version: str) -> None:
        # Until another apt is done, it waits. That one may well be the system's own update, and bring a newer version.
        # So apt itself looks once more, with the lock in its hands and before anything has changed.
        was = self.installed(module)
        still = f"DPkg::Pre-Invoke::=test \"$(dpkg-query -W -f '${{Version}}' {module})\" = {shlex.quote(was)}"
        try:
            self._change(module, "-o", still, "--allow-downgrades", "install", f"{module}={version}",
                         message="Your package manager couldn’t put it back.")
        except Failed:
            now = self.installed(module)
            if not is_version(now) or now in (was, version):
                raise
            raise Failed("changed", f"{upstream(now)} is installed by now.", f"expected {was}, found {now}") from None

    def upgrade(self, module: str, version: str) -> None:
        self._change(module, "--only-upgrade", "install", f"{module}={version}",
                     message="Your package manager couldn’t install it.")

    def _rewrite(self, module: str, versions: list[str]) -> None:
        now = {m: vs for m, vs in _skipped("debian").items() if m != module}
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

    def in_the_way(self, module: str, skip: set[str]) -> str:
        """A pin of the person's own that apt goes by before Elite's."""
        m = re.search(r"^  Candidate: (\S+)$", _ask(["/usr/bin/apt-cache", "policy", module]), re.M)
        if m and m.group(1) in skip:
            return (f"A rule of your own in /etc/apt has apt install {upstream(m.group(1))} whatever Elite says. Elite "
                    "leaves that alone: to go back, take it away first.")
        return ""


class Pacman:
    """Arch. Its index names only the newest version; the two before it stay on the module's site, each with
    its signature, and pacman takes the one in its own cache first. pacman skips a package by its name, so a
    hook of Elite's ends that as soon as a newer version is out."""

    family = "arch"
    PACMAN = "/usr/bin/pacman"
    # Whatever pacman.conf says about files from an address: a module's package needs a signature from a trusted key,
    # as its own repository's section demands.
    SIGNED = (f"Include = {PACMAN_CONF}\n[options]\nRemoteFileSigLevel = Required TrustedOnly\n"
              "LocalFileSigLevel = Required TrustedOnly\n")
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
    def hooks() -> list[Path]:
        """Elite's hook in each folder pacman looks in, besides the one for packages' own."""
        dirs = [d for d in _ask(["/usr/bin/pacman-conf", "HookDir"]).splitlines() if d.startswith("/")]
        return [Path(d) / HOOK_NAME for d in dirs or [PACMAN_HOOKS]]

    def files(self) -> list[Path]:
        return [*self.hooks(), PACMAN_CONF]

    def installed(self, module: str) -> str:
        parts = _ask([self.PACMAN, "-Q", module]).split()
        return parts[1] if len(parts) == 2 and parts[0] == module else ""

    def refresh(self, module: str) -> None:
        pass                             # never "pacman -Sy" on its own: that is for a whole system upgrade

    def available(self, module: str) -> list[str] | None:
        return None                      # its index can't say: install() finds out

    def _repository(self, module: str) -> str:
        """The section of pacman.conf for this package. The one from before its name changed serves the new one too,
        and pacman.conf keeps it."""
        there = _ask(["/usr/bin/pacman-conf", "--repo-list"]).split()
        return next((name for name in (module, *packages(module_of(module))) if name in there), module)

    def newest(self, module: str) -> str:
        """The newest version pacman knows of in the module's own repository."""
        m = re.search(r"^Repository +: (\S+)$.*?^Version +: (\S+)$",
                      _ask([self.PACMAN, "-Si", f"{self._repository(module)}/{module}"]), re.M | re.S)
        return m.group(2) if m and is_version(m.group(2)) else ""

    def addresses(self, module: str, version: str) -> list[str]:
        """Where the module's own repository keeps this version: the newest one's file name, with its number. More than
        one when the repository has more than one address, as Everglass's: pacman.conf has them in order, and one that
        is gone answers 404."""
        repository = self._repository(module)
        servers = _ask(["/usr/bin/pacman-conf", f"--repo={repository}", "Server"]).split()
        name = _ask([self.PACMAN, "-Sddp", "--print-format", "%f", f"{repository}/{module}"]).split()
        tail = re.fullmatch(re.escape(module) + r"-.+-(any|x86_64|aarch64)(\.pkg\.tar\.(?:xz|zst))", "".join(name[-1:]))
        if not servers or not servers[0].startswith("https://") or tail is None:
            raise Failed("missing", "Its repository isn’t set up in pacman.conf.")
        return [f"{s.rstrip('/')}/{module}-{version}-{tail.group(1)}{tail.group(2)}" for s in servers
                if s.startswith("https://")]                    # (not Elite's own copy of the list: no packages there)

    def install(self, module: str, version: str, message: str = "Your package manager couldn’t put it back.") -> None:
        addresses = self.addresses(module, version)
        with tempfile.NamedTemporaryFile("w", prefix="elite-pacman-", suffix=".conf", dir=RUN) as signed:
            signed.write(self.SIGNED)
            signed.flush()
            pacman = [self.PACMAN, "--config", signed.name]
            # pacman checks the signature of the file. That it is this package and version is checked here first.
            for address in addresses:
                code, out = _run([*pacman, "-Uddp", "--print-format", "%n %v", address], timeout=QUERY_S * 5)
                if code == 0 or "error: 404" not in out:
                    break
            if code != 0:
                if "error: 404" in out:
                    raise Failed("missing", GONE, out.strip()[-4000:])
                raise _why(out, message)
            if f"{module} {version}" not in out.splitlines():
                raise Failed("refused", "The module’s site gave another package than that one.", out.strip()[-4000:])
            code, out = _run([*pacman, "-U", "--noconfirm", address])
        if code != 0:
            raise _why(out, message)

    def upgrade(self, module: str, version: str) -> None:
        # The same way as back. "pacman -S" goes by the SigLevel of the module's section in pacman.conf, and one of
        # your own may ask for no signature.
        self.install(module, version, "Your package manager couldn’t install it.")

    def _without(self, text: str, module: str) -> str:
        return _ARCH_LINES.sub(lambda m: "" if m.group(1) == module else m.group(0), text)

    def skip(self, module: str, versions: list[str], back: str) -> None:
        self._put(module, f"# Elite: skips {module} {','.join(versions)} until a newer version is out. "
                          f"It takes these two lines away by itself.\nIgnorePkg = {module}\n")

    def _put(self, module: str, lines: str) -> None:
        text = self._without(_read(PACMAN_CONF), module)
        text, n = re.subn(r"^[ \t]*\[options\][ \t]*\r?\n", lambda m: m.group(0) + lines, text, count=1, flags=re.M)
        if n != 1:
            raise Failed("failed", "pacman.conf has no [options].")
        _write(self.hooks()[0], self.HOOK)      # first: a skip never stays without what ends it
        _write(PACMAN_CONF, text)

    def put_back(self, module: str, before: dict[Path, str]) -> None:
        """Elite's own two lines for the module as they were, in a pacman.conf that somebody else has changed since."""
        lines = [m.group(0) for m in _ARCH_LINES.finditer(before[PACMAN_CONF]) if m.group(1) == module]
        if lines:
            self._put(module, lines[0])
        else:
            self.unskip(module)

    def unskip(self, module: str) -> None:
        old = _read(PACMAN_CONF)
        text = self._without(old, module)
        if text != old:
            _write(PACMAN_CONF, text)
        self.unhook()

    def unhook(self) -> None:
        """The hook goes with the last skip, whichever way that went: Elite's two lines are gone as well when you take
        over a new pacman.conf (.pacnew). Without Elite, every run of pacman would end with an error because of it."""
        if not skipped("arch"):
            for hook in self.hooks():
                hook.unlink(missing_ok=True)

    def in_the_way(self, module: str, skip: set[str]) -> str:
        return ""                        # nothing makes pacman upgrade a package that it is told to leave out

    def tidy(self) -> list[str]:
        out = []
        for module, versions in skipped("arch").items():
            package = _package(self, module)
            newest, installed = self.newest(package), self.installed(package)
            last = order(versions[-1])
            if not installed or (is_version(installed) and order(installed) >= last):
                _unskip(self, module)                   # gone, or past it already
            elif newest and order(newest) > last:
                _unskip(self, module)
                out.append(f"{package} {newest} is out: your next pacman -Syu installs it.")
        self.unhook()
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


def _package(pm, module: str) -> str:
    """The name of the package that has the module on this computer."""
    return next((p for p in packages(module) if pm.installed(p)), module)


def _unskip(pm, module: str) -> None:
    for package in packages(module):
        pm.unskip(package)


@contextlib.contextmanager
def _or_as_before(pm, package: str):
    """What is skipped goes back to how it was if anything in here fails. The copies for that are made first: a full
    disk is one of the things that can go wrong. It can take minutes until something fails, and dnf's list and
    pacman.conf are the person's as well: whatever somebody else has changed there meanwhile stays."""
    before = {path: _read(path) for path in pm.files()}
    spare: dict[Path, str] = {}
    _written.clear()
    try:
        for path, text in before.items():
            if path.exists():                        # an empty one as well
                spare[path] = _beside(_real(path), text)
        yield
    except BaseException:
        for path, text in before.items():
            now = _read(path)
            if text == now:
                continue
            if path in (VERSIONLOCK, PACMAN_CONF) and now != _written.get(path, text):
                with contextlib.suppress(OSError):    # its room on the disk
                    os.unlink(spare.pop(path, ""))
                pm.put_back(package, before)
            elif path in spare:
                os.replace(spare.pop(path), _real(path))
            else:                                    # there was none. A link to where it would be stays
                _real(path).unlink(missing_ok=True)
        raise
    finally:
        for tmp in spare.values():
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def _until(pm, package: str, change: Callable[[], None], there: Callable[[str], bool]) -> str:
    """The version that is installed after the change. A package manager also ends with an error when all is done: a
    script of the replaced version failed, or another package of the system is broken. So what is installed counts."""
    try:
        change()
    except Failed:
        now = pm.installed(package)
        if is_version(now) and there(now):
            return now
        raise
    return pm.installed(package)


def back(pm, module: str, was: str, version: str) -> dict:
    """An earlier version in place of the installed one (was), which is skipped from now on."""
    _module(module)
    if not is_version(version) or not is_version(was):
        raise Failed("refused", "That isn’t a version.")
    package = _package(pm, module)
    pm.refresh(package)
    installed = pm.installed(package)
    if not is_version(installed):
        raise Failed("refused", "That module isn’t installed as a package.")
    if installed != was:
        raise Failed("changed", f"{upstream(installed)} is installed by now.", f"expected {was}, found {installed}")
    if order(version) >= order(installed):
        raise Failed("refused", "That version isn’t older than the one you have.")
    listed = pm.available(package)
    if listed is not None and version not in listed:
        raise Failed("missing", GONE)
    # Everything after it, up to the newest one that was turned down: this one, or one skipped already.
    before = skipped(pm.family).get(module, [])
    last = max(order(v) for v in [installed, *before])
    skip = {v for v in [installed, *before, *(listed or [])] if is_version(v) and order(version) < order(v) <= last}
    with _or_as_before(pm, package):
        pm.skip(package, sorted(skip, key=order), version)
        if missing := skip - set(skipped(pm.family).get(module, [])):
            raise Failed("failed", "Your package manager wouldn’t skip the newer version.",
                         "not skipped: " + ", ".join(sorted(missing)))
        if rule := pm.in_the_way(package, skip):
            raise Failed("own-rule", rule)
        if (now := pm.installed(package)) != was:     # its site can take minutes to answer
            raise Failed("changed", f"{upstream(now)} is installed by now.", f"expected {was}, found {now}")
        now = _until(pm, package, lambda: pm.install(package, version), lambda now: now == version)
        if now != version:
            raise Failed("failed", "Your package manager didn’t put it back.", f"asked for {version}, found {now}")
    return {"installed": version, "skips": sorted(skip, key=order)}


def newest(pm, module: str) -> dict:
    """No longer skipped, and the newest version installed that its repository has."""
    _module(module)
    package = _package(pm, module)
    installed = pm.installed(package)
    if not is_version(installed):
        raise Failed("refused", "That module isn’t installed as a package.")
    before = skipped(pm.family).get(module, [])
    pm.refresh(package)
    with _or_as_before(pm, package):
        if before:
            _unskip(pm, module)
            if rule := pm.in_the_way(package, set()):
                raise Failed("own-rule", rule)
        # Not always the one you went back from: that may have been withdrawn.
        listed = pm.available(package)
        goal = max(filter(is_version, [pm.newest(package)] if listed is None else listed), key=order, default="")
        if not goal:
            raise Failed("download", "Its repository couldn’t be read. Check your connection and try again.")
        now = installed
        if order(goal) > order(installed):
            now = _until(pm, package, lambda: pm.upgrade(package, goal), lambda now: order(now) >= order(goal))
            if not is_version(now) or order(now) < order(goal):
                raise Failed("failed", "Your package manager didn’t install it.", f"asked for {goal}, found {now}")
        elif before:
            raise Failed("missing", "There is no newer version than yours any more.", f"{installed}, there is {goal}")
    return {"installed": now, "skips": []}


@contextlib.contextmanager
def _alone(patience: float = 0):
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        until = time.monotonic() + patience
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise Failed("busy", "Elite is changing a module’s version already.") from None
                time.sleep(0.2)
        yield
    finally:
        os.close(fd)


def _for_the_package_manager(what: str) -> int:
    """tidy and forget: inside a package manager's own run (or Elite's), so never a reason to stop."""
    if what == "forget":
        _forget()
        return 0
    with contextlib.suppress(Failed, OSError, ValueError), _alone():
        pm = manager()
        if isinstance(pm, Pacman):
            for line in pm.tidy():
                print(line)
    return 0


def _forget() -> None:
    """The last chance: after this, nothing of Elite is left that could end a skip. So it waits for a change that is
    under way, but doesn't depend on its end, and says what it couldn't do."""
    with contextlib.ExitStack() as held:
        with contextlib.suppress(Failed, OSError):
            held.enter_context(_alone(FORGET_S))
        try:
            pm = manager()
            for module in skipped(pm.family):
                _unskip(pm, module)
            if isinstance(pm, Pacman):
                pm.unhook()
        except (Failed, OSError, ValueError) as e:
            print(f"Elite couldn’t end what it told your package manager to skip: {e}", file=sys.stderr)


def apart(argv: list[str]) -> int:
    """main() in a process of its own, away from what the caller left on this one: a timer that is still running,
    signals that it ignores or holds back, and a terminal where Ctrl-Z stops it and Ctrl-\\ ends it, half-way and with
    the package manager's lock in its hands. This one only waits, and ends with the same exit status."""
    for timer in (signal.ITIMER_REAL, signal.ITIMER_VIRTUAL, signal.ITIMER_PROF):
        signal.setitimer(timer, 0)
    # (Python sees to SIGPIPE and SIGXFSZ itself. Not SIG_IGN: the package manager would inherit that.)
    for sig in set(signal.Signals) - {signal.SIGKILL, signal.SIGSTOP, signal.SIGPIPE, signal.SIGXFSZ}:
        quiet = sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
        signal.signal(sig, (lambda *_: None) if quiet else signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_SETMASK, ())
    try:
        child = os.fork()
    except OSError as e:                             # no process to be had. Nothing was done yet
        print(json.dumps({"ok": False, "code": "failed", "message": "Something went wrong while changing the version.",
                          "detail": str(e)}))
        return 1
    if child == 0:
        os.setsid()
        _own_pace()
        return main(argv)
    code = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
    return code if code >= 0 else 128 - code


def main(argv: list[str]) -> int:
    args = argv[1:]
    if os.geteuid() != 0:
        print("This runs as root, through Elite: see `elite undo --help`.", file=sys.stderr)
        return 2
    os.umask(0o022)
    _own_limits()
    # Closing the app or the terminal doesn't stop a package manager half-way. (Not SIG_IGN: it would inherit that.)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: None)
    if args in (["tidy"], ["forget"]):
        return _for_the_package_manager(args[0])
    try:
        pm = manager()
        with _alone():
            if len(args) == 4 and args[1] == "back":
                out = back(pm, args[0], args[2], args[3])
            elif len(args) == 2 and args[1] == "newest":
                out = newest(pm, args[0])
            else:
                raise Failed("refused", "usage: elite-module-version MODULE back FROM TO | MODULE newest")
    except (Failed, OSError, ValueError) as e:
        f = e if isinstance(e, Failed) else \
            Failed("disk", FULL, str(e)) if isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EDQUOT) else \
            Failed("failed", "Something went wrong while changing the version.", str(e))
        print(json.dumps({"ok": False, "code": f.code, "message": f.message, "detail": f.detail}))
        return 1
    if pm.family == "fedora":
        _software_reads_again()
    print(json.dumps({"ok": True, **out}))
    return 0
