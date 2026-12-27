"""Child for test_attention.py: what the Overview, the module pages and the main menu say when something is wrong, in the
real app in demo mode. `attention_child.py SCENARIO` prints one RESULT line; the scenarios are the functions below.
Not a test itself."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QObject, Qt  # noqa: E402

import elite_app.bridge.store as bstore  # noqa: E402
from elite_app.demo import DemoShell  # noqa: E402
from tests.integration import _play  # noqa: E402
from tests.integration.window_child import key, of_type, walk  # noqa: E402

SHEETS = {"takeover": "takeover-sheet", "shortcuts": "shortcutsSheet", "about": "aboutSheet", "same": "sameSetupSheet",
          "whatsnew": "whatsNewSheet", "undo": "undoSheet", "repair": "repairSheet", "restore": "restoreSheet",
          "load-setup": "load-setup-sheet", "switch": "switchSheet"}
looked = threading.Event()                  # a slow system: how the modules are is known only once this is set


class Ui(_play.Ui):
    SHEET = "repairSheet"

    def go(self, page):
        self.card.setProperty("page", page)

    def page(self):
        return self.card.property("currentPage")

    def cards(self):
        """Each warning card on the page: its name, title and text, and its buttons."""
        out = []
        for c in of_type(self.page(), "AttentionCard"):
            buttons = [b for b in walk(c) if b.inherits("QQuickAbstractButton")]
            out.append({"name": c.objectName(), "title": c.property("title"), "tone": c.property("tone"),
                        "body": c.property("body").replace("\xa0", " "),
                        "buttons": [b.property("text") for b in buttons],
                        "primary": [b.property("text") for b in buttons if b.property("kind") == "primary"]})
        return out

    def said_above(self):
        return self.page().property("subtitle").replace("\xa0", " ")


def overview(ui, out):
    """The Overview as it is, and where its desktop map starts."""
    yield lambda: ui.find("overviewMap") is not None
    out["cards"], out["sentence"] = ui.cards(), ui.said_above()
    m = ui.find("overviewMap")
    out["map"] = [round(m.mapToScene(m.boundingRect().topLeft()).y()), ui.win.height()]


def missing(ui, out):
    """The page of a module whose files are gone leads to Check and repair, and back."""
    ui.go("trayicons")
    yield lambda: ui.page().property("moduleId") == "trayicons" and ui.there("checkRepair")()
    out["cards"] = ui.cards()
    out["switch"] = ui.find("moduleSwitch").property("enabled")
    ui.press("checkRepair")
    yield ui.open
    yield ui.there("repairFix")
    key(ui.win, Qt.Key.Key_Escape)
    yield ui.closed
    out["back on"] = ui.card.property("page")


def outdated(ui, out):
    """One answer to "it doesn't support this GNOME", on the Overview and the page: who has to do something."""
    yield lambda: ui.cards() != []
    out["overview"] = ui.cards()
    for mid in ("clipperino", "spawn"):
        ui.go(mid)
        yield lambda mid=mid: ui.page().property("moduleId") == mid and ui.cards() != []
        out[mid] = ui.cards()


def menu(ui, out):
    """The menu's entries in their order, with a line between the groups."""
    ui.press("mainMenuButton")
    yield ui.there("menu-about")
    entries = [(it.mapToScene(it.boundingRect().topLeft()).y(), it.objectName().removeprefix("menu-") or "|")
               for it in walk(ui.win.contentItem())
               if it.objectName().startswith("menu-") or it.inherits("QQuickMenuSeparator")]
    out["entries"] = [name for _, name in sorted(entries)]
    key(ui.win, Qt.Key.Key_Escape)


def later(ui, out):
    """No sheet is made before it is opened, and each opens from the menu."""
    def there():
        return [n for n, s in SHEETS.items() if ui.card.findChild(QObject, s) is not None]
    out["at start"] = there()
    for name in ("shortcuts", "about", "same", "restore", "repair", "takeover"):
        ui.card.setProperty("overlay", name)
        sheet = SHEETS[name]
        yield lambda sheet=sheet: (s := ui.card.findChild(QObject, sheet)) is not None and s.property("opened")
        key(ui.win, Qt.Key.Key_Escape)
        yield lambda sheet=sheet: not ui.card.findChild(QObject, sheet).property("visible")
        yield lambda: ui.card.property("overlay") == ""
    out["after"] = there()


def cancelled(ui, out):
    """"Update now", and the password dialog is closed."""
    ui.go("updates")
    yield ui.there("updateNowButton")
    ui.press("updateNowButton")
    yield lambda: ui.bridge.updatePhase == "installing"
    yield lambda: ui.bridge.updatePhase != "installing" and ui.toast() != ""
    out["phase"], out["toast"], out["warns"] = ui.bridge.updatePhase, ui.toast(), ui.warns()
    out["still"] = [ui.find("updateNowButton") is not None, ui.find("updateNowButton").property("enabled")]
    out["words"] = [it.property("text") for it in walk(ui.page()) if isinstance(it.property("text"), str)]


def spoken(ui, out):
    """What a screen reader is told as each panel opens (its dialog's description), and of its own accord after."""
    def dialog(name):
        return ui.card.findChild(QObject, SHEETS[name])
    for name in ("shortcuts", "about", "takeover", "repair"):
        ui.heard()
        ui.card.setProperty("overlay", name)
        yield lambda name=name: dialog(name) is not None and dialog(name).property("opened")
        if name == "repair":
            yield ui.there("repairFix")
            yield lambda: any("found" in t for t in _play.announced)
        out[name] = {"opens": dialog(name).property("read").replace("\xa0", " "), "heard": ui.heard()}
        if name == "repair":
            yield lambda: ui.focus() == "repairFix"
            ui.find("repairFix").click()
            yield lambda: ui.bridge.repairPhase == "done"
            yield lambda: any("finished" in t or "Not everything" in t for t in _play.announced)
            out["fixed"] = ui.heard()
        key(ui.win, Qt.Key.Key_Escape)
        yield lambda name=name: not dialog(name).property("visible")
        yield lambda: ui.card.property("overlay") == ""


def wait(ui, out):
    """Arch, and the next system update brings a GNOME that Elite isn't ready for."""
    yield ui.there("waitCard")
    out["overview"], out["sentence"] = ui.cards(), ui.said_above()
    ui.go("updates")
    yield ui.there("updateWarning")
    out["updates"] = ui.texts("updateWarning")


def slow(ui, out):
    """GNOME takes its time to say how the modules are: the window is there first and claims nothing."""
    out["first"] = [ui.said_above(), ui.cards(), sorted({s["state"] for s in ui.bridge.statuses.values()})]
    ui.go("spawn")
    yield lambda: ui.page().property("moduleId") == "spawn"
    out["page"] = [ui.cards(), ui.find("moduleSwitch") is not None, ui.texts("moduleChecking")]
    looked.set()
    yield lambda: ui.bridge.statuses["spawn"]["state"] == "on"
    yield ui.there("moduleSwitch")
    ui.go("overview")
    yield lambda: ui.page().property("title") == "Overview"
    out["then"] = ui.said_above()


def replaced(ui, out):
    """After the switch: the card, and the sheet it opens."""
    yield lambda: ui.cards() != []
    out["card"] = ui.cards()[0]
    ui.press("reviewTakeover")
    sheet = SHEETS["takeover"]
    yield lambda: (s := ui.card.findChild(QObject, sheet)) is not None and s.property("opened")
    # (a Label is within a Button: once each)
    out["sheet"] = [t.replace("\xa0", " ") for it in walk(ui.win.contentItem())
                    if it.isVisible() and isinstance(t := it.property("text"), str) and t
                    and not (it.parentItem() and it.parentItem().property("text") == t)]


class Asked(Ui):
    """Someone who still uses the four that Everbar can take over from."""
    SHEET = "switchSheet"

    def offer(self):
        return self.bridge.statuses["everbar"]["offer"]


def _question(ui, out):
    yield ui.open                               # by itself
    yield ui.there("switchGo")
    out["title"], out["said"], out["focus"] = ui.title(), ui.said(), ui.focus()
    out["buttons"] = [ui.find(n).property("text") for n in ("switchKeep", "switchGo")]
    out["keep"] = ui.texts("switchKeepNote")
    out["package"] = ui.texts("switchPackageNote") if ui.find("switchPackageNote") else []
    out["facts"], out["picture"] = ui.texts("switchFacts"), ui.find("switchPicture") is not None


def switch(ui, out):
    """Yes, to a module that this session knows."""
    yield from _question(ui, out)
    ui.press("switchGo")
    yield ui.closed
    yield lambda: not ui.find("switchButton")
    out["after"] = [ui.offer(), ui.bridge.statuses["everbar"]["on"]]


def switch_later(ui, out):
    """Yes, to a module that came after the login."""
    yield from _question(ui, out)
    ui.heard()
    ui.press("switchGo")
    yield ui.there("switchLogOut")
    yield lambda: ui.focus() == "switchLogOut"
    out["then"] = [ui.title(), ui.said(), ui.heard(), ui.find("switchGo") is None, ui.offer()["answer"]]
    ui.press("switchLater")
    yield ui.closed


def switch_keep(ui, out):
    """No. The module's page offers it from then on."""
    yield from _question(ui, out)
    ui.press("switchKeep")
    yield ui.closed
    out["answer"] = ui.offer()["answer"]
    out["button"] = ui.find("switchButton").property("text")
    ui.press("switchButton")                    # at the top, on every page: the same question again
    yield ui.open
    yield ui.there("switchGo")
    out["again"] = ui.title()
    key(ui.win, Qt.Key.Key_Escape)
    yield ui.closed
    ui.go("everbar")
    yield lambda: ui.page().property("moduleId") == "everbar" and ui.cards() != []
    out["page"] = ui.cards()


def switch_escape(ui, out):
    """Closed without an answer: not asked again in this run, and the question stays open."""
    yield from _question(ui, out)
    key(ui.win, Qt.Key.Key_Escape)
    yield ui.closed
    until = time.monotonic() + 1.5
    yield lambda: time.monotonic() > until
    out["again"], out["answer"] = ui.open(), ui.offer()["answer"]


def _patches(scenario):
    if scenario == "slow":
        real = DemoShell.module_status

        def module_status(self, module):
            looked.wait(30)
            return real(self, module)
        DemoShell.module_status = module_status
    if scenario == "unreadable":
        real_open = bstore.open_store
        bstore.open_store = lambda module, path=None: (
            bstore.UnavailableStore("The settings file is not readable.") if module.id == "wheelguard"
            else real_open(module, path))


unreadable = overview

if __name__ == "__main__":
    _patches(sys.argv[1])
    sys.exit(_play.play(Asked if sys.argv[1].startswith("switch") else Ui, {
                             "switch": switch, "switch_later": switch_later, "switch_keep": switch_keep,
                             "switch_escape": switch_escape, "overview": overview, "unreadable": unreadable,
                             "missing": missing, "outdated": outdated,
                             "replaced": replaced, "menu": menu, "later": later, "cancelled": cancelled, "slow": slow,
                             "spoken": spoken, "wait": wait}, (1200, 900)))
