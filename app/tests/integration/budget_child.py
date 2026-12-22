"""Child for test_render_budget.py: starts the real app in demo mode, drawn with OpenGL, opens every page in
turn with Qt Quick's batch renderer reporting each pass (QSG_RENDERER_DEBUG=render), and prints one RESULT
line. Per page (and for the launch, whose first frame draws the Overview, and the warm-up after it): the most draw batches in the
window's own pass in any one frame, the most extra render passes (layers and effects) in any one frame, how
many frames had any, and how many there were in all. Then every MultiEffect in the window, by the glass it
belongs to, with the demo's frost (0.4) and at Elite's default (0).
`budget_child.py wide` does it in a window wide enough for two panes, and scrolls each page once it is still
(phases "scroll:<page>"): the preview beside the settings must not be drawn again as they move."""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QLoggingCategory, QtMsgType, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QCursor, QGuiApplication  # noqa: E402

PASS = re.compile(r'^Renderer::render\(\) \S+\((0x[0-9a-f]+)\)')
COUNTS = re.compile(r'Opaque: (\d+) nodes in (\d+) batches.*Alpha: (\d+) nodes in (\d+) batches', re.S)
log: list[tuple[str, str]] = []      # (page being opened, line)
problems: list[str] = []
phase = ["start"]


def _handler(kind, _context, text):
    if kind in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
        if text.startswith(("Renderer::render()", "Rendering:")):
            log.append((phase[0], text))
    else:
        problems.append(f"{kind.name}: {text}")


qInstallMessageHandler(_handler)
# The batch renderer reports through qDebug's default category, which Fedora's system qtlogging.ini turns off
# (*.debug=false): turn it back on here, where rules set in code win over every file.
QLoggingCategory.setFilterRules("default.debug=true")

from elite_app.application import start  # noqa: E402
from elite_app.demo import prepare  # noqa: E402
from elite_app.security import harden_environment  # noqa: E402

AT_LEAST_MS, QUIET_MS, AT_MOST_MS = 700, 300, 4000     # a page change: 320 ms of motion, then quiet


def frames(lines, main):
    """Each frame of the window: (draw batches in the window's own pass, extra passes before it)."""
    out, extra, current = [], 0, None
    for text in lines:
        m = PASS.match(text)
        if m:
            current = m[1]
            continue
        c = COUNTS.search(text)
        if not c or current is None:
            continue
        if current == main:
            out.append((int(c[2]) + int(c[4]), extra))
            extra = 0
        else:
            extra += 1
    return out


def glass_of(effect):
    """The glass an effect is part of: the item, it or a parent, whose backdrop (the picture behind it) is
    what the effect's source grabs. None for an effect on anything else."""
    src = effect.property("source")
    if src is None or not src.inherits("QQuickShaderEffectSource"):
        return None
    grabbed = src.property("sourceItem")
    item = effect.parentItem()
    while item is not None and grabbed is not None:
        if item.property("backdrop") is grabbed:
            return item
        item = item.parentItem()
    return None


def effects(win):
    """Every MultiEffect in the window, shown or not (a walk of the visual tree, which reaches delegates
    and layer effects too): {"Glass" (a preview stage's glass), "MapGlass" (the desktop map's) or
    "other": [effects, with blur on]}."""
    found, todo = {}, [win.contentItem()]
    while todo:
        it = todo.pop()
        if it.inherits("QQuickMultiEffect"):
            g = glass_of(it)
            kind = "other" if g is None else ("Glass" if g.metaObject().className().startswith("Glass_")
                                              else "MapGlass")
            row = found.setdefault(kind, [0, 0])
            row[0] += 1
            row[1] += bool(it.property("blurEnabled"))
        todo.extend(it.childItems())
    return found


def main() -> int:
    harden_environment()
    prepare()
    app = QGuiApplication(["elite-app"])
    # Xvfb's pointer rests in the middle of its screen, which is over the desktop map: a label under it lights up,
    # in a fade, and does so or not by where the fonts put it. Into the corner with it, away from the window.
    QCursor.setPos(app.primaryScreen().geometry().bottomRight())
    running = start(["elite-app"], {})
    if running is None:
        print("RESULT " + json.dumps({"error": "the app did not start", "problems": problems}))
        return 2
    card, win = running.card, running.win
    mods = [m["id"] for m in running.bridge.property("modules")]
    wide = "wide" in sys.argv[1:]
    keys = [*mods, "all:dash-to-panel"] if wide else ["updates", *mods, *(f"all:{m}" for m in mods), "overview"]
    if wide:
        win.resize(1800, 900)
    out = {"api": win.rendererInterface().graphicsApi().name, "pages": {}, "slow_to_settle": []}

    def guarded(fn):
        """A callback's exception would vanish into Qt and leave the child running: report it and stop."""
        def call(*args):
            try:
                fn(*args)
            except Exception as err:  # noqa: BLE001
                out["error"] = f"{type(err).__name__}: {err}"
                app.quit()
        return call

    def visit(i=0):
        if i == len(keys):
            finish()
            return
        phase[0] = keys[i]
        card.setProperty("page", keys[i])
        began, seen = time.monotonic(), [len(log), time.monotonic()]

        def settled():
            now = time.monotonic()
            if len(log) != seen[0]:
                seen[:] = [len(log), now]
            waited, quiet = (now - began) * 1000, (now - seen[1]) * 1000
            if waited >= AT_MOST_MS or (waited >= AT_LEAST_MS and quiet >= QUIET_MS):
                if quiet < QUIET_MS:
                    out["slow_to_settle"].append(keys[i])
                if wide:
                    scroll(i)
                else:
                    visit(i + 1)
            else:
                QTimer.singleShot(50, check)
        check = guarded(settled)
        QTimer.singleShot(50, check)

    def scroll(i, step=0):
        page = card.property("currentPage")
        room = page.property("contentHeight") - page.height()
        if step == 0:
            out.setdefault("beside", {})[keys[i]] = page.property("beside")
            phase[0] = "scroll:" + keys[i]
        if step == 12 or room <= 0:
            QTimer.singleShot(QUIET_MS, guarded(lambda: visit(i + 1)))
            return
        page.setProperty("contentY", min(room, page.property("contentY") + 40))
        QTimer.singleShot(30, guarded(lambda: scroll(i, step + 1)))

    def finish():
        phase[0] = "end"
        passes = {}
        for _p, text in log:
            m = PASS.match(text)
            if m:
                passes[m[1]] = passes.get(m[1], 0) + 1
        main_pass = max(passes, key=passes.get) if passes else None
        for key in ["start", "warmup", *keys, *("scroll:" + k for k in keys)]:
            fr = frames([t for p, t in log if p == key], main_pass)
            if fr:
                out["pages"][key] = {"frames": len(fr), "batches": max(b for b, _x in fr),
                                     "passes": max(x for _b, x in fr),
                                     "pass_frames": sum(1 for _b, x in fr if x),
                                     "pass_total": sum(x for _b, x in fr)}
        out["effects_demo"] = effects(win)          # the demo's frost is 0.4
        running.bridge.setValue("fedora-glass", "frost", 0.0)
        QTimer.singleShot(400, at_default)

    def at_default():
        out["frost"] = running.bridge.property("values")["fedora-glass"]["frost"]
        out["effects_default"] = effects(win)
        out["problems"] = problems
        app.quit()

    def warmup_item():
        todo = [win.contentItem()]
        while todo:
            it = todo.pop()
            if it.objectName() == "warmup":
                return it
            todo.extend(it.childItems())
        return None

    warm = warmup_item()
    waited = [0]

    def watch():
        """The warm-up (the preview stages drawn once, out of sight, after start-up) is timed as its own
        phase; the pages are visited once it is over and the pages made ahead of time are ready."""
        if warm is None:
            out["error"] = "no warm-up item in the window"
            app.quit()
            return
        waited[0] += 20
        if warm.property("active") and phase[0] == "start":
            phase[0] = "warmup"
        if waited[0] >= 3000 and warm.property("done") and not warm.property("active"):
            QTimer.singleShot(300, visit)
        elif waited[0] >= 15000:
            out["error"] = "the warm-up never ended"
            app.quit()
        else:
            QTimer.singleShot(20, watch)

    visit, finish, at_default, watch = guarded(visit), guarded(finish), guarded(at_default), guarded(watch)
    QTimer.singleShot(20, watch)
    app.exec()
    running.look.close()
    print("RESULT " + json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
