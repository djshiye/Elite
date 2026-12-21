#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# The login screen before a login and after a logout, with the glass on as a first install leaves it
# (see README.md). Run as root, from the repository root, inside a disposable system that has GDM and
# Elite's packages installed (CI runs it after upgrade-login, in the same container):
#   tests/smoke/login-logout/run.sh
# Exit status 0 when every check passes.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK=/tmp/elite-login-logout
HELPER=/usr/libexec/fedora-glass-login
GREETER=login-greeter
PERSON=login-person
rm -rf "${WORK:?}" && mkdir -p "$WORK" && chmod 755 "$WORK"
RC=0
ok() { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; RC=1; }
check() { local what="$1"; shift; if "$@"; then ok "$what"; else bad "$what"; fi; }
field() { "$HELPER" status | python3 -I -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }

# What a container lacks: a running systemd's folder, and GDM switched on as the display manager.
mkdir -p /run/systemd/system /run/systemd/seats /run/dbus
for unit in /usr/lib/systemd/system/gdm.service /usr/lib/systemd/system/gdm3.service; do
  [ -e "$unit" ] && ln -sf "$unit" /etc/systemd/system/display-manager.service && break
done
rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
python3 -m dbusmock --template "$HERE/gdm_bus.py" > "$WORK/gdm.log" 2>&1 &
MOCK_GDM=$!
trap 'kill "$MOCK" "$MOCK_GDM" "$BUS" 2>/dev/null' EXIT
sleep 2

HOME_DIR=/var/lib/gdm; [ -d /var/lib/gdm3 ] && HOME_DIR=/var/lib/gdm3
SEAT="$HOME_DIR/seat0"
id "$GREETER" >/dev/null 2>&1 || useradd -M -K UID_MAX=61000 -u 60579 -d "$SEAT" -s /bin/bash "$GREETER"
id "$PERSON" >/dev/null 2>&1 || useradd -m -s /bin/bash "$PERSON"
install -d -m 755 "$HOME_DIR"
install -d -m 700 -o "$GREETER" "$SEAT" "$SEAT/state" "$SEAT/config" "$WORK/run-$GREETER"
install -d -m 700 -o "$PERSON" "$WORK/run-$PERSON"

phase() {   # what the login screen's add-on last wrote about itself
  local note
  note="$(find "$SEAT/state" -name health.json 2>/dev/null | head -1)"
  [ -n "$note" ] && python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["phase"])' "$note" 2>/dev/null
}

login_screen() {   # GDM's greeter: GNOME Shell in its gdm mode, with the settings and folders GDM gives it
  : > "$WORK/greeter-ready"
  find "$SEAT/state" -name health.json -delete 2>/dev/null
  setsid runuser -u "$GREETER" -- env -i PATH=/usr/bin:/bin HOME="$SEAT" USER="$GREETER" LOGNAME="$GREETER" \
    XDG_RUNTIME_DIR="$WORK/run-$GREETER" XDG_SESSION_TYPE=wayland XDG_SESSION_CLASS=greeter \
    XDG_STATE_HOME="$SEAT/state" XDG_CONFIG_HOME="$SEAT/config" \
    XDG_DATA_DIRS=/usr/share/gdm/greeter:/usr/local/share:/usr/share \
    DCONF_PROFILE=gdm RUNNING_UNDER_GDM=true GDM_GREETER_TEST=1 GDM_SEAT_ID=seat0 \
    LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1 LANG=C.UTF-8 \
    dbus-run-session -- gnome-shell --mode=gdm --headless --wayland --virtual-monitor 1920x1200 \
    >> "$WORK/greeter.log" 2>&1 &
  LOGIN=$!
  for _ in $(seq 1 240); do
    case "$(phase)" in ok) return 0 ;; error|safe) return 1 ;; esac
    kill -0 "$LOGIN" 2>/dev/null || return 1
    sleep 0.25
  done
  return 1
}

stop() {   # ask a session to end, as logging out does, and see that it does
  pkill -TERM -u "$1" -x gnome-shell
  for _ in $(seq 1 80); do pgrep -u "$1" -x gnome-shell >/dev/null || return 0; sleep 0.25; done
  pkill -KILL -u "$1"
  return 1
}

session() {   # the person's own desktop
  setsid su - "$PERSON" -c "env XDG_RUNTIME_DIR=$WORK/run-$PERSON XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME \
    LIBGL_ALWAYS_SOFTWARE=1 dbus-run-session -- sh -c 'elite takeover --login; exec gnome-shell --headless \
    --wayland --virtual-monitor 1920x1200'" >> "$WORK/session.log" 2>&1 &
  for _ in $(seq 1 160); do [ -S "$WORK/run-$PERSON/wayland-0" ] && return 0; sleep 0.25; done
  return 1
}

echo "== a first install"
"$HELPER" off >/dev/null 2>&1
/usr/share/elite/login-glass-first-install.sh
if [ "$(field available)" != True ]; then
  "$HELPER" status; bad "the glass login screen can be on here"; exit 1
fi
check "the glass login screen is on, with nothing to click" [ "$(field state)" = trial ]

echo "== the PC starts"
"$HELPER" guard boot >/dev/null
check "the login screen comes up with the glass" login_screen
echo "== a login"
check "the login screen makes way" stop "$GREETER"
check "the desktop comes up" session
echo "== a logout"
check "the desktop ends" stop "$PERSON"
check "the login screen comes back with the glass" login_screen
check "it still ends cleanly" stop "$GREETER"

# What the login screen writes once a password was right (none is typed here): it ends the trial.
note="$(find "$SEAT/state" -name health.json | head -1)"
edit_note() {   # KEY=VALUE...
  python3 -I -c 'import json, sys
n = json.load(open(sys.argv[1]))
n.update(a.split("=", 1) for a in sys.argv[2:])
json.dump(n, open(sys.argv[1], "w"))' "$note" "$@"
}
edit_note "verified=$(python3 -I -c 'import json; print(json.load(open("/var/lib/fedora-glass/login/state.json"))["token"])')"

echo "== a restart, and an update of Elite"
"$HELPER" guard boot >/dev/null
/usr/share/elite/login-glass-first-install.sh
check "the glass stays on" [ "$(field state)" = on ]

echo "== the power button held down while the login screen starts"
edit_note phase=starting boot=00000000-0000-4000-8000-000000000000 verified=
"$HELPER" guard boot >/dev/null
check "the safety check turns the glass off" [ "$(field state)/$(field stopped)" = off/crash ]
/usr/share/elite/login-glass-first-install.sh
check "nothing turns it on again without the person" [ "$(field state)" = off ]
kind="$(su - "$PERSON" -c 'elite login-glass --json' | python3 -I -c 'import json, sys; print((json.load(sys.stdin) or {}).get("kind"))')"
check "Elite tells the person" [ "$kind" = stopped ]

if [ $RC != 0 ]; then
  grep -iE "fedora.glass|JS ERROR|critical" "$WORK/greeter.log" | grep -v AddMatch | tail -20
  tail -5 "$WORK/session.log"
fi
exit $RC
