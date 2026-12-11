"""Keeps a screen reader's queue clear while Elite makes pages out of sight.

Elite makes its pages ahead of time, hidden, so a click never waits for one. Qt tells a screen
reader about every part of a page as it is made: each name it gets and each part hidden with the
page. For Elite's pages that is about 4,000 messages, and Orca asks the app back about each one,
about 30,000 questions in all. On the real-GNOME bench Orca then spoke the window up to 8.5 s
late, and the first key presses after it later still. A screen reader can't see or reach a page
that has never been shown, so nothing it is told about one is of use to it.

QuietPages sits in Qt's own hook for accessibility updates (QAccessible::installUpdateHandler:
public and exported, but not in PySide) and holds back the updates about the parts of a page that
has not been shown yet, about a tree of parts that is still being made and so is in no window
(Qt itself announces no new part there), and about the parts of a popup while it is closed. Qt
takes a closed popup out of the window, so a screen reader told about a part of one (a color
palette's code field gets its name when its row is made) finds that part in no window and keeps
that: once the popup opens, Orca then searched the whole window on every key in it, about 0.9 s
a Tab on the bench. Every other update goes on to Qt unchanged, and once a page has been shown,
all of its updates do, as Qt sends them. It is in place only while
accessibility is on (a screen reader or another assistive tool), and only when every check below
passes; otherwise Qt behaves as it always does. Nothing here raises into Qt or crashes.

It reads three fields that Qt's public headers read inline (so they can't move within Qt 6):
QAccessibleEvent's type and object, and QObject's d_ptr->q_ptr and d_ptr->parent. Each is checked
on a real object first, and every step of a walk checks that q_ptr points back at the object.
"""

from __future__ import annotations

import atexit
import ctypes

from .wayland import TESTED_QT, QtLoader

INSTALL = "_ZN11QAccessible20installUpdateHandlerEPFvP16QAccessibleEventE"
UPDATE = "_ZN11QAccessible19updateAccessibilityEP16QAccessibleEvent"
HANDLER = ctypes.CFUNCTYPE(None, ctypes.c_void_p)

EVENT_TYPE, EVENT_OBJECT = 8, 16       # QAccessibleEvent: vptr, m_type, m_object
D_PTR, Q_PTR, PARENT = 8, 8, 16        # QObject: vptr, d_ptr; QObjectData: vptr, q_ptr, parent
MAX_DEPTH = 512


def _at(addr: int) -> int:
    """The pointer stored at addr (0 for null)."""
    return ctypes.c_void_p.from_address(addr).value or 0


class QuietPages:
    """Holds back accessibility updates about Elite's pages until each is first shown.

    attach(window, pages) names the window and the Item that holds the pages (its children are
    the pages). Call prepare() before a page is made or shown: it puts the hook in place when
    accessibility is on and takes it away when it is off. `held` and `passed` count updates."""

    def __init__(self, allow: bool = True, loader=None, active=None):
        self.notes: list[str] = []
        self.held = 0
        self.passed = 0
        self._ok = False
        self._installed = False
        self._prev = None
        self._window = self._pages = 0
        self._pages_item = None
        self._born: set[int] = set()
        self._roots: dict[int, object] = {}       # page address -> its wrapper (for the signals)
        self._item_kinds: dict[int, bool] = {}     # vtable address -> is a QQuickItem
        self._popup_kinds: dict[int, bool] = {}    # vtable address -> is a QQuickPopup
        self._handler = HANDLER(self._on_update)
        self._handler_ptr = ctypes.cast(self._handler, ctypes.c_void_p).value
        if active is None:
            from PySide6.QtGui import QAccessible
            active = QAccessible.isActive
        self._active = active
        if not allow:
            self.notes.append("Quiet pages turned off: Qt tells a screen reader about pages as it makes them.")
            return
        self._loader = loader or QtLoader()
        version = ".".join(self._loader.qt_version().split(".")[:2])
        if version not in TESTED_QT:
            self.notes.append(f"Qt {version} is not one we tested ({', '.join(TESTED_QT)}): pages are not kept quiet.")
            return
        ptr = ctypes.c_void_p
        self._install = self._loader.function("gui", INSTALL, [ptr], ptr)
        self._update = self._loader.function("gui", UPDATE, [ptr], None)
        if self._install is None or self._update is None:
            self.notes.append("Qt's accessibility update hook is not available: pages are not kept quiet.")
            return
        if not self._layout_checks():
            self.notes.append("Qt's object layout is not the one checked: pages are not kept quiet.")
            return
        self._ok = True

    # ------------------------------------------------------------------ checks
    def _layout_checks(self) -> bool:
        """The fields read here hold what PySide says they hold, on real objects."""
        try:
            import shiboken6
            from PySide6.QtCore import QObject
            from PySide6.QtGui import QAccessible, QAccessibleEvent

            parent = QObject()
            child = QObject(parent)
            p = shiboken6.getCppPointer(parent)[0]
            c = shiboken6.getCppPointer(child)[0]
            d = _at(c + D_PTR)
            if not d or _at(d + Q_PTR) != c or _at(d + PARENT) != p:
                return False
            dp = _at(p + D_PTR)
            if not dp or _at(dp + Q_PTR) != p or _at(dp + PARENT) != 0:
                return False
            ev = QAccessibleEvent(child, QAccessible.Event.NameChanged)
            e = shiboken6.getCppPointer(ev)[0]
            kind = ctypes.c_int.from_address(e + EVENT_TYPE).value
            return kind == int(QAccessible.Event.NameChanged.value) and _at(e + EVENT_OBJECT) == c
        except Exception:   # noqa: BLE001 - any surprise means: don't use it
            return False

    @property
    def available(self) -> bool:
        return self._ok

    @property
    def installed(self) -> bool:
        return self._installed

    # ------------------------------------------------------------------ set-up
    def attach(self, window, pages) -> bool:
        if not self._ok or window is None or pages is None:
            return False
        import shiboken6
        from PySide6.QtCore import QCoreApplication

        self._window = shiboken6.getCppPointer(window)[0]
        self._pages = shiboken6.getCppPointer(pages)[0]
        self._pages_item = pages
        pages.childrenChanged.connect(self._track)
        self._track()
        # Out of Qt's hook before Python goes away: Qt still sends updates while it tears down.
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.close)
        atexit.register(self.close)
        return True

    def prepare(self) -> None:
        """Before a page is made or shown: the hook is in place exactly while accessibility is on."""
        if not self._ok or not self._pages:
            return
        on = bool(self._active())
        if on and not self._installed:
            self._prev = self._install(self._handler_ptr)
            self._installed = True
        elif not on and self._installed:
            self._install(self._prev)
            self._prev = None
            self._installed = False

    def close(self) -> None:
        if self._installed:
            self._install(self._prev)
            self._prev = None
            self._installed = False

    # ------------------------------------------------------------------ pages
    def _track(self) -> None:
        import shiboken6
        from PySide6.QtCore import QTimer

        for page in self._pages_item.childItems():
            a = shiboken6.getCppPointer(page)[0]
            if a in self._roots:
                continue
            self._roots[a] = page
            page.visibleChanged.connect(lambda a=a: self._visible(a))
            page.destroyed.connect(lambda *_, a=a: self._gone(a))
            # A page that is on screen without ever being hidden and shown (not how Elite makes
            # pages, but never leave one quiet that someone can reach).
            QTimer.singleShot(0, lambda a=a: self._visible(a))

    def _visible(self, a: int) -> None:
        page = self._roots.get(a)
        try:
            if page is not None and page.isVisible():
                self._born.add(a)
        except RuntimeError:          # gone already
            self._gone(a)

    def _gone(self, a: int) -> None:
        self._roots.pop(a, None)
        self._born.discard(a)

    def shown(self, a: int) -> bool:
        return a in self._born

    # ------------------------------------------------------------------ the hook
    def _on_update(self, ev) -> None:
        try:
            hold = bool(self._active()) and self._hold(ev)
        except Exception:   # noqa: BLE001 - never let anything cross into Qt
            hold = False
        if hold:
            self.held += 1
            return
        self.passed += 1
        self._forward(ev)

    def _forward(self, ev) -> None:
        """On to Qt (or to the hook that was there before): with this one out of the way for the call."""
        self._install(self._prev)
        try:
            self._update(ev)
        finally:
            self._install(self._handler_ptr)

    def _hold(self, ev) -> bool:
        cur = _at(ev + EVENT_OBJECT)
        if not cur:
            return False
        for _ in range(MAX_DEPTH):
            d = _at(cur + D_PTR)
            if not d or _at(d + Q_PTR) != cur:
                return False                       # not the layout checked: let Qt have it
            if self._kind(cur, self._popup_kinds, "QQuickPopup"):
                return not self._open(cur)         # a popup's part: quiet while it is closed
            parent = _at(d + PARENT)
            if parent == self._pages:
                return cur not in self._born       # a page: quiet until it has been shown
            if not parent:
                if cur == self._window:
                    return False
                # No owner: a list's or a Repeater's delegate (those have none) goes on through the
                # item it is shown in; an item in none is a tree still being made, in no window.
                if not self._is_item(cur):
                    return False                   # not a part on screen: Qt's business
                import shiboken6
                from PySide6.QtQuick import QQuickItem

                shown_in = shiboken6.wrapInstance(cur, QQuickItem).parentItem()
                if shown_in is None:
                    return True
                parent = shiboken6.getCppPointer(shown_in)[0]
                if parent == self._pages:
                    return cur not in self._born
            cur = parent
        return False

    def _is_item(self, a: int) -> bool:
        return self._kind(a, self._item_kinds, "QQuickItem")

    @staticmethod
    def _kind(a: int, kinds: dict[int, bool], name: str) -> bool:
        """Whether the object at a is a name (one of Qt's own classes), known by its class's vtable."""
        vt = _at(a)
        kind = kinds.get(vt)
        if kind is None:
            import shiboken6
            from PySide6.QtCore import QObject

            kind = bool(shiboken6.wrapInstance(a, QObject).inherits(name))
            kinds[vt] = kind
        return kind

    @staticmethod
    def _open(a: int) -> bool:
        """Whether the popup at a is open: Qt takes a closed one's item out of the window."""
        import shiboken6
        from PySide6.QtCore import QObject

        return bool(shiboken6.wrapInstance(a, QObject).property("visible"))
