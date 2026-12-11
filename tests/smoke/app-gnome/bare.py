"""A bare Qt Quick window (no Elite code) the size of Elite's, on the same Qt and graphics stack: its memory
is what any Qt Quick app costs here, so the check can tell Elite's own share apart. Prints JSON and exits.
With --first-frame it prints instead the time (seconds since the epoch) of its first frame, at once: what
starting Python, Qt and a Qt Quick window costs in this session, so the check can tell Elite's own start apart."""
import json
import os
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

QML = b"""
import QtQuick
Window {
    width: 1220; height: 820; visible: true; color: "#242428"
    Repeater {
        model: 60
        Rectangle {
            required property int index
            x: 20 + (index % 6) * 196; y: 20 + Math.floor(index / 6) * 78; width: 180; height: 64; radius: 12
            color: "#36363c"
            Text { anchors.centerIn: parent; text: "Row " + parent.index; color: "white"; font.pixelSize: 15 }
        }
    }
}
"""


def report():
    mem = {}
    with open(f"/proc/{os.getpid()}/smaps_rollup", encoding="ascii") as fh:
        for line in fh:
            k, _, v = line.partition(":")
            if k in ("Rss", "Pss"):
                mem[k] = round(int(v.split()[0]) / 1024)
    print(json.dumps(mem), flush=True)
    os._exit(0)


def first_frame():
    print(json.dumps({"first_frame": time.time()}), flush=True)
    os._exit(0)


app = QGuiApplication(sys.argv[:1])
engine = QQmlApplicationEngine()
engine.loadData(QML)
if "--first-frame" in sys.argv[1:]:
    engine.rootObjects()[0].frameSwapped.connect(first_frame)
else:
    QTimer.singleShot(3000, report)
app.exec()
