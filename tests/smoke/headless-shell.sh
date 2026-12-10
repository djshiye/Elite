#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Smoke test: start a headless GNOME Shell, enable the given extensions
# (already installed system-wide), report each one's state, open each settings
# window, and save screenshots to /tmp.
#
# Run as root inside a disposable GNOME system (VM, container or chroot) that has:
#   gnome-shell dbus-daemon dbus-user-session gnome-shell-extension-prefs
#   gir1.2-adw-1 python3-dbusmock dconf-cli
# e.g. on Ubuntu:  debootstrap resolute /srv/u2604 && chroot /srv/u2604 ...
# Install first:  python3 tools/vendor.py install all --shell N --destdir ROOT --with-extension
#
# Usage: headless-shell.sh [uuid ...]   (default: Elite's third-party extensions)
# Exit status: 0 if every extension is ACTIVE (state 1) with no error.
set -u
UUIDS="${*:-dash-to-panel@jderose9.github.com just-perfection-desktop@just-perfection extension-list@tu.berry deja-window@mcast.gnomext.com}"

glib-compile-schemas /usr/share/glib-2.0/schemas
mkdir -p /run/dbus
rm -f /run/dbus/system_bus_socket /run/dbus/pid
dbus-daemon --system --fork --print-pid > /tmp/sysbus.pid
python3 -m dbusmock --system --template logind > /tmp/logind.log 2>&1 &   # no systemd here
MOCK=$!
sleep 2
id tester >/dev/null 2>&1 || useradd -m tester

LIST="['${UUIDS// /\', \'}']"
cat > /home/tester/run.sh <<IN
set -u
export XDG_RUNTIME_DIR=/tmp/xdg-tester; mkdir -p -m 700 \$XDG_RUNTIME_DIR
gsettings set org.gnome.shell enabled-extensions "$LIST"
gsettings set org.gnome.shell disable-user-extensions false
gnome-shell --headless --unsafe-mode --wayland --no-x11 --virtual-monitor 1600x900 > /tmp/shell.log 2>&1 &
sleep 25
fail=0
for u in $UUIDS; do
  info=\$(gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell \
          --method org.gnome.Shell.Extensions.GetExtensionInfo \$u)
  state=\$(echo "\$info" | grep -o "'state': <[0-9.]*>" | grep -o '[0-9][0-9.]*')
  err=\$(echo "\$info" | grep -o "'error': <'[^']*'>" | cut -d"'" -f4)
  echo "\$u state=\${state:-?} \${err:+error=\$err}"
  [ "\${state%.*}" = "1" ] && [ -z "\$err" ] || fail=1
done
gdbus call --session --dest org.gnome.Shell.Screenshot --object-path /org/gnome/Shell/Screenshot \
  --method org.gnome.Shell.Screenshot.Screenshot false false /tmp/elite-shell.png >/dev/null
export WAYLAND_DISPLAY=\$(cd \$XDG_RUNTIME_DIR; ls | grep -m1 '^wayland-[0-9]*\$')
dbus-update-activation-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR
for u in $UUIDS; do
  timeout 20 gnome-extensions prefs \$u || fail=1
  sleep 8
  gdbus call --session --dest org.gnome.Shell.Screenshot --object-path /org/gnome/Shell/Screenshot \
    --method org.gnome.Shell.Screenshot.Screenshot false false /tmp/prefs-\$u.png >/dev/null
  pkill -u tester -f "gjs.*Extensions"; sleep 2
done
kill %1 2>/dev/null; sleep 2
echo \$fail > /tmp/smoke.result
IN
chown tester /home/tester/run.sh
su - tester -c "dbus-run-session -- bash /home/tester/run.sh" 2>/dev/null
kill "$MOCK" "$(cat /tmp/sysbus.pid)" 2>/dev/null
echo "--- JS errors in the shell log ---"
grep -A3 "JS ERROR" /tmp/shell.log || echo "none"
exit "$(cat /tmp/smoke.result 2>/dev/null || echo 1)"
