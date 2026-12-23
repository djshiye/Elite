#!/bin/sh
# Installs Elite on Fedora, Ubuntu or Arch with GNOME, using your system's own package manager.
#
#   sh install.sh                 add Elite's signed repository and install Elite from it
#   sh install.sh --from-source   build the package here from this checkout, then install it
#   sh install.sh --remove        turn Elite off for you, then uninstall it and the modules it brought
#
# Running it again is safe: it brings an older Elite up to date (any version, 0.1 too).
#
# Elite is a harness: Fedora Glass, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard are
# packages of their own, each from its own signed repository, and installing Elite installs all
# six. (Dash to Panel, Just Perfection, Extension List and Deja Window are set up for you from
# extensions.gnome.org at your first login.) Each module package brings its own repository, so
# after this your normal system update brings each new version of each one.
#
# It asks for your password (sudo) to install. Run it as yourself, not as root: at your next
# login Elite turns its extensions on for you.
#
# Every Elite package and repository index is signed with Dino's own key (docs/SIGNING.md); the
# module repositories are signed with the same key.
# This script trusts that key only if its fingerprint is exactly the one below. After that,
# your normal system update brings each new version.
set -eu

REPO="djshiye/Elite"
SITE="https://djshiye.github.io/Elite"
FPR="D49A308168257FDBF9D5AE14BD1AC1C6F56A7252"
# Dino's six modules: each is a package of this name, from its own repository on the same site.
MODULES="fedora-glass trayicons soundmix clipperino spawn wheelguard"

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
# Removing Elite works without GNOME too (someone who moved to another desktop).
[ "${1:-}" = --remove ] || command -v gnome-shell >/dev/null 2>&1 \
    || fail "GNOME Shell is not installed. Elite needs a GNOME desktop."
shell_major="$(gnome-shell --version 2>/dev/null | sed 's/[^0-9]*\([0-9]*\).*/\1/')"
# GNOME 50 is no longer supported (2026-12-19). Removing Elite still works there.
[ "${1:-}" = --remove ] || [ "${shell_major:-0}" -ge 51 ] \
    || fail "Elite needs GNOME 51 or newer (Fedora 45, Ubuntu 26.10 or Arch); this is GNOME $shell_major."

# A module's repository (no trailing slash): KIND is rpm, apt or arch. Each lives on its own
# GitHub Pages site (SoundMix's is SoundMix); Clipperino's dnf folder is rpm/, the others' rpms/.
module_url() {
    site="$1" kind="$2"
    [ "$site" != soundmix ] || site=SoundMix
    [ "$kind" != rpm ] || [ "$1" = clipperino ] || kind=rpms
    echo "https://djshiye.github.io/$site/$kind"
}

# Which of the six module packages this PC has installed, for --remove.
installed_modules() {
    for m in $MODULES; do
        case "$family" in
            fedora) rpm -q "$m" >/dev/null 2>&1 || continue ;;
            debian) [ "$(dpkg-query -W -f='${db:Status-Status}' "$m" 2>/dev/null)" = installed ] || continue ;;
            arch)   pacman -Q "$m" >/dev/null 2>&1 || continue ;;
        esac
        printf '%s ' "$m"
    done
}

# Whether apt already has this repository, and it isn't turned off.
apt_has() {   # URL
    for f in /etc/apt/sources.list.d/*.sources; do
        [ -f "$f" ] && ! grep -Eiq '^Enabled:[[:space:]]*no[[:space:]]*$' "$f" || continue
        ! grep -Eq "^URIs:[[:space:]]*${1%/}/?[[:space:]]*\$" "$f" || return 0
    done
    return 1
}

# pacman only knows the repositories in /etc/pacman.conf, and no package can add one: so the
# blocks for Elite and its modules are added here (and by the Elite package, for modules added
# later). A block is only added when none of that name is there. Its second server is this PC's own
# copy of the last good package list, which the Elite package keeps: pacman stops the upgrade of the
# whole system when it can't get one repository's list, so without it an outage of one would do that.
add_pacman_block() {   # NAME SERVER
    if ! grep -qx "\[$1\]" /etc/pacman.conf; then
        printf '\n[%s]\nSigLevel = Required DatabaseRequired\nServer = %s\nServer = file:///var/lib/elite/arch/%s\n' "$1" "$2" "$1" \
            | sudo tee -a /etc/pacman.conf >/dev/null
    fi
}

# The exact block add_pacman_block wrote goes (and the blank line before it); one you changed, or added a
# line to, stays.
drop_pacman_block() {   # NAME SERVER
    grep -qx "\[$1\]" /etc/pacman.conf || return 0
    conf="$(mktemp)"
    awk -v name="[$1]" -v server="Server = $2" '
        { line[NR] = $0 }
        END {
            for (i = 1; i <= NR; i++) {
                if (line[i] == name && line[i+1] == "SigLevel = Required DatabaseRequired" \
                    && line[i+2] == server) {
                    last = i + 2
                    if (line[last+1] ~ "^Server = file:///var/lib/elite/arch/") last++     # Elite 0.5 had no such line
                    if (last >= NR || line[last+1] ~ /^[ \t]*([[#]|$)/) {
                        if (n > 0 && out[n] == "") n--      # the blank line before it, too
                        i = last; continue
                    }
                }
                out[++n] = line[i]
            }
            for (i = 1; i <= n; i++) print out[i]
        }' /etc/pacman.conf > "$conf"
    if [ "$(cat "$conf")" != "$(cat /etc/pacman.conf)" ]; then
        # The file as it was before this script, once. Then a new one takes its place in one step.
        [ -n "${backed_up:-}" ] || sudo cp -p /etc/pacman.conf /etc/pacman.conf.elite-backup
        backed_up=yes
        sudo sh -c 'f="$(readlink -f /etc/pacman.conf)" && cp -p "$f" "$f.elite-new" && cat "$1" > "$f.elite-new" \
            && mv -f "$f.elite-new" "$f"' sh "$conf" || fail "/etc/pacman.conf could not be written."
        say "Took the [$1] repository out of /etc/pacman.conf (a copy is in /etc/pacman.conf.elite-backup)."
    fi
    rm -f "$conf"
}

# ---- remove ---------------------------------------------------------------------------------
remove_packages() {
    # Elite and the module packages it brought, in one go (Elite depends on them).
    mods="$(installed_modules)"
    # shellcheck disable=SC2086
    case "$family" in
        fedora) sudo dnf remove -y elite $mods ;;
        # purge: also their files in /etc, such as Elite's login entry. (Your settings are in your home folder.)
        debian) sudo apt-get purge -y elite $mods ;;
        arch) sudo pacman -R elite $mods ;;
    esac
}

if [ "${1:-}" = --remove ]; then
    say "Removing Elite…"
    sudo -v || fail "Your password is needed to remove Elite. Nothing was changed."
    left=""
    # First what is yours rather than the system's: the extensions go off, what they replaced (Ubuntu's
    # dock, say) is back on, and the ones Elite installed for you from extensions.gnome.org go.
    # (An Elite that can't do that yet says so in its help.)
    if elite setup --help 2>/dev/null | grep -q -- --leave; then
        left=yes
        elite setup --leave || say "Some of it could not be undone; removing Elite all the same."
    fi
    if ! remove_packages; then
        if [ -n "$left" ] && command -v elite >/dev/null 2>&1; then
            say "Elite is still here, so what was on is turned on again."
            elite setup --force || :
        fi
        fail "Elite was not removed: see the message above. Then run this again."
    fi
    case "$family" in
        # The key that dnf took in with the first of these packages.
        fedora) sudo rpmkeys --delete "$FPR" >/dev/null 2>&1 || : ;;
        arch)
            # On Arch this script (and the Elite package) added the repositories of Elite and its
            # modules to pacman.conf and trusted their key; no package takes them away. Left there,
            # the repositories' replaces= could offer to bring them back at a later pacman -Syu.
            # Only the exact blocks written are removed.
            drop_pacman_block elite "$SITE/arch"
            for m in $MODULES; do drop_pacman_block "$m" "$(module_url "$m" arch)"; done
            # A repository that you changed stays, and needs the key.
            grep -Eq '^[[:space:]]*Server[[:space:]]*=[[:space:]]*https://djshiye\.github\.io/' /etc/pacman.conf \
                || sudo pacman-key --delete "$FPR" >/dev/null 2>&1 || : ;;
    esac
    say "Elite is removed. Your own settings are kept; log out and back in to finish."
    exit 0
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# sh runs the EXIT trap on exit, but not when a signal ends it: Ctrl-C would leave the temporary
# repository below in /etc (and, once Elite is removed, a source whose key is gone).
trap 'exit 130' INT TERM HUP

fetch() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --proto '=https' --tlsv1.2 "$1" -o "$2"
    elif command -v wget >/dev/null 2>&1; then
        wget -q --https-only -O "$2" "$1"
    else
        fail "curl or wget is needed to download Elite."
    fi
}

# Elite's signing key (the modules' repositories are signed with the same one), to $key. It must be
# exactly one key, and it must be Dino's.
get_key() {   # FILE: where the key is now ("" downloads it)
    command -v gpg >/dev/null 2>&1 || fail "gpg is needed to check Elite's signing key (install the gnupg package)."
    key="$work/RPM-GPG-KEY-elite"
    if [ -n "$1" ]; then
        cp "$1" "$key"
    else
        say "Getting Elite's signing key…"
        fetch "$SITE/RPM-GPG-KEY-elite" "$key" \
            || fail "could not download Elite's signing key from $SITE.
If Elite has no published release yet, build it here instead:
  git clone https://github.com/$REPO && sh Elite/install.sh --from-source"
    fi
    fprs="$(GNUPGHOME="$work" gpg --batch --with-colons --import-options show-only --import "$key" 2>/dev/null \
            | awk -F: '$1 == "pub" { want = 1; next } $1 == "fpr" && want { print $10; want = 0 }')"
    [ "$fprs" = "$FPR" ] || fail "the downloaded key is not Elite's signing key; nothing was installed."
    say "Key checked: $FPR"
}

# Installs Elite and, with it, the six module packages it depends on. The module repositories
# are not on this PC yet, so each system is told about them for this one install; each module
# package then brings its own repository file, source or pacman block, and nothing is left behind.
install_elite() {   # "repo": from Elite's repository, or the path of a package built here
    target="$1"
    case "$family" in
        fedora)
            sudo install -Dm644 "$key" /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
            sudo rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
            # One temporary repository for each module, for this command only (dnf's --repofrompath),
            # checked against the same key, and offering only the module it is for.
            set --
            for m in $MODULES; do
                r="elite-setup-$m"
                set -- "$@" "--repofrompath=$r,$(module_url "$m" rpm)/" "--setopt=$r.gpgcheck=1" "--setopt=$r.repo_gpgcheck=1" \
                    "--setopt=$r.gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite" "--setopt=$r.includepkgs=$m"
            done
            if [ "$target" = repo ]; then
                # A temporary repository for Elite itself too. The package brings its own elite.repo.
                setup=/etc/yum.repos.d/elite-setup.repo
                trap 'sudo rm -f "$setup"; rm -rf "$work"' EXIT
                printf '[elite-setup]\nname=Elite\nbaseurl=%s/rpms/\nincludepkgs=elite elite-*\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite\nmetadata_expire=1h\n' "$SITE" \
                    | sudo tee "$setup" >/dev/null
                target=elite
            fi
            say "Installing Elite and its modules…"
            # --best: without it dnf leaves an Elite 0.1 as it is and calls that done.
            sudo dnf install -y --best --refresh "$@" "$target" ;;
        debian)
            sudo install -Dm644 "$key" /usr/share/keyrings/elite.asc
            # A temporary source for this install only: Elite's and each module's repository, all
            # signed with Elite's key. The packages bring their own sources (and Elite's pin). A
            # repository this PC has already is left out: apt refuses the same one twice with two keys.
            setup=/etc/apt/sources.list.d/elite-setup.sources
            # And a temporary pin. A module that was here before Elite pins everything else on this site
            # away from apt, Elite and the other modules too. (zz: your own pins for them come first.)
            setup_pin=/etc/apt/preferences.d/zz-elite-setup.pref
            trap 'sudo rm -f "$setup" "$setup_pin"; rm -rf "$work"' EXIT
            printf 'Package: elite %s\nPin: origin "djshiye.github.io"\nPin-Priority: 500\n' "$MODULES" \
                | sudo tee "$setup_pin" >/dev/null
            {
                if [ "$target" = repo ] && ! apt_has "$SITE/$apt_dir"; then
                    printf 'Types: deb\nURIs: %s/%s\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n\n' "$SITE" "$apt_dir"
                fi
                for m in $MODULES; do
                    ! apt_has "$(module_url "$m" apt)" || continue
                    printf 'Types: deb\nURIs: %s/\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n\n' "$(module_url "$m" apt)"
                done
            } | sudo tee "$setup" >/dev/null
            say "Installing Elite and its modules…"
            sudo apt-get update
            if [ "$target" = repo ]; then sudo apt-get install -y elite; else sudo apt-get install -y "$target"; fi ;;
        arch)
            sudo pacman-key --add "$key"
            sudo pacman-key --lsign-key "$FPR"
            add_pacman_block elite "$SITE/arch"      # built here too: later updates come from there
            for m in $MODULES; do add_pacman_block "$m" "$(module_url "$m" arch)"; done
            say "Installing Elite and its modules (pacman upgrades the rest of your system with it, as Arch requires)…"
            if [ "$target" = repo ]; then
                sudo pacman -Syu --needed elite
            else
                # shellcheck disable=SC2086
                sudo pacman -Syu --needed $MODULES
                sudo pacman -U --needed "$target"
            fi ;;
    esac
    say "Elite is installed. Log out and back in: your extensions and settings will be ready."
}

# ---- build here -----------------------------------------------------------------------------
if [ "${1:-}" = --from-source ]; then
    here="$(cd "$(dirname "$0")" && pwd)"
    [ -f "$here/packaging/install-tree.sh" ] || fail "--from-source needs a checkout of the Elite repository."
    cd "$here"
    say "Building Elite for GNOME $shell_major…"
    # The package holds no compiled code, so only a little is needed to build it.
    case "$family" in
        fedora)
            sudo dnf install -y rpm-build python3 glib2 git gnome-shell hicolor-icon-theme systemd
            ver="$(sh packaging/version.sh)"
            git archive --format=tar.gz --prefix="elite-$ver/" -o "$work/elite-$ver.tar.gz" HEAD
            rpmbuild -bb --define "_topdir $work/rpm" --define "_sourcedir $work" \
                --define "shell_major $shell_major" packaging/elite.spec >/dev/null
            pkg="$(ls "$work"/rpm/RPMS/*/elite-*.rpm)" ;;
        debian)
            sudo apt-get install -y dpkg-dev python3 libglib2.0-bin
            pkg="$(sh packaging/deb/build-deb.sh "$work" "$shell_major")" ;;
        arch)
            sudo pacman -S --needed base-devel python glib2 git
            pkg="$(sh packaging/arch/build-pkg.sh "$work" "$shell_major")" ;;
    esac
    # The modules still come from their own repositories: it is Elite's signing key that makes
    # them trusted, and that key is the one in this checkout (checked against the fingerprint).
    get_key "$here/packaging/RPM-GPG-KEY-elite"
    install_elite "$pkg"
    exit 0
fi
[ -z "${1:-}" ] || fail "unknown option $1 (use --from-source or --remove)"

# ---- the signed repository ------------------------------------------------------------------
# The ready-made packages are for 64-bit PCs (x86_64): the modules' services are compiled programs.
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
get_key ""
install_elite repo
say "Updates come with your normal system update."
