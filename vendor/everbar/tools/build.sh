#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Puts the extension together, ready to copy into GNOME's extensions folder.
#   tools/build.sh [folder]     default: dist/everbar@djshiye.github.io
# Needs glib-compile-schemas. Downloads nothing.
set -eu
cd "$(dirname "$0")/.."
OUT=${1:-dist/everbar@djshiye.github.io}
rm -rf "$OUT"; mkdir -p "$OUT/schemas"
cp metadata.json LICENSE extension.js prefs.js stylesheet.css "$OUT/"
for part in shared bar prefs icons desktop-tweaks window-memory extension-menu keep-awake window-snap system-monitor desktop-icons; do
    [ ! -d "$part" ] || (tar -cf - --exclude=tests --exclude='*.md' --exclude='*.gschema.xml' "$part") | tar -C "$OUT" -xf -
done
cp schemas/*.gschema.xml "$OUT/schemas/"
# The sizes a person can pick for GNOME's own top bar (desktop-tweaks/topBar.js), one style class for each. In a sheet
# of their own that is only loaded for them: GNOME compares every rule it has with everything it draws.
{
    for n in $(seq 60); do
        echo ".everbar-panel-icon-size-$n #panel .panel-button StIcon { icon-size: ${n}px; }"
    done
    for n in $(seq 61); do
        echo ".everbar-panel-button-padding-size-$n #panel .panel-button { -natural-hpadding: $((n - 1))px; -minimum-hpadding: $((n - 1))px; }"
        echo ".everbar-panel-indicator-padding-size-$n #panel .system-status-icon { padding: 0 $((n - 1))px; }"
    done
} > "$OUT/desktop-tweaks/sizes.css"
glib-compile-schemas --strict "$OUT/schemas"
echo "$OUT"
