"""Child process for test_app_boot.py: starts the real app in demo mode, visits every page and the
takeover sheet, and prints what Qt said as one JSON line (after 'RESULT '). Not a test itself."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QtMsgType, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

messages: list[str] = []


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        messages.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)

from elite_app.application import start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

SETTLE = 250


def main() -> int:
    harden_environment()
    prepare()
    app = QGuiApplication(["elite-app"])
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    card = running.card
    mods = [m["id"] for m in running.bridge.property("modules")]
    steps = [("page", "overview"), ("page", "updates")]
    steps += [("page", m) for m in mods] + [("page", "all:" + m) for m in mods]
    steps += [("search", "panel"), ("search", ""), ("overlay", "takeover"), ("overlay", "")]
    seen = []

    def step(i=0):
        if i:
            seen.append({"step": steps[i - 1], "shown": card.property("shownPage")})
        if i >= len(steps):
            app.quit()
            return
        kind, value = steps[i]
        card.setProperty({"page": "page", "search": "searchText", "overlay": "overlay"}[kind], value)
        QTimer.singleShot(SETTLE, lambda: step(i + 1))

    QTimer.singleShot(800, step)
    rc = app.exec()
    running.look.close()
    print("RESULT " + json.dumps({"started": True, "rc": rc, "modules": mods, "seen": seen,
                                  "pagesMade": card.property("pagesMade"), "messages": messages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
