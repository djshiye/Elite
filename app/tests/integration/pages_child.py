"""Child for test_pages.py: the Updates page, the takeover sheet, a module page's cards and search, in the real
app in demo mode, driven with real key and mouse events. `pages_child.py <scenario>` prints one RESULT line.
Not a test itself.

updates-unknown: the report can't say: its own message, Check again, a check running.
updates-none:    no updater at all.
updates-install: Update now, and the page while installing.
takeover-empty / takeover-done: the takeover sheet with nothing, and with entries, closed with Done.
own-copy:        a module on the person's own copy, and Use Elite's copy.
unavailable:     a module whose settings can't be read.
install:         a community extension that isn't installed: Install, then its settings come without a restart.
search:          Ctrl+F, then a settings key, a section title, a module name and nonsense.
all-filter:      All settings' own filter on Dash to Panel's page: a key, a section title and nonsense.
let-go:          All settings pages let go while their rows are still being made: the page finishes them
                 first, and at the end Qt has nothing left half made ("There are still 1 items in the
                 process of being created at engine destruction" at quit, on busy machines).
described:       text fields' descriptions as a screen reader gets them: after accessibility turns on, after a
                 change, for fields made while it is on, and after it turns off and on again."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QEvent, QMetaObject, QPointF, Qt, QtMsgType, QTimer, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QAccessible, QGuiApplication, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtQml import QQmlComponent  # noqa: E402

messages: list[str] = []


def _handler(kind, _context, text):
    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        messages.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)

from elite_app.application import QML_DIR, start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

SETTLE = 300
# Text fields as Elite's pages and sheets make them, and one bare Qt field with its description set the
# plain QML way, which Qt 6.10 loses (it shows the test meets the rule; later Qt keeps it).
FIELDS_PROBE = b"""
import QtQuick
import QtQuick.Templates as T
import Elite
Column {
    width: 600
    y: 400
    Field { objectName: "probeField"; accessibleName: "Color code"; description: "Enter applies it" }
    NumberField { objectName: "probeNumber"; accessibleName: "Delay, ms"; vtype: "i"; unit: "ms"; value: 5
                  defaultWords: "10 ms" }
    T.TextField { objectName: "probeBare"; width: 200; height: 30; Accessible.name: "Bare"
                  Accessible.description: "Said in QML" }
}
"""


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


def texts(root):
    # Qt's typesetting uses no-break spaces: read them as the plain spaces they stand for.
    return [str(it.property("text")).replace("\u00a0", " ").replace("\u202f", " ") for it in walk(root)
            if isinstance(it.property("text"), str) and it.property("text")]


def button(root, text):
    """The shown Button whose text is `text` (a Button's text, not a label that happens to say the same)."""
    found = [it for it in walk(root) if it.inherits("QQuickAbstractButton") and it.property("text") == text]
    return found[0] if found else None


def main() -> int:
    scenario = sys.argv[1]
    harden_environment()
    prepare()
    if scenario == "updates-unknown":
        # A check that can't tell (the package manager gave no answer): the report says so in its own words.
        import elite_app.demo as demo
        from elite_app.backends.updates import Report, UpdateInfo
        from gi.repository import GLib

        def done(self):
            self.report = Report(bundle=UpdateInfo("elite", "1.0.0", ""), unknown=True, method="packagekit",
                                 message="The package service did not answer in time.")
            self.checked_at, self.busy = GLib.DateTime.new_now_local(), False
            self.emit("finished", "check", "")
            return False
        demo.DemoUpdater._done = done
    if scenario == "updates-none":
        import elite_app.demo as demo
        demo.DemoUpdater.available = False          # no updater: Elite's core isn't there
    if scenario == "unavailable":
        import elite_app.bridge.store as bstore
        real_open = bstore.open_store

        def open_store(module, path=None):
            if module.id == "wheelguard":
                return bstore.UnavailableStore("The settings file is not readable.")
            return real_open(module, path)
        bstore.open_store = open_store
    if scenario == "install":
        # Its schema comes with the extension: until it is installed, its settings can't be read.
        import elite_app.bridge.store as bstore
        import elite_app.demo as demo
        real_open = bstore.open_store
        installed = {"just-perfection": False}
        real_install = demo.DemoShell.install_module

        def install_module(self, module):
            msgs = real_install(self, module)
            installed[module.id] = True
            return msgs
        demo.DemoShell.install_module = install_module

        def open_store(module, path=None):
            if installed.get(module.id) is False:
                return bstore.UnavailableStore("Its settings aren't installed yet.")
            return real_open(module, path)
        bstore.open_store = open_store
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

    def failed(kind, err, _tb):          # an error inside a timer's callback ends the child with it said
        out["error"] = f"{kind.__name__}: {err}"
        out["messages"] = messages
        app.quit()
    sys.excepthook = failed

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

    def until(cond, then, tries=60):
        if cond() or tries == 0:
            then()
        else:
            QTimer.singleShot(50, lambda: until(cond, then, tries - 1))

    def page(name, then):
        card.setProperty("page", name)
        QTimer.singleShot(SETTLE * 2, then)

    # Real input: a key press and release, or a left click in the middle of an item, sent to the window.
    def key(k, text="", mods=Qt.KeyboardModifier.NoModifier):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QGuiApplication.sendEvent(win, QKeyEvent(kind, k, mods, text))

    def type_text(s):
        for ch in s:
            code = {" ": Qt.Key.Key_Space, "-": Qt.Key.Key_Minus}.get(ch) or getattr(Qt.Key, f"Key_{ch.upper()}")
            key(code, ch)

    def click(item):
        pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        assert 0 < pos.x() < win.width() and 0 < pos.y() < win.height(), f"{item.property('text')} is outside the window"
        for kind, btn, btns in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton),
                                (QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)):
            QGuiApplication.sendEvent(win, QMouseEvent(kind, pos, win.mapToGlobal(pos), btn, btns,
                                                       Qt.KeyboardModifier.NoModifier))

    def view():
        p = card.property("currentPage")
        return {"texts": texts(p), "checkAgain": button(p, "Check again") is not None,
                "phase": bridge.property("updatePhase")}

    # ---- Updates -----------------------------------------------------------------------------------
    def updates_file(then):
        def opened():
            out["settled"] = view()
            out["modules"] = [[m["name"], m["version"]] for m in bridge.property("modules")]
            btn = button(card.property("currentPage"), "Check again")
            click(btn)
            QTimer.singleShot(60, during)

        def during():
            out["during"] = view()
            until(lambda: bridge.property("updatePhase") == "idle", after)

        def after():
            out["after"] = view()
            then()
        page("updates", lambda: until(lambda: bridge.property("updatePhase") == "idle", opened))

    def updates_none(then):
        def look():
            out["noUpdater"] = view() | {"available": bridge.property("updatesAvailable")}
            then()
        page("updates", look)

    def updates_install(then):
        def ready():
            out["ready"] = view()
            click(button(card.property("currentPage"), "Update now"))
            QTimer.singleShot(60, during)

        def during():
            out["installing"] = view()
            then()
        page("updates", lambda: until(lambda: bridge.property("updatePhase") == "idle", ready))

    # ---- takeover ----------------------------------------------------------------------------------
    def takeover_sheet(then):
        out["seenBefore"] = bridge.property("takeoverSeen")
        card.setProperty("overlay", "takeover")

        def opened():
            out["sheet"] = texts(win.contentItem())
            done = button(win.contentItem(), "Done")
            out["hasDone"] = done is not None
            if done is not None:
                click(done)
            QTimer.singleShot(SETTLE * 2, closed)

        def closed():
            out["overlayAfter"] = card.property("overlay")
            out["seenAfter"] = bridge.property("takeoverSeen")
            out["sheetAfter"] = texts(win.contentItem())
            then()
        QTimer.singleShot(SETTLE * 2, opened)

    # ---- module pages ------------------------------------------------------------------------------
    def module_cards(mid):
        def step(then):
            def look():
                p = card.property("currentPage")
                out["cards"] = {c.objectName(): {"title": c.property("title"), "body": c.property("body")}
                                for c in of_type(p, "AttentionCard") if c.objectName()}
                out["name"] = next(m["name"] for m in bridge.property("modules") if m["id"] == mid)
                reset = button(p, "Back to Elite defaults")
                out["resetOffered"] = reset is not None and reset.isEnabled()
                out["resetShown"] = reset is not None
                if scenario == "install":
                    out["rowsBefore"] = len([r for r in of_type(p, "SettingRow") if r.isVisible()])
                    install = button(p, "Install")
                    out["installShown"] = install is not None
                    if install is not None:
                        click(install)

                    def installed():
                        q = card.property("currentPage")
                        out["toasts"] = list(toasts)
                        out["statusAfter"] = bridge.property("statuses").get(mid, {}).get("state")
                        out["cardAfter"] = any(c.objectName() == "notInstalledCard" and c.isVisible()
                                               for c in of_type(q, "AttentionCard"))
                        out["rowsAfter"] = len([r for r in of_type(q, "SettingRow") if r.isVisible()])
                        then()

                    def busy():
                        out["installing"] = bridge.property("statuses").get(mid, {}).get("installing")
                        until(lambda: bool(toasts), lambda: QTimer.singleShot(SETTLE * 2, installed), 200)
                    QTimer.singleShot(150, busy)
                elif scenario == "own-copy":
                    use = button(p, "Use Elite’s copy")
                    out["useShown"] = use is not None
                    if use is not None:
                        click(use)
                    until(lambda: bool(toasts), lambda: (out.__setitem__("toasts", list(toasts)), then()), 80)
                else:
                    then()
            page(mid, look)
        return step

    # ---- search ------------------------------------------------------------------------------------
    def search_for(label, query):
        def step(then):
            def typed():
                p = card.property("currentPage")
                rows = [r for r in of_type(p, "SettingRow") if r.property("spec")]
                rows.sort(key=lambda r: r.mapToScene(QPointF(0, 0)).y())
                out.setdefault("search", {})[label] = {
                    "query": query, "page": p.metaObject().className(), "subtitle": p.property("subtitle"),
                    "count": p.property("countWords"), "total": p.property("total"),
                    "modules": [it.objectName()[6:] for it in walk(p) if it.objectName().startswith("found-")
                                and it.property("visible")],
                    "titles": [r.property("spec")["title"] for r in rows],
                    "first": rows[0].property("spec")["title"] if rows else None,
                    "firstKey": rows[0].property("spec")["key"] if rows else None,
                    "texts": texts(p), "field": [it.property("text") for it in named(win.contentItem(), "sidebarSearch")]}
                then()
            key(Qt.Key.Key_F, "f", Qt.KeyboardModifier.ControlModifier)      # Ctrl+F: into the field, text selected
            QTimer.singleShot(100, lambda: (type_text(query), QTimer.singleShot(SETTLE * 2, typed)))
        return step

    def search_facts(then):
        # What the searches should find, from the stored modules (not from the page).
        mods = {m["id"]: m for m in bridge.property("modules")}
        deja = mods["deja-window"]
        out["facts"] = {"dejaName": deja["name"],
                        "dejaTitles": [r["title"] for s in deja["sections"] for r in s["rows"]],
                        "showIndicator": next((r["title"] for s in deja["sections"] for r in s["rows"]
                                               if r.get("key") == "show-indicator"), None),
                        "sections": {s["title"]: [r["title"] for r in s["rows"]]
                                     for m in mods.values() for s in m["sections"] if s["title"]
                                     and m["id"] == "wheelguard"},
                        "wheelguardName": mods["wheelguard"]["name"],
                        "wheelguardTitles": [r["title"] for s in mods["wheelguard"]["sections"] for r in s["rows"]]}
        then()

    def filter_for(label, query):
        """All settings' own filter on Dash to Panel's page: typed into the field, read once it has caught up."""
        def step(then):
            p = card.property("currentPage")
            field = named(p, "allSettingsFilter")[0]
            inputs = [it for it in walk(field) if it.inherits("QQuickTextInput")]
            inputs[0].forceActiveFocus()
            key(Qt.Key.Key_A, "a", Qt.KeyboardModifier.ControlModifier)       # what was typed before goes
            key(Qt.Key.Key_Backspace)

            def typed():
                rows = [r for r in of_type(p, "SettingRow") if r.property("spec")]
                rows.sort(key=lambda r: r.mapToScene(QPointF(0, 0)).y())
                empty = named(p, "allSettingsEmpty")
                out.setdefault("filter", {})[label] = {
                    "query": query, "count": p.property("countWords"),
                    "firstKey": rows[0].property("spec")["key"] if rows else None,
                    "keys": [r.property("spec")["key"] for r in rows],
                    "empty": texts(empty[0]) if empty else None}
                then()
            QTimer.singleShot(100, lambda: (type_text(query), QTimer.singleShot(SETTLE * 3, typed)))
        return step

    def filter_page(then):
        card.setProperty("page", "all:dash-to-panel")
        QTimer.singleShot(SETTLE * 3, then)

    # ---- described: what a screen reader gets from each kind of text field (review round 9) -------------
    probe = {}

    def said(it):
        iface = QAccessible.queryAccessibleInterface(it)
        return iface.text(QAccessible.Text.Description) if iface is not None else None

    def make_probe():
        comp = QQmlComponent(running.engine)
        comp.setData(FIELDS_PROBE, QUrl.fromLocalFile(str(QML_DIR / "FieldsProbe.qml")))
        obj = comp.create()
        if obj is None:
            raise RuntimeError("; ".join(e.toString() for e in comp.errors()))
        obj.setParent(win.contentItem())        # owned by the window while it is looked at
        obj.setParentItem(win.contentItem())
        probe.update(comp=comp, obj=obj, **{n: named(obj, n)[0] for n in ("probeField", "probeNumber", "probeBare")})

    def drop_probe():
        probe["obj"].setParentItem(None)
        probe["obj"].deleteLater()

    def read_fields(label):
        def step(then):
            row = next(r for r in of_type(card.property("currentPage"), "SettingRow")
                       if r.property("spec") and r.property("spec")["key"] == "menu-button-text")
            field = next(it for it in walk(row) if it.inherits("QQuickTextField"))
            num = probe["probeNumber"]
            out.setdefault("described", {})[label] = {
                "active": QAccessible.isActive(),
                "field": [said(probe["probeField"]), probe["probeField"].property("description")],
                "number": [said(num), num.property("error") if num.property("bad") else "Elite default: 10 ms"],
                "row": [said(field), row.property("note"), field.property("text")],
                "bare": said(probe["probeBare"])}
            then()
        return step

    def turn_on(then):
        make_probe()                            # made with accessibility off, as at start
        QAccessible.setActive(True)             # a screen reader arrives
        QTimer.singleShot(SETTLE, then)

    def change(then):
        probe["probeField"].setProperty("description", "Use a color code like #3584e4")
        probe["probeNumber"].setProperty("text", "abc")
        QTimer.singleShot(SETTLE, then)

    def remake(then):
        drop_probe()
        make_probe()                            # made while accessibility is on
        QTimer.singleShot(SETTLE, then)

    def off_and_on(then):
        QAccessible.setActive(False)
        QAccessible.setActive(True)
        QTimer.singleShot(SETTLE, then)

    def turn_off(then):
        drop_probe()
        QAccessible.setActive(False)
        QTimer.singleShot(SETTLE, then)

    # ---- let go --------------------------------------------------------------------------------------
    def makers(p):
        return [it for it in walk(p, False) if it.metaObject().className() == "QQuickLoader"
                and it.property("sourceComponent") is not None and it.parentItem() is not None
                and it.parentItem().property("asked") is not None]

    def loading(p):
        """Rows asked for and not made yet: their Loader is still making them."""
        return sum(1 for it in makers(p) if it.property("active") and it.property("item") is None)

    def ask_all(p):
        """Every row of the page asked for in the background, as a long scroll asks for them."""
        for it in makers(p):
            if not it.parentItem().property("asked"):
                QMetaObject.invokeMethod(it.parentItem(), "make")

    def finish_first(then):
        def shown():
            p = card.property("currentPage")
            ask_all(p)
            seen = out["finish"] = {"rows": len(makers(p))}
            seen["loadingBefore"] = loading(p)
            QMetaObject.invokeMethod(p, "finishMaking")
            seen["loadingAfter"] = loading(p)
            then()
        page("all:dash-to-panel", shown)

    def let_go(then):
        mods = [m["id"] for m in bridge.property("modules")]
        out["letGo"] = {"pages": 0}

        def one(i):
            if i == 3 * len(mods):
                then()
                return
            card.setProperty("page", "all:" + mods[i % len(mods)])

            def ask():
                p = card.property("currentPage")
                if p is not None and str(p.property("moduleId")) == mods[i % len(mods)]:
                    ask_all(p)
                    out["letGo"]["pages"] += 1
                QTimer.singleShot(40, lambda: one(i + 1))     # its rows half made when the next page comes
            QTimer.singleShot(60, ask)
        one(0)

    if scenario == "updates-unknown":
        steps += [updates_file]
    elif scenario == "updates-none":
        steps += [updates_none]
    elif scenario == "updates-install":
        steps += [updates_install]
    elif scenario == "takeover-empty" or scenario == "takeover-done":
        steps += [takeover_sheet]
    elif scenario == "own-copy":
        steps += [module_cards("wheelguard")]
    elif scenario == "unavailable":
        steps += [module_cards("wheelguard")]
    elif scenario == "install":
        steps += [module_cards("just-perfection")]
    elif scenario == "search":
        steps += [search_facts]
        # the queries come from the facts, so the steps are made when they run
        def make(then):
            f = out["facts"]
            section = next(iter(f["sections"]))
            out["sectionTitle"] = section
            chain = [search_for("key", "show-indicator"), search_for("section", section),
                     search_for("module", f["wheelguardName"]),
                     search_for("panel", "panel"),
                     search_for("nothing", "qzxjvkw"), search_for("american", "color"),
                     search_for("british", "colour")]
            steps.extend(chain)
            then()
        steps.append(make)
    elif scenario == "all-filter":
        steps += [filter_page, filter_for("key", "trans-bg-color"), filter_for("section", "grouping"),
                  filter_for("nothing", "qzxjvkw"), filter_for("american", "color"), filter_for("british", "colour"),
                  filter_for("grey", "grey"), filter_for("gray", "gray")]
    elif scenario == "let-go":
        steps += [finish_first, let_go]
    elif scenario == "described":
        steps += [search_for("text", "button label"), turn_on, read_fields("turned on"), change,
                  read_fields("changed"), remake, read_fields("made while on"), off_and_on,
                  read_fields("on again"), turn_off]
    QTimer.singleShot(1500, run)          # the pages made ahead of time are on their way by then
    app.exec()
    if scenario == "let-go":
        # As the app quits: what is still being made is finished, then the engine goes, and Qt says if
        # anything was left half made.
        from elite_app.application import finish_incubation
        finish_incubation(running.engine)
        running.quiet.close()
        running.look.close()
        win.close()
        before = len(messages)
        running.engine.deleteLater()
        QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        out["atEngineEnd"] = messages[before:]
    else:
        running.look.close()
    print("RESULT " + json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
