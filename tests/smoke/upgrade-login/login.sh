#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# A login, in GNOME's own order: what elite-takeover.service runs, GNOME Shell, then GNOME's session
# manager, which alone decides whether Elite's autostart entry runs. Nothing here calls `elite setup`.
# Then check.py looks around, or the script that ELITE_LOGIN_CHECK names.
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_ID=c1
dbus-update-activation-environment XDG_RUNTIME_DIR XDG_SESSION_TYPE XDG_CURRENT_DESKTOP
# systemd's "-" in front of a command (its failure is ignored) isn't part of the command.
sh -c "$(sed -n 's/^ExecStart=-\{0,1\}//p' /usr/lib/systemd/user/elite-takeover.service)"
gnome-shell --headless --wayland --no-x11 --unsafe-mode --virtual-monitor 1920x1200 \
  > "$XDG_RUNTIME_DIR/shell.log" 2>&1 &
SHELL_PID=$!
for _ in $(seq 1 120); do
  gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner org.gnome.Shell 2>/dev/null | grep -q true && break
  sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
dbus-update-activation-environment WAYLAND_DISPLAY
for SESSION in /usr/libexec/gnome-session-service /usr/lib/gnome-session-service; do
  [ -x "$SESSION" ] && break
done
"$SESSION" --session=gnome > "$XDG_RUNTIME_DIR/session.log" 2>&1 &
SESSION_PID=$!
sleep 2
gdbus call --session --dest org.gnome.SessionManager --object-path /org/gnome/SessionManager \
  --method org.gnome.SessionManager.Initialized >/dev/null
/usr/bin/python3 -I "${ELITE_LOGIN_CHECK:-$(dirname "$0")/check.py}" "$1"
RC=$?
kill $SESSION_PID $SHELL_PID 2>/dev/null
for _ in $(seq 1 40); do kill -0 $SHELL_PID 2>/dev/null || break; sleep 0.25; done
kill -9 $SHELL_PID 2>/dev/null
exit $RC
