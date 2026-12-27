#!/usr/bin/env python3
"""Screenshots of the Qt app's pages, in demo mode (stand-in data; the desktop is never touched).

    GSETTINGS_SCHEMA_DIR=<schemas> ELITE_SCHEMA_DIR=<schemas> \
        xvfb-run -a -s "-screen 0 2560x1600x24" python3 -I tools/screenshot.py OUT_DIR [options]

<schemas> is a folder with gschemas.compiled for GNOME's desktop schemas and the extensions'
schemas (tests/fixtures/gnome-schemas plus vendor/). Options:
    --scale=2            device pixel ratio (default 2, as on a HiDPI screen)
    --light              light style (default dark, as on Dino's desktop)
    --accent=NAME        GNOME accent colour (blue, teal, green, yellow, orange, red, pink, purple, slate)
    --only=a,b           only these shots (names below)
    --size=WxH           window size in logical px (default: the app's own start size)
    --settle=MS          how long each page settles before its picture (default 900; more for a big window here)
    --up-to-date         Elite shows as up to date at this build's version (no made-up update)
    --wallpaper=FILE     the desktop picture on the Overview's map (default: a plain colour)
    --width=N            window width in logical pixels (the window's smallest is the default narrowest)
Xvfb needs OpenGL (Mesa) for the effects; the offscreen platform has none.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
OPTS = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[1:] if a.startswith("--"))
OUT = Path(ARGS[0] if ARGS else "screenshots")

os.environ["ELITE_DEMO"] = "1"
os.environ["ELITE_DEMO_SCHEME"] = "light" if "light" in OPTS else "dark"
if "accent" in OPTS:
    os.environ["ELITE_DEMO_ACCENT"] = OPTS["accent"]
if "up-to-date" in OPTS:
    os.environ["ELITE_DEMO_UPDATES"] = "current"
os.environ["QT_SCALE_FACTOR"] = OPTS.get("scale", "2")
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

# (file name, App properties to set). Pages settle for SETTLE ms before each grab.
SHOTS = [
    ("overview", {"page": "overview"}),
    ("updates", {"page": "updates"}),
    ("fedora-glass", {"page": "fedora-glass"}),
    ("everbar", {"page": "everbar"}),
    ("everbar-all", {"page": "all:everbar"}),
    ("spawn", {"page": "spawn"}),
    ("clipperino", {"page": "clipperino"}),
    ("wheelguard", {"page": "wheelguard"}),
    ("trayicons", {"page": "trayicons"}),
    ("soundmix", {"page": "soundmix"}),
    ("search", {"page": "overview", "searchText": "panel"}),
    ("repair", {"page": "overview", "overlay": "repair"}),      # ELITE_DEMO_STATES / ELITE_DEMO_CLASH=1: what is broken
    ("restore-points", {"page": "overview", "overlay": "restore"}),
    ("switch", {"page": "overview", "asked": ""}),          # ELITE_DEMO_OFFER=1, with --settle=3000
    ("replaced", {"page": "overview", "overlay": "takeover"}),   # ELITE_DEMO_TAKEOVER=everbar (or everbar-saved, 1)
    ("whats-new", {"page": "updates", "overlay": "whatsnew"}),
]
SETTLE = int(OPTS.get("settle", "900"))


def main() -> int:
    from elite_app.application import start
    from elite_app.demo import prepare
    from elite_app.security import harden_environment

    harden_environment()
    prepare()
    if "wallpaper" in OPTS:
        from gi.repository import Gio
        background = Gio.Settings.new("org.gnome.desktop.background")      # the demo's own copy, in memory
        for key in ("picture-uri", "picture-uri-dark"):
            background.set_string(key, Path(OPTS["wallpaper"]).resolve().as_uri())
        background.set_string("picture-options", "zoom")
    running = start(["elite-app"], {})
    if running is None:
        return 2
    from PySide6.QtCore import QMetaObject, QObject, QTimer

    only = set(filter(None, OPTS.get("only", "").split(",")))
    shots = [s for s in SHOTS if not only or s[0] in only]
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = "" if "light" not in OPTS else "-light"
    card = running.card
    if "size" in OPTS:
        w, h = (int(v) for v in OPTS["size"].split("x"))
        running.win.resize(w, h)
    if "width" in OPTS:
        running.win.setWidth(max(running.win.minimumWidth(), int(OPTS["width"])))

    # The pointer starts in the middle of the screen: out of the way, or it lights whatever is under it.
    from PySide6.QtGui import QCursor
    QCursor.setPos(running.win.screen().geometry().bottomRight())

    def step(i=0):
        if i >= len(shots):
            running.app.quit()
            return
        name, props = shots[i]
        card.setProperty("searchText", "")
        card.setProperty("overlay", "")
        for sheet in card.findChildren(QObject):
            if sheet.inherits("QQuickPopup") and sheet.objectName().endswith("Sheet") and sheet.property("visible"):
                QMetaObject.invokeMethod(sheet, "close")
        for k, v in props.items():
            card.setProperty(k, v)

        def grab():
            img = running.win.grabWindow()
            path = OUT / f"{name}{suffix}.png"
            img.save(str(path))
            print("saved", path, f"{img.width()}x{img.height()}")
            step(i + 1)
        QTimer.singleShot(SETTLE, grab)

    QTimer.singleShot(1500, step)   # the first page, fonts and effects settle
    rc = running.app.exec()
    running.look.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
