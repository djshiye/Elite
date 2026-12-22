"""The window shell's launcher logic: start size, Wayland margins, tiling, input region, pixel ratio.

It drives a Window.qml-style QQuickWindow (properties tiled, geometryCall, margin, maximized, flat)
and the App item inside it (property windowDpr). Order and behaviour follow the design prototype's
tools/run_window.py; only the structure and the guards differ. Nothing is written to disk here.
"""

from __future__ import annotations

import logging
import os
import time

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QTimer, Slot
from PySide6.QtGui import QGuiApplication, QRegion

from .wayland import QtWaylandPrivate

log = logging.getLogger("elite.window")

CARD = (1180, 700)          # the card on an ordinary screen: about the screen's shape, so the Overview fills it
ORDINARY = 1920             # up to this screen width
GROW = 0.5                  # on wider ones it gains up to this share of its width,
GROW_OVER = 1650            # a full card width more for each of these px
MIN_CARD = (640, 520)
SHADOW = 20                 # Window.qml's shadowMargin
GRIP = 10                   # resize grip outside the card, inside the input region
PANELS = 48                 # room for GNOME's top bar and a panel (Wayland doesn't tell apps the work area)


def start_size(avail_w: int, avail_h: int) -> tuple[int, int]:
    """The card's start size: 1180 x 700, larger on a screen over 1920 wide (1638 at 2560, up to 1.5 times;
    its height grows two thirds as much, so the Overview's map and list fill it), but fitting the screen
    with room for panels, and under 75% of its area (GNOME maximizes new windows that nearly fill the
    work area)."""
    aw, ah = avail_w, avail_h - PANELS
    grow = max(0.0, min(GROW, (aw - ORDINARY) / GROW_OVER))
    w, h = CARD[0] * (1 + grow), CARD[1] * (1 + grow * 2 / 3)
    s = min(1.0, (0.75 * aw * ah / (w * h)) ** 0.5, (ah - 2 * SHADOW) / h, (aw - 2 * SHADOW) / w)
    return max(MIN_CARD[0], round(w * s)), max(MIN_CARD[1], round(h * s))


class DprWatch(QObject):
    """Hands the window's own device pixel ratio to the App (App.windowDpr). On Wayland with
    fractional scaling the screen reports its whole-number scale (2 at 125% and 150%), while the
    window draws at 1.25 or 1.5; hairlines drawn from the screen's ratio fall between pixels."""

    def __init__(self, win, app_item):
        super().__init__(win)
        self.win, self.app_item = win, app_item
        win.installEventFilter(self)
        self.sync()

    def sync(self):
        r = float(self.win.devicePixelRatio())
        if r > 0 and abs(float(self.app_item.property("windowDpr") or 0) - r) > 1e-6:
            self.app_item.setProperty("windowDpr", r)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.DevicePixelRatioChange, QEvent.Type.Expose):
            QTimer.singleShot(0, self.sync)
        return False


class FirstFrame(QObject):
    """Calls then once: when the window's first frame is on the screen, or after a second when it draws none (a window
    that nobody can see)."""

    def __init__(self, win, then, at_most_ms: int = 1000):
        super().__init__(win)
        self._win, self._then = win, then
        win.frameSwapped.connect(self._drawn)       # the render thread says so, and this runs on the window's
        self._timer = QTimer(self, singleShot=True, interval=at_most_ms)
        self._timer.timeout.connect(self._drawn)
        self._timer.start()

    @Slot()
    def _drawn(self):
        then, self._then = self._then, None
        if then is not None:                        # a second frame may have been under way
            self._timer.stop()
            self._win.frameSwapped.disconnect(self._drawn)
            then()


class WindowShell(QObject):
    def __init__(self, win, app_item, private: QtWaylandPrivate | None = None):
        super().__init__(win)
        self.win, self.app_item = win, app_item
        self.wl = private or QtWaylandPrivate(allow=os.environ.get("ELITE_WINDOW_GEOMETRY", "").lower() != "off")
        self.card = (0, 0)
        self._applied: int | None = None   # the margin last sent to Wayland
        self._busy = False
        self._dpr_watch = DprWatch(win, app_item)

    # -- start ---------------------------------------------------------------------------------
    def start(self):
        """Before the first show: the platform window, then the margins, then the size. Then show."""
        win = self.win
        ag = win.screen().availableGeometry()
        self.card = start_size(ag.width(), ag.height())
        win.create()
        if self.wl.set_margins(win, SHADOW):
            self._applied = SHADOW
            win.setProperty("geometryCall", True)
        win.resize(self.card[0] + 2 * SHADOW, self.card[1] + 2 * SHADOW)
        self._log_start()

        for sig in (win.widthChanged, win.heightChanged, win.visibilityChanged):
            sig.connect(lambda *_: QTimer.singleShot(0, self.update))
        win.show()
        QTimer.singleShot(0, self.update)
        # Qt drops an input region set before the window's surface exists: set it again once the
        # window is mapped (activation follows mapping), and shortly after showing.
        win.activeChanged.connect(lambda: QTimer.singleShot(0, self.update))
        QTimer.singleShot(400, self.update)

    def _log_start(self):
        from PySide6.QtCore import qVersion

        platform = QGuiApplication.platformName()
        line = (f"Qt {qVersion()} on {platform}, card {self.card[0]} x {self.card[1]}, "
                f"geometry call {'on' if self.win.property('geometryCall') else 'off'}, "
                f"tiling {'read' if self.wl.tiling_available else 'not read'}")
        if self.wl.offset:
            line += f" (QPlatformWindow at +{self.wl.offset})"
        log.info(line)
        for note in self.wl.notes:
            log.info(note)
        if os.environ.get("XDG_SESSION_TYPE") == "wayland" and platform != "wayland":
            log.warning("The session is Wayland but Qt runs on %s: XWayland is blurry at fractional scales "
                        "and gets no margins.", platform)

    # -- after every change --------------------------------------------------------------------
    def update(self):
        if self._busy:
            return
        self._busy = True
        try:
            win = self.win
            t = self.wl.tiling(win)
            if t is not None:
                win.setProperty("tiled", bool(t) and not win.property("maximized"))
            elif QGuiApplication.platformName() == "wayland" and win.screen() is not None:
                # Without Qt's private calls (a Qt release Elite has not tested) Wayland doesn't say
                # a window is tiled. One as tall as the screen less two panels and half its width (less
                # a side panel) is taken as tiled, so its card fills the tile instead of leaving a
                # transparent gap at the edges; a floating window dragged to full height keeps its card.
                sg = win.screen().geometry()
                tall = win.height() >= sg.height() - 2 * PANELS
                half = sg.width() / 2 - PANELS <= win.width() <= sg.width() / 2 + 1
                win.setProperty("tiled", tall and half and not win.property("maximized"))
            m = int(win.property("margin"))
            if win.property("geometryCall") and self._applied != m and self.wl.set_margins(win, m):
                self._applied = m
            if QGuiApplication.platformName() == "wayland":
                # Qt keeps a region it was given before the surface existed and then skips the same
                # region again, so clear it first: the region is always sent. It is surface state,
                # so it takes effect with the next frame, which update() asks for.
                win.setMask(QRegion())
                if m > 0:
                    w, h = win.width(), win.height()
                    win.setMask(QRegion(QRect(m - GRIP, m - GRIP, w - 2 * m + 2 * GRIP, h - 2 * m + 2 * GRIP)))
                win.update()
        finally:
            self._busy = False

    # -- for test drivers ----------------------------------------------------------------------
    def buttons(self) -> dict:
        """Window buttons and sidebar rows in window coordinates. Only what is showing, and never the
        pages: a walk over every item of every page took 50 to 110 ms of the GUI thread, which showed up
        as slow frames in the very measurements this serves."""
        out, stack = {}, [self.win.contentItem()]
        while stack:
            it = stack.pop()
            if not it.isVisible() or it.objectName() == "pages":
                continue
            stack.extend(it.childItems())
            if it.metaObject().indexOfProperty("text") < 0 or it.width() <= 0:
                continue
            t = it.property("text")
            p = it.mapToScene(QPointF(0, 0))
            box = [round(p.x()), round(p.y()), round(it.width()), round(it.height())]
            if t in ("Close", "Minimize", "Maximize", "Restore"):
                out[t] = box
            elif it.metaObject().indexOfProperty("eid") >= 0:
                out["row:" + str(it.property("eid"))] = box
        return out

    def controls(self) -> dict:
        """The settings' controls on the page showing now ("setting-<key>"), in window coordinates. Only
        the current page, and only for a test that asks for them (see application.py)."""
        page = self.app_item.property("currentPage")
        out, stack = {}, [page] if page is not None else []
        while stack:
            it = stack.pop()
            if not it.isVisible():
                continue
            stack.extend(it.childItems())
            if it.objectName().startswith("setting-") and it.width() > 0:
                p = it.mapToScene(QPointF(0, 0))
                out[it.objectName()] = [round(p.x()), round(p.y()), round(it.width()), round(it.height())]
        return out

    def state(self) -> dict:
        from PySide6.QtCore import qVersion

        win = self.win
        g = win.geometry()
        return dict(
            t=round(time.time(), 2), platform=QGuiApplication.platformName(), qt=qVersion(),
            dpr=win.devicePixelRatio(), screenDpr=win.screen().devicePixelRatio() if win.screen() else None,
            windowDpr=self.app_item.property("windowDpr"), geometry=[g.x(), g.y(), g.width(), g.height()],
            card=list(self.card), visibility=str(win.visibility()).split(".")[-1], margin=win.property("margin"),
            tiled=win.property("tiled"), flat=win.property("flat"), tiling=self.wl.tiling(win),
            applied=self._applied, geometryCall=win.property("geometryCall"), offset=self.wl.offset,
            marginsAvailable=self.wl.margins_available, tilingAvailable=self.wl.tiling_available,
            notes=list(self.wl.notes), buttons=self.buttons(),
        )
