"""Child process for test_quiet_pages.py: a small QML window with an Item of pages, and QuietPages in
Qt's accessibility hook on top of a recording hook that stands in for Qt's own bridge to the screen
reader. Prints one line, RESULT {json}: for each step, how many updates about the page reached the
recording hook. Run with QT_QPA_PLATFORM=offscreen."""
import ctypes
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import shiboken6  # noqa: E402
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QCoreApplication, QElapsedTimer, QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402

from elite_app.native import a11y  # noqa: E402

QML = b"""
import QtQuick
import QtQuick.Templates as T
Window {
    width: 320; height: 200; visible: true
    Item {
        id: pages
        objectName: "pages"
        anchors.fill: parent
        function make(name) { return pageC.createObject(pages, { visible: false, objectName: name }) }
        function makeLater(name) { pageC.incubateObject(pages, { visible: false, objectName: name }, Qt.Asynchronous) }
    }
    Component {
        id: pageC
        Item {
            id: page
            property string word: "one"
            Accessible.role: Accessible.Pane
            Accessible.name: "Page " + word
            Column {
                Text { text: page.word; Accessible.role: Accessible.StaticText; Accessible.name: "Label " + text }
                Rectangle { width: 10; height: 10; Accessible.role: Accessible.Button; Accessible.name: "Fixed" }
                Repeater {
                    model: 3
                    Text {
                        objectName: "row" + index; text: page.word + index
                        Accessible.role: Accessible.StaticText; Accessible.name: text
                    }
                }
            }
        }
    }
    Text { objectName: "outside"; text: "a"; Accessible.role: Accessible.StaticText; Accessible.name: "Outside " + text }
    Item {
        id: host
        objectName: "popupHost"
        y: 170; width: 100; height: 20
        property string word: "c"
        T.Popup {
            objectName: "popup"
            width: 100; height: 40
            contentItem: Column {
                Text { text: host.word; Accessible.role: Accessible.StaticText; Accessible.name: "Code " + text }
                Repeater {
                    model: 2
                    Rectangle {
                        width: 10; height: 10
                        Accessible.role: Accessible.Button; Accessible.name: "Swatch " + host.word + index
                    }
                }
            }
        }
    }
    ListView {
        objectName: "list"
        y: 100; width: 100; height: 60
        property string word: "x"
        model: 2
        delegate: Text {
            objectName: "entry" + index; text: ListView.view.word + index
            Accessible.role: Accessible.ListItem; Accessible.name: text
        }
    }
}
"""

app = QGuiApplication(sys.argv[:1])
seen = []


@a11y.HANDLER
def recorder(ev):
    seen.append(a11y._at(ev + a11y.EVENT_OBJECT))


install = a11y.QtLoader().function("gui", a11y.INSTALL, [ctypes.c_void_p], ctypes.c_void_p)
install(ctypes.cast(recorder, ctypes.c_void_p).value)

engine = QQmlApplicationEngine()
engine.loadData(QML)
win = shiboken6.wrapInstance(shiboken6.getCppPointer(engine.rootObjects()[0])[0], QQuickWindow)
pages = win.findChild(QQuickItem, "pages")
outside = win.findChild(QQuickItem, "outside")
quiet = a11y.QuietPages(active=lambda: True)
R = {"available": quiet.available, "notes": quiet.notes, "attached": quiet.attach(win, pages)}
quiet.prepare()
R["installed"] = quiet.installed


def ptr(o):
    return shiboken6.getCppPointer(o)[0]


def tree(page):
    """The page and every part in it: its own objects and what it shows (delegates have no owner)."""
    out, stack = set(), [page]
    while stack:
        o = stack.pop()
        try:
            a = ptr(o)
            if a in out:
                continue
            out.add(a)
            stack.extend(o.findChildren(QObject))
            if isinstance(o, QQuickItem):
                stack.extend(o.childItems())
        except RuntimeError:        # an object Qt has deleted since
            continue
    return out



def settle(ms=200):
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QCoreApplication.processEvents()


def about(page):
    parts = tree(page)
    return sum(1 for o in seen if o in parts)


steps = {}
# 1. A page made at once, hidden.
seen.clear()
QMetaObject.invokeMethod(pages, "make", Qt.ConnectionType.DirectConnection, Q_RETURN_ARG("QVariant"),
                         Q_ARG("QVariant", "p1"))
p1 = pages.findChild(QQuickItem, "p1")
steps["made_hidden"] = about(p1)
held_after_make = quiet.held
settle()
# 2. Something outside the pages changes: it goes through.
seen.clear()
outside.setProperty("text", "b")
steps["outside_change"] = sum(1 for o in seen if o == ptr(outside))
# 2b. A list's rows on screen (a delegate has no owner, only the list it is shown in): they go through.
lst = win.findChild(QQuickItem, "list")
entries = set()
stack = [lst]
while stack:
    o = stack.pop()
    if o.objectName().startswith("entry"):
        entries.add(ptr(o))
    stack.extend(o.childItems())
seen.clear()
lst.setProperty("word", "y")
steps["list_rows"] = len(entries)
steps["list_row_changes"] = sum(1 for o in seen if o in entries)
# 3. The page is shown for the first time: still quiet; after that it is shown.
seen.clear()
p1.setProperty("visible", True)
steps["first_show"] = about(p1)
R["shown_after_first_show"] = quiet.shown(ptr(p1))
# 4. A page that has been shown: its updates go through as Qt sends them.
seen.clear()
p1.setProperty("word", "two")
steps["shown_page_change"] = about(p1)
rows = set()
stack = [p1]
while stack:
    o = stack.pop()
    if o.objectName().startswith("row"):
        rows.add(ptr(o))
    stack.extend(o.childItems())
steps["shown_page_rows"] = len(rows)
steps["shown_page_row_changes"] = sum(1 for o in seen if o in rows)
seen.clear()
p1.setProperty("visible", False)
steps["shown_page_hidden"] = about(p1)
# 4b. A popup's parts while it is closed (Qt takes its item out of the window): quiet. Open: they go
# through. Closed again: quiet again.
host = win.findChild(QQuickItem, "popupHost")
popup = next(c for c in host.children() if c.objectName() == "popup")


def popup_parts():
    return sum(1 for o in seen if o in tree(popup))


seen.clear()
host.setProperty("word", "d")
steps["closed_popup"] = popup_parts()
QMetaObject.invokeMethod(popup, "open", Qt.ConnectionType.DirectConnection)
settle()
seen.clear()
host.setProperty("word", "e")
steps["open_popup"] = popup_parts()
QMetaObject.invokeMethod(popup, "close", Qt.ConnectionType.DirectConnection)
settle()
seen.clear()
host.setProperty("word", "f")
steps["closed_again"] = popup_parts()
# 5. A page made in the background (incubated over several event loop turns).
seen.clear()
QMetaObject.invokeMethod(pages, "makeLater", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", "p2"))
settle(600)
p2 = pages.findChild(QQuickItem, "p2")
R["p2_made"] = p2 is not None
steps["made_in_background"] = about(p2) if p2 is not None else -1
p2_parts = tree(p2) if p2 is not None else set()
steps["any_unknown_object"] = sum(1 for o in seen if o and o not in p2_parts and o != ptr(outside)) if p2 else -1
# 6. With the hook out, the same page sends its updates (so the quiet above was the hook's doing).
quiet.close()
R["installed_after_close"] = quiet.installed
seen.clear()
QMetaObject.invokeMethod(pages, "make", Qt.ConnectionType.DirectConnection, Q_RETURN_ARG("QVariant"),
                         Q_ARG("QVariant", "p3"))
p3 = pages.findChild(QQuickItem, "p3")
steps["made_hidden_without_hook"] = about(p3)
R["steps"] = steps
R["held"], R["passed"], R["held_after_make"] = quiet.held, quiet.passed, held_after_make
install(None)
print("RESULT " + json.dumps(R), flush=True)
