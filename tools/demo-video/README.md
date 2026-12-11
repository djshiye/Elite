# Demo video

`make.sh` records the README's demo from the real app and writes `docs/media/elite-demo.mp4` (full video),
`elite-demo.webp` (the README's loop) and `elite-demo-poster.png`.

The app runs in demo mode (stand-in desktop, nothing touched) with the real modules from `modules/`, on Xvfb,
driven only by mouse and key events. `fakeclock.c` is preloaded so the app's clock moves exactly 1/60 s for
each frame the recorder grabs: every animation is captured at a steady 60 fps however slow the machine is.
`record_demo.py` adds the desktop wallpaper, the pointer, the captions and the end card; `scenes.py` is the
shot list. The demo's update check is set to the shipped version, and its takeover rows to copies a little older
than the versions Elite pins.

Run it on Ubuntu 26.04 (a container or a debootstrap chroot is fine) as a normal user, from the repo root:

```sh
sudo apt-get install --no-install-recommends xvfb xauth dbus dbus-x11 ffmpeg gcc libc6-dev python3-gi \
  gir1.2-glib-2.0 libglib2.0-bin gsettings-desktop-schemas python3-numpy python3-pil python3-pyside6.qtcore \
  python3-pyside6.qtgui python3-pyside6.qtqml python3-pyside6.qtquick python3-pyside6.qtsvg qml6-module-qtquick \
  qml6-module-qtquick-templates qml6-module-qtquick-shapes qml6-module-qtquick-effects qml6-module-qtquick-window \
  qml6-module-qtqml-workerscript qt6-svg-plugins libgl1-mesa-dri libglx-mesa0 fonts-adwaita-sans
tools/demo-video/make.sh          # about 5 minutes on 4 cores
```
