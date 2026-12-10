#!/bin/sh
# After installing the package in CI: proves the package's settings work end to end. The
# distro's own trigger must have compiled the schemas with Elite's override, so GSettings
# reads Dino's values as the defaults, and every extension must be in place.
set -eu
test -x /usr/bin/elite
test -x /usr/lib/elite/elite-hooks
test -f /etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop
n=0
for d in /usr/share/gnome-shell/extensions/*/; do
    test -f "$d/metadata.json" && n=$((n+1))
done
echo "extensions installed: $n"
[ "$n" -ge 8 ]
# Every typelib an installed extension imports (gi://Name) must be present: Spawn needs GMenu.
for ns in $(grep -rhoE "gi://[A-Za-z0-9]+" /usr/share/gnome-shell/extensions/ | sort -u | cut -d/ -f3); do
    case "$ns" in Meta|Shell|St|Clutter|Cogl|Mtk|Gvc|Mtk*) continue ;; esac  # gnome-shell's private ones
    ls /usr/lib*/girepository-1.0/"$ns"-*.typelib /usr/lib/*/girepository-1.0/"$ns"-*.typelib >/dev/null 2>&1 \
        || ls /usr/lib*/gnome-shell/"$ns"-*.typelib /usr/lib/*/gnome-shell/"$ns"-*.typelib /usr/lib*/mutter-*/"$ns"-*.typelib /usr/lib/*/mutter-*/"$ns"-*.typelib >/dev/null 2>&1 \
        || { echo "missing typelib for gi://$ns" >&2; exit 1; }
done
echo "ok: every gi:// import has its typelib"
# Every PySide6 module the installed Python code imports must load (Wheelguard needs QtDBus).
if command -v rpm >/dev/null 2>&1 && rpm -q elite >/dev/null 2>&1; then files="$(rpm -ql elite)"
elif command -v dpkg >/dev/null 2>&1 && dpkg -s elite >/dev/null 2>&1; then files="$(dpkg -L elite)"
else files="$(pacman -Qlq elite)"; fi
mods="$(echo "$files" | grep -E '\.py$' | xargs grep -hoE 'PySide6\.Qt[A-Za-z0-9]+' 2>/dev/null | sort -u)"
for m in $mods; do
    QT_QPA_PLATFORM=offscreen python3 -c "import $m" || { echo "cannot import $m" >&2; exit 1; }
done
echo "ok: PySide6 modules load:" $mods
check() {   # schema key expected
    got="$(GSETTINGS_BACKEND=memory gsettings get "$1" "$2")"
    [ "$got" = "$3" ] || { echo "$1 $2: expected $3, got $got" >&2; exit 1; }
    echo "ok: $1 $2 = $got"
}
check org.gnome.shell.extensions.dash-to-panel panel-sizes "'{\"SAM-H1AK500000\":44,\"DP-2\":44,\"DP-1\":44}'"
check org.gnome.shell.extensions.spawn pinned-apps-display "'List'"
check org.gnome.shell.extensions.trayicons icon-size 18
check org.gnome.shell.extensions.just-perfection support-notifier-type 0
check org.gnome.shell.extensions.deja-window show-indicator false
