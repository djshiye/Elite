#!/bin/sh
# Lays out everything Elite installs under DEST_DIR, for the Fedora RPM, the Ubuntu .deb and
# the Arch package alike (one script, so the three can never drift apart).
#
#   packaging/install-tree.sh DEST_DIR [SHELL_MAJOR]
#
# Run from the top of the source tree. Needs no network: every module's source is committed
# under vendor/. SHELL_MAJOR is the GNOME Shell the package is for (default: what
# packaging/shell-major.sh finds on this build system).
#
#   /usr/bin/elite, /usr/share/elite/...        the harness and control app (tools/install.py)
#   /usr/share/gnome-shell/extensions/<uuid>/   each module's extension, under its real UUID
#   /usr/share/glib-2.0/schemas/                their settings schemas (compiled by the distro's
#                                               glib trigger: rpm file trigger, dpkg trigger,
#                                               pacman hook) and 90_elite.gschema.override,
#                                               which makes Dino's settings the defaults
#   /etc/xdg/autostart/                         runs `elite setup` once per user at login
#   system files of app/service modules         (tools/vendor.py install: udev, polkit, units)
set -eu
dest="$(realpath -m "$1")"
shell_major="${2:-$(sh packaging/shell-major.sh)}"
case "$shell_major" in ''|*[!0-9]*) echo "bad GNOME Shell major: $shell_major" >&2; exit 1 ;; esac
[ -d modules ] && [ -f packaging/install-tree.sh ] || { echo "run from the Elite source tree" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
ext_root="$dest/usr/share/gnome-shell/extensions"
schema_dir="$dest/usr/share/glib-2.0/schemas"
install -d "$ext_root" "$schema_dir"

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

# Whether a module runs on this GNOME (its "shell_versions"). SoundMix needs GNOME 51, so a
# GNOME 50 package leaves it out: tools/install.py leaves it out of the registry the same way.
for_shell() {
    python3 -I -c 'import json,sys
sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1]))["shell_versions"] else 1)' "$1" "$2"
}

# 2. Every module this GNOME can run.
for manifest in modules/*/module.json; do
    id="$(basename "$(dirname "$manifest")")"
    if ! for_shell "$manifest" "$shell_major"; then
        echo "$id is not for GNOME $shell_major: left out"
        continue
    fi
    uuid="$(field "$manifest" extension.uuid)"
    if [ -n "$uuid" ]; then
        out="$work/$id"
        python3 -I tools/vendor.py build "$id" --shell "$shell_major" --out "$out"
    fi
    # Fedora Glass builds no tree here: its app installs its extension for each user.
    if [ -n "$uuid" ] && [ -d "$work/$id/$uuid" ]; then
        out="$work/$id"
        [ ! -e "$ext_root/$uuid" ] || { echo "$uuid is installed twice" >&2; exit 1; }
        cp -r "$out/$uuid" "$ext_root/$uuid"
        # Schemas live in the system folder, compiled there by glib; the extension finds them
        # through the default schema source when it has no schemas/ of its own. A stale
        # gschemas.compiled left inside would be a second copy to go out of date.
        if [ -d "$ext_root/$uuid/schemas" ]; then
            for x in "$ext_root/$uuid/schemas"/*.gschema.xml; do
                [ -e "$x" ] || continue
                [ ! -e "$schema_dir/$(basename "$x")" ] || { echo "$(basename "$x") comes from two modules" >&2; exit 1; }
                install -m644 "$x" "$schema_dir/"
            done
            rm -r "$ext_root/$uuid/schemas"
        fi
    fi
    # System files (programs, desktop files, icons, polkit, udev, units); a no-op for modules
    # that have none.
    python3 -I tools/vendor.py install "$id" --destdir "$dest" --prefix /usr --shell "$shell_major"
done
find "$ext_root" -type d -exec chmod 755 {} +
find "$ext_root" -type f -exec chmod 644 {} +

# Fedora Glass's undo helpers get a guard in front: replacing a standalone fedora-glass
# package must not undo everyone's look (see packaging/elite-guard).
for name in fedora-glass-undo-for-users fedora-glass-stop-watchers liquid-glass-login-screen fedora-glass-login; do
    f="$dest/usr/libexec/$name"
    [ -f "$f" ] || continue
    install -d "$dest/usr/lib/elite/guarded"
    mv "$f" "$dest/usr/lib/elite/guarded/$name"
    install -m755 packaging/elite-guard "$f"
done

# Taking over copies of the nine from the home folder, before GNOME Shell loads extensions:
# core's user unit, on for everyone (gnome-session-pre.target comes before the session).
for unit in data/elite-takeover.service core/data/elite-takeover.service; do
    [ -f "$unit" ] || continue
    install -Dm644 "$unit" "$dest/usr/lib/systemd/user/elite-takeover.service"
    install -d "$dest/usr/lib/systemd/user/gnome-session-pre.target.wants"
    ln -sf ../elite-takeover.service "$dest/usr/lib/systemd/user/gnome-session-pre.target.wants/elite-takeover.service"
    break
done

# 3. Dino's settings as the defaults, checked against the schemas they belong to.
python3 -I packaging/make-override.py modules "$schema_dir" "$schema_dir/90_elite.gschema.override"
glib-compile-schemas --strict --dry-run "$schema_dir"

# 4. The runner for the modules' package hooks (/usr/lib/elite/hooks/<phase>.d/).
install -Dm755 packaging/elite-hooks "$dest/usr/lib/elite/elite-hooks"

# 5. First-login setup for each user.
install -Dm644 packaging/io.github.djshiye.Elite.Setup.desktop \
    "$dest/etc/xdg/autostart/io.github.djshiye.Elite.Setup.desktop"

echo "installed Elite for GNOME $shell_major into $dest"
