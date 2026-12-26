#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# A bad update of a module, undone: with the system's own package manager, the module's real signed packages and
# the system's password check (see check.py for what is checked).
#
# Run as root inside a disposable system (container, VM or chroot) with Elite's package and the seven modules' own
# (packaging/ci-real-modules.sh) installed. It takes Elite away at the end, to see that nothing stays behind.
#   tests/smoke/undo-update/run.sh
# Exit status 0 when every check passes.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
. /etc/os-release
case " $ID ${ID_LIKE:-} " in
  *" fedora "*) dnf install -y -q --setopt=install_weak_deps=False PackageKit dbus-daemon createrepo_c rpm-build util-linux shadow-utils ;;
  *" debian "*)
    # A module's package sets its repository up at its first install only. Over CI's stand-ins it isn't the first:
    # this makes up for it. apt then has to read them once, as the system does every day.
    for m in fedora-glass trayicons soundmix clipperino spawn wheelguard everbar; do
      n="$m"                 # (its files have the package's name, which is everglass for fedora-glass from 2.0.0 on)
      [ ! -e "/usr/share/$m/apt/everglass.sources" ] || n=everglass
      for f in "sources.list.d/$n.sources" "preferences.d/$n.pref"; do
        [ -e "/etc/apt/$f" ] || install -Dm644 "/usr/share/$m/apt/${f#*/}" "/etc/apt/$f"
      done
    done
    apt-get update -qq
    # (dbus has the part that starts services: GNOME alone comes with dbus-broker, which leaves that to systemd)
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends packagekit dbus ;;
  *" arch "*)
    # Elite's own repository, as install.sh adds it: an Elite from a package file alone looks for no updates.
    grep -qx '\[elite\]' /etc/pacman.conf ||
      printf '\n[elite]\nSigLevel = Required DatabaseRequired\nServer = https://djshiye.github.io/Elite/arch\n' >> /etc/pacman.conf
    pacman -Sy --noconfirm --needed dbus pacman-contrib fakeroot ;;
esac
id undotester >/dev/null 2>&1 || useradd -m -s /bin/bash undotester

# A system bus of its own; it starts polkit and PackageKit when they are asked for.
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
RC=0
/usr/bin/python3 -I "$HERE/check.py" undotester || RC=$?
pkill -x polkitd || true
pkill -x packagekitd || true
kill "$BUS" 2>/dev/null || true
exit $RC
