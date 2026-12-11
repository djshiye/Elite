"""Child for test_parity.py: the jobs the GTK app did, done by the Qt app, in the real app in demo mode.
`parity_child.py states|empty|actions` prints one RESULT line. Not a test itself.

states:  modules that aren't installed, can't be read, or are off for a reason (ELITE_DEMO_STATES).
empty:   no modules at all (no folder to find them in).
actions: the takeover sheet closed with Escape, the login-glass question while the password is asked,
         a colour typed as a code, Back to Elite defaults and Undo, a setting's key when its name is
         pointed at, About's developer line, and an old update check made again when Updates opens."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import Q_ARG, QEvent, QMetaObject, QPointF, Qt, QtMsgType, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent  # noqa: E402

messages: list[str] = []


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        messages.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)

from gi.repository import GLib  # noqa: E402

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


def key(win, k, text=""):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QGuiApplication.sendEvent(win, QKeyEvent(kind, k, Qt.KeyboardModifier.NoModifier, text))


def main() -> int:
    scenario = sys.argv[1]
    harden_environment()
    prepare()
    if scenario == "empty":       # Elite with none of its modules: no folder to find them in
        import elite_app.registry as registry
        registry.sources = lambda: []
    app = QGuiApplication(["elite-app"])
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    card, win, bridge = running.card, running.win, running.bridge
    win.resize(1400, 900)
    toasts: list[str] = []
    bridge.message.connect(toasts.append)
    out = {"started": True}
    steps = []

    def run(i=0):
        if i == len(steps):
            out["messages"] = messages
            app.quit()
            return
        try:
            steps[i](lambda: QTimer.singleShot(SETTLE, lambda: run(i + 1)))
        except Exception as err:  # noqa: BLE001 - said, and the child ends
            out["error"] = f"step {i}: {type(err).__name__}: {err}"
            out["messages"] = messages
            app.quit()

    def page(name, then):
        card.setProperty("page", name)
        QTimer.singleShot(SETTLE * 2, then)

    def cards_on(item):
        return [c.property("title") for c in of_type(item, "AttentionCard")]

    # ---- states ------------------------------------------------------------------------------------
    def overview_states(then):
        def look():
            ov = card.property("currentPage")
            out["sentence"] = ov.property("subtitle")
            out["overviewCards"] = cards_on(ov)
            then()
        page("overview", look)

    def module_states(then):
        found = {}

        def one(mids):
            if not mids:
                out["modulePages"] = found
                then()
                return
            mid = mids[0]

            def look():
                p = card.property("currentPage")
                sw = named(p, "moduleSwitch")
                found[mid] = {"cards": {c.objectName(): {"title": c.property("title"), "body": c.property("body"),
                                                         "note": c.property("note")}
                                        for c in of_type(p, "AttentionCard") if c.objectName()},
                              "switchEnabled": bool(sw and sw[0].isEnabled())}
                one(mids[1:])
            page(mid, look)
        one(["spawn", "clipperino", "wheelguard"])

    # ---- empty -------------------------------------------------------------------------------------
    def empty_look(then):
        def look():
            ov = card.property("currentPage")
            out["sentence"] = ov.property("subtitle")
            out["noModulesCard"] = bool(named(ov, "noModulesCard"))
            out["modules"] = len(bridge.property("modules"))
            page("updates", lambda: page("overview", then))
        page("overview", look)

    # ---- actions -----------------------------------------------------------------------------------
    def takeover_escape(then):
        out["takeoverSeenBefore"] = bridge.property("takeoverSeen")
        card.setProperty("overlay", "takeover")

        def opened():
            out["takeoverOpen"] = any(it.property("text") == "Extensions you already had" for it in walk(win.contentItem()))
            key(win, Qt.Key.Key_Escape)
            QTimer.singleShot(SETTLE * 2, closed)

        def closed():
            out["takeoverSeenAfterEscape"] = bridge.property("takeoverSeen")
            out["overlayAfterEscape"] = card.property("overlay")
            then()
        QTimer.singleShot(SETTLE * 2, opened)

    def login_glass_busy(then):
        def ask():
            bridge.loginGlassTurnOn()
            QTimer.singleShot(SETTLE, during)

        def buttons():
            ov = card.property("currentPage")
            return {b.property("text"): b.isEnabled() for c in of_type(ov, "AttentionCard")
                    if c.property("title") == "Turn the glass login screen back on?"
                    for b in walk(c) if b.inherits("QQuickAbstractButton")}

        def during():
            out["loginGlassPhaseDuring"] = bridge.property("loginGlassPhase")
            out["loginGlassButtonsDuring"] = buttons()
            wait(0)

        def wait(n):
            if bridge.property("loginGlassPhase") == "working" and n < 40:
                QTimer.singleShot(100, lambda: wait(n + 1))
                return
            ov = card.property("currentPage")
            out["loginGlassAfter"] = bridge.property("loginGlassPhase")
            out["loginGlassTitles"] = cards_on(ov)
            out["loginGlassToasts"] = [t for t in toasts if "glass login screen" in t]
            then()
        page("overview", ask)

    def colour_code(then):
        def open_well():
            wells = of_type(card.property("currentPage"), "ColorWell")
            if not wells:
                out["colour"] = {"error": "no colour setting on Fedora Glass's All settings"}
                then()
                return
            out["colourBefore"] = bridge.property("values")["fedora-glass"]["tint"]
            QMetaObject.invokeMethod(wells[0], "clicked")
            QTimer.singleShot(SETTLE, typed)

        def typed():
            fields = named(win.contentItem(), "colourCode")
            if not fields:
                out["colour"] = {"error": "no colour code field in the palette"}
                then()
                return
            f = fields[0]
            f.setProperty("text", "#12")
            bad = f.property("bad")
            f.setProperty("text", "3584E4")
            f.forceActiveFocus()
            key(win, Qt.Key.Key_Return, "\r")
            QTimer.singleShot(SETTLE, lambda: done(bad))

        def done(bad):
            out["colour"] = {"badFlagged": bad, "stored": bridge.property("values")["fedora-glass"]["tint"],
                             "paletteClosed": not named(win.contentItem(), "colourCode")}
            then()
        page("all:fedora-glass", open_well)

    def reset_and_undo(then):
        bridge.setValue("wheelguard", "lock_ms", 450)

        def reset():
            QMetaObject.invokeMethod(card, "resetModule", Q_ARG("QVariant", "wheelguard"))
            QTimer.singleShot(SETTLE, undo)

        def undo():
            toast = of_type(card, "Toast", shown_only=False)[0]
            out["resetToast"] = toast.property("text")
            out["afterReset"] = bridge.property("values")["wheelguard"]["lock_ms"]
            QMetaObject.invokeMethod(toast, "action")
            QTimer.singleShot(SETTLE, lambda: (out.__setitem__("afterUndo", bridge.property("values")["wheelguard"]["lock_ms"]),
                                               then()))
        page("wheelguard", reset)

    def key_tooltip(then):
        def point():
            # A setting whose name is in the window now (not scrolled out of it).
            found = None
            for row in of_type(card.property("currentPage"), "SettingRow"):
                spec = row.property("spec")
                for it in walk(row):
                    if it.metaObject().className().startswith("Label_QML") and it.property("text") == spec["title"]:
                        pos = it.mapToScene(QPointF(4, it.height() / 2))
                        if 0 < pos.y() < win.height() - 20 and 0 < pos.x() < win.width():
                            found = (row, spec, pos)
                if found:
                    break
            if not found:
                out["keyTip"] = {"error": "no setting name in the window"}
                then()
                return
            row, spec, pos = found
            QGuiApplication.sendEvent(win, QMouseEvent(QEvent.Type.MouseMove, pos, win.mapToGlobal(pos),
                                                       Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                                       Qt.KeyboardModifier.NoModifier))
            QTimer.singleShot(1300, lambda: look(spec["key"], row))

        def look(k, row):
            # The tooltip is a popup: what shows is its item, in the window's overlay, with the key as its text.
            loaders = [it for it in walk(row, shown_only=False) if it.metaObject().className() == "QQuickLoader"]
            out["keyTip"] = {"key": k, "loaderActive": [bool(ld.property("active")) for ld in loaders],
                             "shown": [it.property("text") for it in walk(win.contentItem())
                                       if it.metaObject().className() == "QQuickText" and it.property("text") == k]}
            then()
        page("wheelguard", point)

    def about_line(then):
        card.setProperty("overlay", "about")

        def look():
            lines = named(win.contentItem(), "aboutDeveloper")
            out["aboutDeveloper"] = lines[0].property("text") if lines else None
            card.setProperty("overlay", "")
            then()
        QTimer.singleShot(SETTLE * 2, look)

    def stale_check(then):
        def first():
            bridge._checked_dt = GLib.DateTime.new_now_local().add_hours(-2)
            out["phaseBeforeOpening"] = bridge.property("updatePhase")
            card.setProperty("page", "updates")
            out["phaseOnOpening"] = bridge.property("updatePhase")
            then()
        page("overview", first)

    if scenario == "states":
        steps += [overview_states, module_states]
    elif scenario == "empty":
        steps += [empty_look]
    else:
        steps += [takeover_escape, login_glass_busy, colour_code, reset_and_undo, key_tooltip, about_line,
                  stale_check]
    QTimer.singleShot(1500, run)          # the pages made ahead of time are on their way by then
    app.exec()
    running.look.close()
    print("RESULT " + json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
