import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtCore")

from elite_app.native.window import start_size  # noqa: E402

APP = Path(__file__).resolve().parents[1]


# Expected numbers come from the prototype's own start_size (tools/run_window.py).
@pytest.mark.parametrize("avail, card", [
    ((1920, 1200), (1180, 700)),    # roomy screen: the full card
    ((1280, 800), (1103, 654)),
    ((1366, 768), (1115, 662)),
    ((1536, 928), (1180, 700)),     # 1920 x 1200 at 125%
    ((1280, 768), (1079, 640)),     # 1920 x 1152 at 150%
])
def test_start_size_table(avail, card):
    assert start_size(*avail) == card


def test_start_size_never_below_minimum():
    assert start_size(400, 300) == (640, 520)
    assert start_size(0, 0) == (640, 520)
    # Each side is clamped on its own.
    assert start_size(800, 600) == (747, 520)


def test_start_size_grows_on_bigger_screens():
    assert start_size(1920, 1080) == (1180, 700)
    assert start_size(2560, 1440) == (1638, 881)       # more room for the Overview
    assert start_size(10000, 10000) == (1770, 933)     # never more than 1.5 times as wide


CHILD = """
import json, os, sys, threading, time
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QTimer, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow
from elite_app.native.window import FirstFrame
said = []
qInstallMessageHandler(lambda _kind, _where, text: said.append(text))
app = QGuiApplication(["x"])
win, calls, swapped = QQuickWindow(), [], []
win.frameSwapped.connect(lambda: swapped.append(time.monotonic()))
begun = time.monotonic()
FirstFrame(win, lambda: calls.append((time.monotonic() - begun, len(swapped), threading.current_thread() is threading.main_thread())),
           at_most_ms=400)
if sys.argv[2] == "shown":
    win.show()
    for ms in (50, 100, 150, 500):
        QTimer.singleShot(ms, win.update)                 # more frames, and later ones
QTimer.singleShot(900, app.quit)
app.exec()
print(json.dumps({"calls": calls, "frames": len(swapped), "said": [t for t in said if "propagateSizeHints" not in t]}))
"""


@pytest.mark.parametrize("how", ["shown", "hidden"])
@pytest.mark.parametrize("loop", ["basic", "threaded"])
def test_what_waits_for_the_first_frame_runs_once(how, loop):
    r = subprocess.run([sys.executable, "-c", CHILD, str(APP), how], capture_output=True, text=True, timeout=30, check=False,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QSG_RENDER_LOOP": loop})
    out = json.loads(r.stdout.splitlines()[-1])
    assert out["said"] == [] and len(out["calls"]) == 1, out
    after, frames, here = out["calls"][0]
    assert here is True                         # on the window's own thread, whichever thread draws
    if how == "shown":
        assert frames >= 1 and after < 0.35 and out["frames"] > 1
    else:                                       # nobody sees it, so it draws nothing: not waited for longer than that
        assert frames == 0 and 0.35 <= after < 0.9
