"""Child process for test_app_boot.py: starts the real app in demo mode, visits every page, the
takeover sheet and the editor of every structured setting, opens a module from the overview's map
with the keyboard, and prints as one JSON line (after 'RESULT ') what Qt said, every control that
does nothing when pressed and where focus went. Not a test itself."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QEvent, QMetaObject, Qt, QtMsgType, QTimer, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QAccessible, QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlComponent  # noqa: E402

messages: list[str] = []


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        messages.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)

from elite_app.application import QML_DIR, start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

SETTLE = 250
# The Store as the screens use it, beyond what a page shows: an Everbar menu written and reset
# through the adapter (its two lists together), the program check, About's data and the wording of
# a reordered list.
STORE_PROBE = b"""
import QtQuick
import Elite
QtObject {
    property string result: ""
    function snap(x) { return JSON.parse(JSON.stringify(x)) }
    Component.onCompleted: {
        var d = "everbar", k = "show-apps-button-context-menu", r = {}
        var row = Store.row(d, k)
        r.kind = row ? row.kind : ""
        r.jsonKind = (Store.row(d, "context-menu-entries") || {}).kind || ""
        r.pairShownOnce = Store.row(d, "show-apps-button-context-menu-titles") === null
        r.before = snap(Store.value(d, k))
        r.set = Store.setValue(d, k, [["Files", "nautilus"], [" Terminal ", "TERMINALSETTINGS"], ["", ""]])
        r.after = snap(Store.value(d, k))
        r.commands = snap(Store.stored(d, "show-apps-button-context-menu-commands", null))
        r.titles = snap(Store.stored(d, "show-apps-button-context-menu-titles", null))
        r.changed = Store.isChanged(d, k)
        r.listed = Store.changedKeys(d).indexOf(k) >= 0
        r.summary = Store.fmt(row, Store.value(d, k))
        r.reset = Store.reset(d, k)
        r.afterReset = snap(Store.value(d, k))
        r.changedAfterReset = Store.isChanged(d, k)
        r.json = Store.setValue(d, "context-menu-entries", [["Disks", "gnome-disks"]])
        r.jsonStored = Store.stored(d, "context-menu-entries", "")
        r.jsonValue = snap(Store.value(d, "context-menu-entries"))
        r.jsonReset = Store.reset(d, "context-menu-entries")
        r.hasSh = Store.hasProgram("sh")
        r.hasNone = Store.hasProgram("no-such-program-for-elite")
        r.licence = [Store.licenceName, Store.licenceText.indexOf("Apache License") >= 0]
        r.links = [Store.websiteUrl, Store.issuesUrl]
        var list = { kind: "strv", "default": ["a", "b"] }
        r.reordered = [Store.describeChanged(list, ["b", "a"]), Store.describeDefault(list, ["b", "a"])]
        result = JSON.stringify(r)
    }
}
"""
# What a screen reader hears from a slider and a stepper, at Elite's default and away from it.
CONTROLS_PROBE = b"""
import QtQuick
import Elite
Column {
    width: 600
    Slider { objectName: "slider-at-default"; accessibleName: "Size"; from: 0; to: 10; stepSize: 1; value: 0
             defaultValue: 0; format: function(x) { return x === 0 ? "Automatic" : x + " px" } }
    Slider { objectName: "slider-changed"; accessibleName: "Size"; from: 0; to: 10; stepSize: 1; value: 4
             defaultValue: 0; format: function(x) { return x === 0 ? "Automatic" : x + " px" } }
    Slider { objectName: "slider-beyond-the-end"; accessibleName: "Size"; from: 0; to: 10; stepSize: 1; value: 14
             defaultValue: 0; format: function(x) { return x === 0 ? "Automatic" : x + " px" } }
    Stepper { objectName: "stepper-at-default"; accessibleName: "Gap"; from: 0; to: 10; value: 0; defaultValue: 0
              unit: "px"; special: ({"0": "Automatic"}) }
    Stepper { objectName: "stepper-changed"; accessibleName: "Gap"; from: 0; to: 10; value: 3; defaultValue: 0
              unit: "px"; special: ({"0": "Automatic"}) }
    Stepper { objectName: "stepper-number-at-default"; accessibleName: "Gap"; from: 0; to: 40; value: 18
              defaultValue: 18; unit: "px" }
}
"""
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


def reader_main() -> int:
    """With accessibility on, as with a screen reader running: the pages are still made in the background,
    so a first visit is ready to be read at once."""
    harden_environment()
    prepare()
    app = QGuiApplication(["elite-app"])
    QAccessible.setActive(True)
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    card, out = running.card, {"started": True, "modules": [m["id"] for m in running.bridge.property("modules")]}

    def opened():
        out["afterOpening"] = card.property("pagesMade")
        out["shown"] = card.property("shownPage")
        app.quit()

    # With a reader on, the pages wait until the window has been active for a second (8 s at most),
    # then come one at a time: wait for all of them, however slow the machine, up to 20 s.
    want, began = 3 + len(out["modules"]), time.monotonic()

    def later():
        made = card.property("pagesMade")
        if made < want and time.monotonic() - began < 20:
            QTimer.singleShot(100, later)
            return
        out["background"] = card.property("backgroundPages")
        out["afterStart"] = made
        out["madeWithin"] = round(time.monotonic() - began, 1)
        card.setProperty("page", "spawn")
        QTimer.singleShot(SETTLE * 2, opened)
    QTimer.singleShot(1000, later)
    app.exec()
    running.look.close()
    out["messages"] = messages
    print("RESULT " + json.dumps(out))
    return 0


def main() -> int:
    if "--screen-reader" in sys.argv:
        return reader_main()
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
    steps += [("overlay", "shortcuts"), ("overlay", ""), ("overlay", "about"), ("overlay", "")]
    steps += [("store", "probe"), ("store", "controls")]
    steps += [("editors", m) for m in mods]
    steps += [("keys", "map"), ("keys", "sidebar")]
    seen, dead, editors, focus, store = [], [], [], [], {}

    counts, popups = {}, {}

    def audit(where):
        items = _items(win.contentItem())
        counts[where] = sum(1 for it in items if it.inherits("QQuickAbstractButton"))
        popups[where] = sum(1 for it in items if it.inherits("QQuickPopupItem") and it.isVisible())
        for it in items:
            if _dead(it):
                dead.append({"where": where, "type": it.metaObject().className(), "objectName": it.objectName(),
                             "name": _name(it)})

    def open_popups():
        """Open sheets, alerts and menus: their items sit in the window's overlay; the popup owns its item."""
        return [it.parent() for it in _items(win.contentItem()) if it.inherits("QQuickPopupItem")]

    def edit_buttons():
        return [it for it in _items(card) if it.objectName().startswith("edit-") and it.isEnabled()]

    def every_row(then):
        """All settings makes a row only as it comes near the view, and lets it go once the view has left it
        far behind. makeAll() makes every row and keeps them until the rows change, so every editor can open."""
        for rows in [it for it in _items(card.property("currentPage")) if it.objectName() == "rows"]:
            QMetaObject.invokeMethod(rows, "makeAll")
        flick = next((it for it in _items(card.property("currentPage"))
                      if it.inherits("QQuickFlickable") and it.property("contentHeight") > it.height()), None)
        if flick is None:
            then()
            return

        def down(last_count=-1, still=0):
            end = max(0.0, flick.property("contentHeight") - flick.height())
            y = flick.property("contentY")
            rows = sum(1 for it in _items(card) if it.metaObject().className().startswith("SettingRow_QML"))
            if y >= end and rows == last_count and still >= 2:
                flick.setProperty("contentY", 0)
                QTimer.singleShot(SETTLE, then)
                return
            flick.setProperty("contentY", min(end, y + flick.height() * 0.8))
            QTimer.singleShot(60, lambda: down(rows, still + 1 if rows == last_count else 0))
        down()

    def run_editors(mid, then):
        """Open each structured setting's editor on the module's All settings page, look, close it."""
        every_row(lambda: (audit(f"all:{mid}, every row"), editors_on(mid, then)))

    def editors_on(mid, then):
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

    def keys_sidebar(then):
        """Home and End in the sidebar after a row was clicked: the focused row follows the page shown
        (review 12-11, with Orca: Return on a row, then Home, opened the Overview with focus left on
        the old row, because the click's write had removed currentIndex's binding)."""
        lists = [it for it in _items(card) if it.objectName() == "sidebarList"]
        rows = [it for it in _items(lists[0]) if it.property("eid") == "wheelguard"] if lists else []
        if not rows:
            focus.append({"case": "sidebar-home", "error": "no sidebar row for wheelguard"})
            then()
            return
        lists[0].forceActiveFocus(Qt.FocusReason.TabFocusReason)
        QMetaObject.invokeMethod(rows[0], "clicked")

        def key(k, case, after):
            def send():
                for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                    QGuiApplication.sendEvent(win, QKeyEvent(kind, k, Qt.KeyboardModifier.NoModifier))
                QTimer.singleShot(SETTLE * 2, look)

            def look():
                fi, cur = win.activeFocusItem(), lists[0].property("currentItem")
                focus.append({"case": case, "shown": card.property("shownPage"),
                              "row": cur.property("eid") if cur is not None else None,
                              "focus": fi.property("eid") if fi is not None else None})
                after()
            QTimer.singleShot(SETTLE * 2, send)
        key(Qt.Key.Key_Home, "sidebar-home", lambda: key(Qt.Key.Key_End, "sidebar-end", then))

    def controls_probe(then):
        comp = QQmlComponent(running.engine)
        comp.setData(CONTROLS_PROBE, QUrl.fromLocalFile(str(QML_DIR / "ControlsProbe.qml")))
        obj = comp.create()
        if obj is None:
            store["controlsErrors"] = [e.toString() for e in comp.errors()]
            QTimer.singleShot(SETTLE, then)
            return
        obj.setParent(win.contentItem())     # owned by the window while it is looked at
        obj.setParentItem(win.contentItem())
        keep = (comp, obj)

        def look():
            said = {}
            for it in _items(obj):
                iface = QAccessible.queryAccessibleInterface(it)
                if iface is None or iface.role() not in (QAccessible.Role.Slider, QAccessible.Role.SpinBox):
                    continue
                named = it
                while named is not None and not named.objectName():
                    named = named.parentItem()
                said[named.objectName() if named is not None else "?"] = iface.text(QAccessible.Text.Description)
            store["controls"] = said
            keep[1].setParentItem(None)
            keep[1].deleteLater()
            then()
        QTimer.singleShot(SETTLE, look)

    def store_probe(then):
        comp = QQmlComponent(running.engine)
        comp.setData(STORE_PROBE, QUrl.fromLocalFile(str(QML_DIR / "StoreProbe.qml")))
        obj = comp.create()
        if obj is None:
            store["errors"] = [e.toString() for e in comp.errors()]
        else:
            store.update(json.loads(obj.property("result") or "{}"))
            obj.deleteLater()
        QTimer.singleShot(SETTLE, then)

    def step(i=0):
        if i:
            seen.append({"step": steps[i - 1], "shown": card.property("shownPage")})
            audit(f"{steps[i - 1][0]} {steps[i - 1][1]}")
        if i >= len(steps):
            app.quit()
            return
        kind, value = steps[i]
        if kind == "keys":
            {"map": keys_map, "sidebar": keys_sidebar}[value](lambda: step(i + 1))
            return
        if kind == "store":
            {"probe": store_probe, "controls": controls_probe}[value](lambda: step(i + 1))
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
                                  "editors": editors, "focus": focus, "buttons": counts, "popups": popups, "store": store,
                                  "pagesMade": card.property("pagesMade"),
                                  "messages": messages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
