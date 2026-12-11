"""Child for test_glass.py: draws Glass.qml over a busy backdrop at frost 0 and 0.4, beside the same file with
its blur always on (as it was before frost 0 skipped it) and with its blur always off, and prints the
comparison as one RESULT line, with the graphics API Qt Quick drew with (the software renderer draws no
shader effects at all, so only a GPU API makes the comparison mean anything)."""
import json
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQuick import QQuickItem, QQuickView

GLASS = Path(__file__).resolve().parents[2] / "elite_app/qml/Elite/Glass.qml"
NOW = "        blurEnabled: g.frost > 0\n"
BEFORE = "        blurEnabled: true\n"
NEVER = "        blurEnabled: false\n"

SCENE = """
import QtQuick
import GlassTest
Item {
    width: 640; height: 260
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#2a3140" }
            GradientStop { position: 1; color: "#141820" }
        }
    }
    Item {
        id: wp
        anchors.fill: parent
        Repeater {
            model: 40
            Rectangle {
                required property int index
                x: (index * 97) % 620; y: (index * 53) % 240
                width: 18 + (index % 7) * 9; height: 12 + (index % 5) * 11
                radius: index % 3 ? 4 : 0; rotation: index * 17
                color: Qt.hsla((index * 0.137) % 1, 0.7, 0.55, 1)
            }
        }
        Text { x: 30; y: 120; text: "Fine detail 0123456789 |||| ////"; color: "white"; font.pixelSize: 15 }
    }
    @TYPE@ {
        objectName: "menu"
        backdrop: wp
        x: 300; y: 22; width: 304; height: 152
        r: 15; frost: @FROST@
        tint: "#8fa8c8"; tintStrength: 0.04; rim: 0.9; vibrancy: 0.85; darkScheme: true
    }
    @TYPE@ {
        backdrop: wp
        x: 0; y: 220; width: 640; height: 40
        r: 0; squareBottom: true; frost: @FROST@
        tint: "#8fa8c8"; tintStrength: 0.04; rim: 0.9; vibrancy: 0.85; darkScheme: true
    }
}
"""


def main():
    app = QGuiApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)    # one window after another
    tmp = Path(tempfile.mkdtemp(prefix="glass-test-"))
    mod = tmp / "GlassTest"
    mod.mkdir()
    text = GLASS.read_text(encoding="utf-8")
    assert text.count(NOW) == 1, "Glass.qml no longer skips its blur at frost 0 the way this test expects"
    (mod / "Glass.qml").write_text(text, encoding="utf-8")
    (mod / "GlassBefore.qml").write_text(text.replace(NOW, BEFORE), encoding="utf-8")
    (mod / "GlassNever.qml").write_text(text.replace(NOW, NEVER), encoding="utf-8")
    (mod / "Theme.qml").write_text("pragma Singleton\nimport QtQuick\nQtObject { readonly property real hairline: 1 }\n")
    (mod / "qmldir").write_text("module GlassTest\nsingleton Theme 1.0 Theme.qml\nGlass 1.0 Glass.qml\n"
                                "GlassBefore 1.0 GlassBefore.qml\nGlassNever 1.0 GlassNever.qml\n")
    shots, effects, api = {}, {}, []
    cases = [("now", "Glass", "0"), ("now", "Glass", "0.4"), ("before", "GlassBefore", "0"),
             ("before", "GlassBefore", "0.4"), ("never", "GlassNever", "0.4")]

    def guarded(fn):
        def run(*args):
            try:
                fn(*args)
            except Exception as err:  # noqa: BLE001 - reported to the test, never a hang
                print("RESULT " + json.dumps({"error": repr(err)}), flush=True)
                app.quit()
        return run

    @guarded
    def render(i=0):
        if i == len(cases):
            print("RESULT " + json.dumps({**compare(shots, effects), "api": sorted(set(api))}), flush=True)
            app.quit()
            return
        name, kind, frost = cases[i]
        scene = tmp / f"scene{i}.qml"
        scene.write_text(SCENE.replace("@TYPE@", kind).replace("@FROST@", frost), encoding="utf-8")
        view = QQuickView()
        view.engine().addImportPath(str(tmp))
        view.setSource(QUrl.fromLocalFile(str(scene)))
        if view.status() != QQuickView.Status.Ready:
            print("RESULT " + json.dumps({"error": [e.toString() for e in view.errors()]}), flush=True)
            app.quit()
            return
        view.show()

        last = []

        @guarded
        def grab():
            # The picture once it stops changing: an effect can take a frame or two to settle.
            img = view.grabWindow().convertToFormat(QImage.Format.Format_ARGB32)
            if not last or img != last[-1]:
                if len(last) >= 10:
                    raise RuntimeError(f"{name} at frost {frost} never settled")
                last.append(img)
                QTimer.singleShot(150, grab)
                return
            shots[(name, frost)] = img
            api.append(view.rendererInterface().graphicsApi().name)
            menu = view.rootObject().findChild(QQuickItem, "menu")
            effects[(name, frost)] = sum(1 for c in menu.findChildren(QQuickItem) if c.inherits("QQuickShaderEffect"))
            view.close()
            view.deleteLater()
            QTimer.singleShot(0, lambda: render(i + 1))
        QTimer.singleShot(500, grab)

    QTimer.singleShot(0, render)
    app.exec()


def compare(shots, effects):
    def differing(a, b):
        pa, pb = bytes(a.constBits()), bytes(b.constBits())
        return sum(1 for k in range(0, len(pa), 4) if pa[k:k + 4] != pb[k:k + 4])
    return {
        "same_at_0": differing(shots[("now", "0")], shots[("before", "0")]),
        "same_with_frost": differing(shots[("now", "0.4")], shots[("before", "0.4")]),
        "frost_shows": differing(shots[("now", "0")], shots[("now", "0.4")]),
        "blur_shows": differing(shots[("now", "0.4")], shots[("never", "0.4")]),
        "effects": {f"{n}@{f}": c for (n, f), c in effects.items()},
    }


if __name__ == "__main__":
    main()
