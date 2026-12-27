#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Upgrade Elite the way people do, log in, and see that nobody lost an extension (see README.md).
#
# Run as root, from the repository root, inside a disposable system (container, VM or chroot):
#   tests/smoke/upgrade-login/run.sh rpm|deb|arch <the new package>
# It needs gnome-shell, gnome-session, python3-gi, python3-dbusmock, dbus, dconf, util-linux and curl.
# Exit status 0 when every check passes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
KIND="${1:?rpm, deb or arch}"
NEW="$(realpath "${2:?the new package}")"
WORK=/tmp/elite-upgrade
KEY="$(realpath packaging/RPM-GPG-KEY-elite)"
rm -rf "${WORK:?}" && mkdir -p "$WORK" && chmod 755 "$WORK"

# The releases people upgrade from: 0.1.6 shipped every module itself, 0.2.1 lost the four third-party
# ones, 0.9.4 is the last one that had them, and tells the system where Everbar's packages are,
# and 1.0.0 kept a copy of what Everbar replaced. Their checksums are pinned here.
case "$KIND" in
  rpm)  NAME=elite.x86_64.rpm
        SUM_016=8da9c79a64f3607d9963bcb4edae3d5a04d730ab5bcb95005481d326149e64d4
        SUM_021=7e64157eae22f4e9a99962742956082e198ba6351f3dae1ca476d9de2b1bcfa3
        SUM_094=6b46fab460a475a6e01ea20da695d4dcf08bf534a8fc7a096fb3b1205a13495a
        SUM_100=cc47a80fe36539c4aae1f950af992fa35eba9a01da65e874f1b940bd1f1d0a7b ;;
  deb)  NAME=elite-gnome51.deb
        SUM_016=b1c13044cc241eee01d2364b14faacd7f89b670561793acaab3d56506fa158b1
        SUM_021=f704caf0ac51718710989b4b24b6739e4c987ff6e07dbcaf2a019395a629ce8b
        SUM_094=cdbbd471b90148767926886922b728327e7ee94c51934121a8447435486b688e
        SUM_100=70fb1cd57fb30c02f777688c7b88b5ab423183d56e5eb3a2e3f634e7dcfc51f4 ;;
  arch) NAME=elite.pkg.tar.xz
        SUM_016=211c4df48f3dc6c7fe05773b765912efe75d218ce6479fe674ab7f413e65fc66
        SUM_021=57e5eff9973ab7040fd9cf3f83bad6a6a75451af5571a9713e390c132828560b
        SUM_094=12b5fd4379868c9c1b7e56e2223243ca8c5bd75cbd14ae6dbd393913654ee064
        SUM_100=a039a6faa4996698e81ab1ecb4b0a173b38edd1b6ac94486f0ec27726a0c46b2 ;;
  *) echo "usage: $0 rpm|deb|arch PACKAGE" >&2; exit 2 ;;
esac
fetch() {   # VERSION SHA256
  mkdir -p "$WORK/$1"
  curl -fsSL --retry 3 -o "$WORK/$1/$NAME" "https://github.com/djshiye/Elite/releases/download/v$1/$NAME"
  echo "$2  $WORK/$1/$NAME" | sha256sum -c --quiet
}
fetch 0.1.6 "$SUM_016"
fetch 0.2.1 "$SUM_021"
fetch 0.9.4 "$SUM_094"
fetch 1.0.0 "$SUM_100"

install_pkg() {   # the module packages Elite needs come from their own signed repositories
  local verb=install
  case "$KIND" in   # the new package may still carry the last release's number: it must replace that one all the same
    rpm)  rpm -q "$(rpm -qp --nosignature --qf '%{nevra}' "$1")" >/dev/null && verb=reinstall
          dnf "$verb" -y -q --setopt=install_weak_deps=False "$1" ;;
    deb)  if [ "$(dpkg-query -W -f='${Version}' elite 2>/dev/null)" = "$(dpkg-deb -f "$1" Version)" ]; then
            dpkg -i "$1"
          else
            apt-get update -qq
            DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "$1"
          fi ;;
    arch) pacman -Sy >/dev/null && pacman -U --noconfirm "$1" ;;
  esac > "$WORK/install.log" 2>&1 || { tail -40 "$WORK/install.log"; exit 1; }
  echo "installed: $(elite --version)"
}
if [ "$KIND" = arch ]; then   # what install.sh does on Arch
  pacman-key --init >/dev/null 2>&1 || :
  pacman-key --add "$KEY" >/dev/null 2>&1
  pacman-key --lsign-key D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 >/dev/null 2>&1
  grep -qx '\[elite\]' /etc/pacman.conf || \
    printf '\n[elite]\nSigLevel = Required DatabaseRequired\nServer = https://djshiye.github.io/Elite/arch\n' >> /etc/pacman.conf
fi

FOUR="dash-to-panel@jderose9.github.com just-perfection-desktop@just-perfection extension-list@tu.berry deja-window@mcast.gnomext.com"
as() {   # USER COMMAND...
  local u="$1"; shift
  su - "$u" -c "$(printf '%q ' env XDG_RUNTIME_DIR="$WORK/run-$u" "$@")"
}

echo "== Elite 0.1.6"
install_pkg "$WORK/0.1.6/$NAME"
# own:   had the four extensions before Elite, Deja Window turned off, settings of their own
# lost:  the same with all four on, and logged in under 0.2.1, so the four are already gone
# plain: never had copies of their own
for u in own lost plain; do
  useradd -m -s /bin/bash "$u"
  install -d -m 700 -o "$u" "$WORK/run-$u"
  if [ "$u" != plain ]; then
    ext="/home/$u/.local/share/gnome-shell/extensions"
    mkdir -p "$ext"
    for uuid in $FOUR; do
      cp -r "/usr/share/gnome-shell/extensions/$uuid" "$ext/"
      echo "$u" > "$ext/$uuid/their-own-copy"
      # A copy from extensions.gnome.org carries its settings schema, compiled by GNOME's installer.
      # Elite 0.1 kept the schemas in the system folder instead.
      id="${uuid%%@*}"; id="${id%-desktop}"
      mkdir -p "$ext/$uuid/schemas"
      cp "/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.$id.gschema.xml" "$ext/$uuid/schemas/"
      glib-compile-schemas "$ext/$uuid/schemas"
    done
    chown -R "$u:" "/home/$u/.local"
  fi
  as "$u" dbus-run-session -- "$HERE/before.sh" "$u"
  as "$u" elite takeover --login > "$WORK/takeover-$u.log"
done

echo "== Elite 0.2.1"
install_pkg "$WORK/0.2.1/$NAME"
as lost elite takeover --login
[ ! -e /home/lost/.local/share/gnome-shell/extensions/dash-to-panel@jderose9.github.com ] \
  || { echo "the test no longer starts from a PC that lost its extensions" >&2; exit 1; }

# A system bus, and a stand-in for systemd-logind (containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
sleep 2
RC=0
log_in() {   # USER STEP
  echo "== $1 logs in"
  as "$1" dbus-run-session -- "$HERE/login.sh" "$2" && return
  RC=1
  grep -iE "elite|JS ERROR" "$WORK/run-$1/shell.log" "$WORK/run-$1/session.log" | tail -20 || true
}

# recent: came with 0.9.4, was set up by it, and then made it their own
# keep:   the same, and keeps the four when Elite asks whether Everbar may take over
# off:    the same as recent, and turned all four off
echo "== Elite 0.9.4"
install_pkg "$WORK/0.9.4/$NAME"
for u in recent keep off; do
  useradd -m -s /bin/bash "$u"
  install -d -m 700 -o "$u" "$WORK/run-$u"
  log_in "$u" "$u-first"
done

# switched: what recent had, and said yes to Everbar under 1.0.0, which kept a copy of the four
echo "== Elite 1.0.0"
useradd -m -s /bin/bash switched
install -d -m 700 -o switched "$WORK/run-switched"
cp -a /home/recent/.local /home/recent/.config /home/switched/
chown -R switched: /home/switched
install_pkg "$WORK/1.0.0/$NAME"
as switched dbus-run-session -- sh -c \
  "elite enable everbar; $(sed -n 's/^ExecStart=-\{0,1\}//p' /usr/lib/systemd/user/elite-takeover.service)" > "$WORK/switched.log"
for uuid in $FOUR; do
  ls -d /home/switched/.local/share/elite/backup/*/"$uuid" >/dev/null \
    || { echo "the test no longer starts from a PC where 1.0.0 kept a copy of $uuid" >&2; exit 1; }
done

echo "== the new package"
install_pkg "$NEW"

# GDM's login screen is a GNOME session too, under an account of its own: Elite must leave it alone.
echo "== the login screen"
useradd -m -u 60578 -s /bin/bash greeter
install -d -m 700 -o greeter "$WORK/run-greeter"
as greeter dbus-run-session -- sh -c \
  "$(sed -n 's/^ExecStart=-\{0,1\}//p' /usr/lib/systemd/user/elite-takeover.service); elite setup" || RC=1
if [ -e /home/greeter/.local/state/elite ] || [ -e /home/greeter/.config/dconf ]; then
  echo "FAIL  Elite set something up in the login screen's session"
  RC=1
else
  echo "PASS  Elite leaves the login screen's session alone"
fi
for u in recent keep; do log_in "$u" "$u-ask"; done      # their first login: nothing changes before they answer
for u in own lost plain recent switched keep off; do log_in "$u" "$u"; done
kill "$MOCK" "$BUS" 2>/dev/null || true
exit $RC
