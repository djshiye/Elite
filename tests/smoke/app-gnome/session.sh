#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Inside the test user's fresh D-Bus session (started by run.sh): GNOME Shell headless, then check.py.
# Unsafe mode lets the check read Mutter's view of the window and drive a virtual pointer and keyboard.
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME
# Services the bus starts (dconf) need the same runtime folder, or the app never hears a setting change.
dbus-update-activation-environment XDG_RUNTIME_DIR XDG_SESSION_TYPE XDG_CURRENT_DESKTOP
# A pointer in the top-left corner would open the Activities overview over the window.
gsettings set org.gnome.desktop.interface enable-hot-corners false
gnome-shell --headless --wayland --no-x11 --unsafe-mode --virtual-monitor "$MONITOR" \
  > "$ELITE_APP_E2E/shell-$1.log" 2>&1 &
SHELL_PID=$!
for _ in $(seq 1 80); do
  gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner org.gnome.Shell 2>/dev/null | grep -q true && break
  sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
dbus-update-activation-environment WAYLAND_DISPLAY
/usr/bin/python3 -I "$(dirname "$0")/check.py" "$1"
RC=$?
# A Shell that doesn't end within 10 s is killed, so a stuck session fails the part instead of the job's time.
kill $SHELL_PID 2>/dev/null
for _ in $(seq 1 40); do kill -0 $SHELL_PID 2>/dev/null || break; sleep 0.25; done
if kill -0 $SHELL_PID 2>/dev/null; then
  echo "GNOME Shell did not end 10 s after SIGTERM: killed"
  kill -9 $SHELL_PID 2>/dev/null
  RC=1
fi
wait $SHELL_PID 2>/dev/null
exit $RC
