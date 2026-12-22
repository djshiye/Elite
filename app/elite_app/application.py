"""The Elite control app: one window, drawn with Qt Quick, that follows GNOME's look.

Start-up, in order:
1. Drop the environment switches that would load code from elsewhere (security.py).
2. Register as the one Elite on the session bus (Gio.Application, no GTK). If Elite is already
   running, hand it this launch (with the activation token, so GNOME lets it raise its window) and
   stop. Notifications and `gapplication` reach the running app the same way.
3. Start Qt, pin its plugin and QML paths, block network access from QML, register the bridge to
   Elite's core as Elite.Native/EliteBridge and load qml/Window.qml.
4. Size and show the window (native/window.py), follow GNOME's look live (bridge/system.py). Once its
   first frame is there, ask the core for anything slow: the update check, the modules' versions, reminders.

ELITE_DEMO=1 runs the real screens on stand-in data that never touches the desktop.
"""

from __future__ import annotations

import json
import logging
import os
import re
import stat
import sys
import time
from pathlib import Path

from . import APP_ID, __version__
from .security import harden_environment

HERE = Path(__file__).resolve().parent
QML_DIR = HERE / "qml"
log = logging.getLogger("elite")

# What the app hands from SystemLook to the App item in Window.qml, by property name.
LOOK_PROPERTIES = ("dark", "accentName", "buttonLayout", "textScale", "reduceMotion", "highContrast", "fedoraGlass",
                   "glass", "glassTokens", "wallpaper", "wallpaperOptions", "wallpaperColor", "wallpaperColor2",
                   "wallpaperShading")
PAGE_NAME = re.compile(r"^(overview|updates|search|(all:)?[a-z0-9][a-z0-9-]{0,63})$")


def _options(argv: list[str]) -> dict[str, str]:
    """--name=value options; anything else is ignored (GNOME may pass a file or URI)."""
    return dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)


def _gio_application(app_id: str, service: bool = False):
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    class EliteGApplication(Gio.Application):
        """Single instance and activation, the GNOME way. Qt's event loop is GLib's, so the bus calls
        that reach this object (a second launch, a notification, gapplication) arrive while Qt runs."""

        def __init__(self):
            flags = Gio.ApplicationFlags.DEFAULT_FLAGS
            if service:   # started by D-Bus (a notification's action, GNOME launching the app)
                flags |= Gio.ApplicationFlags.IS_SERVICE
            super().__init__(application_id=app_id, flags=flags)
            GLib.set_application_name("Elite")
            self.token = ""
            self.on_activate = None          # set once the window exists
            self.on_page = None
            page = Gio.SimpleAction.new("show-page", GLib.VariantType.new("s"))
            page.connect("activate", lambda _a, p: self.on_page and self.on_page(p.unpack()))
            self.add_action(page)
            quit_ = Gio.SimpleAction.new("quit", None)
            quit_.connect("activate", lambda *_: self.on_quit and self.on_quit())
            self.add_action(quit_)
            self.on_quit = None

        # The launching side: pass GNOME's activation token along, so the running app may raise itself.
        def do_add_platform_data(self, builder):
            Gio.Application.do_add_platform_data(self, builder)
            token = os.environ.get("XDG_ACTIVATION_TOKEN") or os.environ.get("DESKTOP_STARTUP_ID")
            if token and len(token) < 512:
                builder.add_value(GLib.Variant.new_dict_entry(GLib.Variant("s", "activation-token"),
                                                              GLib.Variant("v", GLib.Variant("s", token))))

        # The running side: keep the token for the next activation.
        def do_before_emit(self, platform_data):
            data = platform_data.unpack() if platform_data is not None else {}
            token = data.get("activation-token") if isinstance(data, dict) else None
            self.token = token if isinstance(token, str) and len(token) < 512 else ""
            Gio.Application.do_before_emit(self, platform_data)

        def do_activate(self):
            if self.on_activate:
                self.on_activate(self.token)
            self.token = ""

    return EliteGApplication()


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    logging.basicConfig(level=logging.INFO if os.environ.get("ELITE_DEBUG") == "1" else logging.WARNING,
                        format="elite: %(message)s")
    harden_environment()
    if "--restore-point" in argv[1:]:
        # The login step (elite-takeover.service), before GNOME Shell and without a display: no Qt,
        # and no gvfs services started for it (GIO would, to read plain files).
        os.environ["GIO_USE_VFS"] = "local"
        from .bridge.restorepoints import main as keep_restore_point
        return keep_restore_point()
    if "--same-setup" in argv[1:]:
        # The same setup as your other computers while the app is closed (elite-same-setup.service): no Qt either.
        os.environ["GIO_USE_VFS"] = "local"
        from .bridge.samefolder import main as same_setup
        return same_setup()
    opts = _options(argv)
    demo = os.environ.get("ELITE_DEMO") == "1"
    if demo:
        # Before anything reads GSettings: the stand-ins keep every setting in memory.
        from .demo import prepare
        prepare()

    # Qt first, then the bus: GLib's bus thread started before Qt's event loop exists leaves GLib's
    # thread contexts out of step with Qt's QML threads, and GLib complains when they stop.
    from PySide6.QtGui import QGuiApplication
    qt_app = QGuiApplication(argv[:1])    # Qt reads no options of its own from the command line
    # A demo has a bus name of its own: it never hands over to, or stands in for, the real app.
    # D-Bus starts the app with --gapplication-service; the call that started it (Activate, or a
    # notification's show-page) arrives once Qt's loop runs.
    service = "--gapplication-service" in argv[1:]
    gapp = _gio_application(APP_ID + ".Demo" if demo else APP_ID, service)
    try:
        gapp.register(None)
    except Exception as err:  # noqa: BLE001 - no session bus (a test, a broken session): run on our own
        if service:
            log.error("D-Bus started Elite, but it could not take its name on the bus: %s", err)
            return 1
        log.warning("running without single-instance support: %s", err)
        gapp = None
    if gapp is not None and gapp.get_is_remote():
        page = opts.get("page", "")
        if PAGE_NAME.match(page):
            from gi.repository import GLib
            gapp.activate_action("show-page", GLib.Variant("s", page))
        gapp.activate()
        return 0
    rc = _run(gapp, argv, opts)
    del qt_app
    return rc


def _backends(demo: bool):
    from .backends.select import demo_backends, real_backends
    return demo_backends() if demo else real_backends()


def _pick_font():
    """Adwaita Sans, GNOME's UI font (a package dependency); Inter (the same design) or the system's
    UI font only when run outside the package. No hinting, as GTK draws at fractional scales."""
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
    families = set(QFontDatabase.families())
    family = next((f for f in ("Adwaita Sans", "Inter", "Cantarell") if f in families), "")
    font = QGuiApplication.font()
    if family:
        font.setFamily(family)
    font.setPixelSize(14)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    QGuiApplication.setFont(font)


def _find_item(root, name):
    stack = [root]
    while stack:
        it = stack.pop()
        if it is None:
            continue
        if it.objectName() == name:
            return it
        stack.extend(it.childItems())
    return None


class Running:
    """What start() built and keeps alive: the Qt app, engine, window, App item, bridge and look."""

    def __init__(self, **parts):
        self.__dict__.update(parts)


def start(argv, opts, gapp=None) -> Running | None:
    """Build the app and show its window; None when the window could not be made. The caller runs
    Qt's event loop. Test drivers and the screenshot tool call this too."""
    import shiboken6
    from PySide6.QtCore import Q_ARG, QMetaObject, QSizeF, QTimer, QUrl
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
    from PySide6.QtQuick import QQuickWindow

    from .bridge import icons
    from .bridge.store import Bridge
    from .bridge.system import SystemLook
    from .native.a11y import QuietPages
    from .native.window import FirstFrame, WindowShell
    from .security import block_external_urls, harden_engine, harden_library_paths

    app = QGuiApplication.instance() or QGuiApplication(argv[:1])
    app.setApplicationName("Elite")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)        # the Wayland app id: GNOME shows Elite's name and icon for the window
    harden_library_paths()
    block_external_urls()
    icon_theme = icons.IconTheme(app)     # GNOME's icon theme, followed live
    app.setWindowIcon(QIcon.fromTheme(APP_ID))
    _pick_font()

    demo = os.environ.get("ELITE_DEMO") == "1"
    if demo:
        from .demo import apply_look
        apply_look()
    shell, updater, modules, problems = _backends(demo)
    # The app's own bus connection (taken when it registered as the one Elite): the bridge asks
    # GNOME's display settings for the screens on it, read only. None in tests and the tools.
    bus = gapp.get_dbus_connection() if gapp is not None else None
    bridge = Bridge(modules, shell, updater, problems, demo=demo, icons=icon_theme, bus=bus)
    look = SystemLook()

    # Register before the engine exists: PySide registered after it breaks QML's type checks, and
    # a Timer, Binding or ShapePath can then no longer be put inside an Item.
    qmlRegisterSingletonInstance(Bridge, "Elite.Native", 1, 0, "EliteBridge", bridge)
    engine = QQmlApplicationEngine()
    factory = harden_engine(engine, QML_DIR)
    icons.install(engine)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Window.qml")))
    if not engine.rootObjects():
        log.error("the window could not be loaded")
        return None
    # PySide hands the root back as a QWindow: wrap it as the QQuickWindow it is.
    win = shiboken6.wrapInstance(shiboken6.getCppPointer(engine.rootObjects()[0])[0], QQuickWindow)
    card = _find_item(win.contentItem(), "app")
    if card is None:
        log.error("the window has no app item")
        return None
    # A screen reader hears nothing about pages made out of sight until each is shown.
    quiet = QuietPages()
    quiet.attach(win, _find_item(card, "pages"))
    bridge.set_quiet_pages(quiet)
    for note in quiet.notes:
        log.info(note)

    # GNOME's look, live.
    def push(name):
        if name in LOOK_PROPERTIES:
            card.setProperty(name, getattr(look, name))
    for name in LOOK_PROPERTIES:
        push(name)
    look.changed.connect(push)
    for note in look.notes:
        log.info(note)

    # The monitor the window is on, for the desktop map.
    def screen_size(*_):
        s = win.screen()
        if s is not None:
            card.setProperty("screenSize", QSizeF(s.size()))
    screen_size()
    win.screenChanged.connect(screen_size)

    def show_page(p):
        if isinstance(p, str) and PAGE_NAME.match(p):
            QTimer.singleShot(0, lambda: QMetaObject.invokeMethod(card, "openPage", Q_ARG("QVariant", p)))
    show_page(opts.get("page", ""))

    shell_ = WindowShell(win, card)
    shell_.start()
    _test_hooks(opts, win, card, shell_, quiet)

    def raise_window(token=""):
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token   # Qt's Wayland plugin uses it, then clears it
        if win.visibility() == QQuickWindow.Visibility.Minimized:
            win.showNormal()
        win.show()
        if QGuiApplication.platformName() != "offscreen":   # tests: offscreen can't raise and says so
            win.raise_()
        win.requestActivate()

    if gapp is not None:
        gapp.on_activate = raise_window
        gapp.on_page = show_page
        gapp.on_quit = app.quit
    QTimer.singleShot(0, lambda: bridge.start(drawn=lambda then: FirstFrame(win, then)))
    app.setQuitOnLastWindowClosed(True)
    return Running(app=app, engine=engine, factory=factory, win=win, card=card, bridge=bridge, look=look,
                   icons=icon_theme, shell=shell_, show_page=show_page, raise_window=raise_window, quiet=quiet)


def finish_incubation(engine, budget_ms: int = 5000) -> int:
    """Finishes the objects QML is still making in the background (a page made ahead, a row of a long
    list) once the event loop has ended, so the engine never goes with work half done: Close pressed
    while a page was being made printed "There are still 1 items in the process of being created at
    engine destruction". Returns how many were left unfinished (0 unless the budget ran out)."""
    ctrl = engine.incubationController()
    if ctrl is None:
        return 0
    spent = 0
    while ctrl.incubatingObjectCount() > 0 and spent < budget_ms:
        ctrl.incubateFor(20)
        spent += 20
    return ctrl.incubatingObjectCount()


def _give_up_name(gapp) -> None:
    """Closing can take a second (Bridge.close), and the window is gone by then: opening Elite again starts a new
    one instead of calling on this one."""
    from gi.repository import Gio, GLib
    bus = gapp.get_dbus_connection() if gapp is not None else None
    if bus is None:
        return
    try:
        bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReleaseName",
                      GLib.Variant("(s)", (gapp.get_application_id(),)), None, Gio.DBusCallFlags.NONE, 1000, None)
    except GLib.Error as err:
        log.info("kept the name on the bus: %s", err)


def _run(gapp, argv, opts) -> int:
    running = start(argv, opts, gapp)
    if running is None:
        return 2
    rc = running.app.exec()
    _give_up_name(gapp)
    running.bridge.close()
    # App.qml starts nothing new once the app is quitting (pages.closing), so this only finishes what was
    # already being made. Once more after the closes below, in case one of them started something.
    finish_incubation(running.engine)
    running.quiet.close()
    running.look.close()
    left = finish_incubation(running.engine)
    if left:
        log.warning("quit with %d QML objects still being made", left)
    return rc


TEST_HOOKS = "ELITE_TEST_HOOKS"


def _hook_file(path: str):
    """A test driver's output file, opened for appending: an ordinary file of the person's own, never a
    link, a pipe or a device. None when it can't be opened."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                     0o600)
    except OSError as err:
        log.warning("test output %s: %s", path, err.strerror)
        return None
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
        os.close(fd)
        log.warning("test output %s: not an ordinary file of yours", path)
        return None
    return os.fdopen(fd, "a", encoding="utf-8", buffering=1)


def _test_hooks(opts, win, card, shell, quiet=None):
    """For test drivers, and only with ELITE_TEST_HOOKS=1 in the environment, so no launcher, desktop
    file or notification can turn them on. --state=FILE and --frames=FILE: a JSON line per change and
    every 500 ms, and the time of every frame. --quit-after=MS: quit after that long. With
    ELITE_TEST_CONTROLS=1 as well, each state line has where the current page's setting controls are
    (a walk over that page, so frame tests leave it off)."""
    if os.environ.get(TEST_HOOKS) != "1":
        if any(k in opts for k in ("quit-after", "state", "frames")):
            log.warning("--quit-after, --state and --frames are for test drivers and need %s=1", TEST_HOOKS)
        return
    import faulthandler

    from PySide6.QtCore import Qt, QTimer
    faulthandler.enable()           # a crash under a test prints where it happened
    import signal
    faulthandler.register(signal.SIGUSR1, all_threads=True)   # and SIGUSR1 prints where every thread is now
    quit_after = opts.get("quit-after", "")
    if quit_after.isdigit():
        QTimer.singleShot(int(quit_after), win.close)
    state_out = _hook_file(opts["state"]) if opts.get("state") else None
    frames_out = _hook_file(opts["frames"]) if opts.get("frames") else None
    if state_out is None and frames_out is None:
        return
    frames = []
    controls = os.environ.get("ELITE_TEST_CONTROLS") == "1"

    def dump(event):
        if state_out is None:
            return
        rec = shell.state()
        rec["event"] = event
        rec["app"] = {k: card.property(k) for k in ("dark", "accentName", "buttonLayout", "textScale", "reduceMotion",
                                                     "highContrast", "fedoraGlass", "glass", "fontFamily", "page",
                                                     "shownPage", "pagesMade", "radius", "overlay")}
        if quiet is not None:
            rec["quiet"] = {"installed": quiet.installed, "held": quiet.held, "passed": quiet.passed}
        if controls:
            rec["controls"] = shell.controls()
        state_out.write(json.dumps(rec, default=str) + "\n")

    def flush():
        if frames_out is not None and frames:
            done = frames[:]
            del frames[:len(done)]
            frames_out.write("".join(f"{t:.6f}\n" for t in done))

    if frames_out is not None:
        # frameSwapped comes from the render thread: the slot only notes the time.
        win.frameSwapped.connect(lambda: frames.append(time.time()), Qt.ConnectionType.DirectConnection)
    beat = QTimer(win)
    beat.setInterval(500)
    beat.timeout.connect(lambda: (dump("beat"), flush()))
    beat.start()
    for sig in (win.widthChanged, win.heightChanged, win.visibilityChanged):
        sig.connect(lambda *_: QTimer.singleShot(0, lambda: dump("configure")))
