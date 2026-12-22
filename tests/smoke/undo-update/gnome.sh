#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# A bad update of Dash to Panel, undone, in a real GNOME. The four modules from extensions.gnome.org have no package
# manager: GNOME puts their updates in place by itself as you log in, and keeps nothing of the version before.
# Four logins of one person (see gnome.py for what is checked in each):
#   1  all is well. Then GNOME downloads an update, and it is a bad one.
#   2  GNOME put the update in place, and Dash to Panel stops. Elite says so, and the person goes back.
#   3  the version before runs again. Then a good update comes.
#   4  GNOME brings that one by itself.
#
# Run as root inside a disposable system with Elite installed, gnome-shell, gnome-session, python3-gi, python3-dbusmock,
# dbus and dconf. EXTENSIONS is a folder with the four extensions as extensions.gnome.org hands them out:
#   tests/smoke/undo-update/gnome.sh EXTENSIONS
# Exit status 0 when every check passes.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
FROM="$(realpath "${1:?the folder with the four extensions}")"
WORK=/tmp/elite-undo-gnome
WHO=undognome
rm -rf "$WORK" && mkdir -p "$WORK" && chmod 755 "$WORK"
id "$WHO" >/dev/null 2>&1 || useradd -m -s /bin/bash "$WHO"
install -d -m 700 -o "$WHO" "$WORK/run"
data="/home/$WHO/.local/share"
rm -rf "$data" "/home/$WHO/.config" "/home/$WHO/.local/state"
mkdir -p "$data/gnome-shell/extensions" "$data/applications"
for uuid in dash-to-panel@jderose9.github.com just-perfection-desktop@just-perfection extension-list@tu.berry \
  deja-window@mcast.gnomext.com; do
  cp -r "$FROM/$uuid" "$data/gnome-shell/extensions/"
done
# GNOME updates extensions only where its Extensions app is there. The name is what it looks for.
printf '[Desktop Entry]\nType=Application\nName=Extensions\nExec=true\n' > "$data/applications/org.gnome.Extensions.desktop"
chown -R "$WHO:" "/home/$WHO/.local"

# A system bus, and a stand-in for systemd-logind (containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
sleep 2
RC=0
for n in 1 2 3 4; do
  echo "== login $n"
  su - "$WHO" -c "$(printf '%q ' env XDG_RUNTIME_DIR="$WORK/run" ELITE_LOGIN_CHECK="$HERE/gnome.py" \
    dbus-run-session -- "$HERE/../upgrade-login/login.sh" "$n")" 2> "$WORK/login-$n.log" \
    || { RC=1; grep -B1 -A25 "^Traceback" "$WORK/login-$n.log"; grep -A3 "JS ERROR" "$WORK/run/shell.log" | head -30; break; }
done
kill "$MOCK" "$BUS" 2>/dev/null || true
exit $RC
