#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# The installed Elite app in a real, headless GNOME Shell on Wayland (see check.py for what is checked).
#
# Run as root inside a disposable system (container, VM or chroot) with Elite's package installed and:
#   gnome-shell, python3-gi, python3-dbusmock, dbus, dbus-daemon or dbus-user-session, dconf, procps,
#   and GLib's gapplication and gsettings tools
#   tests/smoke/app-gnome/run.sh [setup|glass|main|frames|warm|hidpi|plain ...]   (default: all, setup first)
# Each part gets a fresh GNOME Shell (hidpi a 3840 x 2400 screen) as a normal user in a new session.
# Exit status 0 when every check passes.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK=/tmp/elite-app-e2e
PARTS="${*:-setup glass main frames warm hidpi plain}"
echo "$(gnome-shell --version), $(/usr/bin/python3 -I -c 'import PySide6.QtCore as q; print("Qt", q.qVersion())')"
rm -rf "$WORK" && mkdir -p "$WORK"
id eliteapp >/dev/null 2>&1 || useradd -m -s /bin/bash eliteapp
chown eliteapp "$WORK"

# A system bus, and a stand-in for systemd-logind (GNOME Shell needs one; containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
sleep 2

RC=0
for part in $PARTS; do
  echo "== $part"
  monitor=1920x1200
  [ "$part" = hidpi ] && monitor=3840x2400
  run="$WORK/run-$part"
  install -d -m 700 -o eliteapp "$run"
  if ! su - eliteapp -c "$(printf '%q ' env ELITE_APP_E2E="$WORK" XDG_RUNTIME_DIR="$run" MONITOR="$monitor" \
    dbus-run-session -- "$HERE/session.sh" "$part")"; then
    RC=1
    # What GNOME Shell said about clients (a Wayland protocol error ends one) when a check failed.
    grep -iE "WL:|protocol|Window manager warning|elite" "$WORK/shell-$part.log" | tail -20 || true
  fi
  grep -A3 "JS ERROR" "$WORK/shell-$part.log" | head -20 || true
done
kill "$MOCK" "$BUS" 2>/dev/null || true
exit $RC
