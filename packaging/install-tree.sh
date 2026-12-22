#!/bin/sh
# Lays out everything the Elite package installs under DEST_DIR, for the Fedora RPM, the Ubuntu
# .deb and the Arch package alike (one script, so the three can never drift apart).
#
#   packaging/install-tree.sh DEST_DIR [SHELL_MAJOR]
#
# Run from the top of the source tree. Needs no network. SHELL_MAJOR is the GNOME Shell the
# package is for (default: what packaging/shell-major.sh finds on this build system).
#
# Elite is a harness: it ships no module. Dino's six modules (origin "own" in module.json) are
# packages of their own, from their own repositories, which the Elite package depends on and
# which bring their extension, schemas, programs and system files. The four third-party ones
# are installed for each user from extensions.gnome.org by `elite setup`.
#
#   /usr/bin/elite, /usr/share/elite/...        the CLI, library, registry of all ten modules
#                                               (tools/install.py) and the Qt control app
#   /usr/share/glib-2.0/schemas/                90_elite.gschema.override: Dino's settings as the
#                                               defaults of the six own modules' schemas (their
#                                               packages install those; the distro's glib trigger
#                                               recompiles when either side changes)
#   /etc/xdg/autostart/                         runs `elite setup` once per user at login
#   /usr/libexec/elite-module-version           puts another version of a module's package in place, as root and
#                                               after your password (/usr/share/polkit-1/actions/ has the rule)
#   /usr/lib/systemd/user/                      the takeover unit, on for every session, and the three that keep
#                                               your computers the same, at rest until you pick a folder in Elite
set -eu
# What it makes is installed as it is here. A step of Elite's runs as root (elite-module-version): nobody else may
# write to its code, whatever the umask of who builds the package.
umask 022
dest="$(realpath -m "$1")"
shell_major="${2:-$(sh packaging/shell-major.sh)}"
case "$shell_major" in ''|*[!0-9]*) echo "bad GNOME Shell major: $shell_major" >&2; exit 1 ;; esac
[ -d modules ] && [ -f packaging/install-tree.sh ] || { echo "run from the Elite source tree" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
schema_dir="$dest/usr/share/glib-2.0/schemas"
install -d "$schema_dir"

# Field of a module.json, empty when it has none. Python's json, not grep, so odd spacing or
# key order can never make this read the wrong value.
field() {
    python3 -I -c 'import json,sys
d=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."):
    d=d.get(k) if isinstance(d,dict) else None
print("" if d is None else (d if isinstance(d,str) else "yes"))' "$1" "$2"
}

# 1. The harness: CLI, library, registry, control app, module data.
python3 -I tools/install.py --destdir "$dest" --prefix /usr --shell "$shell_major"
# Their Python, compiled once here. Nobody can write beside it once installed, so without this every
# start compiled it all again: about a tenth of a second of the app's first frame. Checked against
# each source file's hash (mtimes don't matter), with the installed paths recorded in it.
python3 -I -m compileall -q -j 0 --invalidation-mode checked-hash -s "$dest" -p / "$dest/usr/share/elite"

# 2. Taking over copies of the modules from the home folder, before GNOME Shell loads extensions:
# core's user unit, on for everyone (gnome-session-pre.target comes before the session).
for unit in data/elite-takeover.service core/data/elite-takeover.service; do
    [ -f "$unit" ] || continue
    install -Dm644 "$unit" "$dest/usr/lib/systemd/user/elite-takeover.service"
    install -d "$dest/usr/lib/systemd/user/gnome-session-pre.target.wants"
    ln -sf ../elite-takeover.service "$dest/usr/lib/systemd/user/gnome-session-pre.target.wants/elite-takeover.service"
    break
done

# The same setup on every computer while the app is closed: systemd watches the folder you share. In every session
# from the start, and at rest until you pick a folder in Elite (each has a condition for that).
for unit in elite-same-setup.path elite-same-setup.timer elite-same-setup.service; do
    install -Dm644 "core/data/$unit" "$dest/usr/lib/systemd/user/$unit"
done
install -d "$dest/usr/lib/systemd/user/graphical-session.target.wants"
for unit in elite-same-setup.path elite-same-setup.timer; do
    ln -sf "../$unit" "$dest/usr/lib/systemd/user/graphical-session.target.wants/$unit"
done

# 3. Dino's settings as the defaults. Only the six own modules' schemas live in the system folder
# (their packages install them there); the third-party modules' schemas stay inside each user's
# own copy of the extension, so `elite setup` seeds those per user and the override leaves them
# out (make-override.py reads only modules whose origin is "own").
#
# The override names schemas this package does not install. Its keys are checked here against
# the schemas as the modules' sources carry them (the same files their packages install), in a
# scratch folder that is never packaged. On a real system the distro's glib trigger recompiles
# after every package of the transaction is in, and glib ignores a section whose schema is
# not installed, so the order of the packages in a transaction does not matter.
check="$work/schemas"
install -d "$check"
for manifest in modules/*/module.json; do
    id="$(basename "$(dirname "$manifest")")"
    [ "$(field "$manifest" origin)" = own ] || continue
    [ -d "vendor/$id" ] || { echo "vendor/$id is missing" >&2; exit 1; }
    find "vendor/$id" -name '*.gschema.xml' ! -path '*/cargo-vendor/*' ! -path '*/migration/*' \
        -exec install -m644 -t "$check" {} +
done
python3 -I packaging/make-override.py modules "$check" "$schema_dir/90_elite.gschema.override"
cp "$schema_dir/90_elite.gschema.override" "$check/"
glib-compile-schemas --strict --dry-run "$check"

# 4. First-login setup for each user.
install -Dm644 packaging/io.github.djshiye.Elite.Setup.desktop \
    "$dest/etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop"

# 5. The glass login screen, turned on once at the first install (the packages' scripts run it).
install -Dm755 packaging/login-glass-first-install.sh "$dest/usr/share/elite/login-glass-first-install.sh"

# 6. Undoing a module's update: the one step that runs as root, and polkit's rule for it (your password).
install -Dm755 packaging/elite-module-version "$dest/usr/libexec/elite-module-version"
install -Dm644 packaging/io.github.djshiye.Elite.policy \
    "$dest/usr/share/polkit-1/actions/io.github.djshiye.Elite.policy"

echo "installed Elite for GNOME $shell_major into $dest"
