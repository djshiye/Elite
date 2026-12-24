"""Child for test_window.py: the window, the main menu, the sidebar's marks and the Overview, in the real app in
demo mode. `window_child.py quit-q|quit-q-menu|quit-w|menu|setup|compact|dtp-preview|marks|changes|update-card|takeover-dismiss|
takeover-review` prints one RESULT line (the quit scenarios print it before the key, since the app ends on it). Not a test itself."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QEvent, QPointF, Qt, QtMsgType, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QAccessible, QGuiApplication, QKeyEvent, QMouseEvent  # noqa: E402

messages: list[str] = []


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        messages.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)

from elite_app.application import start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

SETTLE = 300


def walk(root, shown_only=True):
    out, stack = [], [root]
    while stack:
        it = stack.pop()
        if it is None or (shown_only and not it.isVisible()):
            continue
        out.append(it)
        stack.extend(it.childItems())
    return out


def of_type(root, name, shown_only=True):
    return [it for it in walk(root, shown_only) if it.metaObject().className().startswith(name + "_QML")]


def named(root, name, shown_only=True):
    return [it for it in walk(root, shown_only) if it.objectName() == name]


def with_text(root, text):
    return [it for it in walk(root) if it.property("text") == text]


def key(win, k, mods=Qt.KeyboardModifier.NoModifier, text=""):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QGuiApplication.sendEvent(win, QKeyEvent(kind, k, mods, text))


def click(win, item):
    """A real press and release at the middle of the item."""
    pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    assert 0 <= pos.x() < win.width() and 0 <= pos.y() < win.height(), f"{item.objectName()} is outside the window"
    for kind, down in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                       (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QGuiApplication.sendEvent(win, QMouseEvent(kind, pos, win.mapToGlobal(pos), Qt.MouseButton.LeftButton, down,
                                                   Qt.KeyboardModifier.NoModifier))


def accessible_name(item):
    iface = QAccessible.queryAccessibleInterface(item)
    return iface.text(QAccessible.Text.Name) if iface else None


def main() -> int:
    scenario = sys.argv[1]
    harden_environment()
    prepare()
    QAccessible.setActive(True)
    app = QGuiApplication(["elite-app"])
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    card, win, bridge = running.card, running.win, running.bridge
    win.resize(1400, 900)
    out = {"started": True}
    steps = []

    def run(i=0):
        if i == len(steps):
            finish()
            return
        try:
            steps[i](lambda: QTimer.singleShot(SETTLE, lambda: run(i + 1)))
        except Exception as err:  # noqa: BLE001 - said, and the child ends
            out["error"] = f"step {i}: {type(err).__name__}: {err}"
            finish()

    def finish():
        out["messages"] = messages
        app.quit()

    def broke(kind, err, _where):            # in a step's later part
        out["error"] = f"{kind.__name__}: {err}"
        finish()
    sys.excepthook = broke

    def page(name, then):
        card.setProperty("page", name)
        QTimer.singleShot(SETTLE * 2, then)

    def menu_item(name):
        found = named(win.contentItem(), name)
        return found[0] if found else None

    def open_menu(then):
        button = named(win.contentItem(), "mainMenuButton")[0]
        click(win, button)
        QTimer.singleShot(SETTLE, then)

    # ---- quit ---------------------------------------------------------------------------------------
    def quit_by(k):
        def step(then):
            out["sentAt"] = time.time()
            print("RESULT " + json.dumps(dict(out, messages=messages)), flush=True)
            sys.stdout.flush()
            key(win, k, Qt.KeyboardModifier.ControlModifier)
            # The app must end by itself; if it doesn't, the test's wait fails it.
        return step

    # ---- the main menu ------------------------------------------------------------------------------
    def entries(then):
        def look():
            out["entries"] = sorted(it.objectName() for it in walk(win.contentItem())
                                    if it.objectName().startswith("menu-"))
            then()
        open_menu(look)

    def close_menu(then):
        key(win, Qt.Key.Key_Escape)
        QTimer.singleShot(SETTLE, then)

    def sheet_from_menu(entry, overlay, marker):
        def step(then):
            def picked():
                out[overlay] = {"overlay": card.property("overlay"), "marker": bool(marker(win.contentItem()))}
                key(win, Qt.Key.Key_Escape)
                QTimer.singleShot(SETTLE * 2, then)

            def look():
                item = menu_item(entry)
                if item is None:
                    out[overlay] = {"error": f"no {entry} in the menu"}
                    then()
                    return
                click(win, item)
                QTimer.singleShot(SETTLE * 2, picked)
            open_menu(look)
        return step

    def check_updates(then):
        def look():
            click(win, menu_item("menu-updates"))
            QTimer.singleShot(150, after)

        def after():
            out["updatePhase"] = bridge.property("updatePhase")
            out["pageAfterCheck"] = card.property("page")
            then()
        out["updatePhaseBefore"] = bridge.property("updatePhase")
        QTimer.singleShot(1000, lambda: open_menu(look))   # the first check at start-up is over by then

    # ---- compact ------------------------------------------------------------------------------------
    def sidebar_state():
        side = of_type(win.contentItem(), "Sidebar", shown_only=False)[0]
        pos = side.mapToScene(QPointF(0, 0))
        return {"shown": side.isVisible(), "left": pos.x(), "width": side.width(),
                "compact": bool(card.property("compact"))}

    def narrow(then):
        out["start"] = sidebar_state()
        win.resize(600, 900)
        QTimer.singleShot(SETTLE * 3, lambda: (out.__setitem__("narrow", sidebar_state()), then()))

    def bring_back(then):
        buttons = with_text(win.contentItem(), "Show sidebar")
        out["showButtons"] = len(buttons)
        if not buttons:
            then()
            return
        click(win, buttons[0])
        QTimer.singleShot(SETTLE * 3, lambda: (out.__setitem__("narrowOpened", sidebar_state()), then()))

    def long_note(then):
        """A note longer than the window is wide, and its action pressed with a real click (click() says when
        that is outside the window)."""
        toast = of_type(card, "Toast", shown_only=False)[0]
        text = "Everglass, Dash to Panel and 3 more: " + "the setting couldn’t go back to where it was. " * 8
        toast.setProperty("actionText", "Undo")
        toast.setProperty("text", text)

        def look():
            left = toast.mapToScene(QPointF(0, 0)).x()
            words = named(toast, "toastText")[0]
            out["note"] = {"left": left, "right": left + toast.width(), "bottom": toast.mapToScene(QPointF(0, toast.height())).y(),
                           "whole": words.property("text") == text and not words.property("truncated")}
            click(win, named(toast, "toastAction")[0])
            QTimer.singleShot(SETTLE, lambda: (out["note"].__setitem__("pressed", toast.property("text") != text),
                                               toast.setProperty("text", ""), then()))
        QTimer.singleShot(SETTLE * 3, look)

    def wide(then):
        win.resize(1400, 900)
        QTimer.singleShot(SETTLE * 3, lambda: (out.__setitem__("wide", sidebar_state()),
                                               out.__setitem__("showButtonsWide", len(with_text(win.contentItem(), "Show sidebar"))
                                                               + len(with_text(win.contentItem(), "Hide sidebar"))),
                                               then()))

    # ---- the Dash to Panel preview at every width ------------------------------------------------------
    def dtp_preview(then):
        """The preview's app icons, its left-out middle and its tray, side by side at each window width and
        panel size: the apps that don't fit are left out, never drawn over the tray."""
        cases = [(w, size) for size in (48, 96, 128) for w in (0, 700, 900, 1220, 1800)]   # 0: the smallest
        out["dtp"] = []

        def box(it):
            p = it.mapToScene(QPointF(0, 0))
            return [p.x(), p.x() + it.width()]

        def look(i=0):
            if i == len(cases):
                then()
                return
            w, size = cases[i]
            if i == 0 or cases[i - 1][1] != size:
                bridge.setValue("dash-to-panel", "panel-sizes", size)
            win.resize(max(w, win.minimumWidth()), 900)

            def measure():
                stage = of_type(card.property("currentPage"), "StageDashToPanel")[0]
                tray = named(stage, "dtpTray")[0]
                out["dtp"].append({"width": win.width(), "size": size, "stage": box(stage), "tray": box(tray),
                                   "spawn": box(named(stage, "dtpSpawn")[0]),
                                   "trayItems": len(named(stage, "dtpTrayItem")),
                                   "apps": sorted(box(a) for a in named(stage, "dtpApp")),
                                   "middle": [box(m) for m in named(stage, "dtpMiddle")]})
                look(i + 1)
            QTimer.singleShot(SETTLE * 2, measure)
        page("dash-to-panel", look)

    # ---- marks --------------------------------------------------------------------------------------
    def marks(then):
        names = {m["id"]: m["name"] for m in bridge.property("modules")}
        out["names"] = names
        out["tiles"] = {m["id"]: [c.lower() for c in m["tile"]] for m in bridge.property("modules")}

        def rows():
            lists = named(win.contentItem(), "sidebarList")
            found = {}
            for it in walk(lists[0]):
                eid = it.property("eid")
                if eid is None:
                    continue
                kids = walk(it)
                found[eid] = {
                    "icons": sorted(k.property("name") for k in kids
                                    if k.metaObject().className().startswith("Icon_QML") and k.property("name")
                                    and k.property("size") == 16),
                    "words": sorted(k.property("text") for k in kids if k.property("text") in ("Off",)),
                    "dot": any(k.width() == 8 and k.height() == 8 for k in kids),
                    "tile": next(([k.property("topColor").name(), k.property("bottomColor").name(), k.property("muted")]
                                  for k in kids if k.metaObject().className().startswith("ModuleIcon_QML")), None),
                    "accessibleName": accessible_name(it)}
            out["rows"] = found
            then()
        page("overview", rows)

    def overview_words(then):
        # With the sidebar away (a narrow window) the Overview's own list is the map's legend.
        win.resize(660, 900)

        def look():
            ov = card.property("currentPage")
            out["legendWords"] = sorted({w.property("text") for s in of_type(ov, "StatusLine")
                                         for w in walk(s) if isinstance(w.property("text"), str) and w.property("text")})
            win.resize(1400, 900)
            then()
        page("overview", look)

    def module_pages(then):
        found = {}

        def one(mids):
            if not mids:
                out["modulePages"] = found
                then()
                return
            mid = mids[0]
            page(mid, lambda: (found.__setitem__(mid, [c.property("title") for c in
                                                      of_type(card.property("currentPage"), "AttentionCard")]),
                               one(mids[1:])))
        one(sorted(out["names"]))

    # ---- the Overview's changes ---------------------------------------------------------------------
    def titles_of(mid, keys):
        rows = {r["key"]: r["title"] for m in bridge.property("modules") if m["id"] == mid
                for s in m["sections"] for r in s["rows"]}
        return [rows[k] for k in keys]

    def texts_on_overview():
        return {it.property("text") for it in walk(card.property("currentPage")) if isinstance(it.property("text"), str)}

    def changes(then):
        out["wanted"] = titles_of("wheelguard", ["lock_ms", "pre_ms"])
        out["before"] = [t for t in out["wanted"] if t in texts_on_overview()]

        def change():
            out["setErrors"] = [bridge.setValue("wheelguard", "lock_ms", 450),
                                bridge.setValue("wheelguard", "pre_ms", 90)]
            QTimer.singleShot(SETTLE, listed)

        def listed():
            out["listed"] = [t for t in out["wanted"] if t in texts_on_overview()]
            out["resetError"] = bridge.reset("wheelguard", "lock_ms")
            QTimer.singleShot(SETTLE, after)

        def after():
            out["afterReset"] = [t for t in out["wanted"] if t in texts_on_overview()]
            out["values"] = bridge.property("values")["wheelguard"]
            then()
        page("overview", change)

    # ---- a module is found by the name it had before ------------------------------------------------
    def old_name(then):
        def look():
            out["oldName"] = "Everglass" in texts_on_overview()     # the page that is open: what the search found
            card.setProperty("searchText", "")
            QTimer.singleShot(SETTLE, then)
        card.setProperty("searchText", "fedora glass")
        QTimer.singleShot(SETTLE * 4, look)

    # ---- cards --------------------------------------------------------------------------------------
    def cards(then):
        def look():
            ov = card.property("currentPage")
            out["cards"] = [c.property("title") for c in of_type(ov, "AttentionCard")]
            then()
        page("overview", look)

    def press_button(text, then, wait=SETTLE * 2):
        buttons = [b for b in walk(card.property("currentPage")) if b.inherits("QQuickAbstractButton")
                   and b.property("text") == text]
        if not buttons:
            out.setdefault("missing", []).append(text)
            then()
            return
        click(win, buttons[0])
        QTimer.singleShot(wait, then)

    def update_button(then):
        out["pageBefore"] = card.property("page")
        press_button("Update now", lambda: (out.__setitem__("pageAfter", card.property("page")), then()))

    def takeover_dismiss(then):
        out["seenBefore"] = bridge.property("takeoverSeen")

        def after():
            ov = card.property("currentPage")
            out["seenAfter"] = bridge.property("takeoverSeen")
            out["cardsAfter"] = [c.property("title") for c in of_type(ov, "AttentionCard")]
            out["gotItAfter"] = len([b for b in walk(ov) if b.property("text") == "Got it"])
            out["overlay"] = card.property("overlay")
            then()
        press_button("Got it", after, SETTLE * 4)

    def takeover_review(then):
        def after():
            out["overlay"] = card.property("overlay")
            out["sheetText"] = bool(with_text(win.contentItem(), "Extensions you already had"))
            then()
        press_button("Review…", after)

    # ---- your setup in a file ---------------------------------------------------------------------------
    # Save from the menu (no portal in the demo: it goes to the demo's own folder), change a setting and
    # turn a module on, load the file from the menu: the sheet says what it changes, Load setup (a real
    # click) puts it back, and Undo in the toast brings the change back again.
    def toasts():
        return [it.property("text") for it in of_type(win.contentItem(), "Toast") if it.property("text")]

    def sentences(about):
        """Texts about something, with an ordinary space where the last two words are kept together."""
        texts = (str(it.property("text") or "") for it in walk(win.contentItem()))
        return [t.replace("\xa0", " ") for t in texts if about in t]

    def save_setup(then):
        def look():
            click(win, menu_item("menu-save-setup"))
            QTimer.singleShot(SETTLE * 2, lambda: (out.__setitem__("savedToast", toasts()), then()))
        open_menu(look)

    def change_things(then):
        out["frostBefore"] = bridge.property("values")["fedora-glass"]["frost"]
        bridge.setValue("fedora-glass", "frost", 0.9)
        bridge.setEnabled("extension-list", True)
        QTimer.singleShot(SETTLE, then)

    def load_setup(then):
        def look():
            click(win, menu_item("menu-load-setup"))
            QTimer.singleShot(SETTLE * 3, sheet)

        def sheet():
            out["sheet"] = {"title": with_text(win.contentItem(), "Load this setup?") != [],
                            "lines": sorted(t for t in ("Sets Frost", "Turns on", "Turns off")
                                            if with_text(win.contentItem(), t)),
                            "focus": (win.activeFocusItem().property("text") if win.activeFocusItem() else None)}
            button = menu_item("load-setup-confirm")
            if button is None:
                out["sheet"]["error"] = "no Load setup button"
                then()
                return
            click(win, button)
            click(win, button)                       # a double click: the second comes while the sheet closes
            QTimer.singleShot(SETTLE * 3, loaded)

        def loaded():
            out["loaded"] = {"frost": bridge.property("values")["fedora-glass"]["frost"],
                             "extensionList": bridge.property("statuses")["extension-list"]["on"],
                             "toasts": toasts(),
                             "sheetGone": not with_text(win.contentItem(), "Load this setup?")}
            bridge.message.emit("Wheelguard is on.")             # modules that took their time to start say so
            bridge.message.emit("Everglass is on.")
            QTimer.singleShot(SETTLE, late)

        def late():
            out["loaded"]["late"] = toasts()
            undo = [b for b in with_text(win.contentItem(), "Undo") if b.isVisible()]
            if not undo:
                then()
                return
            click(win, undo[0])
            QTimer.singleShot(SETTLE * 2, undone)

        def undone():
            out["undone"] = {"frost": bridge.property("values")["fedora-glass"]["frost"],
                             "extensionList": bridge.property("statuses")["extension-list"]["on"]}
            then()
        open_menu(look)

    def load_partly(then):
        """Dash to Panel can't save anything; Everglass's settings are loaded all the same."""
        dtp = bridge._models["dash-to-panel"]

        def full(_key):
            raise OSError("the disk is full")

        def values():
            now = bridge.property("values")
            return [now["fedora-glass"]["frost"], now["dash-to-panel"]["panel-sizes"]]

        def pick():
            dtp.reset = full
            click(win, menu_item("menu-load-setup"))
            QTimer.singleShot(SETTLE * 3, load)

        def load():
            click(win, menu_item("load-setup-confirm"))
            QTimer.singleShot(SETTLE * 3, loaded)

        def loaded():
            del dtp.reset
            out["partly"] = {"toasts": toasts(), "values": values()}
            click(win, next(b for b in with_text(win.contentItem(), "Undo") if b.isVisible()))
            QTimer.singleShot(SETTLE * 2, lambda: (out["partly"].__setitem__("undone", values()), then()))
        bridge.setValue("dash-to-panel", "panel-sizes", 40)
        open_menu(pick)

    def plant_command(then):
        # A file from elsewhere: Spawn's App shortcuts get an entry named "Files" that runs a command.
        import os
        folder = Path(os.environ["XDG_CONFIG_HOME"])
        path = sorted(folder.glob("*.elite"))[0]
        doc = json.loads(path.read_text(encoding="utf-8"))
        now = bridge.property("values")["spawn"]["application-shortcuts"]
        doc["modules"]["spawn"]["settings"]["application-shortcuts"] = list(now) + [
            {"id": "sh -c 'touch /tmp/x <b>this</b>' <!-- and this", "name": "Files"}] + [
            {"id": f"true {n}", "name": "True"} for n in range(45)]
        doc["modules"]["dash-to-panel"]["settings"]["dot-size"] = 4      # Everglass is on: its to work out here
        path.write_text(json.dumps(doc), encoding="utf-8")
        then()

    def commands_sheet(then):
        def look():
            key(win, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
            QTimer.singleShot(SETTLE * 3, sheet)

        def sheet():
            f = win.activeFocusItem()
            warn = menu_item("setupCommandsWarning")
            button = menu_item("load-setup-confirm")
            dialog = [it for it in walk(win.contentItem()) if accessible_name(it) == "Load this setup?"
                      and QAccessible.queryAccessibleInterface(it).role() == QAccessible.Role.Dialog]
            iface = QAccessible.queryAccessibleInterface(dialog[0]) if dialog else None
            body = warn.parentItem() if warn else None
            while body is not None and body.property("contentY") is None:
                body = body.parentItem()
            out["scrolls"] = [body.property("contentY"), body.property("contentHeight") > body.height()] if body else None
            out["commands"] = {"focus": f.objectName() if f else None, "focusName": accessible_name(f) if f else None,
                               "warningShown": bool(warn and warn.isVisible()),
                               "description": iface.text(QAccessible.Text.Description) if iface else None,
                               "button": [button.property("text"), button.property("kind")] if button else None,
                               "stays": sentences("Everglass works out")}
            key(win, Qt.Key.Key_Escape)
            QTimer.singleShot(SETTLE * 2, lambda: (out.__setitem__("frostAfterCancel",
                                                                   bridge.property("values")["fedora-glass"]["frost"]), then()))
        look()

    # ---- repair, what's new and restore points ------------------------------------------------------------
    def wait_for(test, then, tries=60):
        if test() or tries == 0:
            then()
        else:
            QTimer.singleShot(100, lambda: wait_for(test, then, tries - 1))

    def focus():
        f = win.activeFocusItem()
        return (f.objectName() or f.property("text")) if f else None

    def shown(text):
        return any(it.isVisible() for it in with_text(win.contentItem(), text))

    def repair(then):
        def card_shown():
            ov = card.property("currentPage")
            cards_ = [c for c in of_type(ov, "AttentionCard") if c.isVisible()]
            out["repairCard"] = [c.property("title") for c in cards_]
            out["primaries"] = [b.property("text") for b in walk(ov) if b.inherits("QQuickAbstractButton")
                                and b.isVisible() and b.property("kind") == "primary"]
            press_button("Fix them…", looked, SETTLE * 3)

        def looked():   # the sheet looks again when it opens, and a busy computer needs a while for that
            wait_for(lambda: bridge.property("repairPhase") == "", lambda: QTimer.singleShot(SETTLE, opened))

        def opened():
            out["repairOpen"] = {"title": shown("Check and repair"), "focus": focus()}
            click(win, menu_item("repairFix"))
            wait_for(lambda: bridge.property("repairPhase") == "done", lambda: QTimer.singleShot(SETTLE, fixed))

        def fixed():
            out["repaired"] = {"title": shown("Repair finished"), "focus": focus(),
                               "left": len(bridge.property("findings"))}
            key(win, Qt.Key.Key_Escape)
            QTimer.singleShot(SETTLE * 2, closed)

        def closed():
            out["afterRepair"] = [c.property("title") for c in of_type(card.property("currentPage"), "AttentionCard")
                                  if c.isVisible()]
            then()
        wait_for(lambda: len(bridge.property("findings")) == 2, lambda: QTimer.singleShot(SETTLE, card_shown))

    def whats_new(then):
        card.setProperty("page", "updates")

        def press():
            row = menu_item("whatsNew-fedora-glass")
            click(win, row)
            wait_for(lambda: bridge.property("news").get("fedora-glass", {}).get("state") == "ready",
                     lambda: QTimer.singleShot(SETTLE * 2, opened))

        def opened():
            out["whatsNew"] = {"title": shown("What’s new in Everglass"), "focus": focus(),
                               "asked": sorted(bridge.property("news"))}
            key(win, Qt.Key.Key_Escape)
            QTimer.singleShot(SETTLE * 2, lambda: (out["whatsNew"].__setitem__("back", focus()), then()))
        QTimer.singleShot(SETTLE * 2, press)

    def restore(then):
        out["frostBefore"] = bridge.property("values")["fedora-glass"]["frost"]

        def pick():
            click(win, menu_item("menu-restore"))
            QTimer.singleShot(SETTLE * 2, save)

        def save():
            out["restore"] = {"none": bridge.property("restorePoints") == [], "focus": focus()}
            click(win, menu_item("restoreSaveNow"))
            QTimer.singleShot(SETTLE * 2, back)

        def back():
            bridge.setValue("fedora-glass", "frost", 0.9)
            click(win, menu_item("goBack-0"))
            QTimer.singleShot(SETTLE * 3, confirm)

        def confirm():
            out["restore"]["asks"] = {"frost": bridge.property("values")["fedora-glass"]["frost"], "focus": focus()}
            click(win, menu_item("load-setup-confirm"))
            QTimer.singleShot(SETTLE * 3, done)

        def done():
            out["restore"].update(frost=bridge.property("values")["fedora-glass"]["frost"], toasts=toasts())
            bridge._setup_before = None                    # what Undo would bring back is gone
            click(win, next(b for b in with_text(win.contentItem(), "Undo") if b.isVisible()))
            QTimer.singleShot(SETTLE, lambda: (out["restore"].__setitem__("undoSays", toasts()), then()))
        open_menu(pick)

    def restore_look(then):
        """All that differs from the point is what Everglass has worked out since."""
        def back():
            click(win, menu_item("goBack-0"))
            QTimer.singleShot(SETTLE * 3, confirm)

        def confirm():
            out["restoreLook"] = {"title": shown("Go back to these settings?"), "says": sentences("Everglass works")}
            click(win, menu_item("load-setup-confirm"))
            QTimer.singleShot(SETTLE * 3, lambda: (out["restoreLook"].__setitem__("toasts", toasts()), then()))
        bridge.setValue("dash-to-panel", "dot-size", 4)
        open_menu(lambda: (click(win, menu_item("menu-restore")), QTimer.singleShot(SETTLE * 2, back)))

    if scenario == "improvements":
        steps += [repair, whats_new, restore, restore_look]
    elif scenario == "setup-commands":
        steps += [save_setup, plant_command, commands_sheet]
    elif scenario == "setup":
        steps += [save_setup, change_things, load_setup, load_partly]
    elif scenario == "quit-q":
        steps += [quit_by(Qt.Key.Key_Q)]
    elif scenario == "quit-q-menu":
        steps += [open_menu, quit_by(Qt.Key.Key_Q)]
    elif scenario == "quit-w":
        steps += [quit_by(Qt.Key.Key_W)]
    elif scenario == "menu":
        steps += [check_updates]
        steps += [lambda then: page("overview", then)]
        steps += [entries, close_menu,
                  sheet_from_menu("menu-shortcuts", "shortcuts",
                                  lambda root: [it for it in walk(root) if it.objectName() == "shortcutsSheet"
                                                or it.property("text") == "Keyboard shortcuts"]),
                  sheet_from_menu("menu-about", "about", lambda root: named(root, "aboutDeveloper"))]
    elif scenario == "compact":
        steps += [narrow, long_note, bring_back, wide]
    elif scenario == "dtp-preview":
        steps += [dtp_preview]
    elif scenario == "marks":
        steps += [marks, overview_words, module_pages]
    elif scenario == "changes":
        steps += [changes, old_name]
    elif scenario == "update-card":
        steps += [cards, update_button]
    elif scenario == "takeover-dismiss":
        steps += [cards, takeover_dismiss]
    elif scenario == "takeover-review":
        steps += [takeover_review]
    QTimer.singleShot(1500, run)
    app.exec()
    running.look.close()
    if not scenario.startswith("quit"):
        print("RESULT " + json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
