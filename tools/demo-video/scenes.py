"""The shot list of the Elite demo video (about 41 s at 60 fps). record_demo.py runs it."""
import os

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage

FPS, W, H = 60, 1920, 1080


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)

SIDEBAR_RIGHT = 700


def of_class(r, name):
    hits = [it for it in r.items() if it.metaObject().className().startswith(name + "_QML")]
    if not hits:
        raise SystemExit(f"not found: class {name}")
    return hits[0]


def sliders(r):
    hits = [it for it in r.items() if it.metaObject().className().startswith("Slider_QML")]
    hits.sort(key=lambda it: r.of_item(it).y())
    return hits


def handle(r, sl, value=None):
    inner = next(c for c in sl.childItems() if c.property("visualPosition") is not None)
    hd = inner.property("handle")
    if value is None:
        return r.of_item(hd)
    f, t = inner.property("from"), inner.property("to")
    frac = (value - f) / (t - f)
    lp, aw = inner.property("leftPadding"), inner.property("availableWidth")
    x = lp + frac * (aw - hd.width()) + hd.width() / 2
    return r.of_item(inner, dx=x - inner.width() / 2)


def run(r):
    # ---- 1. hook: open close on the live desktop map, then pull back to the whole app --------------------------
    r.cursor_alpha = 0.0
    r.fit(r.find("Your desktop"), of_class(r, "DesktopMap"), s=0.0)
    r.cam, r.cam_tween = r.cam_tween[3], None
    r.caption("Elite", "Ten GNOME extensions. One app.", 3.3)
    r.wait(0.5)
    r.camera(None, 1.0, s=2.2)
    r.wait(2.6)

    # ---- 2. takeover ----------------------------------------------------------------------------------------
    r.cursor = r.pt(1300, 820)
    r.animate(0.3, lambda t: setattr(r, "cursor_alpha", t))
    r.caption("Already had some of them?", "Elite takes them over and keeps your settings.", 4.8)
    r.click(r.find("Review…"), s=0.8, after=0.15)
    r.fit(r.find("Extensions you already had"), r.find("Done"))
    r.move(r.pt(1640, 560), s=0.8)
    r.wait(2.0)
    r.camera(None, 1.0, s=0.9)
    r.click(r.find("Done"), s=0.7, after=0.9)

    # ---- 3. the desktop map ---------------------------------------------------------------------------------
    r.caption("See what each one does", "Point at a part of your desktop.", 3.4)
    glass = r.of_item(r.find("Glass"))
    r.fit(r.find("Your desktop"), of_class(r, "DesktopMap"))
    r.move(r.find("Taskbar"), s=0.9)
    r.wait(1.0)
    r.move(glass, s=0.6)
    r.wait(0.9)
    r.camera(None, 1.0, s=0.9)

    # ---- 4. a setting, live ---------------------------------------------------------------------------------
    r.click(r.find("Fedora Glass", right=SIDEBAR_RIGHT), s=0.8, after=0.5)
    r.caption("Change any setting", "It applies at once, and one click puts it back.", 5.2)
    r.move(r.pt(1250, 640), s=0.5)
    r.scroll(260, s=0.8)
    r.wait(0.2)
    sl = sliders(r)[0]
    h = handle(r, sl)
    r.fit(r.find("Look", left=SIDEBAR_RIGHT), sl)
    r.move(h, s=0.8)
    r.wait(0.15)
    r.drag(handle(r, sl, sl.property("from") + 0.75 * (sl.property("to") - sl.property("from"))), s=1.1)
    r.wait(0.9)
    r.camera(None, 1.0, s=0.9)

    # ---- 5. on and off --------------------------------------------------------------------------------------
    r.click(r.find("Dash to Panel", right=SIDEBAR_RIGHT), s=0.8, after=0.5)
    r.caption("Turn each one on or off", "One switch for each, and it applies at once.", 3.6)
    sw = r.named("moduleSwitch")
    r.fit(r.named("pageHeading"), sw)
    r.click(sw, s=0.8, after=1.2)
    r.click(sw, s=0.2, after=0.8)
    r.camera(None, 1.0, s=0.9)

    # ---- 6. search ------------------------------------------------------------------------------------------
    r.caption("Search every setting of all ten", "Hundreds of settings, one search field.", 3.8)
    r.fit(r.named("sidebarSearch"))
    r.click(r.named("sidebarSearch"), s=0.7, after=0.2)
    r.type("panel", per=0.07)
    r.wait(2.0)
    r.camera(None, 1.0, s=0.9)
    r.key(Qt.Key.Key_Escape)
    r.wait(0.3)

    # ---- 7. light and dark ----------------------------------------------------------------------------------
    r.click(r.find("Overview", right=SIDEBAR_RIGHT), s=0.7, after=0.4)
    r.caption("Light or dark, like the rest of GNOME", "It follows your style and accent colour.", 3.4)
    r.wait(0.5)
    r.set_scheme("light", dur=0.7)
    r.wait(2.4)

    # ---- 8. updates -----------------------------------------------------------------------------------------
    r.click(r.find("Updates", right=SIDEBAR_RIGHT), s=0.7, after=0.4)
    r.caption("Each one updates by itself", "As soon as it has a new release, with the rest of your system.", 3.2)
    r.move(r.pt(1500, 700), s=0.8)
    r.wait(1.9)
    r.caption("An update turned out bad?", "Go back to the version you had. Your settings stay.", 6.2)
    r.fit(r.named("recentlyUpdated"))
    r.click(r.named("goBack-spawn"), s=0.8, after=1.5)
    r.click(r.named("undoGo"), s=0.7, after=2.4)
    r.camera(None, 1.0, s=0.8)
    r.click(r.named("undoClose"), s=0.6, after=0.4)

    # ---- 9. end card ----------------------------------------------------------------------------------------
    end_card(r)


def end_card(r):
    big = QFont("Adwaita Sans", 76)
    big.setWeight(QFont.Weight.Bold)
    mid = QFont("Adwaita Sans", 26)
    small = QFont("Adwaita Sans", 21)
    small.setWeight(QFont.Weight.DemiBold)
    icon = QImage(os.path.join(os.environ.get("REC_ASSETS", "/opt/rec/assets"), "icon.png"))

    def leave(t):
        r.win_alpha = 1 - t
        r.win_scale = 1 - 0.03 * t
        r.cursor_alpha = 1 - t
    r.animate(0.6, leave)
    start = r.n

    def draw(p, n):
        t = ease((n - start) / (0.9 * FPS))
        p.setOpacity(t)
        p.fillRect(QRectF(0, 0, W, H), QColor(12, 10, 34, 165))
        y = H / 2 - 190 + (1 - t) * 18
        if not icon.isNull():
            p.drawImage(QRectF(W / 2 - 72, y, 144, 144), icon)
        p.setPen(QColor(255, 255, 255))
        p.setFont(big)
        p.drawText(QRectF(0, y + 160, W, 110), Qt.AlignmentFlag.AlignHCenter, "Elite")
        p.setFont(mid)
        p.setPen(QColor(255, 255, 255, 230))
        p.drawText(QRectF(0, y + 282, W, 44), Qt.AlignmentFlag.AlignHCenter,
                   "Ten GNOME extensions in one app")
        p.setPen(QColor(255, 255, 255, 200))
        p.drawText(QRectF(0, y + 330, W, 44), Qt.AlignmentFlag.AlignHCenter,
                   "Fedora 45  \u00b7  Ubuntu 26.10  \u00b7  Arch  \u00b7  GNOME 51 or newer")
        p.setFont(small)
        p.setPen(QColor(255, 255, 255, 215))
        p.drawText(QRectF(0, y + 398, W, 36), Qt.AlignmentFlag.AlignHCenter, "github.com/djshiye/Elite")
        p.setOpacity(1)

    r.end_card = draw
    r.wait(3.0)
