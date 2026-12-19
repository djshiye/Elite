#!/bin/sh
# Installs Elite on Fedora, Ubuntu or Arch with GNOME, using your system's own package manager.
#
#   sh install.sh                 add Elite's signed repository and install Elite from it
#   sh install.sh --from-source   build the package here from this checkout, then install it
#   sh install.sh --remove        uninstall Elite
#
# It asks for your password (sudo) to install. Run it as yourself, not as root: at your next
# login Elite turns its extensions on for you.
#
# Every Elite package and repository index is signed with Dino's own key (docs/SIGNING.md).
# This script trusts that key only if its fingerprint is exactly the one below. After that,
# your normal system update brings each new version.
set -eu

REPO="djshiye/Elite"
SITE="https://djshiye.github.io/Elite"
FPR="D49A308168257FDBF9D5AE14BD1AC1C6F56A7252"

say()  { printf '\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\033[31mElite: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "run this as yourself, not as root (it uses sudo when it needs to)."

# ---- which system is this? ------------------------------------------------------------------
[ -r /etc/os-release ] || fail "cannot tell which Linux this is (no /etc/os-release)."
# shellcheck disable=SC1091
. /etc/os-release
family=""
for id in ${ID:-} ${ID_LIKE:-}; do
    case "$id" in
        fedora) family=fedora; break ;;
        ubuntu|debian) family=debian; break ;;
        arch) family=arch; break ;;
    esac
done
[ -n "$family" ] || fail "Elite supports Fedora, Ubuntu and Arch. This is ${PRETTY_NAME:-unknown}."
command -v gnome-shell >/dev/null 2>&1 || fail "GNOME Shell is not installed. Elite needs a GNOME desktop."
shell_major="$(gnome-shell --version | sed 's/[^0-9]*\([0-9]*\).*/\1/')"
# GNOME 50 is no longer supported (2026-12-19). Removing Elite still works there.
[ "${1:-}" = --remove ] || [ "${shell_major:-0}" -ge 51 ] \
    || fail "Elite needs GNOME 51 or newer (Fedora 45, Ubuntu 26.10 or Arch); this is GNOME $shell_major."

install_file() {
    case "$family" in
        fedora) sudo dnf install -y "$1" ;;
        debian) sudo apt-get install -y "$1" ;;
        arch)   sudo pacman -U --needed "$1" ;;
    esac
}

# ---- remove ---------------------------------------------------------------------------------
if [ "${1:-}" = --remove ]; then
    say "Removing Elite…"
    case "$family" in
        fedora) sudo dnf remove -y elite ;;
        debian) sudo apt-get remove -y elite ;;
        arch)
            sudo pacman -R elite
            # On Arch this script added the [elite] repository to pacman.conf and trusted its key; no
            # package takes them away. Left there, the repository's replaces= would offer to bring
            # Elite back at a later pacman -Syu. Only the exact block this script wrote is removed.
            if grep -qx '\[elite\]' /etc/pacman.conf; then
                conf="$(mktemp)"
                awk -v server="Server = $SITE/arch" '
                    { line[NR] = $0 }
                    END {
                        for (i = 1; i <= NR; i++) {
                            if (line[i] == "[elite]" && line[i+1] == "SigLevel = Required DatabaseRequired" \
                                && line[i+2] == server) {
                                if (n > 0 && out[n] == "") n--      # the blank line before it, too
                                i += 2; continue
                            }
                            out[++n] = line[i]
                        }
                        for (i = 1; i <= n; i++) print out[i]
                    }' /etc/pacman.conf > "$conf"
                if ! cmp -s "$conf" /etc/pacman.conf; then
                    sudo cp /etc/pacman.conf /etc/pacman.conf.elite-backup
                    sudo sh -c 'cat "$1" > /etc/pacman.conf' sh "$conf"
                    say "Took Elite's repository out of /etc/pacman.conf (a copy is in /etc/pacman.conf.elite-backup)."
                fi
                rm -f "$conf"
            fi
            sudo pacman-key --delete "$FPR" >/dev/null 2>&1 || : ;;
    esac
    say "Elite is removed. Your own settings are kept; log out and back in to finish."
    exit 0
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# sh runs the EXIT trap on exit, but not when a signal ends it: Ctrl-C would leave the temporary
# repository below in /etc (and, once Elite is removed, a source whose key is gone).
trap 'exit 130' INT TERM HUP

# ---- build here -----------------------------------------------------------------------------
if [ "${1:-}" = --from-source ]; then
    here="$(cd "$(dirname "$0")" && pwd)"
    [ -f "$here/packaging/install-tree.sh" ] || fail "--from-source needs a checkout of the Elite repository."
    cd "$here"
    say "Building Elite for GNOME $shell_major…"
    case "$family" in
        fedora)
            # This machine's glib2: dnf could pick the 32-bit glib2-devel when a newer one is out for it first.
            arch="$(rpm --eval '%{_arch}')"
            sudo dnf install -y rpm-build python3 "glib2.$arch" "glib2-devel.$arch" gettext meson ninja-build sassc git gnome-shell hicolor-icon-theme polkit systemd cargo rustc gcc
            ver="$(sh packaging/version.sh)"
            git archive --format=tar.gz --prefix="elite-$ver/" -o "$work/elite-$ver.tar.gz" HEAD
            rpmbuild -bb --define "_topdir $work/rpm" --define "_sourcedir $work" \
                --define "shell_major $shell_major" packaging/elite.spec >/dev/null
            pkg="$(ls "$work"/rpm/RPMS/*/elite-*.rpm)" ;;
        debian)
            sudo apt-get install -y dpkg-dev python3 libglib2.0-bin libglib2.0-dev-bin gettext meson ninja-build sassc cargo rustc gcc libc6-dev
            pkg="$(sh packaging/deb/build-deb.sh "$work" "$shell_major")" ;;
        arch)
            sudo pacman -S --needed base-devel python glib2 glib2-devel gettext meson ninja sassc git rust
            pkg="$(sh packaging/arch/build-pkg.sh "$work" "$shell_major")" ;;
    esac
    say "Installing…"
    install_file "$pkg"
    say "Elite is installed. Log out and back in: your extensions and settings will be ready."
    exit 0
fi
[ -z "${1:-}" ] || fail "unknown option $1 (use --from-source or --remove)"

# ---- the signed repository ------------------------------------------------------------------
# The ready-made packages are for 64-bit PCs (x86_64); Wheelguard's service is a compiled program.
case "$(uname -m)" in
    x86_64|amd64) ;;
    *) fail "Elite's ready-made packages are for 64-bit Intel and AMD PCs (x86_64). On $(uname -m), build it here instead:
  git clone https://github.com/$REPO && sh Elite/install.sh --from-source" ;;
esac
# The signed repository's Fedora package is built for Fedora 45, Elite's target.
if [ "$family" = fedora ] && [ "${VERSION_ID:-0}" -lt 45 ] 2>/dev/null; then
    fail "Elite's ready-made package is for Fedora 45. On Fedora ${VERSION_ID}, build it here instead:
  git clone https://github.com/$REPO && sh Elite/install.sh --from-source"
fi
# Ubuntu's packages are for GNOME 51 (Ubuntu 26.10), at apt/gnome51/. apt/ keeps the last
# GNOME 50 (Ubuntu 26.04) packages for PCs that already have them; it gets no new ones.
apt_dir=apt/
if [ "$family" = debian ]; then
    case "$shell_major" in
        51) apt_dir=apt/gnome51/ ;;
        *) fail "Elite's ready-made Ubuntu packages are for GNOME 51 (Ubuntu 26.10). On GNOME $shell_major, build it here instead:
  git clone https://github.com/$REPO && sh Elite/install.sh --from-source" ;;
    esac
fi
fetch() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --proto '=https' --tlsv1.2 "$1" -o "$2"
    elif command -v wget >/dev/null 2>&1; then
        wget -q --https-only -O "$2" "$1"
    else
        fail "curl or wget is needed to download Elite."
    fi
}
command -v gpg >/dev/null 2>&1 || fail "gpg is needed to check Elite's signing key (install the gnupg package)."
say "Getting Elite's signing key…"
key="$work/RPM-GPG-KEY-elite"
fetch "$SITE/RPM-GPG-KEY-elite" "$key" \
    || fail "could not download Elite's signing key from $SITE.
If Elite has no published release yet, build it here instead:
  git clone https://github.com/$REPO && sh Elite/install.sh --from-source"
# Exactly one key in the file, and it must be Dino's.
fprs="$(GNUPGHOME="$work" gpg --batch --with-colons --import-options show-only --import "$key" 2>/dev/null \
        | awk -F: '$1 == "pub" { want = 1; next } $1 == "fpr" && want { print $10; want = 0 }')"
[ "$fprs" = "$FPR" ] || fail "the downloaded key is not Elite's signing key; nothing was installed."
say "Key checked: $FPR"

case "$family" in
    fedora)
        sudo install -Dm644 "$key" /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
        sudo rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
        # A temporary repository for this install only. The package brings its own elite.repo.
        setup=/etc/yum.repos.d/elite-setup.repo
        trap 'sudo rm -f "$setup"; rm -rf "$work"' EXIT
        printf '[elite-setup]\nname=Elite\nbaseurl=%s/rpms/\nincludepkgs=elite elite-*\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite\nmetadata_expire=1h\n' "$SITE" \
            | sudo tee "$setup" >/dev/null
        say "Installing Elite…"
        sudo dnf install -y --refresh elite ;;
    debian)
        sudo install -Dm644 "$key" /usr/share/keyrings/elite.asc
        # A temporary source for this install only. The package brings its own source and pin.
        setup=/etc/apt/sources.list.d/elite-setup.sources
        trap 'sudo rm -f "$setup"; rm -rf "$work"' EXIT
        printf 'Types: deb\nURIs: %s/%s\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n' "$SITE" "$apt_dir" \
            | sudo tee "$setup" >/dev/null
        say "Installing Elite…"
        sudo apt-get update
        sudo apt-get install -y elite ;;
    arch)
        sudo pacman-key --add "$key"
        sudo pacman-key --lsign-key "$FPR"
        if ! grep -q '^\[elite\]' /etc/pacman.conf; then
            printf '\n[elite]\nSigLevel = Required DatabaseRequired\nServer = %s/arch\n' "$SITE" | sudo tee -a /etc/pacman.conf >/dev/null
        fi
        say "Installing Elite (pacman upgrades the rest of your system with it, as Arch requires)…"
        sudo pacman -Syu --needed elite ;;
esac
say "Elite is installed. Log out and back in: your extensions and settings will be ready."
say "Updates come with your normal system update."
