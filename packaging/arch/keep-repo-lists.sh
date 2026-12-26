#!/bin/sh
# Arch: keeps the last good package lists of Elite's repository and its modules' repositories, so that
# one of them being away doesn't stop "pacman -Syu".
#
# pacman gives up on the whole upgrade when it can't get the list of any one repository. So each block Elite
# writes in /etc/pacman.conf has a second server: this PC's own copy of that list, in /var/lib/elite/arch.
# While the site is away, pacman says so, uses the copy and goes on with the rest of your system.
# The copies are signed lists like the ones on the site, and pacman checks their signature the same way.
#
# pacman runs this after every transaction (elite-keep-repo-lists.hook), as root.
set -eu
umask 022
sync=/var/lib/pacman/sync
keep=/var/lib/elite/arch
for m in elite fedora-glass trayicons soundmix clipperino spawn wheelguard everbar; do
    grep -qxF "Server = file://$keep/$m" /etc/pacman.conf 2>/dev/null || continue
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
