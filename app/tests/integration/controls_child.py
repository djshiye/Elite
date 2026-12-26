"""Child for test_controls.py: each kind of setting control, worked with real input in the real app in demo mode.
`controls_child.py switch|choices|numbers|stepsize|text|list|failed|refused` prints one RESULT line. Not a test itself.

switch:   a switch toggled with Space and back; the per-row reset button hidden, shown and used.
choices:  a segmented control picked by a click, a drop-down opened by a click and an entry clicked.
numbers:  a stepper moved by Up and by its + button, a whole-number slider and a decimal slider moved by an arrow key.
stepsize: a stepper whose setting has a step of 100, moved by Up.
text:     a text setting typed and applied with Enter.
list:     a list of text: items added with Enter and one removed (no module page shows one in demo mode, so the
          setting's row is made in the window the way a page makes it).
failed:   writes of two settings fail; changing them says why and the controls show the stored value again.
refused:  a Wheelguard value its own program would reject (Direction lock moved to Hold) is refused: the toast
          says why with a warning sign, and the slider goes back to the stored value.
richer:   a picture choice clicked and moved with Left, a spot on the screen picker clicked and moved with Up,
          a quick pick and Custom with its stepper, and a part of the Desktop preview clicked to hide it.
panes:    a wide window: the preview stays in view while the settings scroll beside it, the index goes to a group by
          mouse and keyboard on a module's page and in All settings; then a narrower one, in one column.
place:    neither pane moves the other (the switch clicked while the settings are scrolled, a pane taller than the
          window), Tab goes on from the group picked, a window that changes size keeps the control with focus or the
          top setting where it was, and a filter typed while scrolled starts at the first match. Right after a resize
          the wheel and a picked group count at once; a shorter window keeps the control with focus in view; at the
          page's end the wheel shows a tall pane's end; every setting is back once a filter is cleared.
scroll:   the arrows, Page Up, Page Down, Home and End scroll the page with the focus on a button, in the sidebar and nowhere;
          a slider and a stepper at its last value keep their keys, and a sheet or a held modifier keeps the page still.
colour:   a colour stored as CSS with an opacity (shown with it, the opacity changed, a swatch picked, a CSS code
          typed) and a plain #rrggbb colour (no opacity, a colour that lets the background through refused)."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QAccessible, QGuiApplication, QKeyEvent, QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtQml import QQmlComponent  # noqa: E402

from tests.integration._qt_messages import listen  # noqa: E402

messages = listen()

from elite_app.application import QML_DIR, start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

SETTLE = 250
NONE = Qt.KeyboardModifier.NoModifier
FAILING = {"clicklock_ignore_drag", "menu-button-text"}       # the keys whose writes fail in the "failed" scenario
LIST_ROW = b"""
import QtQuick
import Elite
SettingRow { moduleId: "everbar"; width: 700; z: 1000 }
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


def named_in(root, name, shown_only=True):
    return [it for it in walk(root, shown_only) if it.objectName() == name]


def inheriting(root, cls, shown_only=True):
    return [it for it in walk(root, shown_only) if it.inherits(cls)]


def key(win, k, text="", mods=NONE):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QGuiApplication.sendEvent(win, QKeyEvent(kind, k, mods, text))


def typed(win, text):
    for ch in text:
        key(win, Qt.Key(ord(ch.upper())), ch)


def click(win, pos):
    for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                          (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QGuiApplication.sendEvent(win, QMouseEvent(kind, pos, win.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                                                   buttons, NONE))


def wheel(win, pos, dy):
    e = QWheelEvent(pos, win.mapToGlobal(pos), QPoint(), QPoint(0, dy), Qt.MouseButton.NoButton, NONE,
                    Qt.ScrollPhase.NoScrollPhase, False)
    e.setTimestamp(int(time.monotonic() * 1000))        # as a real one has: Qt leaves out ticks with no time between them
    QGuiApplication.sendEvent(win, e)


def centre(item, dx=0.0):
    return item.mapToScene(QPointF(item.width() / 2 + dx, item.height() / 2))


def main() -> int:
    scenario = sys.argv[1]
    harden_environment()
    prepare()
    if scenario == "failed":
        # Writes of two settings fail, as a locked file or a refusing settings service would make them.
        from elite_app.bridge.modules import ModuleModel
        real_set = ModuleModel.set

        def set_or_fail(self, k, value):
            if k in FAILING:
                raise OSError("Permission denied")
            real_set(self, k, value)
        ModuleModel.set = set_or_fail
    app = QGuiApplication(["elite-app"])
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"started": False, "messages": messages}))
        return 2
    card, win, bridge = running.card, running.win, running.bridge
    win.resize(1400, 900)
    out = {"started": True}
    steps = []
    kept = []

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

    def stored(mid, k):
        return bridge.property("values")[mid][k]

    def row_of(k, parent=None):
        for r in of_type(parent or card.property("currentPage"), "SettingRow"):
            if r.property("spec")["key"] == k:
                return r
        raise LookupError(f"no row for {k} on the page")

    def reveal(item):
        # Scrolling the page is not under test: it is moved so the control is inside the window for real input.
        p = item.parentItem()
        while p is not None and p.property("contentY") is None:
            p = p.parentItem()
        if p is None:
            return
        y = item.mapToItem(p.property("contentItem"), QPointF(0, item.height() / 2)).y()
        p.setProperty("contentY", max(0.0, min(y - p.height() / 2, p.property("contentHeight") - p.height())))

    def focus(item):
        reveal(item)
        item.forceActiveFocus()

    def reset_button(row):
        found = [b for b in of_type(row, "IconButton", shown_only=False) if str(b.property("text")).startswith("Reset ")]
        return found[0] if found else None

    def reset_shown(row):
        b = reset_button(row)
        return bool(b is not None and b.isVisible())

    def later(fn, ms=SETTLE):
        def call():
            try:
                fn()
            except Exception as err:  # noqa: BLE001 - said, and the child ends
                out["error"] = f"{type(err).__name__}: {err} (line {err.__traceback__.tb_next.tb_lineno})"
                out["messages"] = messages
                app.quit()
        QTimer.singleShot(ms, call)

    def played(steps_, then):
        """Runs a generator that yields how long to wait (ms) between what it does, then `then`."""
        try:
            wait = next(steps_)
        except StopIteration:
            then()
            return
        except Exception as err:  # noqa: BLE001 - said, and the child ends
            out["error"] = f"{type(err).__name__}: {err} (line {err.__traceback__.tb_next.tb_lineno})"
            out["messages"] = messages
            app.quit()
            return
        later(lambda: played(steps_, then), wait)

    def toast_text():
        return of_type(card, "Toast", shown_only=False)[0].property("text")

    # ---- switch ------------------------------------------------------------------------------------
    def switch_steps(then):
        mid, k = "everbar", "desktop-tweaks.type-to-search"
        seen = out.setdefault("switch", {})

        def start_():
            row = row_of(k)
            sw = of_type(row, "Switch")[0]
            seen["before"] = {"stored": stored(mid, k), "checked": sw.property("checked"), "reset": reset_shown(row)}
            focus(sw)
            later(lambda: press_space(row, sw, "off"))

        def press_space(row, sw, name, after=None):
            reveal(sw)
            key(win, Qt.Key.Key_Space, " ")
            later(lambda: look(row, sw, name, after))

        def look(row, sw, name, after):
            seen[name] = {"stored": stored(mid, k), "checked": sw.property("checked"), "reset": reset_shown(row)}
            nxt[name](row, sw)

        def to_on(row, sw):
            press_space(row, sw, "backOn")

        def again(row, sw):
            press_space(row, sw, "offAgain")

        def reset(row, sw):
            b = reset_button(row)
            reveal(b)
            later(lambda: (click(win, centre(b)), later(lambda: done(row, sw))))

        def done(row, sw):
            seen["afterReset"] = {"stored": stored(mid, k), "checked": sw.property("checked"), "reset": reset_shown(row)}
            then()
        nxt = {"off": to_on, "backOn": again, "offAgain": reset}
        page(mid, start_)

    # ---- choices -----------------------------------------------------------------------------------
    def segmented(then):
        mid, k = "wheelguard", "clicklock_button"

        def start_():
            row = row_of(k)
            seg = of_type(row, "Segmented")[0]
            spec = row.property("spec")
            target = next(c for c in spec["choices"] if c[0] != stored(mid, k))
            button = next(b for b in inheriting(seg, "QQuickAbstractButton") if b.property("text") == target[1])
            reveal(seg)
            out["segmented"] = {"before": stored(mid, k), "target": target[0]}
            later(lambda: (click(win, centre(button)), later(lambda: look(row, seg, target))))

        def look(row, seg, target):
            out["segmented"].update(stored=stored(mid, k), shownAs=seg.property("current"))
            then()
        page(mid, start_)

    def dropdown(then):
        mid, k = "everbar", "desktop-tweaks.animation"

        def start_():
            row = row_of(k)
            dd = of_type(row, "DropDown")[0]
            spec = row.property("spec")
            current = stored(mid, k)
            target = next(c for c in spec["choices"][:4] if c[0] != current)     # near the top: shown without scrolling
            reveal(dd)
            out["dropdown"] = {"before": current, "target": target[0], "label": target[1]}
            later(lambda: (click(win, centre(dd)), later(lambda: pick(dd, target))))

        def pick(dd, target):
            entry = [it for it in inheriting(win.contentItem(), "QQuickItemDelegate") if it.property("text") == target[1]]
            out["dropdown"]["entries"] = len(entry)
            out["dropdown"]["saidOnOpen"] = dd.property("lastSaid")
            out["dropdown"]["choices"] = len(dd.property("choices"))
            out["dropdown"]["name"] = dd.property("accessibleName")
            if not entry:
                then()
                return
            click(win, centre(entry[0]))
            later(lambda: look(dd, target))

        def look(dd, target):
            out["dropdown"].update(stored=stored(mid, k), shownAs=dd.property("displayText"),
                                   saidOnClose=dd.property("lastSaid"))
            then()
        page(mid, start_)

    def more_menu(then):
        # A module page's More menu: focus goes into it as it opens, and back to its button as it closes.
        def start_():
            btn = [b for b in inheriting(win.contentItem(), "QQuickAbstractButton")
                   if str(b.property("text")).startswith("More for ")][0]
            seen = out["moreMenu"] = {}
            reveal(btn)
            click(win, centre(btn))
            later(lambda: (seen.update(onOpen=focus_of(win)), key(win, Qt.Key.Key_Escape),
                           later(lambda: (seen.update(onClose=focus_of(win)), then()))))
        page("everbar", start_)

    # ---- numbers -----------------------------------------------------------------------------------
    def stepper(then):
        mid, k = "trayicons", "tray-index"

        def start_():
            row = row_of(k)
            st = of_type(row, "Stepper")[0]
            focus(st)
            seen = out["stepper"] = {"before": stored(mid, k)}
            later(lambda: (key(win, Qt.Key.Key_Up), later(lambda: after_key(row, st, seen))))

        def after_key(row, st, seen):
            seen["afterUp"] = stored(mid, k)
            seen["text"] = st.property("value")
            # The + button: the right-hand end of the stepper.
            click(win, centre(st, st.width() / 2 - 14))
            later(lambda: after_plus(st, seen))

        def after_plus(st, seen):
            seen["afterPlus"] = stored(mid, k)
            then()
        page(mid, start_)

    def int_slider(then):
        mid, k = "wheelguard", "scroll_speed"

        def start_():
            row = row_of(k)
            sl = of_type(row, "Slider")[0]
            knob = inheriting(sl, "QQuickSlider")[0]
            focus(knob)
            seen = out["intSlider"] = {"before": stored(mid, k), "step": row.property("spec")["step"]}
            later(lambda: (key(win, Qt.Key.Key_Right), later(lambda: look(sl, seen))))

        def look(sl, seen):
            seen["after"] = stored(mid, k)
            seen["text"] = sl.property("valueText")
            seen["labels"] = [it.property("text") for it in of_type(sl, "Label")]
            then()
        page(mid, start_)

    def double_slider(then):
        mid, k = "fedora-glass", "frost"

        def start_():
            row = row_of(k)
            sl = of_type(row, "Slider")[0]
            knob = inheriting(sl, "QQuickSlider")[0]
            focus(knob)
            spec = row.property("spec")
            seen = out["doubleSlider"] = {"before": stored(mid, k), "step": spec["step"]}
            seen["labelsBefore"] = [it.property("text") for it in of_type(sl, "Label")]
            later(lambda: (key(win, Qt.Key.Key_Right), later(lambda: look(sl, seen))))

        def look(sl, seen):
            seen["after"] = stored(mid, k)
            seen["text"] = sl.property("valueText")
            seen["labels"] = [it.property("text") for it in of_type(sl, "Label")]
            then()
        page(mid, start_)

    def slider_keys(then):
        # Home and End to the ends, Page Up and Page Down by a tenth of the range, written at once.
        mid, k = "wheelguard", "scroll_speed"

        def start_():
            row = row_of(k)
            sl = of_type(row, "Slider")[0]
            knob = inheriting(sl, "QQuickSlider")[0]
            focus(knob)
            spec = row.property("spec")
            seen = out["sliderKeys"] = {"min": spec["min"], "max": spec["max"], "step": spec["step"]}
            press(sl, seen, [("end", Qt.Key.Key_End), ("home", Qt.Key.Key_Home), ("pageUp", Qt.Key.Key_PageUp),
                             ("pageUp2", Qt.Key.Key_PageUp), ("pageDown", Qt.Key.Key_PageDown)])

        def press(sl, seen, keys):
            if not keys:
                then()
                return
            name, kk = keys[0]
            key(win, kk)
            later(lambda: (seen.__setitem__(name, [stored(mid, k), sl.property("valueText")]), press(sl, seen, keys[1:])))
        page(mid, start_)

    def big_step(then):
        mid, k = "wheelguard", "clicklock_ms"

        def start_():
            row = row_of(k)
            st = of_type(row, "Stepper")[0]
            focus(st)
            seen = out["bigStep"] = {"before": stored(mid, k), "step": row.property("spec")["step"]}
            later(lambda: (key(win, Qt.Key.Key_Up), later(lambda: look(seen))))

        def look(seen):
            seen["after"] = stored(mid, k)
            then()
        page(mid, start_)

    # ---- text --------------------------------------------------------------------------------------
    def text_setting(then):
        mid, k = "spawn", "menu-button-text"

        def start_():
            row = row_of(k)
            field = inheriting(row, "QQuickTextField")[0]
            focus(field)
            out["text"] = {"before": stored(mid, k)}
            later(lambda: (key(win, Qt.Key.Key_A, "a", Qt.KeyboardModifier.ControlModifier), typed(win, "Launcher"),
                           later(lambda: unapplied(field))))

        def unapplied(field):
            out["text"]["whileTyping"] = stored(mid, k)
            key(win, Qt.Key.Key_Return, "\r")
            later(lambda: look(field))

        def look(field):
            out["text"].update(stored=stored(mid, k), shown=field.property("text"), reset=reset_shown(row_of(k)))
            then()
        page(mid, start_)

    # ---- list --------------------------------------------------------------------------------------
    def list_setting(then):
        mid, k = "everbar", "show-apps-button-context-menu-commands"
        spec = next(r for m in bridge.property("modules") if m["id"] == mid for s in m["sections"] for r in s["rows"]
                    if r["key"] == k)
        comp = QQmlComponent(running.engine)
        comp.setData(LIST_ROW, QUrl.fromLocalFile(str(QML_DIR / "ListRowProbe.qml")))
        row = comp.createWithInitialProperties({"spec": spec})
        if row is None:
            out["list"] = {"error": [e.toString() for e in comp.errors()]}
            then()
            return
        kept.append((comp, row))
        row.setParentItem(win.contentItem())
        row.setX(100)
        row.setY(150)
        seen = out["list"] = {"kind": spec["kind"], "before": list(stored(mid, k))}

        def field():
            return inheriting(row, "QQuickTextField")[0]

        def add(text, then_):
            field().forceActiveFocus()
            typed(win, text)
            key(win, Qt.Key.Key_Return, "\r")
            later(then_, 150)

        def step1():
            add("alpha", lambda: add("beta", lambda: step2()))

        def step2():
            seen["afterTwo"] = list(stored(mid, k))
            add("", lambda: add("   ", step3))

        def step3():
            seen["afterEmpty"] = list(stored(mid, k))
            seen["fieldAfterAdd"] = field().property("text")
            btn = [b for b in of_type(row, "IconButton") if b.property("text") == "Remove alpha"][0]
            click(win, centre(btn))
            later(step4)

        def step4():
            seen["afterRemove"] = list(stored(mid, k))
            seen["shown"] = [b.property("text") for b in of_type(row, "IconButton") if str(b.property("text")).startswith("Remove ")]
            row.setParentItem(None)
            row.deleteLater()
            then()
        later(step1)

    # ---- failed ------------------------------------------------------------------------------------
    def failed_switch(then):
        mid, k = "wheelguard", "clicklock_ignore_drag"

        def start_():
            row = row_of(k)
            sw = of_type(row, "Switch")[0]
            focus(sw)
            seen = out["failedSwitch"] = {"title": row.property("spec")["title"], "before": stored(mid, k),
                                          "checkedBefore": sw.property("checked")}
            later(lambda: (key(win, Qt.Key.Key_Space, " "), later(lambda: look(row, sw, seen))))

        def look(row, sw, seen):
            seen.update(stored=stored(mid, k), checked=sw.property("checked"), toast=toast_text(), reset=reset_shown(row))
            then()
        page(mid, start_)

    def failed_text(then):
        mid, k = "spawn", "menu-button-text"

        def start_():
            row = row_of(k)
            field = inheriting(row, "QQuickTextField")[0]
            focus(field)
            seen = out["failedText"] = {"title": row.property("spec")["title"], "before": stored(mid, k)}
            later(lambda: (key(win, Qt.Key.Key_A, "a", Qt.KeyboardModifier.ControlModifier), typed(win, "Nope"),
                           key(win, Qt.Key.Key_Return, "\r"), later(lambda: look(field, seen))))

        def look(field, seen):
            seen.update(stored=stored(mid, k), shown=field.property("text"), toast=toast_text())
            then()
        page(mid, start_)

    # ---- refused ------------------------------------------------------------------------------------
    def refused_slider(then):
        mid, k = "wheelguard", "lock_ms"

        def start_():
            err = bridge.setValue(mid, "hold_ms", stored(mid, k) - 1)       # Hold just under Direction lock
            row = row_of(k)
            sl = of_type(row, "Slider")[0]
            knob = inheriting(sl, "QQuickSlider")[0]
            focus(knob)
            seen = out["refused"] = {"setHold": err, "title": row.property("spec")["title"], "before": stored(mid, k),
                                     "hold": stored(mid, "hold_ms")}
            later(lambda: (key(win, Qt.Key.Key_Left), later(lambda: look(sl, knob, seen))))

        def look(sl, knob, seen):
            toast = of_type(card, "Toast", shown_only=False)[0]
            seen.update(stored=stored(mid, k), knob=knob.property("value"), text=sl.property("valueText"),
                        toast=toast.property("text"), warning=toast.property("warning"))
            then()
        page(mid, start_)

    # ---- colour ------------------------------------------------------------------------------------
    def made_row(mid, k, **more):
        """The setting's row, made in the window the way a page makes it (All settings is the only page with
        these rows, and its rows are made as they scroll into view)."""
        spec = next(r for m in bridge.property("modules") if m["id"] == mid for s in m["sections"] for r in s["rows"]
                    if r["key"] == k)
        comp = QQmlComponent(running.engine)
        comp.setData(LIST_ROW.replace(b"everbar", mid.encode()), QUrl.fromLocalFile(str(QML_DIR / "RowProbe.qml")))
        row = comp.createWithInitialProperties({"spec": {**spec, **more}})
        if row is None:
            raise RuntimeError("; ".join(e.toString() for e in comp.errors()))
        kept.append((comp, row))
        row.setParentItem(win.contentItem())
        row.setX(100)
        row.setY(150)
        return row

    def app_setting(then):
        """A text that holds an app: the extension menu's, and a list of apps, with ids of apps that aren't here."""
        mid, k = "everbar", "extension-menu.extension-appid"
        row = made_row(mid, k)
        box = of_type(row, "DropDown")[0]
        seen = out["app"] = {"shown": [], "entries": []}

        def steps_():
            for value in ("", "com.example.SomeTool.desktop", "org.gnome.Settings.desktop"):
                bridge.setValue(mid, k, value)
                yield SETTLE
                choices = box.property("choices")
                choices = choices.toVariant() if hasattr(choices, "toVariant") else choices
                seen["shown"].append(box.property("displayText"))
                seen["entries"].append([c[1] for c in choices][:2])
            click(win, centre(box))                             # opened with a short name in the box
            yield SETTLE * 2
            key(win, Qt.Key.Key_Home)
            yield SETTLE
            over = [i for i in win.contentItem().childItems() if "Overlay" in i.metaObject().className()]
            seen["list"] = [[t.property("text"), t.property("truncated")] for o in over for t in inheriting(o, "QQuickText")]
            key(win, Qt.Key.Key_Escape)
            yield SETTLE
            row.setParentItem(None)
            row.deleteLater()
            apps = made_row("spawn", "hidden-apps")
            bridge.setValue("spawn", "hidden-apps", ["org.telegram.desktop.desktop", "com.spotify.Client.desktop",
                                                     "org.qbittorrent.qBittorrent.desktop", "org.gnome.Nautilus.desktop"])
            yield SETTLE * 2
            buttons = sorted(of_type(apps, "IconButton"), key=lambda b: b.mapToScene(QPointF(0, 0)).y())
            seen["removes"] = [b.property("text") for b in buttons if str(b.property("text")).startswith("Remove ")]
            seen["ids"] = [t.property("text") for t in inheriting(apps, "QQuickText") if " · " in str(t.property("text"))]
            apps.setParentItem(None)
            apps.deleteLater()
        played(steps_(), then)

    def well_of(row):
        return of_type(row, "ColorWell")[0]

    def palette():
        found = named_in(win.contentItem(), "colourCode")
        return found[0] if found else None

    def checker(well):
        loaders = [it for it in inheriting(well, "QQuickLoader", shown_only=False) if it.property("active")]
        return bool(loaders)

    def focus_of(w):
        """Where focus is: the item's objectName, or its text, and its accessible name."""
        f = w.activeFocusItem()
        if f is None:
            return None
        a = QAccessible.queryAccessibleInterface(f)
        return {"object": f.objectName() or f.property("text"),
                "name": a.text(QAccessible.Text.Name) if a is not None else None}

    def css_colour(then):
        mid, k = "everbar", "highlight-appicon-hover-background-color"
        bridge.setValue(mid, k, "rgba(238, 238, 236, 0.1)")         # no swatch's colour
        row = made_row(mid, k)
        well = well_of(row)
        seen = out["cssColour"] = {"before": stored(mid, k), "alpha": well.property("alpha"),
                                   "shown": well.property("codeText"), "checker": checker(well)}

        def opened():
            seen["opacityShown"] = bool(named_in(win.contentItem(), "colourOpacity"))
            seen["focusOnOpen"] = focus_of(win)      # the first opening: no swatch is this colour
            knob = inheriting(named_in(win.contentItem(), "colourOpacity")[0], "QQuickSlider")[0]
            knob.forceActiveFocus()
            key(win, Qt.Key.Key_Right)
            later(moved)

        def moved():
            seen["afterOpacity"] = stored(mid, k)
            swatch = [b for b in inheriting(win.contentItem(), "QQuickAbstractButton") if b.property("text") == "#8fa8c8"][0]
            click(win, centre(swatch))
            later(picked)

        def picked():
            seen["afterSwatch"] = stored(mid, k)
            seen["closedAfterSwatch"] = palette() is None
            seen["shownAfterSwatch"] = well.property("codeText")
            click(win, centre(well))
            later(typing)

        def typing():
            field = palette()
            seen["focusOnReopen"] = focus_of(win)    # now a swatch is: focus starts on it
            seen["codeShown"] = field.property("text")              # the colour; the opacity has its slider
            field.forceActiveFocus()
            field.setProperty("text", "3584e4")
            key(win, Qt.Key.Key_Return, "\r")
            later(lambda: (seen.update(afterPlainCode=stored(mid, k)), click(win, centre(well)), later(typing_css)))

        def typing_css():
            field = palette()
            field.forceActiveFocus()
            field.setProperty("text", "rgb(10,20,30)")
            key(win, Qt.Key.Key_Return, "\r")
            later(lambda: (seen.update(afterCode=stored(mid, k), checkerWhenOpaque=checker(well)),
                           row.setParentItem(None), then()))
        click(win, centre(well))
        later(opened)

    def hex_colour(then):
        mid, k = "everbar", "dot-color-1"
        row = made_row(mid, k)
        well = well_of(row)
        seen = out["hexColour"] = {"before": stored(mid, k), "alpha": well.property("alpha"),
                                   "shown": well.property("codeText")}

        def opened():
            seen["opacityShown"] = bool(named_in(win.contentItem(), "colourOpacity"))
            field = palette()
            field.forceActiveFocus()
            field.setProperty("text", "rgba(1,2,3,0.5)")
            seen["seeThroughRefused"] = field.property("bad")
            key(win, Qt.Key.Key_Return, "\r")
            seen["afterRefused"] = stored(mid, k)
            field.setProperty("text", "rgb(10,20,30)")
            seen["cssAccepted"] = not field.property("bad")
            key(win, Qt.Key.Key_Return, "\r")
            later(lambda: (seen.update(afterCode=stored(mid, k)), row.setParentItem(None), then()))
        click(win, centre(well))
        later(opened)

    def css_field(then):
        """Spawn's own colour, (enabled, CSS), edited as CSS: a code that isn't CSS says what to type, to a
        screen reader too (the field's description), and says nothing once it is CSS again."""
        mid, k = "spawn", "menu-button-fg-color"
        row = made_row(mid, k)
        seen = out["cssField"] = {}
        click(win, centre(named_in(row, "edit-" + k)[0]))

        def opened():
            fields = [f for f in inheriting(win.contentItem(), "QQuickTextField")
                      if str(f.property("accessibleName")).endswith(" as CSS")]
            seen["fields"] = len(fields)
            field = fields[0]
            seen["goodDescription"] = field.property("placeholderText")
            field.setProperty("text", "not a colour")
            seen["bad"] = field.property("bad")
            seen["badDescription"] = field.property("placeholderText")
            shown = [t for t in inheriting(win.contentItem(), "QQuickText") if t.property("text") == seen["badDescription"]]
            seen["errorShown"] = bool(shown)
            field.setProperty("text", "rgb(1,2,3)")
            seen["fixedDescription"] = field.property("placeholderText")
            key(win, Qt.Key.Key_Escape)
            later(lambda: (row.setParentItem(None), then()))
        later(opened)

    # ---- richer controls -----------------------------------------------------------------------------
    def a11y_of(item):
        a = QAccessible.queryAccessibleInterface(item)
        if a is None:
            return None
        return {"name": a.text(QAccessible.Text.Name), "role": a.role().name,
                "checked": bool(a.state().checked)}

    def show_part(text):
        """Everbar's preview of one of its parts, chosen above it."""
        stage = of_type(card.property("currentPage"), "ModuleStage")[0]
        seg = of_type(stage, "Segmented")[0]
        reveal(seg)
        click(win, centre(next(b for b in inheriting(seg, "QQuickAbstractButton") if b.property("text") == text)))

    def pictures(then):
        mid, k = "spawn", "layout-style"

        def start_():
            row = row_of(k)
            pc = named_in(row, "pictures-" + k)[0]
            seen = out["pictures"] = {"before": stored(mid, k)}
            target = "Grid" if seen["before"] != "Grid" else "Classic"
            card_ = named_in(pc, "picture-" + target)[0]
            seen["target"] = target
            seen["cards"] = [a11y_of(c) for c in inheriting(pc, "QQuickAbstractButton")]
            reveal(pc)
            later(lambda: (click(win, centre(card_)), later(lambda: clicked(pc, card_))))

        def clicked(pc, card_):
            seen = out["pictures"]
            seen["afterClick"] = stored(mid, k)
            seen["shownAs"] = pc.property("current")
            card_.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            key(win, Qt.Key.Key_Left)
            later(lambda: (seen.update(afterLeft=stored(mid, k), focus=focus_of(win)), then()))
        page(mid, start_)

    def spot(then):
        mid, k = "everbar", "desktop-tweaks.notification-banner-position"

        def start_():
            row = row_of(k)
            sp = named_in(row, "spot-" + k)[0]
            seen = out["spot"] = {"before": stored(mid, k)}
            target = 5 if seen["before"] != 5 else 3            # bottom end, else bottom start
            s_ = named_in(sp, f"spot-{target}")[0]
            seen["target"] = target
            seen["spot"] = a11y_of(s_)
            reveal(sp)
            later(lambda: (click(win, centre(s_)), later(lambda: clicked(sp, s_))))

        def clicked(sp, s_):
            seen = out["spot"]
            seen["afterClick"] = stored(mid, k)
            s_.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            key(win, Qt.Key.Key_Up)
            later(lambda: (seen.update(afterUp=stored(mid, k), focus=focus_of(win)), osd()))

        def osd():
            row = row_of("desktop-tweaks.osd-position")
            sp = named_in(row, "spot-desktop-tweaks.osd-position")[0]
            out["spot"]["osdChoices"] = sorted(str(c.objectName()) for c in inheriting(sp, "QQuickAbstractButton"))
            auto = named_in(sp, "spot-0")[0]
            out["spot"]["automatic"] = a11y_of(auto)
            out["spot"]["osdBefore"] = stored(mid, "desktop-tweaks.osd-position")
            reveal(sp)
            auto.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            key(win, Qt.Key.Key_Right)          # after Automatic, the last choice: wraps to the first spot
            later(lambda: (out["spot"].update(osdAfterRight=stored(mid, "desktop-tweaks.osd-position")), back_to_auto(sp)))

        def back_to_auto(sp):
            key(win, Qt.Key.Key_Left)           # and back
            later(lambda: (out["spot"].update(osdAfterLeft=stored(mid, "desktop-tweaks.osd-position")), down_from_auto(sp)))

        def down_from_auto(sp):
            key(win, Qt.Key.Key_Down)           # Down from beside the screen goes into it, at its first spot
            later(lambda: (out["spot"].update(osdAfterDown=stored(mid, "desktop-tweaks.osd-position"),
                                              osdFocus=focus_of(win)), then()))
        page(mid, start_)

    def presets(then):
        mid, k = "clipperino", "expire-days"

        def start_():
            row = row_of(k)
            seg = named_in(row, "presets-" + k)[0]
            out["presets"] = {"before": stored(mid, k),
                             "labels": [b.property("text") for b in inheriting(seg, "QQuickAbstractButton")]}
            week = next(b for b in inheriting(seg, "QQuickAbstractButton") if b.property("text") == "1 week")
            reveal(seg)
            later(lambda: (click(win, centre(week)), later(lambda: custom(row, seg))))

        def custom(row, seg):
            seen = out["presets"]
            seen["afterWeek"] = stored(mid, k)
            seen["stepperShownAtPreset"] = bool(of_type(row, "Stepper"))
            btn = next(b for b in inheriting(seg, "QQuickAbstractButton") if b.property("text") == "Custom")
            click(win, centre(btn))
            later(lambda: stepper_(row))

        def stepper_(row):
            seen = out["presets"]
            st = of_type(row, "Stepper")
            seen["stepperShown"] = bool(st)
            seen["focus"] = focus_of(win)
            key(win, Qt.Key.Key_Up)
            later(lambda: (seen.update(afterUp=stored(mid, k), current=named_in(row, "presets-" + k)[0].property("current")),
                           then()))
        page(mid, start_)

    def preview_parts(then):
        mid, k = "everbar", "desktop-tweaks.clock-menu"

        def start_():
            show_part("Desktop")
            later(shown_, 400)

        def shown_():
            part = named_in(card.property("currentPage"), "part-clock-menu")[0]
            out["preview"] = {"before": stored(mid, k)}
            reveal(part)
            later(lambda: (click(win, centre(part)), later(lambda: clicked(part))))

        def clicked(part):
            seen = out["preview"]
            seen["afterClick"] = stored(mid, k)
            seen["toast"] = toast_text()
            seen["rowSwitch"] = of_type(row_of(k), "Switch")[0].property("checked")
            click(win, centre(part))
            later(lambda: (seen.update(afterSecond=stored(mid, k)), then()))
        page(mid, start_)

    def menu_buttons(then):
        """The extension menu's preview: the button at each entry's end is the one that is chosen."""
        def tails():
            return {i.objectName()[5:]: i.property("name") for i in walk(card.property("currentPage"))
                    if i.objectName().startswith("tail-")}

        def steps_():
            card.setProperty("page", "everbar")
            yield SETTLE * 2
            show_part("Extensions")
            yield SETTLE
            seen = out["menuButtons"] = {"settings": tails()}
            bridge.setValue("everbar", "extension-menu.button-icon", 1)
            yield SETTLE
            seen["remove"] = tails()
        played(steps_(), then)

    # ---- two panes on a wide window ----------------------------------------------------------------
    def panes(then):
        seen = out["panes"] = {}

        def cur():
            return card.property("currentPage")

        def y_of(item):
            return round(item.mapToScene(QPointF(0, 0)).y())

        def x_of(item):
            return round(item.mapToScene(QPointF(0, 0)).x())

        def chips():
            return sorted((c for c in walk(cur()) if c.objectName().startswith("index-")),
                          key=lambda c: int(c.objectName()[6:]))

        def marked():
            return [i for i, c in enumerate(chips()) if c.property("here")]

        def heading(title):
            return next(h for h in of_type(cur(), "Heading") if h.property("text") == title)

        def start_():
            stage = of_type(cur(), "StageEverbar")[0]
            seen["beside"] = x_of(of_type(cur(), "SettingRow")[0]) >= x_of(stage) + stage.width()
            seen["marked"] = [marked()]
            seen["stageY"] = [y_of(stage)]
            cur().setProperty("contentY", 500)
            later(lambda: scrolled(stage))

        def scrolled(stage):
            seen["stageY"].append(y_of(stage))
            seen["compactTitle"] = cur().property("compactTitle")
            seen["switchShown"] = y_of(named_in(cur(), "moduleSwitch")[0]) > 0
            click(win, centre(chips()[2]))
            later(lambda: picked(stage), 700)

        def picked(stage):
            seen["stageY"].append(y_of(stage))
            seen["marked"].append(marked())
            seen["groupY"] = y_of(heading("App icons")) - y_of(cur())
            chips()[2].forceActiveFocus(Qt.FocusReason.TabFocusReason)
            key(win, Qt.Key.Key_Left)
            seen["arrow"] = win.activeFocusItem().objectName()
            key(win, Qt.Key.Key_Space, " ")
            later(keyed, 700)

        def keyed():
            it = win.activeFocusItem()
            while it is not None and not it.metaObject().className().startswith("SettingRow_QML"):
                it = it.parentItem()
            seen["focusedRow"] = it.property("spec")["title"] if it is not None else None
            seen["keyedGroupY"] = y_of(heading("Taskbar")) - y_of(cur())
            # The wheel over the side that stays, then the scroll bar's way of moving the page.
            before = cur().property("contentY")
            wheel(win, centre(of_type(cur(), "StageEverbar")[0]), -120)
            later(lambda: wheeled(before))

        def wheeled(before):
            seen["wheel"] = cur().property("contentY") - before
            cur().setProperty("contentY", 0)
            later(lambda: (seen["marked"].append(marked()), typing()))

        def typing():
            page("all:everbar", filtered)

        def filtered():
            field = named_in(cur(), "allSettingsFilter")[0]
            field.forceActiveFocus()
            typed(win, "hover")
            key(win, Qt.Key.Key_Tab)            # at once, before the rows have followed the typing
            later(to_row)

        def to_row():
            it = win.activeFocusItem()
            while it is not None and not it.metaObject().className().startswith("SettingRow_QML"):
                it = it.parentItem()
            rows = sorted(of_type(cur(), "SettingRow"), key=y_of)
            seen["tabAfterTyping"] = [it is not None, it is not None and it.property("spec")["key"],
                                      rows[0].property("spec")["key"], len(rows)]
            named_in(cur(), "allSettingsFilter")[0].setProperty("text", "")
            later(every, 900)

        def every():
            seen["allStage"] = len(of_type(cur(), "StageEverbar"))
            seen["tabStops"] = sum(bool(c.property("focusPolicy") & Qt.FocusPolicy.TabFocus) for c in chips())
            chips()[-1].forceActiveFocus(Qt.FocusReason.TabFocusReason)     # its pane is taller than the window
            later(lambda: (click(win, centre(chips()[-1])), later(jumped, 1200)), 700)

        def jumped():
            seen["allMarked"] = marked() == [len(chips()) - 1]
            seen["lastGroupY"] = y_of(heading(chips()[-1].property("modelData")["title"])) - y_of(cur())
            seen["viewHeight"] = round(cur().height())
            win.resize(1200, 800)
            page("everbar", narrow)

        def narrow():
            stage, row = of_type(cur(), "StageEverbar")[0], of_type(cur(), "SettingRow")[0]
            seen["oneColumn"] = y_of(row) > y_of(stage) + stage.height()
            seen["narrowIndex"] = len(chips())
            shape()

        def shape():
            row = made_row("clipperino", "expire-days")
            control = named_in(row, "presets-expire-days")[0]
            row.setWidth(1400)
            while not row.property("stacked"):
                row.setWidth(row.width() - 4)
            row.setWidth(row.width() + 4)       # as narrow as it gets with the control beside its text, in any font
            seen["rowBefore"] = [row.property("stacked"), x_of(control), y_of(control)]
            bridge.setValue("clipperino", "expire-days", 7)
            later(lambda: (seen.update(rowAfter=[row.property("stacked"), x_of(control), y_of(control)],
                                       rowChanged=row.property("changed")), row.setParentItem(None), row.deleteLater(),
                           smallest()))

        def smallest():
            win.resize(1552, 900)               # the smallest window with two panes
            page("trayicons", lambda: tray([16, 24]))

        def tray(sizes):
            stage = of_type(cur(), "StageTrayIcons")[0]
            icons = named_in(stage, "trayPreviewIcons")[0]
            seen.setdefault("tray", []).append({"beside": cur().property("beside"), "drawn": stage.property("zoom"),
                                                "caption": stage.property("caption"),
                                                "room": x_of(icons) - x_of(stage)})
            if len(sizes) == 1:
                then()
                return
            bridge.setValue("trayicons", "icon-size", sizes[1])
            later(lambda: tray(sizes[1:]))

        def there(was=()):
            """A new page glides into its place, which takes longer on a busy machine."""
            at = (*was[-2:], y_of(cur()))
            if len(at) == 3 and len(set(at)) == 1:
                start_()
            else:
                later(lambda: there(at), 60)

        win.resize(1700, 900)
        page("everbar", there)

    def place(then):
        seen = out["place"] = {}

        def cur():
            return card.property("currentPage")

        def at():
            return round(cur().property("contentY"))

        def y(item):
            return round(item.mapToItem(cur(), QPointF(0, 0)).y())      # in the view

        def switch():
            return named_in(cur(), "moduleSwitch")[0]

        def row_with_focus():
            it = win.activeFocusItem()
            while it is not None and not it.metaObject().className().startswith("SettingRow_QML"):
                it = it.parentItem()
            return it

        def top_row():
            return next(r for r in sorted(of_type(cur(), "SettingRow"), key=y) if y(r) + r.height() > 1)

        def steps_():
            win.resize(1700, 900)
            card.setProperty("page", "spawn")
            yield 700
            # The module's switch, clicked while its settings are scrolled.
            cur().setProperty("contentY", 900)
            yield SETTLE
            seen["switch"] = [at(), y(switch())]
            for _ in range(2):
                click(win, centre(switch()))
                yield 500
                seen["switch"] += [at(), y(switch())]
            # A group picked with the mouse, then Tab.
            click(win, centre(named_in(cur(), "index-2")[0]))
            yield 700
            seen["picked"] = at()
            key(win, Qt.Key.Key_Tab, "\t")
            yield 500
            row = row_with_focus()
            seen["tab"] = [at(), row is not None and row.property("spec")["title"]]
            # One column and two, larger and smaller: the control with focus stays where it is.
            seen["focus"], seen["beside"] = [y(row)], [cur().property("beside")]
            for w in (1200, 1700, 2400, 1700):
                win.resize(w, 900)
                yield 700
                seen["focus"].append(y(row))
                seen["beside"].append(cur().property("beside"))
            # Without focus in the settings it is the setting at the top of the view.
            switch().forceActiveFocus()
            cur().setProperty("contentY", 700)
            yield SETTLE
            row = top_row()
            seen["top"] = [y(row)]
            for w in (1200, 1700):
                win.resize(w, 900)
                yield 700
                seen["top"].append(y(row))
            # A page still at its start stays there.
            cur().setProperty("contentY", 0)
            for w in (1200, 1700):
                win.resize(w, 900)
                yield 500
                seen.setdefault("start", []).append(at())
            # A pane taller than the window: scrolling down shows its end, a little up its start again, and
            # focus on a part out of view moves that pane alone.
            win.resize(1700, 520)
            yield 500
            over = round(cur().property("asideOverflow"))
            cur().setProperty("contentY", 700)
            yield SETTLE
            seen["tall"] = {"over": over, "down": y(switch())}
            cur().setProperty("contentY", 700 - over)
            yield SETTLE
            seen["tall"]["up"] = y(switch())
            named_in(cur(), "index-0")[0].forceActiveFocus()
            cur().setProperty("contentY", 700)
            yield SETTLE
            switch().forceActiveFocus(Qt.FocusReason.TabFocusReason)
            yield 500
            seen["tall"].update(focused=y(switch()), settings=at())
            # A filter typed while the settings are scrolled.
            win.resize(1700, 900)
            card.setProperty("page", "all:everbar")
            yield 900
            cur().setProperty("contentY", 6000)
            yield SETTLE
            named_in(cur(), "allSettingsFilter")[0].forceActiveFocus()
            typed(win, "color")
            yield 900
            seen["filter"] = [at(), y(top_row())]
            # Typed and cleared a few times, every row still has its own setting.
            for word in ("color", "overview", "color"):
                if word != "color" or not named_in(cur(), "allSettingsFilter")[0].property("text"):
                    typed(win, word)
                    yield 900
                for _ in word:
                    key(win, Qt.Key.Key_Backspace)
                yield 900
            places = {i.property("uid"): i.property("spec") for i in walk(cur(), shown_only=False) if i.property("uid")}
            specs = {uid: s.toVariant() if hasattr(s, "toVariant") else s for uid, s in places.items()}
            seen["cleared"] = [len(specs), [u for u, s in specs.items() if not s or u != "everbar:" + s["key"]]]

        def switches_below(top):
            return [s for r in sorted(of_type(cur(), "SettingRow"), key=y) if y(r) > top for s in of_type(r, "Switch")[:1]]

        def soon_():
            card.setProperty("page", "spawn")
            yield 700
            # Right after the window changed size, what you do yourself counts at once.
            for name, do in (("wheel", lambda: wheel(win, centre(cur()), -240)),
                             ("group", lambda: click(win, centre(named_in(cur(), "index-2")[0])))):
                win.resize(1700, 900)
                yield 500
                cur().setProperty("contentY", 300)
                yield SETTLE
                win.resize(1900, 900)
                yield 60
                do()
                yield 900
                seen[name] = at()
            title = next(h for h in of_type(cur(), "Heading") if h.property("text") == "Search")
            seen["group"] = y(title)
            # On its way to the control that just got focus when the window turns to one column: it still gets there.
            win.resize(1700, 900)
            yield 500
            cur().setProperty("contentY", 0)
            yield SETTLE
            low = switches_below(900)[0]
            low.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            yield 40
            win.resize(1200, 900)
            yield 900
            seen["glided"] = [cur().property("beside"), y(low), y(low) + low.height() <= cur().height()]
            # A shorter window: the control with focus, low in the view, stays in view.
            win.resize(1700, 1100)
            yield 500
            cur().setProperty("contentY", 500)
            yield SETTLE
            low = [s for s in switches_below(500) if y(s) < cur().height() - 60][-1]
            low.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            yield 500
            seen["shorter"] = [y(low)]
            win.resize(1700, 600)
            yield 700
            seen["shorter"] += [y(low), round(cur().height() - low.height())]
            # The page's end reached by focus, so the pane beside it stayed: the wheel then moves that pane alone.
            win.resize(1700, 520)
            cur().setProperty("contentY", 0)
            yield 500
            last = sorted(of_type(cur(), "SettingRow"), key=y)[-1]
            last.nextItemInFocusChain(True).forceActiveFocus(Qt.FocusReason.TabFocusReason)
            yield 700
            chip = named_in(cur(), "index-3")[0]
            seen["end"] = {"hidden": y(chip) + chip.height() - cur().height()}
            for _ in range(12):
                wheel(win, centre(cur()), -120)
                yield 60
            yield 500
            seen["end"].update(after=y(chip) + chip.height() - cur().height(), settings=at(),
                               most=round(cur().property("contentHeight") - cur().height()))
        played(steps_(), lambda: played(soon_(), then))

    def scroll(then):
        seen = out["scroll"] = {}
        K = Qt.Key

        def cur():
            return card.property("currentPage")

        def at():
            return round(cur().property("contentY"))

        def bottom():
            return round(cur().property("contentHeight") - cur().height())

        def in_page(item):
            return item.mapToItem(cur().property("contentItem"), QPointF(0, 0)).y()

        def steps_():
            seen["nowhere"] = [win.activeFocusItem() == win.contentItem()]
            win.resize(1000, 700)
            yield 400
            for k in (K.Key_End, K.Key_Home, K.Key_PageDown):
                key(win, k)
                yield 500
                seen["nowhere"].append(at() if k != K.Key_End else at() == bottom())
            page("all:everbar", lambda: None)       # a long list, made row by row: one press, all the way
            yield 900
            key(win, K.Key_End)
            yield 1200
            seen["longList"] = [at(), bottom()]
            cur().setProperty("contentY", 0)                # End again, and the scroll bar is taken on the way
            yield 300
            key(win, K.Key_End)
            yield 230
            bar = next(b for b in inheriting(cur(), "QQuickScrollBar") if b.height() > 200)
            grip = bar.mapToScene(QPointF(bar.width() / 2, (bar.property("position") + bar.property("size") / 2)
                                          * bar.height()))

            def mouse(kind, up, button, held):
                where = QPointF(grip.x(), grip.y() - up)
                QGuiApplication.sendEvent(win, QMouseEvent(kind, where, win.mapToGlobal(where), button, held,
                                                           Qt.KeyboardModifier.NoModifier))
            left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
            mouse(QEvent.Type.MouseButtonPress, 0, left, left)
            seen["dragged"] = [bar.property("pressed")]
            for up in range(15, 135, 15):
                mouse(QEvent.Type.MouseMove, up, none, left)
                yield 16
            win.grabWindow()                            # a frame: a row that was just made has moved the ones below it
            top = cur().property("contentY")            # the first row that is wholly in view
            first = min((it for it in walk(cur().property("contentItem"), False) if it.property("rowSlotOf") is not None
                         and in_page(it) >= top), key=in_page)
            seen["dragged"].append(round(in_page(first) - top))
            yield 500
            win.grabWindow()
            seen["dragged"] += [round(in_page(first) - cur().property("contentY")), at(), bottom()]
            mouse(QEvent.Type.MouseButtonRelease, 120, left, none)
            yield 200
            page("everbar", lambda: None)
            yield 900
            named_in(win.contentItem(), "sidebarList")[0].forceActiveFocus(Qt.FocusReason.TabFocusReason)
            seen["view"] = round(cur().height())
            for k in (K.Key_PageDown, K.Key_PageUp):
                key(win, k)
                yield 500
                seen.setdefault("sidebar", []).append(at())
            seen["samePage"] = card.property("page")
            switch = named_in(cur(), "moduleSwitch")[0]
            switch.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            yield 300
            for k in (K.Key_Down, K.Key_Down, K.Key_Up, K.Key_PageDown, K.Key_End, K.Key_Home):
                key(win, k)
                yield 500
                seen.setdefault("button", []).append(at())
            seen["bottom"] = bottom()
            seen["focusStays"] = win.activeFocusItem() == switch
            for _ in range(5):                  # held down: every press counts, also while the page is on its way
                key(win, K.Key_Down)
            yield 600
            seen["held"] = at()
            key(win, K.Key_PageDown, mods=Qt.KeyboardModifier.ControlModifier)
            yield 400
            seen["withCtrl"] = at()
            page("fedora-glass", lambda: None)
            yield 900
            sl = inheriting(cur(), "QQuickSlider")[0]
            focus(sl)
            yield 500
            before = at(), sl.property("value")
            for k in (K.Key_Home, K.Key_End, K.Key_PageUp, K.Key_PageDown):
                key(win, k)
                yield 200
            seen["slider"] = [at() - before[0], sl.property("value") != before[1]]
            page("trayicons", lambda: None)
            yield 900
            st = inheriting(row_of("tray-index"), "QQuickSpinBox")[0]
            focus(st)
            st.setProperty("value", st.property("to"))
            yield 500
            before = at()
            key(win, K.Key_Up)
            yield 400
            seen["stepper"] = at() - before
            card.setProperty("overlay", "about")
            yield 700
            key(win, K.Key_PageDown)
            yield 400
            seen["sheet"] = at() - before
            card.setProperty("overlay", "")
            # Beside the settings, a pane taller than the window comes along, and shows its end at the page's end.
            key(win, K.Key_Escape)
            win.resize(1700, 520)
            page("everbar", lambda: None)
            yield 1200
            named_in(cur(), "moduleSwitch")[0].forceActiveFocus(Qt.FocusReason.TabFocusReason)
            yield 300
            over = round(cur().property("asideOverflow"))
            key(win, K.Key_End)
            yield 700
            seen["pane"] = [over > 0, round(cur().property("asideShift")) == over, at() == bottom()]
        played(steps_(), then)

    steps += {"scroll": [scroll], "richer": [pictures, spot, presets, preview_parts, menu_buttons],
              "switch": [switch_steps], "choices": [segmented, dropdown, more_menu],
              "numbers": [stepper, int_slider, double_slider], "slider-keys": [slider_keys],
              "stepsize": [big_step], "text": [text_setting, app_setting],
              "list": [list_setting], "failed": [failed_switch, failed_text], "refused": [refused_slider],
              "panes": [panes], "place": [place], "colour": [css_colour, hex_colour, css_field]}[scenario]
    QTimer.singleShot(1500, run)          # the pages made ahead of time are on their way by then
    app.exec()
    running.look.close()
    print("RESULT " + json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
