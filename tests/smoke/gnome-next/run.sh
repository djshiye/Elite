#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Elite's modules on the next GNOME, in a disposable Fedora Rawhide container (as root):
#
#   tests/smoke/gnome-next/run.sh [--now]
#
# Rawhide gets each new GNOME months before it is out. When its GNOME Shell is no newer than the ones
# Elite supports there is nothing to learn yet, and this ends at once with status 0; --now tries the
# modules on it anyway (to test this test). Otherwise Dino's modules come from their own signed
# repositories (every signature checked against Elite's key), any other from extensions.gnome.org,
# GNOME's version check is off, and each module runs alone in a fresh headless GNOME
# Shell, then all together. Each session is used a little: an app opens with a window and a tray icon, every
# menu in the panel opens once, and so does the overview. check.py says what counts as working.
# GNOME_NEXT_ZIPS: a folder with those from extensions.gnome.org as UUID.zip, instead of downloading them.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
WORK=/tmp/gnome-next
CHECK="python3 -I $HERE/check.py"

add() { dnf install -y --setopt=install_weak_deps=False "$@" > /tmp/dnf.log 2>&1 || { tail -n 25 /tmp/dnf.log; return 1; }; }

add python3
GNOME="GNOME Shell $(dnf repoquery -q --latest-limit=1 --qf '%{version}' gnome-shell | tail -n 1)"
if ! $CHECK newer "$GNOME" && [ "${1:-}" != --now ]; then
  echo "Fedora Rawhide has $GNOME, which Elite already supports. There is no newer GNOME to test yet." \
    | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
  exit 0
fi
add gnome-shell gnome-extensions-app python3-dbusmock dbus-daemon dbus-tools dconf glib2 procps-ng util-linux systemd \
  mesa-dri-drivers mesa-libEGL shadow-utils gsettings-desktop-schemas python3-pyside6
GNOME="$(gnome-shell --version)"
rm -rf "$WORK" && mkdir -p "$WORK/zips"

# One module that can't be installed on Rawhide never costs the others their test.
GLASS="$(sh "$ROOT/packaging/everglass-site.sh")" || GLASS=everglass
for m in $($CHECK own); do
  site="$m" kind=rpms names="$m"
  [ "$m" != fedora-glass ] || { site="$GLASS"; names="$m,everglass"; }     # (its name from 2.0.0 on)
  [ "$m" != soundmix ] || site=SoundMix
  [ "$m" != everbar ] || site=Everbar
  [ "$m" != clipperino ] || kind=rpm
  add --repofrompath="next-$m,https://djshiye.github.io/$site/$kind/" \
    --setopt="next-$m.gpgcheck=1" --setopt="next-$m.repo_gpgcheck=1" --setopt="next-$m.includepkgs=$names" \
    --setopt="next-$m.gpgkey=file://$ROOT/packaging/RPM-GPG-KEY-elite" "$m" || echo "$m: not installed"
done
$CHECK fetch "$WORK/zips" "${GNOME_NEXT_ZIPS:-}"

id gnomenext >/dev/null 2>&1 || useradd -m -s /bin/bash gnomenext
chown -R gnomenext "$WORK"
as_user() { su - gnomenext -c "$(printf '%q ' "$@")"; }
for z in "$WORK"/zips/*.zip; do
  [ -e "$z" ] || continue
  as_user gnome-extensions install --force "$z" || echo "$(basename "$z"): not installed"
done
# Everglass writes its extension into the home folder itself.
as_user timeout 60 dbus-run-session -- fedora-glass apply > "$WORK/fedora-glass.log" 2>&1 \
  || { echo "fedora-glass apply failed"; tail -n 20 "$WORK/fedora-glass.log"; }
as_user $CHECK declares "$WORK/declares.json"

# A system bus, and a stand-in for systemd-logind (GNOME Shell needs one; containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
sleep 2
for part in $($CHECK parts) all; do
  install -d -m 700 -o gnomenext "$WORK/run-$part"
  as_user env XDG_RUNTIME_DIR="$WORK/run-$part" timeout 120 dbus-run-session -- bash "$HERE/session.sh" "$part" "$WORK" \
    2> "$WORK/session-$part.log" \
    || echo "$part: the session didn't finish"
done
kill "$MOCK" "$BUS" 2>/dev/null || true
$CHECK report "$GNOME" "$WORK"
