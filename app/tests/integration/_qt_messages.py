"""What Qt says while a child script runs the app. Every warning fails the test, but for one that is Qt's own."""
from PySide6.QtCore import QtMsgType, qInstallMessageHandler

messages: list[str] = []

# A QML Timer counts as a paused animation, and while nothing else runs Qt has stopped its animation driver. A timer that
# starts just as the last one ends can then have Qt stop the driver twice, and Qt says so. The timer still runs.
# test_qt_messages.py shows it with three plain timers and none of Elite's code; when that test fails, Qt has mended it,
# and this goes.
QTS_OWN = "QUnifiedTimer::stopAnimationDriver: driver is not running"


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg) and text != QTS_OWN:
        messages.append(f"{kind.name}: {text}")


def listen() -> list[str]:
    qInstallMessageHandler(_handler)
    return messages
