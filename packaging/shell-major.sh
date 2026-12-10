#!/bin/sh
# Prints the GNOME Shell major version that the package is being built for (50, 51...).
# Some modules ship one build per GNOME version (Extension List), so a package is made for
# one major and depends on it. Set ELITE_SHELL to choose it yourself; otherwise this asks
# the build system's own package manager what gnome-shell it has or would install.
set -eu
if [ -n "${ELITE_SHELL:-}" ]; then v="$ELITE_SHELL"
elif command -v rpm >/dev/null 2>&1 && rpm -q gnome-shell >/dev/null 2>&1; then
    v="$(rpm -q --qf '%{VERSION}' gnome-shell)"
elif command -v dnf >/dev/null 2>&1; then
    v="$(dnf -q repoquery --latest-limit=1 --qf '%{version}\n' gnome-shell 2>/dev/null | head -1)"
elif command -v dpkg-query >/dev/null 2>&1 && [ "$(dpkg-query -W -f='${db:Status-Status}' gnome-shell 2>/dev/null)" = installed ]; then
    v="$(dpkg-query -W -f='${Version}' gnome-shell)"
elif command -v apt-cache >/dev/null 2>&1; then
    v="$(apt-cache policy gnome-shell | sed -n 's/^ *Candidate: *//p')"
elif command -v pacman >/dev/null 2>&1 && pacman -Q gnome-shell >/dev/null 2>&1; then
    v="$(pacman -Q gnome-shell | cut -d' ' -f2)"
elif command -v pacman >/dev/null 2>&1; then
    v="$(pacman -Si gnome-shell | sed -n 's/^Version *: *//p' | head -1)"
else v=""
fi
v="${v#*:}"          # drop a Debian epoch
major="${v%%[!0-9]*}"
case "$major" in ''|*[!0-9]*) echo "cannot tell the GNOME Shell version; set ELITE_SHELL" >&2; exit 1 ;; esac
[ "$major" -ge 46 ] || { echo "GNOME Shell $major is too old for Elite" >&2; exit 1; }
echo "$major"
