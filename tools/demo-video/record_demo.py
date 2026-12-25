#!/usr/bin/env python3
"""Records the Elite demo video from the real app in demo mode, frame by frame.

make.sh runs it. By hand, from the repo's app/ folder, with Xvfb, PySide6 6.10+ and ffmpeg:

    GSETTINGS_SCHEMA_DIR=<schemas> ELITE_SCHEMA_DIR=<schemas> REC_ASSETS=<dir> \
    dbus-run-session -- xvfb-run -a -s "-screen 0 2880x1620x24" \
        env LD_PRELOAD=<dir>/fakeclock.so python3 -I record_demo.py OUT.mkv [--probe=DIR --every=N]

REC_ASSETS holds wallpaper-dark.jpg, wallpaper-light.jpg and icon.png (make.sh makes them). With --probe it
writes every Nth frame as a PNG instead of a video. scenes.py is the shot list.

fakeclock.so makes the GUI thread's monotonic clock advance exactly one frame per frame we grab, so every
animation of the app is captured at a steady 60 fps however slow the machine is. Nothing here changes the app:
it is driven only with ordinary mouse and key events and the demo's in-memory settings.
"""
from __future__ import annotations

import ctypes
import math
import os
import subprocess
import sys
from pathlib import Path

APP = Path.cwd()
sys.path.insert(0, str(APP))
sys.path.insert(0, str(Path(__file__).resolve().parent))

FPS = 60
W, H = 1920, 1080            # the video
SS = 1.5                     # the canvas is drawn this much larger, so the camera can zoom in and stay sharp
CW, CH = int(W * SS), int(H * SS)
SCALE = 1.2 * SS             # app pixels per logical pixel on the canvas (120 % on a 1080p screen)
BAND = 130                   # the caption band under the window, in video pixels
CARD_TOP = 40                # where the window's card starts, in video pixels
WALL = Path(os.environ.get("REC_ASSETS", "/opt/rec/assets"))
OUT = Path(sys.argv[1])
OPTS = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[2:] if a.startswith("--"))

# The real modules (their pinned versions, summaries and Elite's defaults) and Extension List on, as shipped.
os.environ.setdefault("ELITE_MODULES_DIR", str(APP.parent / "modules"))
os.environ.update(ELITE_DEMO="1", ELITE_DEMO_TAKEOVER="1", ELITE_DEMO_SCHEME="dark", QT_SCALE_FACTOR=str(SCALE),
                  ELITE_DEMO_STATES="extension-list=on",
                  # What people have on the day of the recording: the newest release of each of Dino's modules, which
                  # can be newer than modules/. Look them up again before every recording.
                  ELITE_DEMO_VERSIONS="fedora-glass=2.0.0;trayicons=1.4.1;soundmix=0.1.2;clipperino=2.1.0;"
                                      "spawn=1.9.0;wheelguard=1.15.1;just-perfection=38;deja-window=",
                  ELITE_DEMO_UNDO="spawn=updated:1.8.3:1.9.0",
                  QSG_RENDER_LOOP="basic", QT_QPA_PLATFORM="xcb")

from elite_app import demo  # noqa: E402
from elite_app.application import start  # noqa: E402
from elite_app.backends.updates import Report, UpdateInfo  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)

clock = ctypes.c_longlong.in_dll(ctypes.CDLL(None), "fake_ns")
NONE = Qt.KeyboardModifier.NoModifier


# ---- the demo's update report: this build's version, up to date (the stock demo shows made-up versions) -----
def _done(self):
    from elite_app import __version__
    from gi.repository import GLib
    self.report = Report(bundle=UpdateInfo("elite", __version__, __version__))
    self.checked_at = GLib.DateTime.new_now_local()
    self.busy = False
    self.emit("finished", "check", "")
    return False


for _name in dir(demo):
    _cls = getattr(demo, _name)
    if isinstance(_cls, type) and hasattr(_cls, "_done") and hasattr(_cls, "check"):
        _cls._done = _done
# Shown in the takeover sheet: the folder as a person reads it, not this build machine's home.
# The copies someone had in their home folder: only Dino's modules are swapped for a package, and each is a
# little older than that package.
demo.DemoShell.TAKEN = (("spawn", "1.7.4"), ("clipperino", "2.0.1"), ("trayicons", "1.3"))
demo.DemoShell.takeover_backup_folder = lambda self: "~/.local/share/elite/backup"


def ease(t):          # smooth in and out
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


class Recorder:
    def __init__(self, running):
        self.r = running
        self.win = running.win
        self.card = running.card
        self.app = running.app
        self.n = 0
        self.cursor = QPointF(1300 * SS, 820 * SS)
        self.cursor_alpha = 0.0
        self.press = 0.0          # 0..1 press squeeze
        self.ripples = []         # (frame, point)
        self.captions = []        # (start, end, title, sub)
        self.fade = []            # (start, end, image) crossfades from a still
        self.win_alpha = 1.0
        self.win_scale = 1.0
        self.wall = {k: QImage(str(WALL / f"wallpaper-{k}.jpg")) for k in ("dark", "light")}
        self.scheme = "dark"
        self.wall_mix = None      # (start, end, from, to)
        self.cam = (CW / 2, CH / 2, 1.0)
        self.cam_tween = None     # (start, end, from, to)
        self.ff = None
        self.probe = Path(OPTS["probe"]) if "probe" in OPTS else None
        self.end_card = None
        self.title_font = QFont("Adwaita Sans", 25)
        self.title_font.setWeight(QFont.Weight.DemiBold)
        self.sub_font = QFont("Adwaita Sans", 15)

    # -- geometry: the window's place on screen, in output pixels
    def origin(self):
        g = self.win.geometry()
        return QPointF(g.x() * SCALE, g.y() * SCALE)

    def to_win(self, p):
        o = self.origin()
        return QPointF((p.x() - o.x()) / SCALE, (p.y() - o.y()) / SCALE)

    def of_item(self, item, dx=0.0, dy=0.0):
        s = item.mapToScene(QPointF(item.width() / 2 + dx, item.height() / 2 + dy))
        o = self.origin()
        return QPointF(o.x() + s.x() * SCALE, o.y() + s.y() * SCALE)

    # -- items
    def items(self, root=None):
        out, stack = [], [root or self.win.contentItem()]
        while stack:
            it = stack.pop()
            if it is None or not it.isVisible() or it.opacity() == 0:
                continue
            out.append(it)
            stack.extend(it.childItems())
        return out

    def find(self, text, left=None, right=None, top=None, bottom=None, nth=0):
        hits = []
        for it in self.items():
            t = it.property("text")
            if isinstance(t, str) and t.replace(" ", " ") == text:
                c = self.of_item(it)
                if left is not None and c.x() < left or right is not None and c.x() > right:
                    continue
                if top is not None and c.y() < top or bottom is not None and c.y() > bottom:
                    continue
                hits.append(it)
        hits.sort(key=lambda it: (self.of_item(it).y(), self.of_item(it).x()))
        if len(hits) <= nth:
            raise SystemExit(f"not found: {text!r}")
        return hits[nth]

    def named(self, name, nth=0):
        hits = [it for it in self.items() if it.objectName() == name]
        hits.sort(key=lambda it: (self.of_item(it).y(), self.of_item(it).x()))
        if len(hits) <= nth:
            raise SystemExit(f"not found: objectName {name!r}")
        return hits[nth]

    # -- input
    def mouse(self, kind, p, buttons):
        w = self.to_win(p)
        ev = QMouseEvent(kind, w, self.win.mapToGlobal(w), Qt.MouseButton.LeftButton if kind != QEvent.Type.MouseMove
                         else Qt.MouseButton.NoButton, buttons, NONE)
        QGuiApplication.sendEvent(self.win, ev)

    def key(self, k, text="", mods=NONE):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QGuiApplication.sendEvent(self.win, QKeyEvent(kind, k, mods, text))

    # -- time
    def frame(self):
        clock.value = int(round(self.n * 1e9 / FPS))
        for _ in range(4):
            self.app.processEvents()
        img = self.win.grabWindow()
        self.compose(img)
        self.n += 1

    def wait(self, s):
        for _ in range(int(round(s * FPS))):
            self.frame()

    def move(self, target, s=0.7, drag=False):
        if not isinstance(target, QPointF):
            target = self.of_item(target)
        a = QPointF(self.cursor)
        k = int(round(s * FPS))
        for i in range(1, k + 1):
            t = ease(i / k)
            # a gentle arc, as a hand moves
            mid = math.sin(math.pi * t) * 0.06
            dx, dy = target.x() - a.x(), target.y() - a.y()
            self.cursor = QPointF(a.x() + dx * t - dy * mid, a.y() + dy * t + dx * mid)
            self.mouse(QEvent.Type.MouseMove, self.cursor,
                       Qt.MouseButton.LeftButton if drag else Qt.MouseButton.NoButton)
            self.frame()

    def click(self, target=None, s=0.7, hold=0.08, after=0.35):
        if target is not None:
            self.move(target, s)
            self.wait(0.12)
        for i in range(4):
            self.press = (i + 1) / 4
            self.frame()
        self.mouse(QEvent.Type.MouseButtonPress, self.cursor, Qt.MouseButton.LeftButton)
        self.ripples.append((self.n, QPointF(self.cursor)))
        self.wait(hold)
        self.mouse(QEvent.Type.MouseButtonRelease, self.cursor, Qt.MouseButton.NoButton)
        for i in range(4):
            self.press = 1 - (i + 1) / 4
            self.frame()
        self.wait(after)

    def drag(self, target, s=0.9):
        if not isinstance(target, QPointF):
            target = self.of_item(target)
        for i in range(4):
            self.press = (i + 1) / 4
            self.frame()
        self.mouse(QEvent.Type.MouseButtonPress, self.cursor, Qt.MouseButton.LeftButton)
        self.move(target, s, drag=True)
        self.wait(0.1)
        self.mouse(QEvent.Type.MouseButtonRelease, self.cursor, Qt.MouseButton.NoButton)
        for i in range(4):
            self.press = 1 - (i + 1) / 4
            self.frame()

    def scroll(self, pixels, s=0.6):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QWheelEvent
        k = int(round(s * FPS))
        done = 0
        for i in range(1, k + 1):
            want = int(round(pixels * ease(i / k)))
            d = want - done
            done = want
            if d:
                w = self.to_win(self.cursor)
                ev = QWheelEvent(w, self.win.mapToGlobal(w), QPoint(0, -d), QPoint(0, 0), Qt.MouseButton.NoButton,
                                 NONE, Qt.ScrollPhase.NoScrollPhase, False)
                ev.setTimestamp(clock.value // 1_000_000)      # a flickable works out speed from it
                QGuiApplication.sendEvent(self.win, ev)
            self.frame()

    def scroll_to(self, item, y=640, notches=12):
        """Turns the mouse wheel, a notch at a time, until the middle of this item is at y (video pixels) or higher."""
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QWheelEvent
        for _ in range(notches):
            if self.of_item(item).y() <= y * SS:
                return
            w = self.to_win(self.cursor)
            ev = QWheelEvent(w, self.win.mapToGlobal(w), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                             NONE, Qt.ScrollPhase.NoScrollPhase, False)
            ev.setTimestamp(clock.value // 1_000_000)
            QGuiApplication.sendEvent(self.win, ev)
            self.wait(0.12)
        raise SystemExit("the wheel didn't bring the item into view")

    def animate(self, s, fn):
        k = int(round(s * FPS))
        for i in range(1, k + 1):
            fn(ease(i / k))
            self.frame()

    def type(self, text, per=0.11):
        for ch in text:
            self.key(Qt.Key(ord(ch.upper())), ch)
            self.wait(per)

    def pt(self, x, y):
        return QPointF(x * SS, y * SS)

    def camera(self, target, zoom, s=0.9):
        if target is None:
            target = QPointF(CW / 2, CH / 2)
        elif not isinstance(target, QPointF):
            target = self.of_item(target)
        self.cam_tween = (self.n, self.n + int(s * FPS), self.cam_at(self.n), (target.x(), target.y(), zoom))

    def rect(self, item):
        if isinstance(item, QRectF):
            return item
        if isinstance(item, QPointF):
            return QRectF(item.x(), item.y(), 1, 1)
        r = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
        o = self.origin()
        return QRectF(o.x() + r.x() * SCALE, o.y() + r.y() * SCALE, r.width() * SCALE, r.height() * SCALE)

    def card_rect(self):
        return self.rect(self.card)

    def solid_spans(self):
        """Vertical spans (canvas px) of the small things a horizontal crop must not cut: text, icons, controls."""
        card = self.card_rect()
        spans = []
        for it in self.items(self.card):
            if it.childItems() or it.height() <= 0 or it.width() <= 0 or it.height() > 120:
                continue
            rc = self.rect(it)
            if rc.bottom() < card.top() or rc.top() > card.bottom():
                continue
            spans.append((rc.top() - 4 * SS, rc.bottom() + 4 * SS))
        return spans

    def fit(self, *things, pad=24, max_zoom=1.6, s=0.9):
        """Moves the camera in on these items. The window keeps its full width and its bottom edge stays above
        the caption band, so the band shows only the desktop; the top of the view falls in a gap between rows."""
        u = None
        for t in things:
            rc = self.rect(t)
            u = rc if u is None else u.united(rc)
        card = self.card_rect()
        bottom = card.bottom() + 14 * SS
        zcap = min(max_zoom, CW / (card.width() + 56 * SS))
        spans = self.solid_spans()

        def zoom_for(top):
            return (CH - BAND * SS) / (bottom - top)

        want = u.top() - pad * SS
        best = None
        for d in range(0, int(140 * SS), 2):
            for top in (want - d, want + d * 0.5):
                if top <= card.top() + 30 * SS or top >= u.top():
                    continue
                z = zoom_for(top)
                if z > zcap or z < 1.12:
                    continue
                if any(a < top < b for a, b in spans):
                    continue
                best = (top, z)
                break
            if best:
                break
        if best is None:              # no clean crop: show the whole window
            self.camera(None, 1.0, s)
            return
        top, z = best
        self.camera(QPointF(card.center().x(), top + CH / z / 2), z, s)

    def cam_at(self, n):
        if not self.cam_tween:
            return self.cam
        s, e, a, b = self.cam_tween
        t = ease((n - s) / max(1, e - s))
        # zoom moves in log space so it feels even
        z = math.exp(math.log(a[2]) + (math.log(b[2]) - math.log(a[2])) * t)
        self.cam = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, z)
        return self.cam

    def caption(self, title, sub, dur):
        self.captions.append((self.n, self.n + int(dur * FPS), title, sub))

    def set_scheme(self, scheme, dur=0.6):
        from gi.repository import Gio
        still = self.last
        Gio.Settings.new("org.gnome.desktop.interface").set_string(
            "color-scheme", "default" if scheme == "light" else "prefer-dark")
        self.wall_mix = (self.n, self.n + int(dur * FPS), self.scheme, scheme)
        self.scheme = scheme
        self.fade.append((self.n, self.n + int(dur * FPS), still))

    # -- one output frame
    def compose(self, win_img):
        out = QImage(CW, CH, QImage.Format.Format_RGB32)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        n = self.n
        # desktop
        if self.wall_mix and n < self.wall_mix[1]:
            s, e, a, b = self.wall_mix
            p.drawImage(0, 0, self.wall[a])
            p.setOpacity(ease((n - s) / max(1, e - s)))
            p.drawImage(0, 0, self.wall[b])
            p.setOpacity(1)
        else:
            p.drawImage(0, 0, self.wall[self.scheme])
        # the window, as Xvfb places it (its own shadow is part of the grab)
        o = self.origin()
        win_img.setDevicePixelRatio(1.0)
        if self.win_alpha > 0:
            p.save()
            p.setOpacity(self.win_alpha)
            cx, cy = o.x() + win_img.width() / 2, o.y() + win_img.height() / 2
            p.translate(cx, cy)
            p.scale(self.win_scale, self.win_scale)
            p.translate(-cx, -cy)
            p.drawImage(QPointF(o.x(), o.y()), win_img)
            p.restore()
        # cursor
        self.draw_cursor(p)
        p.end()
        # crossfade from a still (the light/dark switch)
        for s, e, still in self.fade:
            if s <= n < e:
                q = QPainter(out)
                q.setOpacity(1 - ease((n - s) / max(1, e - s)))
                q.drawImage(0, 0, still)
                q.end()
        self.last = out.copy()
        cx, cy, z = self.cam_at(n)
        vw, vh = CW / z, CH / z
        x0 = min(max(cx - vw / 2, 0), CW - vw)
        y0 = min(max(cy - vh / 2, 0), CH - vh)
        from PySide6.QtCore import QRect
        crop = out.copy(QRect(int(round(x0)), int(round(y0)), int(round(vw)), int(round(vh))))
        out = crop.scaled(W, H, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        out = out.convertToFormat(QImage.Format.Format_RGB32)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.draw_captions(p)
        if self.end_card is not None:
            self.end_card(p, n)
        p.end()
        self.emit(out)

    def draw_cursor(self, p):
        n = self.n
        for born, pt in self.ripples:
            t = (n - born) / (0.45 * FPS)
            if 0 <= t < 1:
                p.setPen(QPen(QColor(255, 255, 255, int(200 * (1 - t))), 2.5 * SS))
                p.setBrush(QColor(255, 255, 255, int(55 * (1 - t))))
                r = (10 + 22 * ease(t)) * SS
                p.drawEllipse(pt, r, r)
        if self.cursor_alpha <= 0:
            return
        sc = 1.3 * SS * (1 - 0.12 * self.press)
        path = QPainterPath()
        pts = [(0, 0), (0, 17), (4.2, 13.2), (7, 19.5), (9.6, 18.4), (6.9, 12.3), (12.3, 12.3)]
        path.moveTo(*pts[0])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        path.closeSubpath()
        p.save()
        p.translate(self.cursor)
        p.scale(sc, sc)
        p.setOpacity(self.cursor_alpha)
        p.translate(0.6, 1.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawPath(path)
        p.translate(-0.6, -1.2)
        p.setPen(QPen(QColor(20, 20, 20), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(QColor(255, 255, 255))
        p.drawPath(path)
        p.restore()

    def draw_captions(self, p):
        n = self.n
        for s, e, title, sub in self.captions:
            if not s <= n < e:
                continue
            k = int(0.3 * FPS)
            a = min(ease((n - s) / k), ease((e - n) / k))
            rise = (1 - a) * 10
            fm_t, fm_s = QFontMetricsF(self.title_font), QFontMetricsF(self.sub_font)
            bw = max(fm_t.horizontalAdvance(title), fm_s.horizontalAdvance(sub) if sub else 0) + 56
            bh = 86 if sub else 54
            box = QRectF((W - bw) / 2, H - BAND / 2 - bh / 2 + 6 + rise, bw, bh)
            p.setOpacity(a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 10, 22, 200))
            p.drawRoundedRect(box, 20, 20)
            p.setPen(QPen(QColor(255, 255, 255, 34), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 20, 20)
            p.setPen(QColor(255, 255, 255))
            p.setFont(self.title_font)
            p.drawText(QRectF(box.x(), box.y() + 9, bw, 40), Qt.AlignmentFlag.AlignHCenter, title)
            if sub:
                p.setPen(QColor(255, 255, 255, 205))
                p.setFont(self.sub_font)
                p.drawText(QRectF(box.x(), box.y() + 50, bw, 28), Qt.AlignmentFlag.AlignHCenter, sub)
            p.setOpacity(1)

    def emit(self, img):
        if self.probe is not None:
            if self.n % int(OPTS.get("every", "30")) == 0:
                self.probe.mkdir(parents=True, exist_ok=True)
                img.save(str(self.probe / f"f{self.n:05d}.png"))
            return
        if self.ff is None:
            self.ff = subprocess.Popen(
                ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
                 "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "8",
                 "-pix_fmt", "yuv444p", "-map_metadata", "-1", str(OUT)], stdin=subprocess.PIPE)
        self.ff.stdin.write(bytes(img.constBits())[: W * H * 4])

    def close(self):
        if self.ff:
            self.ff.stdin.close()
            self.ff.wait()


def main():
    harden_environment()
    demo.prepare()
    from gi.repository import Gio
    bg = Gio.Settings.new("org.gnome.desktop.background")
    bg.set_string("picture-uri", f"file://{WALL}/wallpaper-light.jpg")
    bg.set_string("picture-uri-dark", f"file://{WALL}/wallpaper-dark.jpg")
    bg.set_string("picture-options", "zoom")
    running = start(["elite-app"], {})
    if running is None:
        return 2
    win = running.win
    # centre the window on the screen, above the caption band
    for _ in range(50):
        running.app.processEvents()
    lw = CW / SCALE
    g = win.geometry()
    cr = running.card.mapRectToScene(QRectF(0, 0, running.card.width(), running.card.height()))
    win.setPosition(int((lw - g.width()) / 2), int(CARD_TOP * SS / SCALE - cr.y()))
    rec = Recorder(running)
    rec.mouse(QEvent.Type.MouseMove, rec.cursor, Qt.MouseButton.NoButton)     # off the desktop map: nothing lit up
    import time
    t0 = time.monotonic()
    while time.monotonic() - t0 < 3.0:     # fonts, first pages, effects (real time)
        running.app.processEvents()
    import scenes
    scenes.run(rec)
    rec.close()
    print("frames", rec.n, f"{rec.n / FPS:.2f}s", file=sys.stderr)
    for s, e, title, _sub in rec.captions:
        print(f"caption {s / FPS:6.2f}-{e / FPS:6.2f} {title}", file=sys.stderr)
    running.app.quit()
    running.look.close()
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
