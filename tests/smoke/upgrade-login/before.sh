#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# What this person had before Elite: which extensions are on or off, and settings of their own.
set -eu
[ "$1" != plain ] || exit 0
on="'dash-to-panel@jderose9.github.com', 'just-perfection-desktop@just-perfection', 'extension-list@tu.berry'"
if [ "$1" = own ]; then
  dconf write /org/gnome/shell/disabled-extensions "['deja-window@mcast.gnomext.com']"
else
  on="$on, 'deja-window@mcast.gnomext.com'"
fi
dconf write /org/gnome/shell/enabled-extensions "[$on]"
dconf write /org/gnome/shell/extensions/dash-to-panel/appicon-margin 7
dconf write /org/gnome/shell/extensions/just-perfection/dash-icon-size 32
