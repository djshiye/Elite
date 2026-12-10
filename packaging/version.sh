#!/bin/sh
# Prints Elite's version: the one line in VERSION at the top of the source tree.
# Digits and dots only, because it becomes the RPM, .deb and Arch package version.
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
v="$(tr -d ' \n' < "$here/VERSION")"
case "$v" in ''|*[!0-9.]*|.*|*.|*..*) echo "VERSION must be digits and dots, got: $v" >&2; exit 1 ;; esac
echo "$v"
