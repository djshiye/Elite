#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Elite's modules, as people get them today, started together in a real GNOME Shell. Run as root in a
# disposable Fedora, Ubuntu or Arch container (see README.md):
#
#   tests/smoke/all-ten/run.sh                      what people have right now (the daily check)
#   tests/smoke/all-ten/run.sh MODULE FOLDER        the same, then with MODULE's new package from FOLDER
#                                                   put over it (the check before a module's release)
#
# Elite and Dino's modules come from their own signed repositories, every signature checked against Elite's
# key. (One from extensions.gnome.org, should Elite have one again, is asked for as GNOME Shell asks.) A new
# user logs in, `elite setup` sets everything up, and the logins after that are the ones that count. check.py says what
# counts as working and whose fault a failure is.
# GNOME_ZIPS: a folder with those from extensions.gnome.org as UUID.zip, instead of downloading them.
# GNOME_JS: the js folder of a gnome-shell checkout, put over the installed Shell's own. It shows what the next
# GNOME's code breaks before any distribution has it (docs/GNOME-VERSIONS.md).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
WORK=/tmp/elite-all-ten
KEY="$ROOT/packaging/RPM-GPG-KEY-elite"
FPR=D49A308168257FDBF9D5AE14BD1AC1C6F56A7252
CHECK="python3 -I $HERE/check.py"
MODULE="${1:-}" FOLDER="${2:-}"
export DEBIAN_FRONTEND=noninteractive

if command -v pacman >/dev/null; then KIND=arch; elif command -v dnf >/dev/null; then KIND=rpm; else KIND=deb; fi

quietly() { "$@" > "$WORK/packages.log" 2>&1 || { tail -n 40 "$WORK/packages.log"; return 1; }; }
again() { quietly "$@" || { echo "once more in 20 s"; sleep 20; quietly "$@"; }; }   # a mirror or the site hiccuped

rm -rf "$WORK" && mkdir -p "$WORK/zips"

echo "== GNOME, and Elite with its modules from their live repositories"
case "$KIND" in
  rpm)
    again dnf install -y --setopt=install_weak_deps=False python3 python3-dbusmock gnome-shell dbus-daemon dbus-tools \
      dconf glib2 procps-ng util-linux shadow-utils mesa-dri-drivers mesa-libEGL gsettings-desktop-schemas ;;
  deb)
    again apt-get update -qq
    again apt-get install -y -qq --no-install-recommends ca-certificates python3 python3-gi python3-dbusmock gnome-shell \
      dbus dbus-user-session dconf-cli dconf-service libglib2.0-bin procps libgl1-mesa-dri libegl-mesa0 ;;
  arch)
    again pacman -Syu --noconfirm --needed python python-gobject python-dbusmock gnome-shell dbus dconf procps-ng mesa ;;
esac
OWN="$($CHECK own)"
if [ -n "$MODULE" ]; then
  grep -qx "$MODULE" <<< "$OWN" || { echo "$MODULE isn't one of Dino's modules" >&2; exit 2; }
  [ -d "$FOLDER" ] || { echo "no folder $FOLDER" >&2; exit 2; }
fi
# A module's package, by the name it has here: Everglass's is called everglass from 2.0.0 on. The old name
# then only brings the new one, and can be there as well.
names() { case "$1" in fedora-glass) echo everglass fedora-glass ;; *) echo "$1" ;; esac; }
is_here() {
  case "$KIND" in rpm) rpm -q "$1" ;; deb) [ "$(dpkg-query -W -f '${db:Status-Status}' "$1")" = installed ] ;;
    arch) pacman -Q "$1" ;; esac >/dev/null 2>&1
}
package() { for n in $(names "$1"); do if is_here "$n"; then echo "$n"; return; fi; done; echo "$1"; }
MAJOR="$(gnome-shell --version | grep -o '[0-9]*' | head -n 1)"

GLASS="$(sh "$ROOT/packaging/everglass-site.sh")"      # its address changes when its repository is renamed
repo() {   # NAME: its repository's address, without the kind of package
  case "$1" in elite) echo https://djshiye.github.io/Elite ;; soundmix) echo https://djshiye.github.io/SoundMix ;;
    everbar) echo https://djshiye.github.io/Everbar ;;
    fedora-glass) echo "https://djshiye.github.io/$GLASS" ;;
    *) echo "https://djshiye.github.io/$1" ;; esac
}
case "$KIND" in
  rpm)
    set --
    for p in elite $OWN; do
      dir=rpms; [ "$p" != clipperino ] || dir=rpm
      set -- "$@" "--repofrompath=live-$p,$(repo "$p")/$dir/" "--setopt=live-$p.gpgcheck=1" \
        "--setopt=live-$p.repo_gpgcheck=1" "--setopt=live-$p.gpgkey=file://$KEY" "--setopt=live-$p.includepkgs=$(names "$p" | tr ' ' ,)"
    done
    # shellcheck disable=SC2086
    again dnf install -y --setopt=install_weak_deps=False "$@" elite $OWN ;;
  deb)
    for p in elite $OWN; do
      dir=apt; [ "$p" != elite ] || dir="apt/gnome$MAJOR"
      printf 'Types: deb\nURIs: %s/%s/\nSuites: ./\nSigned-By: %s\n\n' "$(repo "$p")" "$dir" /usr/share/keyrings/elite-live.asc
    done > /etc/apt/sources.list.d/elite-live.sources
    install -Dm644 "$KEY" /usr/share/keyrings/elite-live.asc
    again apt-get update -qq -o APT::Update::Error-Mode=any
    # shellcheck disable=SC2086
    again apt-get install -y -qq --no-install-recommends elite $OWN
    rm -f /etc/apt/sources.list.d/elite-live.sources   # each package brought its own
    # One that was renamed gets its new name with the next update, as on people's computers.
    again apt-get update -qq -o APT::Update::Error-Mode=any
    # shellcheck disable=SC2086
    again apt-get install -y -qq --no-install-recommends --only-upgrade $OWN ;;
  arch)
    pacman-key --init >/dev/null 2>&1
    pacman-key --add "$KEY" >/dev/null 2>&1
    pacman-key --lsign-key "$FPR" >/dev/null 2>&1
    for p in elite $OWN; do
      grep -qx "\[$p\]" /etc/pacman.conf || printf '\n[%s]\nSigLevel = Required DatabaseRequired\nServer = %s/arch\n' "$p" "$(repo "$p")"
    done >> /etc/pacman.conf
    # shellcheck disable=SC2086
    again pacman -Sy --noconfirm elite $OWN ;;
esac
version_of() {   # MODULE
  set -- "$(package "$1")"
  case "$KIND" in rpm) rpm -q --qf '%{version}\n' "$1" ;; deb) dpkg-query -W -f '${Version}\n' "$1" | sed 's/-[^-]*$//' ;;
    arch) pacman -Q "$1" | sed 's/.* //; s/-[^-]*$//' ;; esac
}
for p in elite $OWN; do echo "  $p $(version_of "$p")"; done

$CHECK fetch "$MAJOR" "$WORK/zips" "${GNOME_ZIPS:-}"

# The modules run as a user without rights, whose number is nobody's on the machine around this container.
id allten >/dev/null 2>&1 || useradd -m -u 7310 -s /bin/bash allten
chown -R allten "$WORK"
as_user() { su - allten -c "$(printf '%q ' "$@")"; }
for z in "$WORK"/zips/*.zip; do
  [ -e "$z" ] || continue
  as_user gnome-extensions install --force "$z" || echo "$(basename "$z"): not installed"
done

# A system bus, and a stand-in for systemd-logind (GNOME Shell needs one; containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
BUS=$(dbus-daemon --system --fork --print-pid)
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
trap 'kill "$MOCK" "$BUS" 2>/dev/null || true' EXIT
sleep 2

login() {   # NAME WHAT [MODULE]
  install -d -m 700 -o allten "$WORK/run-$1"
  as_user env XDG_RUNTIME_DIR="$WORK/run-$1" ${GNOME_JS:+GNOME_JS="$GNOME_JS"} LIBGL_ALWAYS_SOFTWARE=1 timeout -k 10 180 dbus-run-session -- \
    bash "$HERE/session.sh" "$1" "$2" "$WORK" "${3:-}" 2> "$WORK/session-$1.log" || echo "$1: the login didn't end well"
}

echo "== First login: elite setup"
login first setup
echo "== The next login, all of them together"
login before look
LAST=before
if [ -n "$MODULE" ]; then
  echo "== The new $MODULE over it"
  packages_of() {   # NAME: its package files in the folder
    case "$KIND" in
      rpm) find "$FOLDER" -name "$1-[0-9]*.rpm" ! -name '*.src.rpm' ;;
      deb) find "$FOLDER" -name "${1}_[0-9]*.deb" ;;
      arch) find "$FOLDER" -name "$1-[0-9]*.pkg.tar.xz" ;;
    esac
  }
  new=""
  for n in $(names "$MODULE"); do [ -n "$new" ] || new="$(packages_of "$n")"; done
  [ -n "$new" ] && [ "$(wc -l <<< "$new")" = 1 ] || { echo "want one $MODULE package in $FOLDER, found: ${new:-none}"; exit 1; }
  cp "$new" "$WORK/packages.new" && new="$WORK/$(basename "$new")" && mv "$WORK/packages.new" "$new"
  # Under a new name on Arch: pacman swaps the two only together with the empty package that has the old name.
  also=""
  if [ "$KIND" = arch ] && [[ "$(basename "$new")" != "$MODULE"-[0-9]* ]]; then
    also="$(packages_of "$MODULE")"
    [ -n "$also" ] && [ "$(wc -l <<< "$also")" = 1 ] || { echo "want one $MODULE package beside it, found: ${also:-none}"; exit 1; }
  fi
  old="$(version_of "$MODULE")"
  case "$KIND" in
    # It has no signature yet: Dino's computer signs it once this check has passed. Its own sums still count.
    # The second line is for a build with the number people already have: it is put in place as well.
    rpm) again dnf install -y --setopt=install_weak_deps=False --allowerasing "$new"
         quietly rpm -U --define "_pkgverify_level digest" --replacepkgs --oldpackage "$new" ;;
    deb) again apt-get install -y -qq --no-install-recommends --allow-downgrades --reinstall "$new" ;;
    arch) again pacman -U --noconfirm "$new" ${also:+"$also"} ;;
  esac
  echo "  $MODULE $old -> $(version_of "$MODULE")"
  $CHECK same "$(version_of "$MODULE")" "$(basename "$new")"
  # Nothing else may have gone away for it.
  for p in elite $OWN; do version_of "$p" >/dev/null || { echo "installing the new $MODULE removed $p"; exit 1; }; done
  # Everglass keeps its extension in the home folder and brings it up to date itself.
  [ "$MODULE" != fedora-glass ] || as_user timeout 60 dbus-run-session -- fedora-glass apply > "$WORK/fedora-glass.log" 2>&1 \
    || { echo "fedora-glass apply failed"; tail -n 20 "$WORK/fedora-glass.log"; exit 1; }
  login after look "$MODULE"
  LAST=after
fi
# Whoever didn't work gets a login alone, which tells a broken module from two that don't get along.
for m in $($CHECK broken "$WORK/$LAST.json"); do
  echo "== $m alone"
  login "alone-$m" "$m"
done
RC=0
$CHECK report "$(gnome-shell --version)" "$WORK" "$MODULE" || RC=$?
exit $RC
