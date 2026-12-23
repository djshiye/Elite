#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Inside the test user's fresh D-Bus session (started by run.sh): GNOME Shell with one module, or all.
set -u
PART="$1" WORK="$2"
CHECK="python3 -I $(dirname "$0")/check.py"
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME
dbus-update-activation-environment XDG_RUNTIME_DIR XDG_SESSION_TYPE XDG_CURRENT_DESKTOP
LIST="$($CHECK uuids "$PART" | sed "s/.*/'&'/" | paste -sd,)"
[ -n "$LIST" ] || { echo "$PART: not installed"; exit 0; }
gsettings set org.gnome.shell disable-extension-version-validation true
gsettings set org.gnome.shell disable-user-extensions false
gsettings set org.gnome.shell enabled-extensions "[$LIST]"
gnome-shell --headless --wayland --no-x11 --unsafe-mode --virtual-monitor 1920x1200 > "$WORK/shell-$PART.log" 2>&1 &
SHELL_PID=$!
for _ in $(seq 1 120); do
  gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner org.gnome.Shell 2>/dev/null | grep -q true && break
  sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
dbus-update-activation-environment WAYLAND_DISPLAY
$CHECK session "$PART" "$WORK/shell-$PART.log" "$WORK"
RC=$?
kill $SHELL_PID 2>/dev/null
for _ in $(seq 1 40); do kill -0 $SHELL_PID 2>/dev/null || break; sleep 0.25; done
kill -9 $SHELL_PID 2>/dev/null
exit $RC
