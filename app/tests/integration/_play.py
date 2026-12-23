"""Plays a scenario in the real app in demo mode, for same_child.py and undo_child.py. A scenario is a generator: it does what
a person would, notes what they would see (Ui) and hear (Ui.heard) in `out`, and yields what to wait for before the next step.
play() prints one RESULT line."""
import ctypes
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QObject, QTimer  # noqa: E402
from PySide6.QtGui import QAccessible, QGuiApplication  # noqa: E402

from elite_app.application import start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.native import a11y  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402
from tests.integration.window_child import accessible_name, click, messages, named, of_type, walk, with_text  # noqa: E402

WAIT_S = 10
MESSAGE = 40            # QAccessibleAnnouncementEvent, after the 32 bytes of QAccessibleEvent: a QString (d, text, length)
announced: list[str] = []


def _listen() -> None:
    """Notes the words of each announcement as it goes out to a screen reader."""
    forward = a11y.QuietPages._forward

    def noted(self, ev):
        if ctypes.c_int.from_address(ev + a11y.EVENT_TYPE).value == int(QAccessible.Event.Announcement.value):
            text, length = a11y._at(ev + MESSAGE), ctypes.c_ssize_t.from_address(ev + MESSAGE + 8).value
            announced.append(ctypes.string_at(text, 2 * length).decode("utf-16-le").replace("\xa0", " "))
        forward(self, ev)
    a11y.QuietPages._forward = noted


class Ui:
    """The window as a person sees it: what is written where, and what a click or a key does."""
    SHEET = ""

    def __init__(self, running):
        self.win, self.card, self.bridge = running.win, running.card, running.bridge

    def find(self, name):
        found = named(self.win.contentItem(), name)
        return found[0] if found else None

    def there(self, name):
        return lambda: self.find(name) is not None

    @property
    def sheet(self):
        """None until it is opened for the first time: only then is it made."""
        return self.card.findChild(QObject, self.SHEET)

    def open(self):
        return self.sheet is not None and self.sheet.property("opened")

    def closed(self):
        return self.sheet is None or not self.sheet.property("visible")

    def press(self, name):
        item = self.find(name)
        assert item is not None, f"{name} isn't there"
        click(self.win, item)

    def focus(self):
        item = self.win.activeFocusItem()
        return item.objectName() if item else None

    def title(self):
        return self.sheet.property("title")

    def said(self):
        """What a screen reader says of the sheet after its title."""
        return self.sheet.property("description").replace("\xa0", " ")

    def texts(self, name):
        """What is written in one card, top to bottom."""
        item = self.find(name)
        if item is None:
            return None
        labels = [(round(it.mapToScene(it.boundingRect().topLeft()).y()), it.property("text")) for it in walk(item)
                  if it.metaObject().className().startswith(("Label_QML", "QQuickText"))]
        return [t.replace("\xa0", " ") for _, t in sorted(labels, key=lambda x: x[0]) if t]

    def heard(self):
        """What a screen reader was told of its own accord since the last call."""
        out = announced[:]
        announced.clear()
        return out

    def where(self):
        """The name of what has the focus, as a screen reader says it."""
        item = self.win.activeFocusItem()
        return accessible_name(item) if item else None

    def warns(self):
        """Whether the line at the bottom has a warning sign, not a check mark."""
        return next((it.property("warning") for it in of_type(self.win.contentItem(), "Toast")), None)

    def toast(self):
        return next((it.property("text") for it in of_type(self.win.contentItem(), "Toast")), "")

    def press_undo(self):
        click(self.win, with_text(of_type(self.win.contentItem(), "Toast")[0], "Undo")[0])

    def state(self):
        """What the bridge says, for a step that never happened."""
        return {}


def play(ui_class, scenarios: dict, size: tuple[int, int]) -> int:
    harden_environment()
    prepare()
    app = QGuiApplication(["elite-app"])
    QAccessible.setActive(True)                     # a screen reader is there (before the app is, this does nothing)
    _listen()
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    running.quiet.prepare()
    running.win.resize(*size)
    out, ui = {"started": True}, ui_class(running)
    steps = scenarios[sys.argv[1]](ui, out)

    def end(error=""):
        if error:
            out["error"] = error
        out["messages"] = messages
        app.quit()

    def go():
        try:
            ready = next(steps)
        except StopIteration:
            end()
            return
        except Exception as err:  # noqa: BLE001 - said, and the child ends
            end(f"line {err.__traceback__.tb_next.tb_lineno if err.__traceback__.tb_next else 0}: {type(err).__name__}: {err}")
            return
        until, line = time.monotonic() + WAIT_S, steps.gi_frame.f_lineno

        def poll():
            if ready():
                QTimer.singleShot(80, go)            # a few frames, so what it shows is drawn
            elif time.monotonic() > until:
                end(f"line {line}: it never happened. Focus: {ui.focus()}, {json.dumps(ui.state(), default=str)[:1500]}")
            else:
                QTimer.singleShot(30, poll)
        poll()
    QTimer.singleShot(1200, go)
    app.exec()
    running.bridge.close()
    running.look.close()
    print("RESULT " + json.dumps(out, default=str), flush=True)
    return 0
