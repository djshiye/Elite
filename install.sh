#!/bin/sh
# Installs Elite on Fedora, Ubuntu or Arch with GNOME, using your system's own package manager.
#
#   sh install.sh                 download the newest release for this system and install it
#   sh install.sh --from-source   build the package here from this checkout, then install it
#   sh install.sh --remove        uninstall Elite
#
# It asks for your password once (sudo) to install the package. Run it as yourself, not as root:
# at your next login Elite turns its extensions on for you.
set -eu

REPO="djshiye/Elite"
API="https://api.github.com/repos/$REPO/releases/latest"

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
[ "${shell_major:-0}" -ge 50 ] || fail "Elite needs GNOME 50 or newer; this is GNOME $shell_major."

case "$family" in
    fedora) asset="elite-fedora-${VERSION_ID}.noarch.rpm" ;;
    debian) asset="elite-ubuntu-${VERSION_ID}_all.deb" ;;
    arch)   asset="elite-arch-any.pkg.tar.zst" ;;
esac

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
        arch)   sudo pacman -R elite ;;
    esac
    say "Elite is removed. Your own settings are kept; log out and back in to finish."
    exit 0
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# ---- build here -----------------------------------------------------------------------------
if [ "${1:-}" = --from-source ]; then
    here="$(cd "$(dirname "$0")" && pwd)"
    [ -f "$here/packaging/install-tree.sh" ] || fail "--from-source needs a checkout of the Elite repository."
    cd "$here"
    say "Building Elite for GNOME $shell_major…"
    case "$family" in
        fedora)
            sudo dnf install -y rpm-build python3 glib2 glib2-devel gettext meson ninja-build sassc git gnome-shell hicolor-icon-theme polkit systemd
            ver="$(sh packaging/version.sh)"
            git archive --format=tar.gz --prefix="elite-$ver/" -o "$work/elite-$ver.tar.gz" HEAD
            rpmbuild -bb --define "_topdir $work/rpm" --define "_sourcedir $work" \
                --define "shell_major $shell_major" packaging/elite.spec >/dev/null
            pkg="$(ls "$work"/rpm/RPMS/noarch/elite-*.rpm)" ;;
        debian)
            sudo apt-get install -y dpkg-dev python3 libglib2.0-bin libglib2.0-dev-bin gettext meson ninja-build sassc
            pkg="$(sh packaging/deb/build-deb.sh "$work" "$shell_major")" ;;
        arch)
            sudo pacman -S --needed base-devel python glib2 glib2-devel gettext meson ninja sassc git
            pkg="$(sh packaging/arch/build-pkg.sh "$work" "$shell_major")" ;;
    esac
    say "Installing…"
    install_file "$pkg"
    say "Elite is installed. Log out and back in: your extensions and settings will be ready."
    exit 0
fi
[ -z "${1:-}" ] || fail "unknown option $1 (use --from-source or --remove)"

# ---- download the release -------------------------------------------------------------------
command -v curl >/dev/null 2>&1 || fail "curl is needed to download Elite."
say "Looking up the newest Elite release…"
curl -fsSL --proto '=https' --tlsv1.2 "$API" -o "$work/release.json" || fail "could not reach GitHub."
url_of() {
    python3 -I -c 'import json,sys
r=json.load(open(sys.argv[1]))
for a in r.get("assets",[]):
    if a["name"]==sys.argv[2]: print(a["browser_download_url"])' "$work/release.json" "$1"
}
pkg_url="$(url_of "$asset")"
sums_url="$(url_of SHA256SUMS)"
[ -n "$pkg_url" ] || fail "no Elite package for ${PRETTY_NAME:-this system} in the newest release.
Build it here instead:  git clone https://github.com/$REPO && sh Elite/install.sh --from-source"
[ -n "$sums_url" ] || fail "the release has no SHA256SUMS; not installing an unchecked package."
case "$pkg_url$sums_url" in *[!A-Za-z0-9:/._~%+-]*) fail "unexpected download address." ;; esac

say "Downloading $asset…"
curl -fsSL --proto '=https' --tlsv1.2 "$pkg_url" -o "$work/$asset"
curl -fsSL --proto '=https' --tlsv1.2 "$sums_url" -o "$work/SHA256SUMS"
(cd "$work" && grep -E "^[0-9a-f]{64}  $asset\$" SHA256SUMS | sha256sum -c --status) \
    || fail "the download does not match its checksum; nothing was installed."
# Stronger than a checksum: proof that GitHub Actions built it from this repository.
if command -v gh >/dev/null 2>&1; then
    gh attestation verify "$work/$asset" --repo "$REPO" >/dev/null 2>&1 \
        || fail "GitHub cannot confirm this package was built from $REPO; nothing was installed."
fi

say "Installing…"
install_file "$work/$asset"
say "Elite is installed. Log out and back in: your extensions and settings will be ready."
