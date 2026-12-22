"""Child for test_two_computers.py: the real app, not in demo mode, on a home folder of its own. The test that started
it says what to do, one line for each, and gets one line back. `two_child.py NAME`: what this computer is called. Not a
test itself."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QSocketNotifier  # noqa: E402

from elite_app import application  # noqa: E402
from elite_app.bridge import following, samefolder  # noqa: E402
from tests.integration.same_child import Ui  # noqa: E402
from tests.integration.window_child import messages  # noqa: E402


class Remote(Ui):
    """What the test can ask, beside what the window shows and what a click does."""

    def shows(self, name):
        return self.find(name) is not None

    def same(self):
        return self.bridge.same

    def value(self, mid, key):
        return self.bridge.values[mid][key]

    def set(self, mid, key, value):
        return self.bridge.setValue(mid, key, value)

    def is_on(self, mid):
        return self.bridge.statuses[mid]["on"]

    def turn(self, mid, on):
        return self.bridge.setEnabled(mid, on)

    def shot(self, path):
        return self.win.grabWindow().save(path)

    def quit(self):
        self.win.close()


def started(argv, opts, gapp=None):
    running = start(argv, opts, gapp)
    running.win.resize(1800, 1100)
    remote, waiting = Remote(running), [b""]
    running.wakes = wakes = QSocketNotifier(0, QSocketNotifier.Type.Read)

    def asked(*_):
        data = os.read(0, 65536)
        if not data:                                 # the test is gone
            wakes.setEnabled(False)
            running.app.quit()
        *lines, waiting[0] = (waiting[0] + data).split(b"\n")
        for line in lines:
            name, *args = json.loads(line)
            try:
                answer = {"is": getattr(remote, name)(*args), "messages": messages}
            except Exception as err:  # noqa: BLE001 - said there
                answer = {"error": f"{name}: {type(err).__name__}: {err}"}
            print(json.dumps(answer, default=str), flush=True)
    wakes.activated.connect(asked)
    return running


if __name__ == "__main__":
    samefolder.computer_name = lambda: sys.argv[1]
    if os.environ.get("ELITE_TEST_SOON") == "1":     # no slider to wait for, and no slow sync app
        following.SETTLE_MS, following.ARRIVED_MS = 200, 100
    start, application.start = application.start, started
    sys.exit(application.main(["elite-app"]))
