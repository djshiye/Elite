#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# One login of the test user, in a fresh D-Bus session (started by run.sh):
#   session.sh NAME setup WORK          `elite setup`, as Elite's autostart entry runs it at the first login
#   session.sh NAME look WORK [MODULE]  how every module is doing
#   session.sh NAME ID WORK             the same with module ID alone
set -u
NAME="$1" WHAT="$2" WORK="$3" MODULE="${4:-}"
CHECK="python3 -I $(dirname "$0")/check.py"
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME
dbus-update-activation-environment XDG_RUNTIME_DIR XDG_SESSION_TYPE XDG_CURRENT_DESKTOP LIBGL_ALWAYS_SOFTWARE
case "$WHAT" in
  setup|look) ;;
  *) gsettings set org.gnome.shell enabled-extensions "['$($CHECK uuid "$WHAT")']" ;;
esac
env ${GNOME_JS:+G_RESOURCE_OVERLAYS="/org/gnome/shell=$GNOME_JS"} \
  gnome-shell --headless --wayland --no-x11 --unsafe-mode --virtual-monitor 1920x1200 > "$WORK/shell-$NAME.log" 2>&1 &
SHELL_PID=$!
for _ in $(seq 1 160); do
  gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner org.gnome.Shell 2>/dev/null | grep -q true && break
  sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
dbus-update-activation-environment WAYLAND_DISPLAY
if [ "$WHAT" = setup ]; then
  # Its background services need systemd, which a container lacks; what it did for the modules is seen
  # at the next login.
  timeout 100 elite setup > "$WORK/setup.log" 2>&1; sed 's/^/  /' "$WORK/setup.log"
  RC=0
else
  $CHECK look "$WHAT" "$WORK/shell-$NAME.log" "$WORK/$NAME.json" "$MODULE"
  RC=$?
fi
kill $SHELL_PID 2>/dev/null
for _ in $(seq 1 40); do kill -0 $SHELL_PID 2>/dev/null || break; sleep 0.25; done
kill -9 $SHELL_PID 2>/dev/null
exit $RC
