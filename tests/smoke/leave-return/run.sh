#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Elite removed, then installed again, by two people with a real GNOME (check.py has what is checked):
#   leaver   goes the way of install.sh --remove: "elite setup --leave" first
#   stayer   only finds the packages gone, as after "dnf remove"
# Both turned one module off and changed a setting of their own. Once Elite is back, everything must be on again
# at their next login but the module they had off, with their setting as it was.
#
# Run as root, from the repository root, inside a disposable system with Elite and the seven real modules installed,
# gnome-shell, gnome-session, python3-gi, python3-dbusmock, dbus and dconf:
#   tests/smoke/leave-return/run.sh rpm|deb|arch <Elite's package>
# Exit status 0 when every check passes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
KIND="${1:?rpm, deb or arch}"
ELITE="$(realpath "${2:?the package of Elite}")"
MODULES="fedora-glass trayicons soundmix clipperino spawn wheelguard everbar"
# From 2.0.0 on, fedora-glass is called everglass. On Ubuntu and Arch an empty package can keep the old name.
case "$KIND" in
  rpm)  ! rpm -q everglass >/dev/null 2>&1 || MODULES="everglass ${MODULES#* }" ;;
  # (apt-get download takes the newest one, the empty one, also while the last full one of the old name is installed.)
  deb)  ! apt-cache show everglass >/dev/null 2>&1 || MODULES="everglass $MODULES" ;;
  arch) ! pacman -Q everglass >/dev/null 2>&1 || MODULES="everglass $MODULES" ;;
esac
WORK=/tmp/elite-leave-return
rm -rf "${WORK:?}" && mkdir -p "$WORK/packages" && chmod 755 "$WORK"
export DEBIAN_FRONTEND=noninteractive
loud() { "$@" > "$WORK/packages.log" 2>&1 || { tail -n 40 "$WORK/packages.log"; exit 1; }; }

# A system bus, and a stand-in for systemd-logind (containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
trap 'kill "$MOCK" "$BUS" 2>/dev/null || true' EXIT
sleep 2

RC=0
login() {   # PERSON STEP
  echo "== $1: $2"
  su - "$1" -c "$(printf '%q ' env XDG_RUNTIME_DIR="$WORK/run-$1" ELITE_LOGIN_CHECK="$HERE/check.py" \
    dbus-run-session -- "$HERE/../upgrade-login/login.sh" "$2")" 2> "$WORK/$1-$2.log" \
    || { RC=1; tail -n 15 "$WORK/$1-$2.log"; grep -A3 "JS ERROR" "$WORK/run-$1/shell.log" | head -20 || true; }
}
for who in leaver stayer; do
  useradd -m -s /bin/bash "$who"
  install -d -m 700 -o "$who" "$WORK/run-$who"
done
login leaver first-then-leave
login stayer first

echo "== the packages go, and come back"
case "$KIND" in   # the module packages take their repositories with them: get the packages first
  rpm)  loud dnf download -y --destdir "$WORK/packages" $MODULES       # -y: a module may be new here, and its key with it
        loud dnf remove -y elite $MODULES ;;
  deb)  (cd "$WORK/packages" && loud apt-get download $MODULES)
        loud apt-get remove -y elite $MODULES ;;
  arch) loud pacman -Sw --noconfirm --cachedir "$WORK/packages" $MODULES
        rm -f "$WORK"/packages/*.sig
        loud pacman -R --noconfirm elite $MODULES ;;
esac
if command -v elite; then echo "FAIL  Elite is still here"; exit 1; fi
sleep 2     # the records of who was set up are to the second
case "$KIND" in
  rpm)  loud dnf install -y --setopt=install_weak_deps=False "$ELITE" "$WORK"/packages/*.rpm ;;
  deb)  loud apt-get install -y --no-install-recommends "$ELITE" "$WORK"/packages/*.deb ;;
  arch) loud pacman -U --noconfirm "$ELITE" "$WORK"/packages/*.pkg.tar.* ;;
esac
login leaver back
login stayer back
exit $RC
