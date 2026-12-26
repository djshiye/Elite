#!/bin/sh
# Arch: keeps the last good package lists of Elite's repository and its modules' repositories, so that
# one of them being away doesn't stop "pacman -Syu".
#
# pacman gives up on the whole upgrade when it can't get the list of any one repository. So each block Elite
# writes in /etc/pacman.conf has a second server: this PC's own copy of that list, in /var/lib/elite/arch.
# While the site is away, pacman says so, uses the copy and goes on with the rest of your system.
# The copies are signed lists like the ones on the site, and pacman checks their signature the same way.
#
# A repository that was only just added to pacman.conf has no list at all, and until the next "pacman -Syu" pacman
# then refuses to install or remove anything ("could not find database"). So its list is fetched here, and put in
# place only once its signature is one that pacman's own keyring trusts.
#
# pacman runs this after every transaction (elite-keep-repo-lists.hook), as root.
set -eu
umask 022
sync=/var/lib/pacman/sync
keep=/var/lib/elite/arch
conf=/etc/pacman.conf

first_list() {   # NAME: its list from its site, when pacman has none. Its first Server line is the site.
    url="$(awk -v b="[$1]" '$0 == b { on = 1; next } /^\[/ { on = 0 }
        on && /^Server = https:\/\/djshiye\.github\.io\/[A-Za-z-]+\/arch$/ { print $3; exit }' "$conf")"
    [ -n "$url" ] || return 0
    got="$(mktemp -d)" || return 0
    if curl -fsSLR --proto '=https' --connect-timeout 10 --max-time 30 -o "$got/db" "$url/$1.db" 2>/dev/null \
       && curl -fsSLR --proto '=https' --connect-timeout 10 --max-time 30 -o "$got/db.sig" "$url/$1.db.sig" 2>/dev/null \
       && pacman-key --verify "$got/db.sig" "$got/db" >/dev/null 2>&1; then
        install -pm644 "$got/db.sig" "$sync/$1.db.sig" && install -pm644 "$got/db" "$sync/$1.db" || rm -f "$sync/$1.db" "$sync/$1.db.sig"
    else
        echo "Elite: the package list of $1 could not be fetched. Update your system once more (pacman -Syu) before you install or remove anything."
    fi
    rm -rf "$got"
}

for m in elite fedora-glass trayicons soundmix clipperino spawn wheelguard everbar; do
    grep -qxF "Server = file://$keep/$m" "$conf" 2>/dev/null || continue
    [ -f "$sync/$m.db" ] || first_list "$m"
    [ -f "$sync/$m.db" ] && [ -f "$sync/$m.db.sig" ] || continue
    # The list and its signature change together: in a new folder, which then takes the place of the old one.
    new="$keep/.$m.new"
    rm -rf "$new"
    mkdir -p "$new"
    cp "$sync/$m.db" "$sync/$m.db.sig" "$new/"
    # No date (1970). pacman asks each server only for a list newer than its own; without a date it always
    # takes this one, and always asks the site for the newest again afterwards.
    touch -d @0 "$new/$m.db" "$new/$m.db.sig"
    chmod 644 "$new/$m.db" "$new/$m.db.sig"
    rm -rf "${keep:?}/$m"
    mv -T "$new" "$keep/$m"
done
