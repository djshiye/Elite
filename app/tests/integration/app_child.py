"""Child process for test_app_boot.py: starts the real app in demo mode, visits every page, the
takeover sheet and the editor of every structured setting, opens a module from the overview's map
with the keyboard, and prints as one JSON line (after 'RESULT ') what Qt said, every control that
does nothing when pressed and where focus went. Not a test itself."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QEvent, QMetaObject, Qt, QtMsgType, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent  # noqa: E402

messages: list[str] = []


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        messages.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)

from elite_app.application import start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

SETTLE = 250
# A press of a button reaches one of these; a button with none of them connected does nothing.
PRESS_SIGNALS = ("clicked()", "toggled()", "pressed()", "released()", "pressAndHold()", "doubleClicked()")


def _items(root):
    """Every visible item under root, the popups' layer included (it hangs off the window's root)."""
    out, stack = [], [root]
    while stack:
        it = stack.pop()
        if it is None or not it.isVisible():
            continue
        out.append(it)
        stack.extend(it.childItems())
    return out


def _dead(item) -> bool:
    if not item.inherits("QQuickAbstractButton") or not item.isEnabled():
        return False
    mo = item.metaObject()
    for sig in PRESS_SIGNALS:
        i = mo.indexOfSignal(sig)
        if i >= 0 and item.isSignalConnected(mo.method(i)):
            return False
    return True


def _name(item) -> str:
    for p in ("text", "accessibleName", "tip"):
        v = item.property(p)
        if isinstance(v, str) and v:
            return v
    return ""


def main() -> int:
    harden_environment()
    prepare()
    app = QGuiApplication(["elite-app"])
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    card, win = running.card, running.win
    mods = [m["id"] for m in running.bridge.property("modules")]
    steps = [("page", "overview"), ("page", "updates")]
    steps += [("page", m) for m in mods] + [("page", "all:" + m) for m in mods]
    steps += [("search", "panel"), ("search", ""), ("overlay", "takeover"), ("overlay", "")]
    steps += [("editors", m) for m in mods]
    steps += [("keys", "map")]
    seen, dead, editors, focus = [], [], [], []

    counts = {}

    def audit(where):
        items = _items(win.contentItem())
        counts[where] = sum(1 for it in items if it.inherits("QQuickAbstractButton"))
        for it in items:
            if _dead(it):
                dead.append({"where": where, "type": it.metaObject().className(), "objectName": it.objectName(),
                             "name": _name(it)})

    def open_popups():
        """Open sheets, alerts and menus: their items sit in the window's overlay; the popup owns its item."""
        return [it.parent() for it in _items(win.contentItem()) if it.inherits("QQuickPopupItem")]

    def edit_buttons():
        return [it for it in _items(card) if it.objectName().startswith("edit-") and it.isEnabled()]

    def run_editors(mid, then):
        """Open each structured setting's editor on the module's All settings page, look, close it."""
        buttons = edit_buttons()

        def one(i):
            if i >= len(buttons):
                then()
                return
            b = buttons[i]
            QMetaObject.invokeMethod(b, "clicked")

            def look():
                pops = open_popups()
                editors.append({"module": mid, "key": b.objectName()[5:], "opened": len(pops)})
                audit(f"editor {mid} {b.objectName()[5:]}")
                for p in pops:
                    QMetaObject.invokeMethod(p, "close")
                QTimer.singleShot(SETTLE, lambda: one(i + 1))
            QTimer.singleShot(SETTLE, look)
        one(0)

    def keys_map(then):
        """The map from the keyboard: Tab to it, Enter on a part. The part's page opens and focus
        goes to its title, with the ring showing (not left on the overview, which is hidden)."""
        def press():
            parts = [it for it in _items(card) if it.objectName() == "overviewMap"]
            if not parts:
                focus.append({"case": "map-enter", "error": "no map on the overview"})
                then()
                return
            parts[0].forceActiveFocus(Qt.FocusReason.TabFocusReason)
            # A key press and release as the window gets them (Qt's test module is a separate package
            # on Ubuntu, and the installed-package test runs on each distro's own Qt).
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QGuiApplication.sendEvent(win, QKeyEvent(kind, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r"))
            QTimer.singleShot(SETTLE * 2, look)

        def look():
            fi = win.activeFocusItem()
            focus.append({"case": "map-enter", "shown": card.property("shownPage"),
                          "focus": fi.objectName() if fi is not None else None,
                          "visible": bool(fi is not None and fi.isVisible()),
                          "ring": bool(fi is not None and fi.property("ring"))})
            then()
        # The offscreen screen is 800 x 600, where the map gives way to a list: room for the map.
        win.resize(1400, 900)
        card.setProperty("page", "overview")
        QTimer.singleShot(SETTLE * 2, press)

    def step(i=0):
        if i:
            seen.append({"step": steps[i - 1], "shown": card.property("shownPage")})
            audit(f"{steps[i - 1][0]} {steps[i - 1][1]}")
        if i >= len(steps):
            app.quit()
            return
        kind, value = steps[i]
        if kind == "keys":
            keys_map(lambda: step(i + 1))
            return
        if kind == "editors":
            card.setProperty("page", "all:" + value)
            QTimer.singleShot(SETTLE * 2, lambda: run_editors(value, lambda: step(i + 1)))
            return
        card.setProperty({"page": "page", "search": "searchText", "overlay": "overlay"}[kind], value)
        QTimer.singleShot(SETTLE, lambda: step(i + 1))

    QTimer.singleShot(800, step)
    rc = app.exec()
    running.look.close()
    print("RESULT " + json.dumps({"started": True, "rc": rc, "modules": mods, "seen": seen, "dead": dead,
                                  "editors": editors, "focus": focus, "buttons": counts,
                                  "pagesMade": card.property("pagesMade"),
                                  "messages": messages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
