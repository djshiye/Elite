"""Turn on Fedora Glass's glass login screen with Fedora Glass's own code, without its window.

Run by ``elite.loginglass.turn_on()``, as the person (never as root)::

    /usr/bin/python3 -I -B glass_login_on.py /usr/share/fedora-glass

It does what the "Turn on glass login screen" button on Fedora Glass's Lock page does, through
the same calls that button makes: the look the person applied last, its accent colour, a copy of
the wallpaper made as the person, and Fedora Glass's root helper through pkexec (one password
prompt). The helper starts the glass on trial and turns it back off by itself if the login screen
doesn't come up. None of that is Elite's own, so it can't drift from Fedora Glass, and
tests/core/test_loginglass.py checks that the bundled Fedora Glass still has every name used here.

Prints one line of JSON, the answer, and exits with:

* 0, ``{"ran": true, "state", "note", "failed"}``: it ran. State "trial" or "on": the glass is on.
* 3, ``{"ran": false, "state", "note"}``: nothing to do here (already on, or not available: the note
  says why).
* 2, ``{"error"}``: Fedora Glass's code can't be used here, so the caller opens Fedora Glass.

Once the answer is out it leaves at once, without Qt's teardown: nothing of it is still running then,
and a crash on the way out must not turn a glass that is on into an error.
"""

from __future__ import annotations

import json
import os
import sys
import time

WAIT = 30 * 60                      # s: the password prompt waits for the person
ON = ("trial", "on", "behind")      # Fedora Glass's states in which the glass is on


def run(backend, pump, wait: float = WAIT, clock=time.monotonic) -> tuple[int, dict]:
    """Drive Fedora Glass's backend like its Lock page does. pump() lets Qt's events run a moment."""
    backend.waitLoginGlass()                        # its status read, which needs no root
    state = backend.glassLoginState
    if state in ON or not backend.glassLoginCanTurnOn:
        return 3, {"ran": False, "state": state, "note": backend.glassLoginStatus}
    backend.turnOnGlassLogin()
    end = clock() + wait
    while backend.glassLoginState == "busy" and clock() < end:
        pump()
    return 0, {"ran": True, "state": backend.glassLoginState, "note": backend.loginGlassNote,
               "failed": bool(backend.loginGlassFailed)}


def _answer(out: dict, code: int) -> int:
    print(json.dumps(out), flush=True)
    return code


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not os.path.isabs(argv[1]):
        return _answer({"error": "usage: glass_login_on.py /path/to/fedora-glass/code"}, 2)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"     # no window: only Fedora Glass's backend runs
    try:
        from PySide6.QtCore import QCoreApplication, QThread
        from PySide6.QtGui import QGuiApplication
        sys.path.insert(0, argv[1])
        QGuiApplication.setApplicationName("Fedora Glass")
        app = QGuiApplication(["fedora-glass"])     # the wallpaper's copy is made with Qt's image code
        from fedoraglass.gui.backend import Backend
        backend = Backend(start=False, parent=app)

        def pump() -> None:
            QCoreApplication.processEvents()
            QThread.msleep(20)

        code, out = run(backend, pump)
    except Exception as e:  # noqa: BLE001 - whatever stops it, the caller opens Fedora Glass instead
        return _answer({"error": f"{type(e).__name__}: {e}"}, 2)
    return _answer(out, code)


if __name__ == "__main__":
    os._exit(main(sys.argv))
