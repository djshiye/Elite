"""The one Qt warning the app's tests let pass (_qt_messages.py) is Qt's own: three plain timers bring it out, and they
still run. When this fails, Qt has mended it: take the exception out."""
import json
import subprocess
import sys

from ._qt_messages import QTS_OWN

TIMERS = '''
import json
from PySide6.QtCore import QCoreApplication, QMetaObject, QTimer, QUrl, qInstallMessageHandler
from PySide6.QtQml import QQmlComponent, QQmlEngine

said = []
qInstallMessageHandler(lambda _kind, _context, text: said.append(text))
app = QCoreApplication([])
engine = QQmlEngine()
part = QQmlComponent(engine)
part.setData(b"""import QtQml
QtObject {
    id: timers
    property int fired: 0
    property var ends: Timer { interval: 60000; running: true }
    property var brief: Timer { interval: 60000 }
    property var next: Timer { interval: 50; onTriggered: timers.fired++ }
    function startNext() { next.start() }
    function go() { ends.stop(); Qt.callLater(startNext); brief.start(); brief.stop() }
}""", QUrl("file:///timers.qml"))
timers = part.create()
QTimer.singleShot(100, lambda: QMetaObject.invokeMethod(timers, "go"))
QTimer.singleShot(1000, app.quit)
app.exec()
print(json.dumps([said, timers.property("fired")]))
'''


def test_the_warning_that_passes_is_qts_own_and_harmless():
    out = subprocess.run([sys.executable, "-I", "-c", TIMERS], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [[QTS_OWN], 1]
