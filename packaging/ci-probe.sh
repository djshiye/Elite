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
# The files Elite installed, from the package manager.
if command -v rpm >/dev/null 2>&1 && rpm -q elite >/dev/null 2>&1; then files="$(rpm -ql elite)"
elif command -v dpkg >/dev/null 2>&1 && dpkg -s elite >/dev/null 2>&1; then files="$(dpkg -L elite)"
else files="$(pacman -Qlq elite)"; fi
# Where updates come from: the signed repository and the key it is checked against.
if command -v rpm >/dev/null 2>&1 && rpm -q elite >/dev/null 2>&1; then
    grep -qx 'gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite' /etc/yum.repos.d/elite.repo
    test -s /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
elif command -v dpkg >/dev/null 2>&1 && dpkg -s elite >/dev/null 2>&1; then
    grep -qx 'Signed-By: /usr/share/keyrings/elite.asc' /etc/apt/sources.list.d/elite.sources
    test -f /etc/apt/preferences.d/elite.pref
    test -s /usr/share/keyrings/elite.asc
fi
echo "ok: the signed update source is in place"
# Every typelib Elite's own extensions import (gi://Name) must be present: Spawn needs GMenu.
# Only Elite's extensions: the system's own ones may import optional typelibs.
has_typelib() {
    for f in /usr/lib*/girepository-1.0/"$1"-*.typelib /usr/lib/*/girepository-1.0/"$1"-*.typelib \
             /usr/lib*/gnome-shell/"$1"-*.typelib /usr/lib/*/gnome-shell/"$1"-*.typelib \
             /usr/lib*/mutter-*/"$1"-*.typelib /usr/lib/*/mutter-*/"$1"-*.typelib; do
        [ -e "$f" ] && return 0
    done
    return 1
}
ext_js="$(echo "$files" | grep -E '^/usr/share/gnome-shell/extensions/.+\.js$' || :)"
for ns in $(echo "$ext_js" | xargs grep -hoE "gi://[A-Za-z0-9]+" 2>/dev/null | sort -u | cut -d/ -f3); do
    case "$ns" in Meta|Shell|St|Clutter|Cogl|Mtk|Gvc) continue ;; esac  # gnome-shell's private ones
    has_typelib "$ns" || { echo "missing typelib for gi://$ns" >&2; exit 1; }
done
echo "ok: every gi:// import has its typelib"
# Every PySide6 module the installed Python code imports must load (Wheelguard needs QtDBus).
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
check org.gnome.shell.extensions.dash-to-panel panel-sizes "'{\"0\":44,\"1\":44,\"2\":44,\"3\":44,\"4\":44,\"5\":44}'"
check org.gnome.shell.extensions.dash-to-panel panel-size 44
check org.gnome.shell.extensions.dash-to-panel panel-position "'BOTTOM'"
check org.gnome.shell.extensions.spawn pinned-apps-display "'List'"
check org.gnome.shell.extensions.trayicons icon-size 18
check org.gnome.shell.extensions.just-perfection support-notifier-type 0
check org.gnome.shell.extensions.deja-window show-indicator false
# SoundMix (GNOME 51 packages only): its popup shortcut moved off Clipperino's, both programs run
# and find every library they link, and the QML modules the mixer window imports are installed.
if [ -d /usr/share/gnome-shell/extensions/soundmix@djshiye.github.io ]; then
    check org.gnome.shell.extensions.soundmix toggle-popup "['<Super><Shift>a']"
    check org.gnome.shell.extensions.clipperino toggle-history "['<Super><Shift>v']"
    /usr/bin/soundmixd --version
    for b in /usr/bin/soundmixd /usr/bin/soundmix-mixer; do
        if ldd "$b" | grep -q 'not found'; then ldd "$b" >&2; echo "$b: missing libraries" >&2; exit 1; fi
    done
    for m in QtCore QtQuick QtQuick/Layouts QtQuick/Window QtQml/WorkerScript; do
        found=no
        for q in /usr/lib*/qt6/qml/"$m"/qmldir /usr/lib/*/qt6/qml/"$m"/qmldir; do
            [ -f "$q" ] && found=yes
        done
        [ "$found" = yes ] || { echo "SoundMix's mixer needs the QML module $m" >&2; exit 1; }
    done
    test -f /usr/share/dbus-1/services/io.github.djshiye.SoundMix.service
    test -f /usr/lib/systemd/user/soundmixd.service
    echo "ok: SoundMix's engine, mixer and their QML modules are in place"
fi
