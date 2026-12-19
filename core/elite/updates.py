"""Elite updates come only from the signed package repository, through the system package manager.

* Fedora and Ubuntu: PackageKit (the service GNOME Software uses). Checking needs no password; installing
  shows GNOME's own password prompt, and only signed ("trusted") packages are accepted.
* Arch: pacman. PackageKit isn't the norm there and partial upgrades are unsupported, so Elite reports the
  command to run (`sudo pacman -Syu`) and checks with `checkupdates` when pacman-contrib is installed.

An Elite installed from a package file (not from a repository) has nowhere to get updates from. Then the
check says so (method "file", update_available None) instead of calling Elite up to date.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import asdict, dataclass

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import PACKAGE_NAMES, __version__  # noqa: E402

PK_NAME = "org.freedesktop.PackageKit"
PK_PATH = "/org/freedesktop/PackageKit"
PK_IFACE = "org.freedesktop.PackageKit"
PK_TX_IFACE = "org.freedesktop.PackageKit.Transaction"

# PackageKit enums (pk-enum.h); bitfields are 1 << value.
PK_FILTER_NONE = 1 << 1
PK_TRANSACTION_FLAG_ONLY_TRUSTED = 1 << 1
PK_EXIT_SUCCESS = 1
PK_EXIT_CANCELLED = 3
PK_INFO_BLOCKED = 9      # PK_INFO_ENUM_BLOCKED (11 is UPDATING)
PK_INFO_MASK = 0xFFFF    # PackageKit 1.2 packs an update's severity into the high bits

CHECK_TIMEOUT_S = 120
REFRESH_TIMEOUT_S = 300
UPDATE_TIMEOUT_S = 1800
_CHECKUPDATES = "/usr/bin/checkupdates"
_PACMAN = "/usr/bin/pacman"

FROM_FILE = ("Elite was installed from a package file, not from a package repository, so there is nowhere to "
             "check for updates. To update, install the newer Elite package the same way.")
FROM_FILE_ARCH = ("Elite was installed from a package file or the AUR, not from your pacman repositories, so "
                  "pacman -Syu won't update it. Update it the same way you installed it.")

# The last part of a PackageKit package id says where the package comes from. For an installed package the
# backends put its state in front ("installed:" with dnf, "manual:" or "auto:" with apt), then the repository
# it came from. These origins mean "no repository": apt's "local", dnf's "@commandline" (a file), or none.
_STATE_PREFIXES = ("installed", "manual", "auto")
_NO_REPOSITORY = {"", "local", "@commandline", "commandline", "@system", "system", "installed", "unknown"}


@dataclass
class UpdateInfo:
    method: str                    # "packagekit", "pacman", "file" (installed from a file) or "none"
    installed: str                 # Elite's installed version
    update_available: bool | None  # None: couldn't tell
    available: str | None = None   # the newer version, when known
    command: str | None = None     # what to run in a terminal instead, when Elite can't do it
    message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class UpdateError(Exception):
    pass


def _os_release() -> dict[str, str]:
    out = {}
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    if "=" in line and not line.startswith("#"):
                        k, v = line.rstrip("\n").split("=", 1)
                        out[k] = v.strip().strip('"')
            break
        except OSError:
            continue
    return out


def _family() -> str:
    osr = _os_release()
    ids = {osr.get("ID", "")} | set(osr.get("ID_LIKE", "").split())
    if "arch" in ids:
        return "arch"
    if ids & {"fedora", "rhel", "centos"}:
        return "fedora"
    if ids & {"debian", "ubuntu"}:
        return "debian"
    return "other"


def _manual_command(family: str) -> str | None:
    return {
        "arch": "sudo pacman -Syu",
        "fedora": "sudo dnf upgrade --refresh 'elite*'",
        "debian": "sudo apt update && sudo apt upgrade",
    }.get(family)


def _version_from_id(package_id: str) -> str:
    # "name;version;arch;data"
    parts = package_id.split(";")
    return parts[1] if len(parts) > 1 else ""


def _origin(package_id: str) -> str:
    """The repository a PackageKit package id names, without the installed/manual/auto state in front."""
    parts = package_id.split(";")
    data = parts[3] if len(parts) > 3 else ""
    head, sep, rest = data.partition(":")
    if head in _STATE_PREFIXES:
        return rest if sep else ""
    return data


def from_repository(package_id: str) -> bool:
    """Whether this package id comes from a package repository (and so can receive updates)."""
    return _origin(package_id).lower() not in _NO_REPOSITORY


def _arch_foreign() -> bool:
    """True when Elite is installed but none of pacman's repositories has it (pacman -U, or the AUR)."""
    if not os.access(_PACMAN, os.X_OK):
        return False
    try:
        res = subprocess.run([_PACMAN, "-Qmq", *PACKAGE_NAMES], capture_output=True, text=True, timeout=30,
                             stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return res.returncode == 0 and bool(set(res.stdout.split()) & set(PACKAGE_NAMES))


def is_elite_package(name: str) -> bool:
    """elite itself, or one of its module packages (elite-<module>), which update on their own as each
    module's upstream releases (docs/AUTO-UPDATES.md)."""
    return any(name == n or (name.startswith(n + "-") and len(name) > len(n) + 1) for n in PACKAGE_NAMES)


def _elite_version(package_ids: list[str]) -> str | None:
    """The new version of the elite package itself, when it is among the updates."""
    for pid in package_ids:
        if pid.split(";")[0] in PACKAGE_NAMES:
            return _version_from_id(pid).split("-")[0]
    return None


class PackageKit:
    """Just enough of PackageKit's D-Bus API: GetUpdates and UpdatePackages on fresh transactions."""

    def __init__(self, connection: Gio.DBusConnection | None = None):
        self._conn = connection

    @property
    def connection(self) -> Gio.DBusConnection:
        if self._conn is None:
            try:
                self._conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            except GLib.Error as e:
                raise UpdateError(f"no system bus: {e.message}") from e
        return self._conn

    def _bus_call(self, method: str, params, reply: str):
        return self.connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                         method, params, GLib.VariantType.new(reply), Gio.DBusCallFlags.NONE,
                                         5000, None).unpack()[0]

    def available(self) -> bool:
        """Running, or startable on demand."""
        try:
            if self._bus_call("NameHasOwner", GLib.Variant("(s)", (PK_NAME,)), "(b)"):
                return True
            return PK_NAME in self._bus_call("ListActivatableNames", None, "(as)")
        except (GLib.Error, UpdateError):
            return False

    def _transaction(self, method: str, params: GLib.Variant, timeout_s: int, interactive: bool) -> dict:
        conn = self.connection
        try:
            (tid,) = conn.call_sync(PK_NAME, PK_PATH, PK_IFACE, "CreateTransaction", None,
                                    GLib.VariantType.new("(o)"), Gio.DBusCallFlags.NONE, 10000, None).unpack()
        except GLib.Error as e:
            raise UpdateError(f"PackageKit is not answering: {e.message}") from e

        loop = GLib.MainLoop.new(None, False)
        result = {"packages": [], "exit": None, "error": None}

        def on_signal(_c, _s, _p, _i, signal, params):
            v = params.unpack()
            if signal == "Package":
                result["packages"].append((v[0], v[1]))
            elif signal == "ErrorCode":
                result["error"] = v[1]
            elif signal == "Finished":
                result["exit"] = v[0]
                loop.quit()

        sub = conn.signal_subscribe(PK_NAME, PK_TX_IFACE, None, tid, None, Gio.DBusSignalFlags.NONE, on_signal)
        timer = GLib.timeout_add_seconds(timeout_s, lambda: (loop.quit(), False)[1])
        try:
            hints = ["interactive=true" if interactive else "interactive=false"]
            conn.call_sync(PK_NAME, tid, PK_TX_IFACE, "SetHints", GLib.Variant("(as)", (hints,)), None,
                           Gio.DBusCallFlags.NONE, 10000, None)
            conn.call_sync(PK_NAME, tid, PK_TX_IFACE, method, params, None, Gio.DBusCallFlags.NONE, 10000, None)
            loop.run()
        except GLib.Error as e:
            raise UpdateError(f"PackageKit {method} failed: {e.message}") from e
        finally:
            conn.signal_unsubscribe(sub)
            if result["exit"] is not None:
                GLib.source_remove(timer)
        if result["exit"] is None:
            raise UpdateError(f"PackageKit took longer than {timeout_s} seconds")
        if result["exit"] != PK_EXIT_SUCCESS:
            if result["exit"] == PK_EXIT_CANCELLED:
                raise UpdateError("The update was cancelled.")
            raise UpdateError(result["error"] or "PackageKit could not finish")
        return result

    def refresh(self) -> None:
        """Download the repositories' indexes again where they are out of date (each repository's own
        expiry: 10 minutes for Elite's on Fedora; apt always looks), so a check sees a release from
        minutes ago, not only what GNOME Software last fetched. Needs no password, as in GNOME Software."""
        self._transaction("RefreshCache", GLib.Variant("(b)", (False,)), REFRESH_TIMEOUT_S, False)

    def elite_updates(self) -> list[str]:
        """Package ids of Elite's packages (elite and its elite-<module> packages) with an update waiting."""
        res = self._transaction("GetUpdates", GLib.Variant("(t)", (PK_FILTER_NONE,)), CHECK_TIMEOUT_S, False)
        return [pid for info, pid in res["packages"]
                if is_elite_package(pid.split(";")[0]) and (info & PK_INFO_MASK) != PK_INFO_BLOCKED]

    def elite_from_repository(self) -> bool | None:
        """Whether a configured repository has Elite: False when it was only ever installed from a file,
        None when PackageKit doesn't know the package."""
        res = self._transaction("Resolve", GLib.Variant("(tas)", (PK_FILTER_NONE, list(PACKAGE_NAMES))),
                                CHECK_TIMEOUT_S, False)
        ids = [pid for _info, pid in res["packages"] if pid.split(";")[0] in PACKAGE_NAMES]
        if not ids:
            return None
        return any(from_repository(pid) for pid in ids)

    def update(self, package_ids: list[str]) -> None:
        self._transaction("UpdatePackages", GLib.Variant("(tas)", (PK_TRANSACTION_FLAG_ONLY_TRUSTED, package_ids)),
                          UPDATE_TIMEOUT_S, True)


def check(*, packagekit: PackageKit | None = None, family: str | None = None) -> UpdateInfo:
    fam = family or _family()
    if fam == "arch":
        if _arch_foreign():
            return UpdateInfo("file", __version__, None, message=FROM_FILE_ARCH)
        info = UpdateInfo("pacman", __version__, None, command=_manual_command(fam))
        if os.access(_CHECKUPDATES, os.X_OK):
            try:
                res = subprocess.run([_CHECKUPDATES], capture_output=True, text=True, timeout=CHECK_TIMEOUT_S,
                                     stdin=subprocess.DEVNULL, check=False)
                # exit 0: updates listed, 2: none, anything else: couldn't check
                if res.returncode in (0, 2):
                    newer = [ln.split() for ln in res.stdout.splitlines()
                             if ln.split() and is_elite_package(ln.split()[0])]
                    info.update_available = bool(newer)
                    own = [n for n in newer if n[0] in PACKAGE_NAMES and len(n) >= 4]
                    if own:
                        info.available = own[0][3].split("-")[0]
            except (OSError, subprocess.TimeoutExpired):
                pass
        info.message = _message(info)
        return info
    pk = packagekit or PackageKit()
    if not pk.available():
        info = UpdateInfo("none", __version__, None, command=_manual_command(fam))
        info.message = _message(info)
        return info
    _refresh(pk)
    try:
        ids = pk.elite_updates()
    except UpdateError as e:
        info = UpdateInfo("packagekit", __version__, None, command=_manual_command(fam), message=str(e))
        return info
    if not ids and _installed_from_file(pk):
        return UpdateInfo("file", __version__, None, message=FROM_FILE)
    info = UpdateInfo("packagekit", __version__, bool(ids), available=_elite_version(ids))
    info.message = _message(info)
    return info


def apply(*, packagekit: PackageKit | None = None, family: str | None = None) -> UpdateInfo:
    """Install a waiting Elite update through PackageKit. On Arch, only reports the command to run."""
    fam = family or _family()
    if fam == "arch":
        info = check(family=fam)
        if info.method != "file":
            info.message = "On Arch, update Elite with the rest of the system: sudo pacman -Syu"
        return info
    pk = packagekit or PackageKit()
    if not pk.available():
        info = UpdateInfo("none", __version__, None, command=_manual_command(fam))
        info.message = f"Run this in a terminal to update Elite: {info.command}" if info.command else \
            "Update Elite with your system's package manager."
        return info
    _refresh(pk)
    ids = pk.elite_updates()
    if not ids:
        if _installed_from_file(pk):
            return UpdateInfo("file", __version__, None, message=FROM_FILE)
        return UpdateInfo("packagekit", __version__, False, message="Elite is up to date.")
    pk.update(ids)
    new = _elite_version(ids)
    done = f"Elite {new} is installed." if new else "Elite's updates are installed."
    return UpdateInfo("packagekit", __version__, False, available=new,
                      message=f"{done} Log out and back in to finish.")


def _refresh(pk: PackageKit) -> None:
    """Fresh repository indexes when possible; offline, or refused, the check goes on with the ones it has."""
    try:
        pk.refresh()
    except UpdateError:
        pass


def _installed_from_file(pk: PackageKit) -> bool:
    """No update found: is that because no repository has Elite at all? If PackageKit can't say, keep the
    answer it gave (no update)."""
    try:
        return pk.elite_from_repository() is False
    except UpdateError:
        return False


def _message(info: UpdateInfo) -> str:
    if info.update_available:
        if info.available:
            return f"Elite {info.available} is available."
        return "Updates for Elite's modules are available."
    if info.update_available is False:
        return "Elite is up to date."
    if info.command:
        return f"Elite updates come with your system updates ({info.command})."
    return "Elite updates come with your system updates."
