#!/bin/sh
# CI only, for the real-GNOME test. Swaps the stand-ins of Dino's seven modules
# (packaging/ci-module-stubs.sh) for the real packages, so GNOME Shell runs the real extensions
# with Elite. They come from each module's own signed repository at djshiye.github.io, the same
# repositories install.sh adds, and the package manager checks every signature against Elite's
# key in this tree (all of Dino's repositories are signed with it) before it installs anything.
#
#   sh packaging/ci-real-modules.sh rpm|deb|arch
set -eu
kind="${1:-}"
MODULES="fedora-glass trayicons soundmix clipperino spawn wheelguard everbar"
KEY="$(realpath packaging/RPM-GPG-KEY-elite)"
FPR=D49A308168257FDBF9D5AE14BD1AC1C6F56A7252
glass="$(sh packaging/everglass-site.sh)"       # its address changes when its repository is renamed

url() {   # MODULE KIND: the repository, as install.sh's module_url gives it
    site="$1" k="$2"
    [ "$site" != soundmix ] || site=SoundMix
    [ "$site" != everbar ] || site=Everbar
    [ "$site" != fedora-glass ] || site="$glass"
    [ "$k" != rpm ] || [ "$1" = clipperino ] || k=rpms
    echo "https://djshiye.github.io/$site/$k"
}

case "$kind" in
    rpm)
        set --
        for m in $MODULES; do
            r="ci-$m"
            only="$m"
            [ "$m" != fedora-glass ] || only="$m,everglass"     # its name from 2.0.0 on
            set -- "$@" "--repofrompath=$r,$(url "$m" rpm)/" "--setopt=$r.gpgcheck=1" "--setopt=$r.repo_gpgcheck=1" \
                "--setopt=$r.gpgkey=file://$KEY" "--setopt=$r.includepkgs=$only"
        done
        # Elite's own live repository (from the package under test) stays out of it: it is not what is
        # tested here, and the Elite 0.1 it still serves until 0.2.0 is published obsoletes the modules.
        # shellcheck disable=SC2086
        dnf upgrade -y --setopt=install_weak_deps=False --disablerepo='elite*' "$@" $MODULES
        rpm -q elite | grep -q "^elite-$(sh packaging/version.sh)-" || { echo "Elite itself changed" >&2; exit 1; } ;;
    deb)
        list=/etc/apt/sources.list.d/elite-ci-modules.sources
        : > "$list"
        for m in $MODULES; do
            printf 'Types: deb\nURIs: %s/\nSuites: ./\nSigned-By: %s\n\n' "$(url "$m" apt)" "$KEY" >> "$list"
        done
        apt-get update -qq
        # shellcheck disable=SC2086
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends $MODULES
        # Each module package brings its own source for its repository; this one is no longer needed.
        rm -f "$list"
        # From 2.0.0 on, fedora-glass is called everglass: its next update brings the new name.
        apt-get update -qq
        # shellcheck disable=SC2086
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends --only-upgrade $MODULES ;;
    arch)
        pacman-key --init >/dev/null 2>&1 || :
        pacman-key --add "$KEY" >/dev/null
        pacman-key --lsign-key "$FPR" >/dev/null
        for m in $MODULES; do
            grep -qx "\[$m\]" /etc/pacman.conf || \
                printf '\n[%s]\nSigLevel = Required DatabaseRequired\nServer = %s\n' "$m" "$(url "$m" arch)" >> /etc/pacman.conf
        done
        # shellcheck disable=SC2086
        pacman -Sy --noconfirm $MODULES ;;
    *) echo "usage: $0 rpm|deb|arch" >&2; exit 2 ;;
esac
for m in $MODULES; do
    [ ! -e "/usr/share/elite-ci/$m" ] || { echo "$m is still the stand-in" >&2; exit 1; }
done
echo "ok: the seven real module packages, signatures checked"
