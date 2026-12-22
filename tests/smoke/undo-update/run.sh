#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# A bad update of a module, undone: with the system's own package manager, the module's real signed packages and
# the system's password check (see check.py for what is checked).
#
# Run as root inside a disposable system (container, VM or chroot) with Elite's package and the six modules' own
# (packaging/ci-real-modules.sh) installed. It takes Elite away at the end, to see that nothing stays behind.
#   tests/smoke/undo-update/run.sh
# Exit status 0 when every check passes.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
. /etc/os-release
case " $ID ${ID_LIKE:-} " in
  *" fedora "*) dnf install -y -q --setopt=install_weak_deps=False PackageKit dbus-daemon createrepo_c rpm-build util-linux shadow-utils ;;
  *" debian "*) DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends packagekit dbus-daemon ;;
  *" arch "*) pacman -S --noconfirm --needed dbus pacman-contrib fakeroot ;;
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
