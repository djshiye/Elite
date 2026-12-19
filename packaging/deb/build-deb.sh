#!/bin/sh
# Builds the Ubuntu/Debian package: packaging/deb/build-deb.sh OUT_DIR [SHELL_MAJOR]
# Run from the source folder. Needs dpkg-deb, python3 and the build tools tools/vendor.py
# uses (glib-compile-schemas, glib-compile-resources, msgfmt, meson, sassc, cargo, rustc, gcc).
# No network.
set -eu
export ELITE_PACKAGE_FORMAT=deb   # Debian-only module files (see modules/wheelguard)
out="$(realpath -m "$1")"
ver="$(sh packaging/version.sh)"
shell_major="${2:-$(sh packaging/shell-major.sh)}"
root="$(mktemp -d)"
chmod 755 "$root"
trap 'rm -rf "$root"' EXIT
sh packaging/install-tree.sh "$root" "$shell_major"

doc="$root/usr/share/doc/elite"
install -d "$doc"
install -m644 README.md docs/INSTALL.md "$doc/"
# Debian keeps licence texts in copyright; the full Apache text sits beside it.
install -m644 LICENSE "$doc/LICENSE"
cat > "$doc/copyright" <<'TXT'
Elite is licensed Apache-2.0 (see LICENSE). The extensions it carries keep their own
licences (GPL-2.0-or-later, GPL-3.0-or-later, MIT): see each module's LICENSE under
/usr/share/elite/modules and /usr/share/common-licenses on Debian and Ubuntu.
TXT

# The repository it updates from, its key and the pin that lets only elite through. The
# source and the pin are not conffiles: postinst puts them in /etc/apt from here and postrm
# takes them out again, so `apt remove` never leaves a source whose key is gone.
# Each GNOME version has its own repository, because some modules ship one build per GNOME
# version: GNOME 50 (Ubuntu 26.04) is the one at apt/, GNOME 51 (Ubuntu 26.10) is at apt/gnome51/.
# Only those two are published: a build for any other GNOME (from source) ships no source,
# so it never points apt at a repository that doesn't exist (postinst then leaves yours alone).
install -d "$root/usr/share/elite/apt"
case "$shell_major" in
    50) cp packaging/deb/elite.sources "$root/usr/share/elite/apt/elite.sources" ;;
    51) sed "s|^URIs: https://djshiye.github.io/Elite/apt/\$|URIs: https://djshiye.github.io/Elite/apt/gnome$shell_major/|" \
            packaging/deb/elite.sources > "$root/usr/share/elite/apt/elite.sources"
        grep -qx "URIs: https://djshiye.github.io/Elite/apt/gnome$shell_major/" "$root/usr/share/elite/apt/elite.sources" ;;
esac
[ ! -f "$root/usr/share/elite/apt/elite.sources" ] || chmod 644 "$root/usr/share/elite/apt/elite.sources"
install -Dm644 packaging/deb/elite.pref "$root/usr/share/elite/apt/elite.pref"
# Dino's modules' own repositories (postinst), so the next Elite can install each module from there.
install -Dm644 packaging/deb/elite-modules.sources "$root/usr/share/elite/apt/elite-modules.sources"
install -Dm644 packaging/RPM-GPG-KEY-elite "$root/usr/share/keyrings/elite.asc"

install -d "$root/DEBIAN"
size="$(du -sk --exclude=DEBIAN "$root" | cut -f1)"
# Wheelguard's service is a Rust program (Wheelguard 1.15): the package is for this machine's
# architecture.
arch="$(dpkg --print-architecture)"
# The GNOME 50 build is $ver-1; a build for a newer GNOME is $ver-1+gnomeNN, which apt ranks
# higher. So after Ubuntu moves from GNOME 50 to 51 (and the trigger in postinst moves the
# source to apt/gnome51/), apt replaces the GNOME 50 build of the same Elite version, instead
# of keeping it as "already the newest version".
debver="$ver-1"
[ "$shell_major" = 50 ] || debver="$ver-1+gnome$shell_major"
# The libraries the package's programs link (Wheelguard's service, SoundMix's engine and mixer),
# as dpkg-shlibdeps finds them, so each Ubuntu release gets its own library package names.
extra=""
elves="$(find "$root/usr/bin" "$root/usr/libexec" -type f 2>/dev/null | while read -r f; do
    if [ "$(head -c4 "$f" | od -An -c | tr -d ' ')" = '177ELF' ]; then printf '%s\n' "$f"; fi; done)"
if [ -n "$elves" ]; then
    shl="$(mktemp -d)"
    mkdir "$shl/debian"
    printf 'Source: elite\n\nPackage: elite\nArchitecture: any\n' > "$shl/debian/control"
    (cd "$shl" && printf '%s\n' "$elves" | xargs -d '\n' dpkg-shlibdeps -O > substvars)
    libs="$(sed -n 's/^shlibs:Depends=//p' "$shl/substvars")"
    rm -rf "$shl"
    [ -z "$libs" ] || extra=", $libs"
fi
# SoundMix (GNOME 51 builds only): the QML modules its mixer window loads, Qt's Wayland
# plugin, an audio server that speaks the PulseAudio protocol and the user bus its engine runs on.
if [ -x "$root/usr/bin/soundmixd" ]; then
    extra="$extra, qml6-module-qtquick-layouts, qml6-module-qtcore, qml6-module-qtqml-workerscript, qt6-wayland, pipewire-pulse | pulseaudio, dbus-user-session"
fi
sed -e "s/@VERSION@/$debver/" -e "s/@SIZE@/$size/" -e "s/@SHELL@/$shell_major/" -e "s/@ARCH@/$arch/" \
    -e "s/@EXTRA_DEPENDS@/$extra/" packaging/deb/control.in > "$root/DEBIAN/control"
install -m755 packaging/deb/postinst packaging/deb/prerm "$root/DEBIAN/"
# Run postinst's "triggered" step whenever Ubuntu installs a new gnome-shell (a release upgrade).
install -m644 packaging/deb/triggers "$root/DEBIAN/triggers"
# postrm knows our source and pin by their entries (comments aside), as postinst does.
entries_sum() { sed -e 's/[[:space:]]*$//' -e '/^#/d' -e '/^$/d' "$1" | sha256sum | cut -d' ' -f1; }
# The GNOME 51 source differs from it only in its URIs line, which postinst and postrm read
# as the same entry, so a source made by either package is known as ours.
sed -e "s/@SOURCES_SUM@/$(entries_sum packaging/deb/elite.sources)/" \
    -e "s/@PREF_SUM@/$(entries_sum packaging/deb/elite.pref)/" packaging/deb/postrm > "$root/DEBIAN/postrm"
chmod 755 "$root/DEBIAN/postrm"
# Everything Elite puts in /etc is a conffile: your edits survive upgrades.
(cd "$root" && find etc -type f 2>/dev/null | LC_ALL=C sort | sed 's|^|/|') > "$root/DEBIAN/conffiles"
[ -s "$root/DEBIAN/conffiles" ] || rm "$root/DEBIAN/conffiles"
(cd "$root" && find . -path ./DEBIAN -prune -o -type f -printf '%P\n' | LC_ALL=C sort | xargs -d '\n' md5sum) > "$root/DEBIAN/md5sums"
mkdir -p "$out"
deb="$out/elite_${debver}_${arch}.deb"
SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || date +%s)}" \
    dpkg-deb --root-owner-group -Zxz --build "$root" "$deb" >/dev/null
echo "$deb"
