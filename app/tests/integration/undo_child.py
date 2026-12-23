"""Child for test_undo_sheet.py: undoing a module's update, worked with real clicks or keys in the real app in demo mode.
`undo_child.py SCENARIO` prints one RESULT line; the scenarios are the functions below. Not a test itself."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import Q_ARG, QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from elite_app.bridge.store import Bridge  # noqa: E402
from tests.integration import _play  # noqa: E402
from tests.integration.window_child import accessible_name, key  # noqa: E402

asked: list[str] = []
Bridge.logOut = lambda _self: asked.append("log out")           # GNOME's dialog


class Ui(_play.Ui):
    SHEET = "undoSheet"

    def __init__(self, running):
        super().__init__(running)
        self.on("fedora")

    def on(self, system):
        """The words depend on the system, so a scenario says which one it plays, wherever it runs."""
        self.bridge._distro = system
        self.bridge.systemChanged.emit()

    def phase(self, phase):
        return lambda: self.bridge.undoPhase == phase

    def answered(self):
        return self.bridge.undoPhase != "working"

    def go(self, page):
        self.card.setProperty("page", page)

    def rows(self):
        """The Updates page's list: what is written in each row and on its button."""
        return self.texts("recentlyUpdated")

    def kind(self, name):
        return self.find(name).property("kind")

    def sheet_now(self):
        """What the sheet shows and says, and where the next key press goes."""
        shown = [n for n in ("undoDetails", "undoClose", "undoGo", "undoRetry", "undoLogOut") if self.find(n)]
        return {"title": self.title(), "subtitle": self.sheet.property("subtitle"), "facts": self.texts("undoFacts"),
                "note": self.texts("undoNote"), "focus": self.focus(), "said": self.said(), "heard": self.heard(),
                "buttons": [self.find(n).property("text") for n in shown],
                "main": [n for n in shown if self.kind(n) == "primary"]}

    def state(self):
        return {"undo": self.bridge.undo, "phase": self.bridge.undoPhase, "result": self.bridge.undoResult}

    def space(self):
        key(self.win, Qt.Key.Key_Space, text=" ")

    def escape(self):
        key(self.win, Qt.Key.Key_Escape)

    def tab_to(self, name, n=40):
        for _ in range(n):
            if self.focus() == name:
                return
            key(self.win, Qt.Key.Key_Tab)
        raise AssertionError(f"Tab never got to {name}")

    # Steps that several scenarios take.
    def ask(self, page, button):
        self.go(page)
        yield self.there(button)
        self.press(button)
        yield self.open

    def back(self, page="updates", button="goBack-trayicons", phase="done"):
        yield from self.ask(page, button)
        self.press("undoGo")
        yield self.phase(phase)


def mouse(ui, out):
    """Back to the version before, and on to the newer one again."""
    yield from ui.ask("updates", "goBack-trayicons")
    out["rows"] = ui.rows()
    out["names"] = [accessible_name(ui.find(n)) for n in ("goBack-trayicons", "goBack-extension-list")]
    out["question"] = ui.sheet_now()
    # A look that finds something else while it is open: the question stays the one that is being read.
    facts = ui.bridge.undo
    ui.bridge._undoing._take({**facts, "trayicons": {**facts["trayicons"], "backTo": "1.3", "target": "1.3"}})
    yield lambda: ui.bridge.undo["trayicons"]["backTo"] == "1.3"
    out["still"] = [ui.title(), ui.said(), ui.find("undoGo").property("text")]
    ui.bridge._undoing._take(facts)
    ui.press("undoGo")
    yield ui.phase("working")
    out["working"] = ui.sheet_now()
    yield ui.phase("done")
    out["done"] = ui.sheet_now()
    ui.press("undoLogOut")
    out["asked"] = asked[:]
    ui.press("undoClose")
    yield ui.closed
    out["after"] = {"rows": ui.rows(), "focus": ui.focus(), "version": ui.bridge.statuses["trayicons"]["version"],
                    "points": [p["title"] for p in ui.bridge.restorePoints]}
    ui.press("logOut-trayicons")
    ui.go("trayicons")
    yield ui.there("skippingCard")
    out["card"] = ui.texts("skippingCard")
    ui.press("skippingLogOut")
    out["asked"] = asked[:]
    ui.press("useNewest")
    yield ui.open
    out["again"] = ui.sheet_now()
    ui.press("undoGo")
    yield ui.phase("done")
    out["newest"] = ui.sheet_now()
    ui.escape()
    yield ui.closed
    out["end"] = {"version": ui.bridge.statuses["trayicons"]["version"], "card": ui.find("skippingCard") is not None}
    # One without a number people know, which is off.
    yield from ui.ask("updates", "goBack-extension-list")
    out["nameless"] = ui.sheet_now()
    ui.press("undoGo")
    yield ui.phase("done")
    out["off"] = ui.sheet_now()


def closing(ui, out):
    """The sheet closed while the package manager is at work, other work meanwhile, a second look, and the window closed."""
    yield from ui.back(phase="working")
    ui.press("undoClose")
    yield ui.closed
    out["meanwhile"] = {"rows": ui.rows()[1:], "busy": [ui.find(n).property("busy") for n in
                                                        ("goBack-trayicons", "goBack-extension-list")]}
    ui.press("goBack-extension-list")
    yield ui.toast
    out["other"] = {"toast": ui.toast(), "warns": ui.warns(), "sheet": ui.open()}
    yield lambda: "is back to 1.4" in ui.toast()
    out["finished"] = {"toast": ui.toast(), "warns": ui.warns(), "phase": ui.bridge.undoPhase, "rows": ui.rows()}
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
    ui.escape()
    yield ui.closed
    # The app ends while it is at work: that goes on, and is said outside.
    out["told"] = []
    ui.bridge.shell.undo_tell = lambda *how: out["told"].append(how)
    yield from ui.back(phase="working")


def answers(ui, out):
    """The password dialog closed, the package manager busy, or another version there by now (ELITE_DEMO_UNDO_ANSWER)."""
    yield from ui.ask("updates", "goBack-trayicons")
    before = ui.rows()
    ui.press("undoGo")
    yield ui.phase("working")
    ui.heard()
    yield ui.answered
    out["answer"] = ui.sheet_now()
    if ui.find("undoDetails"):
        ui.press("undoDetails")
        out["copied"] = QGuiApplication.clipboard().text()
        ui.press("undoRetry")
        yield ui.phase("working")
        out["retrying"] = ui.sheet_now()
        yield ui.phase("failed")
        # Closed while it tries again: the line at the bottom has a warning sign.
        ui.press("undoRetry")
        yield ui.phase("working")
        ui.press("undoClose")
        yield lambda: "couldn’t" in ui.toast()
        out["line"] = {"text": ui.toast(), "warns": ui.warns()}
    elif ui.sheet.property("subtitle"):
        ui.press("undoGo")
        yield ui.phase("done")
        out["then"] = ui.title()
    ui.escape()
    yield ui.closed
    out["same"] = ui.rows() == before and ui.bridge.undoPhase == ""


def broken(ui, out):
    """A module that stopped working since its update, or doesn't support this GNOME (ELITE_DEMO_STATES): the Overview, its
    own page and Check and repair offer the version before."""
    card, button = ("errorCard", "errorGoBack") if "error" in ui.bridge.statuses["trayicons"]["state"] else \
        ("outdatedCard", "outdatedGoBack")
    yield ui.there("goBack-trayicons")
    out["overview"] = ui.texts("problem-trayicons")
    out["main"] = [n for n in ("goBack-trayicons", "seeUpdates-trayicons", "logOut-trayicons")
                   if ui.find(n) and ui.kind(n) == "primary"]
    ui.press("goBack-trayicons")
    yield ui.open
    out["asks"] = ui.title()
    ui.escape()
    yield ui.closed
    # Check and repair has the button instead of a command to copy.
    ui.card.setProperty("overlay", "repair")
    yield lambda: ui.card.findChild(QObject, "repairSheet") is not None      # made when it is opened
    repair = ui.card.findChild(QObject, "repairSheet")
    yield lambda: repair.property("opened") and ui.find("repairUndo-trayicons") is not None
    out["repair"] = ui.texts("repairList")
    ui.press("repairUndo-trayicons")
    yield ui.open
    out["from repair"] = ui.title()
    ui.escape()
    yield ui.closed
    yield from ui.ask("trayicons", button)
    out["page"] = ui.texts(card)
    ui.press("undoGo")
    yield ui.phase("working")
    out["busy"] = [ui.find(button).property("busy"), ui.find(button).property("text")]
    yield ui.phase("done")
    ui.press("undoClose")
    yield ui.closed
    yield ui.there("skippingCard")
    out["after"] = {"broken": ui.texts(card), "relogin": ui.texts("reloginCard"), "skipping": ui.texts("skippingCard")}


def keys(ui, out):
    """From the module page's menu, without the mouse."""
    ui.go("trayicons")
    yield ui.there("moduleMore")
    ui.tab_to("moduleMore")
    ui.space()
    yield ui.there("menuGoBack")
    out["row"] = ui.find("menuGoBack").property("title")
    ui.tab_to("menuGoBack", 4)
    ui.space()
    yield ui.open
    out["focus"] = [ui.focus()]
    ui.escape()
    yield ui.closed
    out["focus"].append(ui.focus())
    ui.space()
    yield ui.there("menuGoBack")
    ui.tab_to("menuGoBack", 4)
    ui.space()
    yield ui.open
    ui.space()
    yield ui.phase("done")
    out["focus"].append(ui.focus())
    ui.escape()
    yield ui.closed
    out["focus"].append(ui.focus())
    # The button on the card that says so is gone once it is pressed and done: the focus goes on from there.
    ui.tab_to("useNewest")
    ui.space()
    yield ui.open
    ui.space()
    yield ui.phase("done")
    ui.escape()
    yield ui.closed
    at = ui.win.activeFocusItem()
    out["after"] = {"shown": at.isVisible(), "ring": at.property("visualFocus"), "gone": ui.find("useNewest") is None}


def focus(ui, out):
    """Where the focus goes when what had it isn't there any more, or something else was asked for meanwhile."""
    shell = ui.bridge.shell
    ui.go("updates")
    yield ui.there("goBack-trayicons")
    ui.tab_to("goBack-trayicons")
    # Another module comes into the list, and leaves it.
    shell.undo_state["dash-to-panel"] = ("updated", "72", "", "")
    ui.bridge._undoing.look()
    yield ui.there("goBack-dash-to-panel")
    out["came"] = ui.focus()
    del shell.undo_state["dash-to-panel"]
    ui.bridge._undoing.look()
    yield lambda: ui.find("goBack-dash-to-panel") is None
    out["went"] = ui.focus()
    # The row goes with what was done from it.
    ui.space()
    yield ui.open
    ui.space()
    yield ui.phase("working")
    yield ui.phase("done")
    real = shell.undo_list
    shell.undo_list = lambda **how: [u for u in real(**how) if u["id"] != "trayicons"]
    ui.bridge._undoing.look()
    yield lambda: ui.find("useNewest-trayicons") is None
    ui.escape()
    yield ui.closed
    out["row gone"] = ui.where()
    # A notification is clicked while a sheet is open: its page comes next, and the focus is on its title.
    ui.tab_to("whatsNew-trayicons")
    ui.space()
    yield lambda: ui.card.findChild(QObject, "whatsNewSheet") is not None      # made when it is opened
    whats_new = ui.card.findChild(QObject, "whatsNewSheet")
    yield lambda: whats_new.property("opened")
    QMetaObject.invokeMethod(ui.card, "openPage", Q_ARG("QVariant", "spawn"))
    ui.escape()
    yield lambda: ui.card.property("page") == "spawn" and not whats_new.property("visible")
    out["from outside"] = [ui.where(), ui.win.activeFocusItem().metaObject().className().split("_QML")[0]]


def hasty(ui, out):
    """The second click of a double click lands on the sheet as it opens: it answers nothing."""
    ui.go("updates")
    yield ui.there("goBack-extension-list")
    ui.press("goBack-extension-list")
    yield lambda: ui.find("undoGo") is not None
    ui.press("undoGo")
    yield ui.open
    out["phase"] = ui.bridge.undoPhase
    ui.press("undoGo")
    yield ui.phase("done")
    out["then"] = ui.title()


def updating(ui, out):
    """Next to Elite's own "Update now": one of them waits for the other."""
    ui.go("updates")
    yield ui.there("updateNowButton")
    yield from ui.back(phase="working")
    ui.press("undoClose")
    yield ui.closed
    ui.press("updateNowButton")
    yield ui.toast
    out["update"] = {"toast": ui.toast(), "warns": ui.warns(), "phase": ui.bridge.updatePhase}
    yield ui.answered
    ui.press("updateNowButton")
    yield lambda: ui.bridge.updatePhase == "installing"
    ui.press("goBack-extension-list")
    yield lambda: "Updates are" in ui.toast()
    out["undo"] = {"toast": ui.toast(), "warns": ui.warns(), "sheet": ui.open()}


def further(ui, out):
    """Back once more, from a version that was gone back to already."""
    ui.go("updates")
    yield ui.there("useNewest-trayicons")
    out["section"] = ui.find("recentlyUpdated").property("title")
    ui.go("trayicons")
    yield ui.there("moduleMore")
    ui.press("moduleMore")
    yield ui.there("menuGoBack")
    ui.press("menuGoBack")
    yield ui.open
    out["asks"] = ui.sheet_now()
    # Closed while it is at work, and opened again from the button for the way on: the sheet says what is being done.
    ui.press("undoGo")
    yield ui.phase("working")
    ui.press("undoClose")
    yield ui.closed
    ui.press("useNewest")
    yield ui.open
    out["again"] = ui.sheet_now()


def arch(ui, out):
    """On Arch a package comes with the system's updates, and while one is skipped, those after it are too."""
    ui.on("arch")
    yield from ui.ask("updates", "useNewest-trayicons")
    out["rows"], out["asks"] = ui.rows(), ui.sheet_now()
    ui.escape()
    yield ui.closed
    ui.press("goBack-clipperino")
    yield ui.open
    out["back"] = ui.texts("undoFacts")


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
    out["list"] = {"card": box("recentlyUpdated"), "words": [box("words-trayicons"), box("words-extension-list")],
                   "buttons": [box("goBack-trayicons"), box("goBack-extension-list")]}
    ui.find("goBack-trayicons").click()
    yield ui.open
    out["sheet"] = {"facts": box("undoFacts"), "buttons": [box("undoClose"), box("undoGo")]}
    ui.find("undoGo").click()
    yield ui.phase("done")
    ui.find("undoClose").click()
    yield ui.closed
    out["two"] = {"card": box("recentlyUpdated"), "words": [box("words-trayicons")] * 2,
                  "buttons": [box("logOut-trayicons"), box("useNewest-trayicons")]}


if __name__ == "__main__":
    sys.exit(_play.play(Ui, {f.__name__: f for f in (mouse, closing, answers, broken, keys, focus, hasty, updating, further,
                                                     arch, large)}, (1400, 1000)))
