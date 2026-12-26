#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# install.sh, really run: install, again, an update with one repository away, remove, install again.
#
# Run as root, from the repository root, inside a disposable system (container, VM or chroot) with
# gnome-shell, sudo, curl, gpg and diff:
#   tests/smoke/install/run.sh live VERSION   the commands of docs/INSTALL.md as written, from the website;
#                                             VERSION is what they must install
#   tests/smoke/install/run.sh tree           this checkout's install.sh, and the published packages
#   tests/smoke/install/run.sh source         this checkout's install.sh --from-source (what is committed)
#   tests/smoke/install/run.sh old            Elite 0.1.5, then this checkout's install.sh over it
#   tests/smoke/install/run.sh had            Everglass on its own, then this checkout's install.sh
# Exit status 0 when every check passes.
set -uo pipefail
MODE="${1:?live, tree, source, old or had}"
WANT="${2:-}"
MODULES="fedora-glass trayicons soundmix clipperino spawn wheelguard everbar"
FPR=D49A308168257FDBF9D5AE14BD1AC1C6F56A7252
WHO=installer
HOME_DIR=/home/$WHO
LOG=/tmp/elite-install-test.log
SAVED="$(mktemp -d)"
FAILED=0
export DEBIAN_FRONTEND=noninteractive
. /etc/os-release
case " $ID ${ID_LIKE:-} " in
  *" fedora "*) SYSTEM=fedora ;;
  *" debian "*) SYSTEM=ubuntu ;;
  *" arch "*)   SYSTEM=arch ;;
  *) echo "Fedora, Ubuntu or Arch, please" >&2; exit 2 ;;
esac

check() {   # WHAT COMMAND...
  local what="$1"; shift
  if "$@" > "$LOG" 2>&1; then echo "PASS  $what"; else
    echo "FAIL  $what"; tail -n 25 "$LOG" | sed 's/^/      /'; FAILED=$((FAILED + 1))
  fi
}
no() { ! "$@"; }

# A person who may use sudo. Return is the answer to every question, as most people give it.
id "$WHO" >/dev/null 2>&1 || useradd -m -s /bin/bash "$WHO"
printf '%s ALL=(ALL) NOPASSWD: ALL\nDefaults env_keep += "https_proxy no_proxy DEBIAN_FRONTEND"\n' "$WHO" > /etc/sudoers.d/elite-install-test
chmod 440 /etc/sudoers.d/elite-install-test
as() { su "$WHO" -c "cd $HOME_DIR && $1" < <(yes ''); }

if [ "$MODE" != live ]; then
  rm -rf "$HOME_DIR/Elite"
  cp -r . "$HOME_DIR/Elite"
  chown -R "$WHO:" "$HOME_DIR/Elite"
fi
case "$MODE" in
  live)   # "The quick way" in docs/INSTALL.md, word for word
    INSTALL="$(sed -n '/^## The quick way/,/^```$/p' docs/INSTALL.md | sed -e '1,/^```sh$/d' -e '/^```$/d')"
    printf '%s\n' "$INSTALL" | grep -q '^sh install.sh$' || { echo "docs/INSTALL.md has no quick way" >&2; exit 1; }
    INSTALL="rm -f install.sh; $INSTALL"
    SCRIPT=install.sh ;;
  source) SCRIPT=Elite/install.sh; INSTALL="sh $SCRIPT --from-source" ;;
  *)      SCRIPT=Elite/install.sh; INSTALL="sh $SCRIPT" ;;
esac

installed() {   # PACKAGE: its version
  # (From 2.0.0 on, fedora-glass is called everglass.)
  [ "$1" != fedora-glass ] || ! installed everglass || return 0
  case "$SYSTEM" in
    fedora) rpm -q --qf '%{VERSION}\n' "$1" 2>/dev/null ;;
    ubuntu) dpkg-query -W -f='${db:Status-Status} ${Version}\n' "$1" 2>/dev/null | sed -n 's/^installed \([^-+]*\).*/\1/p' | grep . ;;
    arch)   pacman -Q "$1" 2>/dev/null | cut -d' ' -f2 | cut -d- -f1 | grep . ;;
  esac
}
all_there() { local p; for p in elite $MODULES; do installed "$p" >/dev/null || { echo "$p is missing"; return 1; }; done; }
all_gone()  { local p; for p in elite $MODULES; do ! installed "$p" >/dev/null || { echo "$p is still here"; return 1; }; done; }
update_system() {
  case "$SYSTEM" in
    fedora) dnf upgrade -y --refresh --setopt=install_weak_deps=False ;;
    ubuntu) apt-get update -o Acquire::Retries=0 && apt-get upgrade -y ;;
    arch)   pacman -Syu --noconfirm ;;
  esac
}
lists() {   # where the package manager's repositories are written down
  case "$SYSTEM" in
    fedora) ls /etc/yum.repos.d ;;
    ubuntu) ls /etc/apt/sources.list.d /etc/apt/preferences.d ;;
    arch)   cat /etc/pacman.conf ;;
  esac
}
signatures_needed() {   # Elite's and each module's repository is there, and nothing unsigned is taken from it
  local m n text
  for m in elite $MODULES; do
    n="$m"      # (Its list of repositories has the package's name. pacman.conf keeps the section it had.)
    # (On Ubuntu the last package of the old name, 2.0.0-0, brings the list with the new one already.)
    [ "$m" != fedora-glass ] || { ! installed everglass >/dev/null && [ ! -e /etc/apt/sources.list.d/everglass.sources ]; } || n=everglass
    case "$SYSTEM" in
      fedora) text="$(cat "/etc/yum.repos.d/$n.repo")" || return 1
              grep -qx 'gpgcheck=1' <<< "$text" && grep -qx 'repo_gpgcheck=1' <<< "$text" ;;
      ubuntu) grep -q '^Signed-By: /' "/etc/apt/sources.list.d/$n.sources" ;;
      arch)   [ "$(pacman-conf --repo="$m" SigLevel | sort | tr '\n' ' ')" = "DatabaseRequired DatabaseTrustedOnly PackageRequired PackageTrustedOnly " ] ;;
    esac || { echo "$m"; return 1; }
  done
}
ready() {
  check "$1: Elite and its seven modules are installed" all_there
  [ -z "$WANT" ] || check "$1: it is Elite $WANT" test "$(installed elite)" = "$WANT"
  check "$1: elite answers, and lists seven modules" su "$WHO" -c "elite list --json | python3 -c 'import json,sys; assert len(json.load(sys.stdin)[\"modules\"]) == 7'"
  check "$1: every repository is there and must be signed" signatures_needed
  check "$1: nothing temporary is left" no sh -c 'ls /etc/yum.repos.d /etc/apt/sources.list.d /etc/apt/preferences.d 2>/dev/null | grep elite-setup'
}

lists > "$SAVED/before"

echo "== what it refuses"
cp "$PWD/install.sh" "$SAVED/install.sh"; chmod 755 "$SAVED"; chmod 644 "$SAVED/install.sh"
check "it doesn't run as root" sh -c "! sh $SAVED/install.sh && ! command -v elite"
mkdir "$SAVED/bin" "$SAVED/gpg"
gpg --homedir "$SAVED/gpg" --batch --passphrase '' --quick-gen-key 'Somebody else' default default never > "$LOG" 2>&1
gpg --homedir "$SAVED/gpg" --batch --armor --export > "$SAVED/other.asc" 2>> "$LOG"
gpgconf --homedir "$SAVED/gpg" --kill all 2>/dev/null
# What a swapped key on the website would look like: "curl" gives another one.
printf '#!/bin/sh\nfor a; do last="$a"; done\ncat %s > "$last"\n' "$SAVED/other.asc" > "$SAVED/bin/curl"
chmod 755 "$SAVED/bin" "$SAVED/bin/curl"; chmod 644 "$SAVED/other.asc"
other_key() {
  ! as "PATH=$SAVED/bin:\$PATH sh $SAVED/install.sh" > "$SAVED/said" 2>&1 || return 1
  cat "$SAVED/said"
  grep -q "not Elite's signing key; nothing was installed" "$SAVED/said" && all_gone && [ "$(lists)" = "$(cat "$SAVED/before")" ]
}
check "another signing key: it stops, and nothing is installed or changed" other_key

first() {   # REPOSITORY TAG PACKAGE-FILE SHA256: a package that was here before, from its release
  curl -fsSL --retry 3 -o "$SAVED/$3" "https://github.com/djshiye/$1/releases/download/$2/$3" &&
    echo "$4  $SAVED/$3" | sha256sum -c --quiet || return 1
  case "$SYSTEM" in
    fedora) dnf install -y --setopt=install_weak_deps=False "$SAVED/$3" ;;
    ubuntu) apt-get install -y --no-install-recommends "$SAVED/$3" ;;
    arch)   pacman -U --noconfirm "$SAVED/$3" ;;
  esac
}
case "$MODE/$SYSTEM" in
  # The last Elite with no way to update by itself: it doesn't know the modules' repositories.
  old/fedora) check "Elite 0.1.5 is here" first Elite v0.1.5 elite.x86_64.rpm 56596b445c67c327282cfe7c51fb1b1e92be9338eac7e2858bf4c9f55d48b12e ;;
  old/ubuntu) check "Elite 0.1.5 is here" first Elite v0.1.5 elite-gnome51.deb bf14cf305fec9d2fdfcc66dfea14fd27e60d6551bcee13dbd3d48776aa139189 ;;
  old/arch)   check "Elite 0.1.5 is here" first Elite v0.1.5 elite.pkg.tar.xz 968f262e8457f3a0e41dacc24a01140987a8e66731cb1c773f375976a72927f3 ;;
  # On Ubuntu it brings a source with a key of its own, and pins everything else on that site away.
  had/fedora) check "Everglass is here" first fedora-glass v1.9.0 fedora-glass.noarch.rpm c7faf1d193c6c18966bebd7c4692ab8a689fb9ab97e291f610253e4057a7579f ;;
  had/ubuntu) check "Everglass is here" first fedora-glass v1.9.0 fedora-glass.deb e2d40cd0f8fb8c47b6ee07bdfd6c1113ee3e12e1d851d62e3cd047e1495d973d ;;
  had/arch)   check "Everglass is here" first fedora-glass v1.9.0 fedora-glass.pkg.tar.xz 0d7c115575f55f6ede92695462c5122e42c765276701f5bf9cc69071b708aa33 ;;
esac

echo "== install"
check "the installer finishes" as "$INSTALL"
ready "installed"
case "$MODE" in
  old|had)   # the rest is the same as in the other modes
    [ "$MODE" = had ] || check "it is newer than 0.1.5" test "$(installed elite)" != 0.1.5
    check "the system updates" update_system
    echo "== $FAILED failed"; exit $((FAILED > 0)) ;;
esac
echo "== the installer once more"
lists > "$SAVED/installed"
check "it finishes" as "$INSTALL"
ready "again"
check "it changed no repository" sh -c "$(declare -f lists); SYSTEM=$SYSTEM; lists | diff $SAVED/installed -"

# Built here, it may have the number of the published one, which apt would put in its place.
[ "$MODE$SYSTEM" != sourceubuntu ] || apt-mark hold elite >/dev/null

echo "== an update while one module's repository is away"
# Fedora and Arch: the page is gone (404), and the site doesn't answer. Ubuntu: the site doesn't answer; apt
# itself stops at a 404 (docs/TROUBLESHOOTING.md).
away() {   # ADDRESS instead of Spawn's
  local f
  case "$SYSTEM" in
    fedora) f=/etc/yum.repos.d/spawn.repo ;;
    ubuntu) f=/etc/apt/sources.list.d/spawn.sources ;;
    arch)   f=/etc/pacman.conf ;;
  esac
  cp -p "$f" "$SAVED/repository"
  sed -i "s|https://djshiye.github.io/spawn/|$1|" "$f"
  [ "$(cat "$f")" != "$(cat "$SAVED/repository")" ] || { echo "nothing to change in $f"; return 1; }
  local rc=0
  update_system && update_system || rc=$?      # twice: the second has the first one's lists
  cat "$SAVED/repository" > "$f"
  return $rc
}
if [ "$SYSTEM" != arch ] || [ -x /usr/share/elite/keep-repo-lists.sh ]; then
  check "the site doesn't answer: the system updates" away https://127.0.0.1:9/
  [ "$SYSTEM" = ubuntu ] || check "the page is gone: the system updates" away https://djshiye.github.io/spawn-is-away/
else
  echo "skip  this Elite keeps no lists yet"
fi
check "with it back, the system updates" update_system
check "and nothing is missing" all_there

nothing_left() {   # but for the backup of pacman.conf
  local found
  found="$(find /etc /usr /var/lib -xdev \( -path /var/lib/dnf -o -path /var/lib/apt -o -path /var/lib/dpkg -o -path /var/lib/pacman \) -prune \
    -o \( -name elite -o -name 'elite[-._]*' -o -name '*djshiye.Elite*' -o -name '90_elite*' -o -name '*KEY-elite' \) -print \
    | grep -vx '/etc/sudoers.d/elite-install-test')"
  [ -z "$found" ] || { echo "$found"; return 1; }
}

echo "== remove"
[ "$MODE$SYSTEM" != sourceubuntu ] || apt-mark unhold elite >/dev/null
if elite setup --help 2>/dev/null | grep -q -- --leave && grep -q remove_packages "$SAVED/install.sh"; then
  # The package manager is refused: whatever was turned off must come back, and the script must say it failed.
  printf '#!/bin/sh\n[ "$1" = -v ]\n' > "$SAVED/bin/sudo"; chmod 755 "$SAVED/bin/sudo"
  refused() {
    ! as "PATH=$SAVED/bin:\$PATH sh $SCRIPT --remove" > "$SAVED/said" 2>&1 || return 1
    cat "$SAVED/said"
    grep -q "turned on again" "$SAVED/said" && grep -q "Elite was not removed" "$SAVED/said" && all_there
  }
  check "a removal that fails says so, and Elite stays as it was" refused
fi
check "the remover finishes" as "sh $SCRIPT --remove"
check "Elite and its seven modules are gone" all_gone
if [ "$SYSTEM" = arch ]; then
  check "pacman.conf is as it was" sh -c "diff $SAVED/before /etc/pacman.conf"
  check "pacman no longer trusts the key" no pacman-key --list-keys "$FPR"
else
  [ "$SYSTEM" != fedora ] || check "rpm no longer trusts the key" no sh -c "rpmkeys --list | grep -i ${FPR#????????????????????????}"
  check "no repository of theirs is left" sh -c "$(declare -f lists); SYSTEM=$SYSTEM; lists | diff $SAVED/before -"
fi
check "nothing of Elite is left in the system" nothing_left
check "the system still updates" update_system

echo "== install again"
check "the installer finishes" as "$INSTALL"
ready "back"
if [ -e /usr/share/elite/keep-repo-lists.sh ] || grep -qs before_reinstall /usr/share/elite/lib/elite/setup.py; then
  check "it is a new start for each person" test -e /var/lib/elite/installed
fi

echo "== $FAILED failed"
exit $((FAILED > 0))
