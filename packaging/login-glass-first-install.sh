#!/bin/sh
# The glass login screen out of the box: run once, as root, by the package's scripts at the first install
# of Elite (never at an update). It asks Fedora Glass's own helper to turn the glass on, with the same
# checks and the same trial as Fedora Glass's button: the boot guard goes back to GNOME's plain login
# screen by itself if the new one doesn't come up or nobody gets in through it.
#
# It does nothing where the glass is on already, was ever turned off by that guard, or can't be on (no
# GDM, a GNOME it doesn't know), nor outside a running system (an image or container being built).
# The picture is the system's own background: root never reads anyone's files. An Apply in Fedora Glass
# brings the person's wallpaper and colours. It never fails the installation.
root="${1:-}"          # only the tests pass a folder
helper="$root/usr/libexec/fedora-glass-login"
[ -d "$root/run/systemd/system" ] && [ -x "$helper" ] || exit 0
timeout 20 "$helper" status </dev/null 2>/dev/null | /usr/bin/python3 -I -c '
import json, sys
try:
    s = json.loads(sys.stdin.read(65536))
    ready = (s["available"] is True and s["state"] == "off" and not s.get("stopped") and s.get("leaving") is False)
except (ValueError, KeyError, TypeError, AttributeError):
    ready = False
sys.exit(not ready)' || exit 0
if timeout 60 "$helper" on '{"picture":"system"}' </dev/null >/dev/null 2>&1; then
    echo "Elite: the glass login screen is on. Log in through it once and it stays on."
fi
exit 0
