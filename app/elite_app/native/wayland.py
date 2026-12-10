"""Qt's private Wayland calls, found and checked at run time.

Qt has no public way to tell Wayland that a window's "geometry" is only the card inside a larger
transparent window (the card plus its shadow), or to read whether the compositor tiled the window.
Qt does have private, exported functions for both. We call them through ctypes, on the Qt libraries
the process already loaded (never a second copy), and only when every check passes. If a check
fails, that one feature is off, a short sentence goes into `notes`, and the window falls back to
drawing its shadow inside itself. Nothing here raises or crashes.
"""

from __future__ import annotations

import ctypes
import os

# The Qt versions CI's weston test covers, exactly. The private symbols and the class layout can
# change in any Qt release, so add a version here only after CI has tested it.
TESTED_QT = ("6.10", "6.11", "6.12")

MARGINS = "_ZN15QtWaylandClient23QWaylandNativeInterface16setWindowMarginsEP7QWindowRK8QMargins"
TILING = "_ZNK15QtWaylandClient14QWaylandWindow26toplevelWindowTilingStatesEv"
HANDLE = "_ZNK7QWindow6handleEv"
# QWaylandWindow derives from QPlatformWindow as a second base, so the compiler emits "this-adjusting"
# thunks named after the offset. The one for setGeometry tells us the offset without assuming it.
THUNK = "_ZThn{}_N15QtWaylandClient14QWaylandWindow11setGeometryERK5QRect"
THUNK_OFFSETS = range(8, 129, 8)


class QtLoader:
    """The real thing: asks Qt (through PySide6) and looks symbols up in Qt's loaded libraries."""

    LIBS = {"wayland": "libQt6WaylandClient.so.6", "gui": "libQt6Gui.so.6"}

    def __init__(self):
        self._libs = {}

    def platform_name(self) -> str:
        from PySide6.QtGui import QGuiApplication

        return QGuiApplication.platformName()

    def qt_version(self) -> str:
        from PySide6.QtCore import qVersion

        return qVersion()

    def address(self, window) -> int:
        import shiboken6

        return shiboken6.getCppPointer(window)[0]

    def function(self, lib: str, name: str, argtypes: list, restype):
        """The exported function, or None when the library isn't loaded or doesn't export it."""
        if lib not in self._libs:
            try:   # RTLD_NOLOAD: only the copy Qt already loaded, never another one
                self._libs[lib] = ctypes.CDLL(self.LIBS[lib], mode=os.RTLD_NOLOAD)
            except OSError:
                self._libs[lib] = None
        cdll = self._libs[lib]
        if cdll is None:
            return None
        try:
            fn = getattr(cdll, name)
        except AttributeError:
            return None
        fn.argtypes = argtypes
        fn.restype = restype
        return fn


class QtWaylandPrivate:
    def __init__(self, allow: bool = True, loader=None):
        self.notes: list[str] = []
        self.offset: int | None = None
        self._margins_fn = self._tiling_fn = self._handle_fn = None
        self._noted: set[str] = set()
        if not allow:
            self.notes.append("Geometry call turned off: the shadow stays inside the window.")
            return
        self._loader = loader or QtLoader()
        platform = self._loader.platform_name()
        if platform != "wayland":
            self.notes.append(f"Platform is {platform}, not wayland: the shadow stays inside the window.")
            return
        version = ".".join(self._loader.qt_version().split(".")[:2])
        if version not in TESTED_QT:
            self.notes.append(f"Qt {version} is not one we tested ({', '.join(TESTED_QT)}): the shadow stays inside the window.")
            return
        ptr = ctypes.c_void_p
        self._handle_fn = self._loader.function("gui", HANDLE, [ptr], ptr)
        if self._handle_fn is None:
            self.notes.append("QWindow::handle is not available: the shadow stays inside the window.")
            return
        self._margins_fn = self._loader.function("wayland", MARGINS, [ptr, ptr], None)
        if self._margins_fn is None:
            self.notes.append("Qt's setWindowMargins is not available: the shadow stays inside the window.")
        self._find_tiling()

    def _find_tiling(self):
        fn = self._loader.function("wayland", TILING, [ctypes.c_void_p], ctypes.c_int)
        if fn is None:
            self.notes.append("Qt's tiling call is not available: tiling is not read.")
            return
        found = [n for n in THUNK_OFFSETS if self._loader.function("wayland", THUNK.format(n), [], None) is not None]
        if not found:
            self.notes.append("Qt's window layout is not recognised: tiling is not read.")
        elif len(found) > 1:
            self.notes.append("Qt's window layout is ambiguous: tiling is not read.")
        else:
            self.offset = found[0]
            self._tiling_fn = fn

    @property
    def margins_available(self) -> bool:
        return self._margins_fn is not None

    @property
    def tiling_available(self) -> bool:
        return self._tiling_fn is not None

    def _note_once(self, text: str):
        if text not in self._noted:
            self._noted.add(text)
            self.notes.append(text)

    def _platform_window(self, window) -> int | None:
        """QWindow::handle(), the QPlatformWindow. Null before the window is created."""
        return self._handle_fn(self._loader.address(window)) or None

    def set_margins(self, window, m: int) -> bool:
        if self._margins_fn is None:
            return False
        # setWindowMargins uses window->handle() without checking it, so never call it with none.
        if self._platform_window(window) is None:
            self._note_once("The window has no platform window yet: margins not set.")
            return False
        margins = (ctypes.c_int * 4)(m, m, m, m)   # QMargins: left, top, right, bottom
        self._margins_fn(self._loader.address(window), ctypes.addressof(margins))
        return True

    def tiling(self, window) -> int | None:
        """Qt's tiling states: 0 floating, bits 1 left, 2 right, 4 top, 8 bottom. None if unknown."""
        if self._tiling_fn is None:
            return None
        handle = self._platform_window(window)
        if handle is None:
            self._note_once("The window has no platform window yet: tiling not read.")
            return None
        # `this` is the QWaylandWindow; handle() points at its QPlatformWindow base, `offset` bytes in.
        return self._tiling_fn(handle - self.offset)
