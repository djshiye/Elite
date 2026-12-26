#!/bin/sh
# After installing the package in CI: proves what the Elite package itself ships and how it
# fits with the module packages it depends on. Elite is a harness: it ships no extension, and its
# package depends on Dino's six modules (each its own package). CI installs stand-ins for those
# six (packaging/ci-module-stubs.sh), which carry the schema of each, so the distro's own trigger
# must have compiled the schemas with Elite's override and GSettings must read Dino's values as
# the defaults.
set -eu
test -x /usr/bin/elite
test -f /usr/share/elite/registry.json
test -f /etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop
# GNOME skips a login entry that names any phase but "Application" (gsm_app_new in gnome-session), so
# `elite setup` would never run: that is how Elite 0.1.0 to 0.2.1 lost people's taskbar.
if grep '^X-GNOME-Autostart-Phase=' /etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop | grep -vx 'X-GNOME-Autostart-Phase=Application'; then
    echo "GNOME would skip Elite's login setup" >&2; exit 1
fi
echo "ok: GNOME runs Elite's login setup"
# The files Elite installed, from the package manager.
if command -v rpm >/dev/null 2>&1 && rpm -q elite >/dev/null 2>&1; then
    files="$(rpm -ql elite)"
    deps="$(rpm -q --requires elite)"
elif command -v dpkg >/dev/null 2>&1 && dpkg -s elite >/dev/null 2>&1; then
    files="$(dpkg -L elite)"
    deps="$(dpkg-query -W -f='${Depends}' elite | tr ',' '\n' | sed 's/^ *//')"
else
    files="$(pacman -Qlq elite)"
    deps="$(pacman -Qi elite | sed -n 's/^Depends On *: *//p' | tr -s ' ' '\n')"
fi
# Elite ships no module: no extension, no module program, system file or hook.
helper=/usr/libexec/elite-module-version      # Elite's own (undoing a module's update), and the only thing there
if echo "$files" | grep -vxE "$helper|/usr/libexec/?" | grep -E '^/usr/share/gnome-shell/|^/usr/libexec/|^/usr/lib/udev/|^/etc/udev/|^/usr/lib/elite/|\.gschema\.xml$'; then
    echo "the Elite package must not ship a module's files" >&2; exit 1
fi
echo "ok: the Elite package ships no module"
# That one runs as root: nobody else may change it, polkit asks for the password, and it does nothing but its job.
[ "$(stat -c '%U:%G %a' "$helper")" = "root:root 755" ] || { stat "$helper" >&2; exit 1; }
[ "$(stat -c '%U:%G %a' /usr/share/elite/lib/elite/moduleversion.py)" = "root:root 644" ]
# (__pycache__ too: what lies there is what runs.)
if find "$helper" /usr/share/elite ! -type l \( ! -user root -o -perm /022 \) | grep .; then
    echo "others than root can change what the step that runs as root loads" >&2; exit 1
fi
[ "$(grep -c ">$helper</annotate>" /usr/share/polkit-1/actions/io.github.djshiye.Elite.policy)" = 6 ]
test -x /usr/bin/pkexec
if answer="$("$helper" bash back 1.1-1 1.0-1)"; then echo "$helper took on a package that isn't Elite's" >&2; exit 1; fi
echo "$answer" | grep -q '"code": "refused"' || { echo "$helper said: $answer" >&2; exit 1; }
echo "ok: the step that runs as root is root's own, and refuses what isn't its job"
# It depends on each of Dino's six modules, by their package name and an oldest version (never a newest one), and
# on no other module.
for m in fedora-glass trayicons soundmix clipperino spawn wheelguard; do
    if [ "$(echo "$deps" | grep -cE "^$m([^a-z0-9-]|\$)")" != 1 ] \
       || ! echo "$deps" | grep -qxE "$m( >= |>=| \(>= )[0-9.]+\)?"; then
        echo "elite does not depend on $m from some version on" >&2; exit 1
    fi
    test -f "/usr/share/elite-ci/$m"   # the package manager installed the stand-in for it with Elite
done
for m in dash-to-panel just-perfection extension-list deja-window; do
    if echo "$deps" | grep -q "$m"; then echo "elite must not depend on $m" >&2; exit 1; fi
done
echo "ok: elite depends on all six module packages"
# Where updates come from: the signed repository and the key it is checked against.
if command -v rpm >/dev/null 2>&1 && rpm -q elite >/dev/null 2>&1; then
    grep -qx 'gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-elite' /etc/yum.repos.d/elite.repo
    test -s /etc/pki/rpm-gpg/RPM-GPG-KEY-elite
    # Everbar's repository, for the next Elite.
    grep -qx 'includepkgs=everbar' /etc/yum.repos.d/elite-modules.repo
elif command -v dpkg >/dev/null 2>&1 && dpkg -s elite >/dev/null 2>&1; then
    grep -qx 'Signed-By: /usr/share/keyrings/elite.asc' /etc/apt/sources.list.d/elite.sources
    test -f /etc/apt/preferences.d/elite.pref
    test -s /usr/share/keyrings/elite.asc
    grep -qx 'URIs: https://djshiye.github.io/Everbar/apt/' /etc/apt/sources.list.d/elite-modules.sources
fi
echo "ok: the signed update source is in place"
# Every PySide6 module the installed Python code imports must load.
mods="$(echo "$files" | grep -E '\.py$' | xargs grep -hoE 'PySide6\.Qt[A-Za-z0-9]+' 2>/dev/null | sort -u)"
for m in $mods; do
    QT_QPA_PLATFORM=offscreen python3 -c "import $m" || { echo "cannot import $m" >&2; exit 1; }
done
echo "ok: PySide6 modules load:" $mods
# Dino's settings are the defaults of the own modules' schemas (installed by their packages, here the
# stand-ins), compiled by the distro's own trigger together with Elite's override.
check() {   # schema key expected
    got="$(GSETTINGS_BACKEND=memory gsettings get "$1" "$2")"
    [ "$got" = "$3" ] || { echo "$1 $2: expected $3, got $got" >&2; exit 1; }
    echo "ok: $1 $2 = $got"
}
check org.gnome.shell.extensions.spawn pinned-apps-display "'List'"
check org.gnome.shell.extensions.trayicons icon-size 18
# SoundMix's popup shortcut moved off Clipperino's (the override for one, the schema default of the other).
check org.gnome.shell.extensions.soundmix toggle-popup "['<Super><Shift>a']"
check org.gnome.shell.extensions.clipperino toggle-history "['<Super><Shift>v']"
# The four third-party modules' schemas are per user (inside the extension GNOME Shell's installer puts
# in the home folder): no section of the system override is theirs. Only section headers are checked,
# because a value may name one (Tray Icons' icon-order lists ext:extension-list@tu.berry).
if grep -E '^\[[^]]*(dash-to-panel|just-perfection|deja-window|extension-list)' /usr/share/glib-2.0/schemas/90_elite.gschema.override; then
    echo "the override names a third-party schema" >&2; exit 1
fi
echo "ok: the override covers only the own modules"
