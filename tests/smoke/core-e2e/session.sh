#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Inside the test user's fresh D-Bus session (started by run.sh): start GNOME Shell headless, then run the checks.
cd "$ELITE_E2E"
# Before Elite, the person had their own copy of Elite Real on.
gsettings set org.gnome.shell enabled-extensions "['elite-real@example.org']"
# What elite-takeover.service does at a real login, before GNOME Shell starts.
ELITE_REGISTRY="$ELITE_E2E/registry.json" PYTHONPATH="$ELITE_REPO/core" python3 -m elite takeover --login \
  > "$ELITE_E2E/takeover.log" 2>&1
gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800 > "$ELITE_E2E/shell.log" 2>&1 &
SHELL_PID=$!
for _ in $(seq 1 60); do
  gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner org.gnome.Shell 2>/dev/null | grep -q true && break
  sleep 0.5
done
# What gnome-session does at a real login: let D-Bus-started programs (the preferences helper) find the display.
dbus-update-activation-environment WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR"
sleep 2
python3 "$(dirname "$0")/check.py"
RC=$?
kill $SHELL_PID 2>/dev/null
wait $SHELL_PID 2>/dev/null
exit $RC
