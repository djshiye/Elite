"""Child process for test_weston_geometry.py: runs WindowShell on a minimal Window.qml-like window
and prints WindowShell.state() as one JSON line (after 'STATE '). Not a test itself."""
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402
import shiboken6  # noqa: E402

from elite_app.native.window import WindowShell  # noqa: E402

QML = b"""
import QtQuick
import QtQuick.Window
Window {
    id: win
    flags: Qt.Window | Qt.FramelessWindowHint
    color: "transparent"
    property bool tiled: false
    property bool geometryCall: false
    readonly property bool maximized: visibility === Window.Maximized || visibility === Window.FullScreen
    readonly property bool flat: maximized || tiled
    readonly property int margin: flat ? 0 : 20
    width: 1220
    height: 820
    Item {
        objectName: "app"
        property real windowDpr: 1
        x: win.margin
        y: win.margin
        width: win.width - 2 * win.margin
        height: win.height - 2 * win.margin
        Rectangle { anchors.fill: parent; color: "#2b2b2b"; radius: 15 }
    }
}
"""


def find_app(root):
    stack = [root]
    while stack:
        it = stack.pop()
        if it.objectName() == "app":
            return it
        stack.extend(it.childItems())


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    app = QGuiApplication(sys.argv[:1])
    engine = QQmlApplicationEngine()
    engine.loadData(QML, QUrl("file:///weston_child.qml"))
    if not engine.rootObjects():
        print("QML failed to load", file=sys.stderr)
        return 2
    win = shiboken6.wrapInstance(shiboken6.getCppPointer(engine.rootObjects()[0])[0], QQuickWindow)
    shell = WindowShell(win, find_app(win.contentItem()))
    shell.start()

    def finish():
        print("STATE " + json.dumps(shell.state()), flush=True)
        app.quit()

    QTimer.singleShot(1200, finish)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
