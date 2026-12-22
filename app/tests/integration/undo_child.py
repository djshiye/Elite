"""Child for test_undo_sheet.py: undoing a module's update, worked with real clicks or keys in the real app in demo mode.
`undo_child.py mouse|closing|answers|broken|keys|large` prints one RESULT line. Not a test itself."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from tests.integration import _play  # noqa: E402
from tests.integration.window_child import key  # noqa: E402


class Ui(_play.Ui):
    SHEET = "undoSheet"

    def phase(self, phase):
        return lambda: self.bridge.undoPhase == phase

    def go(self, page):
        self.card.setProperty("page", page)

    def rows(self):
        """The Updates page's list: what is written in each row and on its button."""
        return self.texts("recentlyUpdated")

    def sheet_now(self):
        """What the sheet shows, and where the next key press goes."""
        shown = [n for n in ("undoDetails", "undoClose", "undoGo", "undoRetry", "undoLogOut") if self.find(n)]
        return {"title": self.title(), "facts": self.texts("undoFacts"), "note": self.texts("undoNote"), "focus": self.focus(),
                "said": self.said(), "buttons": [self.find(n).property("text") for n in shown]}

    def state(self):
        return {"undo": self.bridge.undo, "phase": self.bridge.undoPhase, "result": self.bridge.undoResult}


def mouse(ui, out):
    """Back to the version before, and on to the newer one again."""
    ui.go("updates")
    yield ui.there("goBack-trayicons")
    out["rows"] = ui.rows()
    ui.press("goBack-trayicons")
    yield ui.open
    out["question"] = ui.sheet_now()
    ui.press("undoGo")
    yield ui.phase("working")
    out["working"] = ui.sheet_now()
    yield ui.phase("done")
    out["done"] = ui.sheet_now()
    ui.press("undoClose")
    yield ui.closed
    out["after"] = {"rows": ui.rows(), "focus": ui.focus(), "version": ui.bridge.statuses["trayicons"]["version"],
                    "points": [p["title"] for p in ui.bridge.restorePoints]}
    ui.go("trayicons")
    yield ui.there("skippingCard")
    out["card"] = ui.texts("skippingCard")
    ui.press("useNewest")
    yield ui.open
    out["again"] = ui.sheet_now()
    ui.press("undoGo")
    yield ui.phase("done")
    out["newest"] = ui.sheet_now()
    key(ui.win, Qt.Key.Key_Escape)
    yield ui.closed
    out["end"] = {"version": ui.bridge.statuses["trayicons"]["version"], "card": ui.find("skippingCard") is not None}
    # One without a number people know.
    ui.go("updates")
    yield ui.there("goBack-extension-list")
    ui.press("goBack-extension-list")
    yield ui.open
    out["nameless"] = ui.sheet_now()


def closing(ui, out):
    """The sheet closed while the package manager is at work, another module meanwhile, and a second look."""
    ui.go("updates")
    yield ui.there("goBack-trayicons")
    ui.press("goBack-trayicons")
    yield ui.open
    ui.press("undoGo")
    yield ui.phase("working")
    ui.press("undoClose")
    yield ui.closed
    ui.press("goBack-extension-list")
    yield ui.toast
    out["other"] = {"toast": ui.toast(), "sheet": ui.open()}
    yield lambda: "is back to 1.4" in ui.toast()
    out["finished"] = {"toast": ui.toast(), "phase": ui.bridge.undoPhase, "rows": ui.rows()}
    # Closed, and opened again before it is done: the sheet says how it goes, not the question.
    ui.press("useNewest-trayicons")
    yield ui.open
    out["asks"] = ui.title()
    ui.press("undoGo")
    yield ui.phase("working")
    ui.press("undoClose")
    yield ui.closed
    ui.press("useNewest-trayicons")
    yield ui.open
    out["again"] = ui.sheet_now()
    yield ui.phase("done")
    out["done"] = ui.sheet_now()


def answers(ui, out):
    """The password dialog closed, or the package manager busy (ELITE_DEMO_UNDO_ANSWER)."""
    ui.go("updates")
    yield ui.there("goBack-trayicons")
    before = ui.rows()
    ui.press("goBack-trayicons")
    yield ui.open
    ui.press("undoGo")
    yield ui.phase("working")
    yield lambda: ui.bridge.undoPhase != "working"
    out["answer"] = ui.sheet_now()
    if ui.find("undoDetails"):
        ui.press("undoDetails")
        out["copied"] = QGuiApplication.clipboard().text()
        ui.press("undoRetry")
        yield ui.phase("working")
        out["retrying"] = ui.sheet_now()
        yield ui.phase("failed")
    key(ui.win, Qt.Key.Key_Escape)
    yield ui.closed
    out["same"] = ui.rows() == before and ui.bridge.undoPhase == ""


def broken(ui, out):
    """A module that stopped working since its update: the Overview and its own page offer the version before."""
    yield ui.there("goBack-trayicons")
    out["overview"] = ui.texts("problem-trayicons")
    ui.go("trayicons")
    yield ui.there("errorGoBack")
    out["page"] = ui.texts("errorCard")
    ui.press("errorGoBack")
    yield ui.open
    ui.press("undoGo")
    yield ui.phase("done")
    ui.press("undoClose")
    yield ui.closed
    yield ui.there("skippingCard")
    out["after"] = {"error": ui.texts("errorCard"), "relogin": ui.texts("reloginCard")}


def keys(ui, out):
    """From the module page's menu, without the mouse."""
    win = ui.win

    def space():
        key(win, Qt.Key.Key_Space, text=" ")

    def tab_to(name, n=30):
        for _ in range(n):
            if ui.focus() == name:
                return
            key(win, Qt.Key.Key_Tab)
        raise AssertionError(f"Tab never got to {name}")
    ui.go("trayicons")
    yield ui.there("moduleMore")
    tab_to("moduleMore")
    space()
    yield ui.there("menuGoBack")
    out["row"] = ui.find("menuGoBack").property("title")
    tab_to("menuGoBack", 4)
    space()
    yield ui.open
    out["focus"] = [ui.focus()]
    key(win, Qt.Key.Key_Escape)
    yield ui.closed
    out["focus"].append(ui.focus())
    space()
    yield ui.there("menuGoBack")
    tab_to("menuGoBack", 4)
    space()
    yield ui.open
    space()
    yield ui.phase("done")
    out["focus"].append(ui.focus())
    key(win, Qt.Key.Key_Escape)
    yield ui.closed
    out["focus"].append(ui.focus())
    # The button on the card that says so is gone once it is pressed and done: the focus goes on from there.
    tab_to("useNewest")
    space()
    yield ui.open
    space()
    yield ui.phase("done")
    key(win, Qt.Key.Key_Escape)
    yield ui.closed
    at = win.activeFocusItem()
    out["after"] = {"shown": at.isVisible(), "ring": at.property("visualFocus"), "gone": ui.find("useNewest") is None}


def large(ui, out):
    """Text twice as large in the smallest window: the list's buttons go under the words, and nothing leaves its card."""
    from gi.repository import Gio
    text = Gio.Settings.new("org.gnome.desktop.interface")
    ui.win.resize(ui.win.minimumWidth(), 760)
    ui.go("updates")
    yield ui.there("goBack-trayicons")

    def box(name):
        it = ui.find(name)
        return [round(v) for v in (*it.mapToScene(it.boundingRect().topLeft()).toTuple(), it.width(), it.height())]
    small = box("goBack-trayicons")
    text.set_double("text-scaling-factor", 2.0)
    yield lambda: box("goBack-trayicons")[3] > small[3]
    out["list"] = {"card": box("recentlyUpdated"), "buttons": [box("goBack-trayicons"), box("goBack-extension-list")]}
    ui.sheet.setProperty("moduleId", "trayicons")
    ui.card.setProperty("overlay", "undo")
    yield ui.open
    out["sheet"] = {"facts": box("undoFacts"), "buttons": [box("undoClose"), box("undoGo")]}


if __name__ == "__main__":
    sys.exit(_play.play(Ui, {"mouse": mouse, "closing": closing, "answers": answers, "broken": broken, "keys": keys,
                             "large": large}, (1400, 1000)))
