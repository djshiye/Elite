#!/bin/sh
# Installs Elite on Fedora, Ubuntu or Arch with GNOME, using your system's own package manager.
#
#   sh install.sh                 add Elite's signed repository and install Elite from it
#   sh install.sh --from-source   build the package here from this checkout, then install it
#   sh install.sh --remove        turn Elite off for you, then uninstall it and the modules it brought
#
# Running it again is safe: it brings an older Elite up to date (any version, 0.1 too).
#
# Elite is a harness: Everglass, Everbar, Tray Icons, SoundMix, Clipperino, Spawn and Wheelguard
# are packages of their own, each from its own signed repository, and installing Elite installs all
# seven. Each module package brings its own repository, so after this your normal system update
# brings each new version of each one.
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
# Keys that signed Elite and its modules before, and that a PC must stop trusting: none so far. If the
# key is ever replaced (docs/SIGNING.md, "Stolen or lost key"), its fingerprint moves
# from FPR to this list, and running this script once more moves a PC over: it trusts FPR, forgets each
# key listed here, and brings Elite and the modules up to the packages that the new key signed.
RETIRED=""
# With RETIRED goes LAST: for Elite and each module, the last version that Dino released while a key
# listed there was still in use, as "elite=0.5.0 fedora-glass=1.9.0 …". A PC that trusted that key and
# has a higher number than this took it from whoever else held the key, and is told so.
LAST=""
moved=""      # set once this run has replaced a key, or forgotten one
# What a run finds while a key is retired, each a list of packages for its last words:
strange=""    # here in a version that was never one of Elite's releases
others=""     # not a package of Elite's at all, and here the same way
waits=""      # still a package from before the key was replaced
unsure=""     # its repository gave nothing to hold it against
mustgo=""     # found to be nobody's release, and still to be replaced
# Where a run writes down what it found, until a run has ended well (only root can change it).
NOTED=/var/lib/elite/key-change
# Dino's seven modules: each is a package of this name, from its own repository on the same site.
MODULES="fedora-glass trayicons soundmix clipperino spawn wheelguard everbar"
# The same, and the names that one of them has besides. From its version 2.0.0 on, fedora-glass is called
# everglass: its repository has it under both names, and the old one only brings the new.
PACKAGES="$MODULES everglass"
# The name of a package's repository and of its copy of the key: the one it began with.
origin_of() { case "$1" in everglass) echo fedora-glass ;; *) echo "$1" ;; esac; }

say()  { printf '\033[1m%s\033[0m\n' "$*"; }
warn() { printf '\033[31m%s\033[0m\n' "$*" >&2; }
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
# GitHub Pages site (SoundMix's is SoundMix, Everbar's is Everbar); Clipperino's dnf folder is rpm/, the others' rpms/.
module_url() {
    site="$1" kind="$2"
    [ "$site" != soundmix ] || site=SoundMix
    [ "$site" != everbar ] || site=Everbar
    [ "$site" != fedora-glass ] || site="${glass:-fedora-glass}"
    [ "$kind" != rpm ] || [ "$1" = clipperino ] || kind=rpms
    echo "https://djshiye.github.io/$site/$kind"
}

# Everglass's repository on GitHub is being renamed from fedora-glass to everglass, and its address goes
# with it: one of the two answers, never both. This finds out which. What comes from there is checked
# against the same key either way. (No answer at all: the first one, and the package manager says why.)
glass=fedora-glass
find_glass() {
    for g in everglass fedora-glass everglass; do
        at="https://djshiye.github.io/$g/RPM-GPG-KEY-fedora-glass"
        if command -v curl >/dev/null 2>&1; then
            curl -fsL --proto '=https' --tlsv1.2 --max-time 20 -o /dev/null "$at" 2>/dev/null || continue
        else
            wget -q --https-only --timeout=20 --tries=1 -O /dev/null "$at" 2>/dev/null || continue
        fi
        glass="$g"
        return 0
    done
}

# Whether Everglass is here and only knows the address that no longer answers (it missed the version that
# brought the new one). It would get no more updates, and on Ubuntu "apt update" ends with an error.
glass_left_behind() {
    [ "$glass" = everglass ] || return 1
    case "$family" in
        fedora) set -- /etc/yum.repos.d/everglass.repo /etc/yum.repos.d/fedora-glass.repo ;;
        debian) set -- /etc/apt/sources.list.d/everglass.sources /etc/apt/sources.list.d/fedora-glass.sources ;;
        *) return 1 ;;      # (Arch: both_glass_servers)
    esac
    for f in "$@"; do
        [ -f "$f" ] && ! grep -Eiq '^Enabled[:=][[:space:]]*(no|0)[[:space:]]*$' "$f" || continue
        ! grep -Eq '^[^#]*https://djshiye\.github\.io/fedora-glass/' "$f" \
            || grep -Eq '^[^#]*https://djshiye\.github\.io/everglass/' "$f" || return 0
    done
    return 1
}

# Which of the module packages this PC has installed, for --remove.
installed_modules() {
    for m in $PACKAGES; do
        case "$family" in
            fedora) rpm -q "$m" >/dev/null 2>&1 || continue ;;
            debian) [ "$(dpkg-query -W -f='${db:Status-Status}' "$m" 2>/dev/null)" = installed ] || continue ;;
            arch)   pacman -Q "$m" >/dev/null 2>&1 || continue ;;
        esac
        printf '%s ' "$m"
    done
}

# The same, only Everglass under either of its names.
installed_glass() {
    for m in $(installed_modules); do
        [ "$(origin_of "$m")" != fedora-glass ] || printf '%s ' "$m"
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
# Everglass has both of its addresses in its block (GLASS_TOO, after the first): pacman takes the one that answers.
GLASS_TOO="Server = https://djshiye.github.io/everglass/arch"
add_pacman_block() {   # NAME SERVER
    if ! grep -qx "\[$1\]" /etc/pacman.conf; then
        {
            printf '\n[%s]\nSigLevel = Required DatabaseRequired\nServer = %s\n' "$1" "$2"
            [ "$1" != fedora-glass ] || echo "$GLASS_TOO"
            printf 'Server = file:///var/lib/elite/arch/%s\n' "$1"
        } | sudo tee -a /etc/pacman.conf >/dev/null
    fi
}

# This file becomes /etc/pacman.conf. The one from before this script is kept, once; then the new one takes its
# place in one step.
put_pacman_conf() {   # FILE
    [ -n "${backed_up:-}" ] || sudo cp -p /etc/pacman.conf /etc/pacman.conf.elite-backup
    backed_up=yes
    sudo sh -c 'f="$(readlink -f /etc/pacman.conf)" && cp -p "$f" "$f.elite-new" && cat "$1" > "$f.elite-new" \
        && mv -f "$f.elite-new" "$f"' sh "$1" || fail "/etc/pacman.conf could not be written."
}

# A block for Everglass from before (Elite's, or the one in Everglass's own guide) gets the new address too. One you
# changed stays. The Elite package does the same with each update.
both_glass_servers() {
    conf="$(mktemp)"
    awk -v too="$GLASS_TOO" '
        { line[NR] = $0 }
        END {
            for (i = 1; i <= NR; i++) {
                print line[i]
                if ((line[i-2] == "[fedora-glass]" || line[i-2] == "[everglass]") \
                    && line[i-1] == "SigLevel = Required DatabaseRequired" \
                    && line[i] == "Server = https://djshiye.github.io/fedora-glass/arch" \
                    && (line[i+1] !~ /^[ \t]*Server[ \t]*=/ || line[i+1] ~ "^Server = file:///var/lib/elite/arch/")) print too
            }
        }' /etc/pacman.conf > "$conf"
    [ "$(cat "$conf")" = "$(cat /etc/pacman.conf)" ] || put_pacman_conf "$conf"
    rm -f "$conf"
}

# The exact block add_pacman_block wrote goes (and the blank line before it); one you changed, or added a
# line to, stays.
drop_pacman_block() {   # NAME SERVER
    grep -qx "\[$1\]" /etc/pacman.conf || return 0
    conf="$(mktemp)"
    awk -v name="[$1]" -v server="Server = $2" -v too="$GLASS_TOO" '
        { line[NR] = $0 }
        END {
            for (i = 1; i <= NR; i++) {
                if (line[i] == name && line[i+1] == "SigLevel = Required DatabaseRequired" \
                    && line[i+2] == server) {
                    last = i + 2
                    if (line[last+1] == too) last++      # the second address of Everglass (Elite 0.9.2 had no such line)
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
        put_pacman_conf "$conf"
        say "Took the [$1] repository out of /etc/pacman.conf (a copy is in /etc/pacman.conf.elite-backup)."
    fi
    rm -f "$conf"
}

# The short name of a key: the last 16 characters of its fingerprint. dnf names its copies by it.
key_id() { printf %s "$1" | cut -c25-40; }
dnf_cache_of_yours() { echo "${XDG_CACHE_HOME:-$HOME/.cache}/libdnf5"; }

# Fedora. dnf keeps the keys it took in for a repository, and the package lists they signed, in that
# repository's cache folder ("dnf clean all" leaves the keys there). There are three sets of these
# folders: the system's, the Software app's (PackageKit), and yours, from when you looked for updates
# yourself. The folders of Elite's and the modules' repositories go, and the keys named go from every
# other repository's folder as well.
forget_dnf_lists() {   # KEY...
    ids=""
    for k in "$@"; do ids="$ids $(key_id "$k")"; done
    # Inside each cache folder, and by names that start with ./ : nothing outside it can be meant.
    # shellcheck disable=SC2016
    lists='for d in "$@"; do
            [ -n "$d" ] && cd "$d" 2>/dev/null || continue
            for n in elite liquid-glass '"$PACKAGES"'; do rm -rf ./"$n"-????????????????; done
            rm -rf ./elite-setup-*
            for id in '"$ids"'; do rm -f ./*/pubring/"$id".pub; done
        done'
    sudo sh -c "set -- /var/cache/libdnf5 /var/cache/PackageKit/*/metadata; $lists"
    sh -c "$lists" sh "$(dnf_cache_of_yours)"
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
        # The key that dnf took in with the first of these packages (and any before it).
        fedora)
            for k in $FPR $RETIRED; do sudo rpmkeys --delete "$k" >/dev/null 2>&1 || :; done
            # dnf's own copies of the key, and of the package lists it signed.
            # (As well as it goes: Elite is removed by now, and nothing below depends on it.)
            # shellcheck disable=SC2086
            forget_dnf_lists $FPR $RETIRED || : ;;
        arch)
            # On Arch this script (and the Elite package) added the repositories of Elite and its
            # modules to pacman.conf and trusted their key; no package takes them away. Left there,
            # the repositories' replaces= could offer to bring them back at a later pacman -Syu.
            # Only the exact blocks written are removed.
            drop_pacman_block elite "$SITE/arch"
            for m in $PACKAGES; do drop_pacman_block "$m" "$(module_url "$(origin_of "$m")" arch)"; done
            drop_pacman_block everglass "${GLASS_TOO#Server = }"      # (as a guide written after the move has it)
            # A repository that you changed stays, and needs the key.
            if ! grep -Eq '^[[:space:]]*Server[[:space:]]*=[[:space:]]*https://djshiye\.github\.io/' /etc/pacman.conf; then
                for k in $FPR $RETIRED; do sudo pacman-key --delete "$k" >/dev/null 2>&1 || :; done
            fi ;;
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

# The fingerprints of the keys in a key file, one to a line.
key_fprs() {   # FILE
    GNUPGHOME="$work" gpg --batch --with-colons --import-options show-only --import "$1" 2>/dev/null \
        | awk -F: '$1 == "pub" { want = 1; next } $1 == "fpr" && want { print $10; want = 0 }'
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
    [ "$(key_fprs "$key")" = "$FPR" ] || fail "the downloaded key is not Elite's signing key; nothing was installed."
    say "Key checked: $FPR"
}

# ---- when the signing key was replaced ------------------------------------------------------
# Elite's package and each module's brought a copy of the signing key of its own, and its repository
# is checked against that copy. One that is not exactly today's key (the key was replaced since) is
# replaced here, or the repository's new packages would be refused. Sets $moved when one was.
renew_key_files() {   # FOLDER BEFORE-THE-NAME AFTER-THE-NAME NAME...
    dir="$1" pre="$2" post="$3"
    shift 3
    for n in "$@"; do
        [ -f "$dir/$pre$n$post" ] && [ "$(key_fprs "$dir/$pre$n$post")" != "$FPR" ] || continue
        sudo install -m644 "$key" "$dir/$pre$n$post"
        moved=yes
    done
}

# Stops unless every key in $RETIRED is gone from where this system's package tools keep their keys.
# Nothing above is taken on trust: a step that was refused, or that failed without a word, shows here.
retired_gone() {
    for old in $RETIRED; do
        at=""
        case "$family" in
            fedora)
                keys="$(rpmkeys --list 2>/dev/null)" || fail "rpm's list of keys could not be read. Run this again."
                ! printf '%s\n' "$keys" | grep -qi "^$old " || at="rpm's list of keys"
                # shellcheck disable=SC2016
                seen="$(sudo sh -c 'for f in /var/cache/libdnf5/*/pubring/"$1".pub /var/cache/PackageKit/*/metadata/*/pubring/"$1".pub "$2"/*/pubring/"$1".pub; do
                        [ ! -e "$f" ] || echo "$f"; done; echo looked' sh "$(key_id "$old")" "$(dnf_cache_of_yours)")" \
                    || fail "dnf's copies of the keys could not be read. Run this again."
                case "$seen" in
                    looked) ;;
                    *looked) at="${at:-$(printf '%s\n' "$seen" | head -n 1)}" ;;
                    *) fail "dnf's copies of the keys could not be read. Run this again." ;;
                esac
                for n in elite fedora-glass spawn trayicons djshiye-clipperino wheelguard soundmix everbar; do
                    [ ! -f "/etc/pki/rpm-gpg/RPM-GPG-KEY-$n" ] || ! key_fprs "/etc/pki/rpm-gpg/RPM-GPG-KEY-$n" | grep -qx "$old" \
                        || at="/etc/pki/rpm-gpg/RPM-GPG-KEY-$n"
                done ;;
            debian)
                for n in elite $MODULES; do
                    [ ! -f "/usr/share/keyrings/$n.asc" ] || ! key_fprs "/usr/share/keyrings/$n.asc" | grep -qx "$old" \
                        || at="/usr/share/keyrings/$n.asc"
                done ;;
            arch)
                keys="$(sudo pacman-key --list-keys 2>/dev/null)" || fail "pacman's list of keys could not be read. Run this again."
                case "$keys" in *"$old"*) at="pacman's list of keys" ;; esac ;;
        esac
        [ -z "$at" ] || fail "this PC still trusts a key that Elite no longer uses ($old, in $at).
Run this again. If it stops here once more, see \"Stolen or lost key\" in docs/SIGNING.md."
    done
}

# Fedora: which of these packages a key in $RETIRED signed. (rpm keeps each package's signature.)
signed_by_retired() {   # PACKAGE...
    for p in "$@"; do
        sig="$(rpm -q --qf '%{RSAHEADER:pgpsig} %{DSAHEADER:pgpsig}' "$p" 2>/dev/null || :) $(rpm -q --qf '%{OPENPGP:pgpsig}' "$p" 2>/dev/null || :)"
        for old in $RETIRED; do
            case "$sig" in *"Key ID $(key_id "$old" | tr A-F a-f)"*) printf '%s ' "$p" ;; esac
        done
    done
}

# The whole version of a package on this PC, as its package tool prints it. Nothing when it is not here.
full_version() {   # PACKAGE
    case "$family" in
        fedora) fv="$(rpm -q --qf '%{EVR}' "$1" 2>/dev/null)" || return 0      # (its "is not installed" is no version)
                echo "$fv" ;;
        debian) [ "$(dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null)" != installed ] || dpkg-query -W -f='${Version}' "$1" ;;
        arch)   LC_ALL=C pacman -Q "$1" 2>/dev/null | cut -d' ' -f2 ;;
    esac
}

# The version this PC has of a package, as Dino numbers releases: "1.2.3", without the packaging's own
# count after it ("-1", "-1.fc45"). One with an epoch comes as "!…": no package of Elite's ever had
# one, and with one even a lower number counts as an update. Nothing when the package is not here.
version_here() {   # PACKAGE
    case "$family" in
        fedora) vh="$(rpm -q --qf '%{EPOCH}:%{VERSION}' "$1" 2>/dev/null)" || return 0
                case "$vh" in "(none):"*) echo "${vh#*:}" ;; *) echo "!$vh" ;; esac ;;
        debian) [ "$(dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null)" = installed ] || return 0
                vh="$(dpkg-query -W -f='${Version}' "$1")"
                case "$vh" in *:*) echo "!$vh" ;; *) echo "${vh%-*}" ;; esac ;;
        arch)   vh="$(LC_ALL=C pacman -Q "$1" 2>/dev/null | cut -d' ' -f2)"
                case "$vh" in "") ;; *:*) echo "!$vh" ;; *) echo "${vh%-*}" ;; esac ;;
    esac
}

# Whether version A counts as newer than B, by this system's own rules.
newer() {   # A B
    case "$family" in
        fedora) case "$1$2" in *[!A-Za-z0-9._+~^]*) return 0 ;; esac      # (no version of Elite's has other characters)
                [ "$(rpm --eval "%{lua:print(rpm.vercmp('$1', '$2'))}")" = 1 ] ;;
        debian) dpkg --compare-versions "$1" gt "$2" ;;
        arch)   [ "$(vercmp "$1" "$2")" = 1 ] ;;
    esac
}

# Whether that version of a package is above the last one Dino released under a retired key ($LAST).
above_last() {   # PACKAGE VERSION
    case "$2" in "!"*) return 0 ;; esac
    for al in $LAST; do
        [ "$(origin_of "${al%%=*}")" = "$(origin_of "$1")" ] || continue     # (either name, the same numbers)
        newer "$2" "${al#*=}"
        return
    done
    return 1
}

is_strange()   { case " $strange " in *" $1 "*) return 0 ;; esac; return 1; }
note_strange() { is_strange "$1" || strange="$strange $1"; }
must_go()      { case " $mustgo " in *" $1 "*) return 0 ;; esac; return 1; }
note_other()   { case " $others " in *" $1 "*) ;; *) others="$others $1" ;; esac; }

# Packages that are not Elite's at all, and that came from one of these repositories while a retired key
# was trusted. Fedora knows which key signed every package on this PC, so there it is exact. Ubuntu and
# Arch know no such thing, so there it is looked for only on a PC that still trusts a retired key
# ($trusts_old), before anything is changed: on Ubuntu a package named "elite-…" (all that Elite's
# repository may give besides Elite) whose version no other repository offers; on Arch a package that
# these repositories list and no other does. A run is not finished while one of them is here.
find_others() {
    case "$family" in
        fedora)
            for old in $RETIRED; do
                for fo in $({ rpm -qa --qf '%{NAME} %{RSAHEADER:pgpsig} %{DSAHEADER:pgpsig}\n' 2>/dev/null || :
                              rpm -qa --qf '%{NAME} %{OPENPGP:pgpsig}\n' 2>/dev/null || :; } \
                            | awk -v id="Key ID $(key_id "$old" | tr A-F a-f)" -v ours=" elite $PACKAGES " \
                                'index($0, id) && !index(ours, " " $1 " ") { print $1 }'); do
                    note_other "$fo"
                done
            done ;;
        debian)
            [ -n "$trusts_old" ] || return 0
            for fo in $(dpkg-query -W -f='${db:Status-Status} ${Package}\n' 'elite-*' 2>/dev/null | awk '$1 == "installed" { print $2 }'); do
                # The version that is installed, and where it can be had from: Elite's site, or nowhere any more.
                if ! apt-cache policy "$fo" 2>/dev/null | awk '
                        /^ \*\*\* / { on = 1; next }
                        /^     [^ ]/ { on = 0 }
                        on && /^        / && $2 != "/var/lib/dpkg/status" && $2 !~ /^https:\/\/djshiye\.github\.io\// { elsewhere = 1 }
                        END { exit !elsewhere }'; then
                    note_other "$fo"
                fi
            done ;;
        arch)
            [ -n "$trusts_old" ] || return 0
            lists="$(LC_ALL=C pacman -Sl 2>/dev/null || :)"
            for fo in $(printf '%s\n' "$lists" | awk -v ours=" elite $PACKAGES " \
                    'index(ours, " " $1 " ") && $4 ~ /^\[installed/ && !index(ours, " " $2 " ") { print $2 }'); do
                # (A name that a repository of your system has too is that repository's package, not theirs.)
                printf '%s\n' "$lists" | awk -v ours=" elite $PACKAGES " -v name="$fo" \
                    '$2 == name && !index(ours, " " $1 " ") { found = 1 } END { exit !found }' || note_other "$fo"
            done ;;
    esac
}

# Before anything is changed: is a package here that was never Elite's? That is one whose number is
# above the last that Dino released under a retired key, and
# - which that key signed (Fedora: rpm knows who signed each package), or
# - whose own copy of the key is not today's (Ubuntu: every package of Elite's brings its copy), or
# - which is here while pacman trusts that key and not yet today's (Arch knows no more; a PC that has
#   today's key already was moved by hand, and what it has may well be today's releases).
# The steps below would replace it without a word, because the new key's releases have higher numbers
# still. So it is looked for first, said at once, and written down ($NOTED) until a run has ended
# well: neither a run that stops half way nor the next one may lose it.
look_before() {
    trusts_old="" judged="" found=""
    # What an earlier run found, and has not finished with. (Read as root: the folder may be closed to you.)
    noted="$(sudo cat "$NOTED" 2>/dev/null || :)"
    while read -r kind name version; do
        case "$kind" in
            strange) note_strange "$name"
                     [ "$(full_version "$name")" != "$version" ] || must_go "$name" || mustgo="$mustgo $name" ;;
            other)   [ -z "$(full_version "$name")" ] || note_other "$name" ;;
        esac
    done <<EOF
$noted
EOF
    case "$family" in
        debian)
            for n in elite $MODULES; do
                for old in $RETIRED; do
                    [ ! -f "/usr/share/keyrings/$n.asc" ] || ! key_fprs "/usr/share/keyrings/$n.asc" | grep -qx "$old" \
                        || trusts_old=yes
                done
            done ;;
        arch)
            keys="$(sudo pacman-key --list-keys 2>/dev/null)" \
                || fail "pacman's list of keys could not be read. Nothing was changed."
            for old in $RETIRED; do
                case "$keys" in *"$old"*) trusts_old=yes ;; esac
            done
            case "$keys" in *"$FPR"*) ;; *) judged="$trusts_old" ;; esac ;;
    esac
    for lb in elite $PACKAGES; do
        was="$(version_here "$lb")"
        [ -n "$was" ] || continue
        case "$family" in
            fedora) [ -n "$(signed_by_retired "$lb")" ] || continue ;;
            # (Its own copy of the key is exactly today's: a package that today's key signed brought it.)
            debian) own="/usr/share/keyrings/$(origin_of "$lb").asc"
                    [ ! -f "$own" ] || [ "$(key_fprs "$own")" != "$FPR" ] || continue ;;
            arch)   [ -n "$judged" ] || continue ;;
        esac
        above_last "$lb" "$was" || continue
        line="strange $lb $(full_version "$lb")"
        case "
$noted
$found" in
            *"
$line
"*) ;;
            *) found="$found$line
" ;;
        esac
        note_strange "$lb"
        must_go "$lb" || mustgo="$mustgo $lb"
    done
    before="$others"
    find_others
    for lb in $others; do
        case " $before " in *" $lb "*) continue ;; esac
        found="${found}other $lb
"
    done
    if [ -n "$found" ]; then
        # shellcheck disable=SC2016
        printf '%s' "$found" | sudo sh -c 'mkdir -p "${1%/*}" && cat >> "$1"' sh "$NOTED" \
            || fail "what was found on this PC could not be written down. Nothing was changed."
    fi
    if [ -n "$strange" ]; then
        case "$found" in
            *"strange "*) lead="this PC has a version of$strange" ;;
            *)            lead="when this command ran before, it found a version of$strange on this PC" ;;
        esac
        warn "Careful: $lead that was never one of Elite's releases
(unless you built it yourself). This goes on and puts the right one in its place; read the last lines when it
is done. If it stops before then, see \"A PC that took a package from the old key\" in
https://github.com/$REPO/blob/main/docs/SIGNING.md"
    fi
    [ -z "$others" ] || warn "Careful: this PC has a package that is not Elite's, from one of Elite's repositories:$others
The last lines say what to do with it."
}

# Ubuntu: these packages, without the ones you hold back (apt stops when it is told to change one).
not_held() {   # PACKAGE...
    held=" $(apt-mark showhold 2>/dev/null | tr '\n' ' ') "
    for nh in "$@"; do
        case "$held" in *" $nh "*) ;; *) printf '%s ' "$nh" ;; esac
    done
}

# Once a key is retired, Elite and its modules have to be packages that today's key signed, and not
# only by their number. After the update above, each one is held against its repository once more:
# - not yet the package that the new key signed (its repository has no release of that key, or this
#   PC holds the package back): named in $waits, and the run does not count as finished. That is one
#   from before the key was replaced, and one that was found to be nobody's release ($mustgo);
# - newer than anything its repository offers: nobody with today's key made that one, and no update
#   would ever replace it. The repository's own takes its place, and $strange names it;
# - at the repository's newest version: fetched from there again, because a number can be copied.
#   (On Ubuntu and Arch that is each time this runs: they keep no record of who signed a package.)
# A package that you hold back at a version of the new key is yours to hold, and stays.
only_from_today() {   # PACKAGE...
    again=""
    case "$family" in
        fedora)
            # rpm knows who signed each installed package, so here it is exact, and only what a retired
            # key signed is fetched again: first whatever the repository offers in its place, then
            # the very same version.
            olds="$(signed_by_retired "$@")"
            [ -n "$olds" ] || return 0
            # shellcheck disable=SC2086
            sudo dnf distro-sync -y $olds || :
            # shellcheck disable=SC2086
            olds2="$(signed_by_retired $olds)"
            # shellcheck disable=SC2086
            [ -z "$olds2" ] || sudo dnf reinstall -y $olds2 || :
            for p in $olds; do
                if [ -n "$(signed_by_retired "$p")" ]; then waits="$waits $p"; else note_strange "$p"; fi
            done ;;
        debian)
            held=" $(apt-mark showhold 2>/dev/null | tr '\n' ' ') "
            for p in "$@"; do
                have="$(dpkg-query -W -f='${Version}' "$p")"
                best="$(apt-cache madison "$p" | awk -F'|' '$3 ~ /https:\/\/djshiye\.github\.io\/|mirror\+file:\/usr\/share\/fedora-glass\/apt\// { gsub(/ /, "", $2); print $2; exit }')"
                if [ -z "$best" ]; then
                    if above_last "$p" "$(version_here "$p")" && ! must_go "$p"; then unsure="$unsure $p"; else waits="$waits $p"; fi
                elif dpkg --compare-versions "$have" lt "$best"; then
                    if must_go "$p" || ! above_last "$p" "$(version_here "$p")"; then waits="$waits $p"; fi
                else
                    if dpkg --compare-versions "$have" gt "$best"; then
                        note_strange "$p"
                        must_go "$p" || mustgo="$mustgo $p"
                    fi
                    case "$held" in
                        *" $p "*) ! must_go "$p" || waits="$waits $p" ;;
                        *) again="$again $p=$best" ;;
                    esac
                fi
            done
            # shellcheck disable=SC2086
            if [ -n "$again" ] && ! sudo apt-get install -y --reinstall --allow-downgrades $again; then
                for p in $again; do unsure="$unsure ${p%%=*}"; done
            fi ;;
        arch)
            for p in "$@"; do
                have="$(LC_ALL=C pacman -Q "$p" | cut -d' ' -f2)"
                best="$(LC_ALL=C pacman -Si "$(origin_of "$p")/$p" 2>/dev/null | awk '$1 == "Version" { print $3 }')"
                if [ -z "$best" ]; then
                    if above_last "$p" "$(version_here "$p")" && ! must_go "$p"; then unsure="$unsure $p"; else waits="$waits $p"; fi
                    continue
                fi
                case "$(vercmp "$have" "$best")" in
                    -*) if must_go "$p" || ! above_last "$p" "$(version_here "$p")"; then waits="$waits $p"; fi
                        continue ;;
                    0) ;;
                    *) note_strange "$p" ;;
                esac
                again="$again $(origin_of "$p")/$p"
            done
            # shellcheck disable=SC2086
            if [ -n "$again" ] && ! sudo pacman -S $again; then
                for p in $again; do unsure="$unsure ${p##*/}"; done
            fi ;;
    esac
}

# The last words of a run while a key is retired. A run that left something behind ends here, with
# status 1, and was never called done. What was written down is kept until a run has ended well.
last_words() {
    [ -n "$RETIRED" ] || return 0
    [ -z "$strange" ] || warn "Careful: a version of$strange was on this PC that was never one of Elite's releases.
If you did not build it yourself, whoever holds the key that Elite no longer uses made it, and it has run here
with full rights. Putting the right package in its place undoes nothing the other one did. What to do:
\"A PC that took a package from the old key\" in https://github.com/$REPO/blob/main/docs/SIGNING.md"
    case "$family" in fedora) off="dnf remove" ;; debian) off="apt-get purge" ;; *) off="pacman -R" ;; esac
    [ -z "$others" ] || warn "Also on this PC, and not a package of Elite's:$others
It came from one of Elite's repositories while the old key was trusted, and this is not finished while it is
here. Take it off, then run this again:
  sudo $off$others
The same part of the guide is for you."
    [ -z "$waits" ] || warn "Not finished:$waits is not yet the package that the new key signed. Its repository has
no release of the new key yet, or this PC holds that package back. It gets no updates like this. Run this
again later, or after you let go of the hold."
    [ -z "$unsure" ] || warn "Not checked:$unsure. It could not be held against its repository: that gave no list,
or the step that fetches the package again did not go through. Run this again."
    if [ -z "$waits$unsure$others" ]; then
        # Said, and nothing is left behind: what was written down can go.
        [ ! -e "$NOTED" ] || sudo rm -f "$NOTED" || :
        return 0
    fi
    exit 1
}

# Installs Elite and, with it, the seven module packages it depends on. The module repositories
# are not on this PC yet, so each system is told about them for this one install; each module
# package then brings its own repository file, source or pacman block, and nothing is left behind.
install_elite() {   # "repo": from Elite's repository, or the path of a package built here
    target="$1"
    from="$1"
    taken=""      # "elite" when Elite comes from its repository, nothing when it was built here
    [ "$from" != repo ] || taken=elite
    # Your password once, before anything changes: no step below goes on after one that was refused.
    # (By a command: "sudo -v" asks for a password even where the commands themselves need none.)
    sudo true || fail "Your password is needed to install Elite. Nothing was changed."
    [ -z "$RETIRED" ] || look_before
    find_glass
    case "$family" in
        fedora)
            renew_key_files /etc/pki/rpm-gpg RPM-GPG-KEY- "" elite fedora-glass spawn trayicons djshiye-clipperino wheelguard soundmix everbar
            if [ -n "$RETIRED" ]; then
                # A key from before goes from rpm's own list…
                keys="$(rpmkeys --list 2>/dev/null)" || fail "rpm's list of keys could not be read. Nothing was installed."
                for old in $RETIRED; do
                    printf '%s\n' "$keys" | grep -qi "^$old " || continue
                    sudo rpmkeys --delete "$old" >/dev/null \
                        || fail "a key that Elite no longer uses could not be removed. Nothing was installed; run this again."
                    moved=yes
                done
                # …and from dnf's. (Each time, not only the first: that run may have stopped half way.)
                # shellcheck disable=SC2086
                forget_dnf_lists $RETIRED
                retired_gone
            fi
            sudo install -Dm644 "$key" /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
            sudo rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
            # One temporary repository for each module, for this command only (dnf's --repofrompath),
            # checked against the same key, and offering only the module it is for (under each of its names).
            set --
            for m in $MODULES; do
                r="elite-setup-$m"
                names="$m"
                for n in $PACKAGES; do
                    [ "$n" = "$m" ] || [ "$(origin_of "$n")" != "$m" ] || names="$names,$n"
                done
                set -- "$@" "--repofrompath=$r,$(module_url "$m" rpm)/" "--setopt=$r.gpgcheck=1" "--setopt=$r.repo_gpgcheck=1" \
                    "--setopt=$r.gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite" "--setopt=$r.includepkgs=$names"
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
            sudo dnf install -y --best --refresh "$@" "$target"
            # Everglass's next version brings its new address. (The setup repositories have it.)
            if glass_left_behind; then
                # shellcheck disable=SC2046
                sudo dnf upgrade -y "$@" $(installed_glass) || :
            fi
            # Built here, and an Elite that a retired key signed is still in its place (dnf leaves a
            # package of the same or a higher number alone): the one built here takes it.
            if [ "$from" != repo ] && [ -n "$RETIRED" ] && [ -n "$(signed_by_retired elite)" ]; then
                sudo dnf reinstall -y "$target" || sudo dnf downgrade -y "$target"
            fi
            # After a change of key, the modules too: their packages bring the new key's copy. (Each
            # time, not only the first: that run may have stopped half way.)
            # shellcheck disable=SC2046
            [ -z "$RETIRED$moved" ] || sudo dnf upgrade -y --refresh $taken $(installed_modules) ;;
        debian)
            # shellcheck disable=SC2086
            renew_key_files /usr/share/keyrings "" .asc elite $MODULES
            # The package lists that the key before signed: apt goes on using its old list of a
            # repository whenever it can't check the new one.
            [ -z "$RETIRED$moved" ] || sudo sh -c 'rm -f /var/lib/apt/lists/djshiye.github.io_* /var/lib/apt/lists/_usr_share_fedora-glass_apt_*'
            retired_gone
            sudo install -Dm644 "$key" /usr/share/keyrings/elite.asc
            # A temporary source for this install only: Elite's and each module's repository, all
            # signed with Elite's key. The packages bring their own sources (and Elite's pin). A
            # repository this PC has already is left out: apt refuses the same one twice with two keys.
            setup=/etc/apt/sources.list.d/elite-setup.sources
            # And a temporary pin. A module that was here before Elite pins everything else on this site
            # away from apt, Elite and the other modules too. (zz: your own pins for them come first.)
            setup_pin=/etc/apt/preferences.d/zz-elite-setup.pref
            trap 'sudo rm -f "$setup" "$setup_pin"; rm -rf "$work"' EXIT
            printf 'Package: elite %s\nPin: origin "djshiye.github.io"\nPin-Priority: 500\n' "$PACKAGES" \
                | sudo tee "$setup_pin" >/dev/null
            {
                if [ "$target" = repo ] && ! apt_has "$SITE/$apt_dir"; then
                    printf 'Types: deb\nURIs: %s/%s\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n\n' "$SITE" "$apt_dir"
                fi
                for m in $MODULES; do
                    ! apt_has "$(module_url "$m" apt)" || continue
                    printf 'Types: deb\nURIs: %s/\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n\n' "$(module_url "$m" apt)"
                done
                # (apt/ has it under its old name only, deb/ under the new one.)
                if glass_left_behind; then
                    printf 'Types: deb\nURIs: https://djshiye.github.io/everglass/deb/\nSuites: ./\nSigned-By: /usr/share/keyrings/elite.asc\n\n'
                fi
            } | sudo tee "$setup" >/dev/null
            say "Installing Elite and its modules…"
            if glass_left_behind; then
                # apt ends with an error for the address that is gone, and has read all the others. Everglass's next
                # version brings the new address, so it comes first.
                sudo apt-get update || say "(The address that failed is Everglass's old one. This puts it right.)"
                # shellcheck disable=SC2046
                sudo apt-get install -y --only-upgrade $(installed_glass)
            fi
            sudo apt-get update
            # Elite 0.1 had Wheelguard's autostart file. dpkg counts it as Elite's until the new Elite is set up, and
            # Wheelguard's package takes files over only from an Elite below 1.0, so it would stop here. It brings its own.
            had="$(dpkg-query -W -f='${db:Status-Status} ${Version}' elite 2>/dev/null)" || had=""
            case "$had" in
                "installed "*) ! dpkg --compare-versions "${had#installed }" lt 0.2.0~ \
                                   || sudo rm -f /etc/xdg/autostart/io.github.djshiye.Wheelguard.desktop ;;
            esac
            if [ "$target" = repo ]; then
                sudo apt-get install -y elite
            elif [ -n "$RETIRED" ]; then
                # Built here: it takes the place of an Elite of the same or a higher number, too.
                sudo apt-get install -y --reinstall --allow-downgrades "$target"
            elif [ "$(dpkg-query -W -f='${db:Status-Status} ${Version}' elite 2>/dev/null)" = "installed $(dpkg-deb -f "$target" Version)" ]; then
                # Built here, with the number of the one that is installed: apt can call that a downgrade.
                sudo apt-get install -y --allow-downgrades "$target"
            else
                sudo apt-get install -y "$target"
            fi
            if [ -n "$RETIRED$moved" ]; then
                # The packages have brought their own sources by now, so the temporary one goes first:
                # apt reads none of its lists while one repository is named twice with two key files.
                sudo rm -f "$setup"
                sudo apt-get update
                # After a change of key, the modules too: their packages bring the new key's copy. (One
                # that you hold back is left alone here, and named at the end.)
                # shellcheck disable=SC2046
                sudo apt-get install -y --only-upgrade $(not_held $taken $(installed_modules))
            fi ;;
        arch)
            if [ -n "$RETIRED" ]; then
                keys="$(sudo pacman-key --list-keys 2>/dev/null)" \
                    || fail "pacman's list of keys could not be read. Nothing was installed."
                # What the key before signed and this PC kept: the package lists, Elite's own copies of
                # them, and the packages pacman has downloaded. (Each time, not only the first: that run
                # may have stopped half way.)
                for n in elite $PACKAGES; do
                    # shellcheck disable=SC2016
                    sudo sh -c 'rm -f "/var/lib/pacman/sync/$1.db" "/var/lib/pacman/sync/$1.db.sig" /var/cache/pacman/pkg/"$1"-[0-9]*.pkg.tar*' sh "$n"
                done
                # (And a downloaded package of any other name that begins with "elite-": Elite's
                # repository is where such a one would have come from.)
                sudo sh -c 'rm -f /var/cache/pacman/pkg/elite-*.pkg.tar*'
                sudo rm -rf /var/lib/elite/arch
                for old in $RETIRED; do
                    case "$keys" in *"$old"*) ;; *) continue ;; esac
                    sudo pacman-key --delete "$old" >/dev/null 2>&1 \
                        || fail "a key that Elite no longer uses could not be removed. Nothing was installed; run this again."
                    moved=yes
                done
                retired_gone
            fi
            sudo pacman-key --add "$key"
            sudo pacman-key --lsign-key "$FPR"
            add_pacman_block elite "$SITE/arch"      # built here too: later updates come from there
            both_glass_servers
            for m in $MODULES; do
                [ "$m" != fedora-glass ] || { add_pacman_block "$m" https://djshiye.github.io/fedora-glass/arch; continue; }
                add_pacman_block "$m" "$(module_url "$m" arch)"
            done
            say "Installing Elite and its modules (pacman upgrades the rest of your system with it, as Arch requires)…"
            if [ "$target" = repo ]; then
                sudo pacman -Syu --needed elite
            else
                # shellcheck disable=SC2086
                sudo pacman -Syu --needed $MODULES
                # (With a key retired, the one built here takes the place of an Elite of the same number, too.)
                if [ -n "$RETIRED" ]; then sudo pacman -U "$target"; else sudo pacman -U --needed "$target"; fi
            fi ;;
    esac
    if [ -n "$RETIRED" ]; then
        retired_gone
        # Held against the repositories: the modules, and Elite unless it was built here. (Fedora knows
        # who signed a package, so there Elite is looked at in any case.)
        ours="$(installed_modules)"
        [ -z "$taken" ] && [ "$family" != fedora ] || ours="elite $ours"
        # shellcheck disable=SC2086
        only_from_today $ours
        # What is not Elite's at all: looked for once more, and named for as long as it is here.
        find_others
        still=""
        for o in $others; do
            [ -z "$(full_version "$o")" ] || still="$still $o"
        done
        others="$still"
    fi
    [ -z "$moved" ] || say "Elite's signing key was replaced. This PC now trusts the new key only: $FPR"
    [ -n "$waits$unsure$others" ] || say "Elite is installed. Log out and back in: your extensions and settings will be ready."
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
    last_words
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
[ -n "$waits$unsure$others" ] || say "Updates come with your normal system update."
last_words
