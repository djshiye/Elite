#!/bin/bash
# Makes docs/media/elite-demo.mp4, elite-demo.webp and elite-demo-poster.png from the real app.
#   tools/demo-video/make.sh [OUT_DIR]      (default: docs/media)
# Run it as a normal user on Ubuntu 26.04 (or a chroot of it) with the packages in README.md.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=$(realpath -m "${1:-$REPO/docs/media}")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT" "$WORK/schemas" "$WORK/assets"

# Desktop and extension schemas, as GNOME Shell has them installed
V=$REPO/vendor
cp "$REPO"/app/tests/fixtures/gnome-schemas/*.xml "$WORK/schemas/"
for f in spawn/schemas/org.gnome.shell.extensions.spawn.gschema.xml \
         dash-to-panel/schemas/org.gnome.shell.extensions.dash-to-panel.gschema.xml \
         clipperino/extension/schemas/org.gnome.shell.extensions.clipperino.gschema.xml \
         soundmix/extension/soundmix@djshiye.github.io/schemas/org.gnome.shell.extensions.soundmix.gschema.xml \
         just-perfection/src/schemas/org.gnome.shell.extensions.just-perfection.gschema.xml \
         deja-window/src/schemas/org.gnome.shell.extensions.deja-window.gschema.xml \
         "trayicons/trayicons@djshiye.github.io/schemas/org.gnome.shell.extensions.trayicons.gschema.xml"; do
    cp "$V/$f" "$WORK/schemas/"
done
sed -e 's|@rdnn@|org.gnome.shell.extensions.extension-list|g' \
    -e 's|@path@|/org/gnome/shell/extensions/extension-list/|g' -e 's|@gettext@|extension-list|g' \
    "$V/extension-list/51/res/schema/schemas.gschema.xml.in" \
    > "$WORK/schemas/org.gnome.shell.extensions.extension-list.gschema.xml"
glib-compile-schemas --strict "$WORK/schemas"

# Wallpapers, the app icon and the frame clock
python3 -I "$HERE/make_wallpaper.py" "$WORK/assets"
QT_QPA_PLATFORM=offscreen python3 -I "$HERE/make_icon.py" "$REPO/app/elite_app/qml/assets/io.github.djshiye.Elite.svg" \
    "$WORK/assets/icon.png"
gcc -O2 -shared -fPIC -o "$WORK/fakeclock.so" "$HERE/fakeclock.c" -ldl

# Record (frame-exact, about 3 minutes on 4 cores)
(cd "$REPO/app" && GSETTINGS_SCHEMA_DIR="$WORK/schemas" ELITE_SCHEMA_DIR="$WORK/schemas" REC_ASSETS="$WORK/assets" \
    dbus-run-session -- xvfb-run -a -s "-screen 0 2880x1620x24" \
    env LD_PRELOAD="$WORK/fakeclock.so" python3 -I "$HERE/record_demo.py" "$WORK/master.mkv")

M=$WORK/master.mkv
# The README's full video: H.264 High, yuv420p, faststart, no encoder notes or other metadata
ffmpeg -loglevel error -y -i "$M" -c:v libx264 -preset slow -crf 21 -profile:v high -level 4.2 -pix_fmt yuv420p \
    -bsf:v filter_units=remove_types=6 -movflags +faststart -map_metadata -1 -fflags +bitexact -flags:v +bitexact \
    -an "$OUT/elite-demo.mp4"
# The README's loop: four highlights joined by short fades
segs=(0 3.4  14.0 19.7  23.95 27.8  29.25 32.7)
f="" ; n=$(( ${#segs[@]} / 2 ))
for ((i = 0; i < n; i++)); do
    f+="[0:v]trim=${segs[2*i]}:${segs[2*i+1]},setpts=PTS-STARTPTS,fps=25,scale=1280:-1:flags=lanczos,format=yuv420p[s$i];"
done
prev=s0; off=$(python3 -c "print(${segs[1]} - ${segs[0]} - 0.4)")
for ((i = 1; i < n; i++)); do
    f+="[$prev][s$i]xfade=transition=fade:duration=0.4:offset=$off[x$i];"; prev=x$i
    off=$(python3 -c "print($off + ${segs[2*i+1]} - ${segs[2*i]} - 0.4)")
done
mkdir -p "$WORK/loop" && rm -f "$WORK"/loop/*.png
ffmpeg -loglevel error -y -i "$M" -filter_complex "${f%;}" -map "[$prev]" -pix_fmt rgb24 "$WORK/loop/f%04d.png"
python3 -I "$HERE/encode_webp.py" "$WORK/loop" "$OUT/elite-demo.webp"   # not ffmpeg's libwebp_anim: see there
# The poster: the opening shot with its title
ffmpeg -loglevel error -y -ss 3.0 -i "$M" -frames:v 1 -map_metadata -1 -fflags +bitexact -flags:v +bitexact \
    "$OUT/elite-demo-poster.png"
ls -l "$OUT"/elite-demo*
