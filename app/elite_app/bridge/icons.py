"""Icons from the person's icon theme for QML: ``image://icon/<name>?v=<theme revision>``.

The lists that name apps and tray icons (Tray Icons' known icons, installed apps) show each with its
own icon from the theme. Only plain icon names are looked up: a name is letters, digits and ``_ . + -``,
never a path (Qt would read an absolute path as a file) and never hidden (a leading dot). Sizes are
capped, and a name the theme doesn't have gives an empty image, so the page shows its own stand-in.

QML asks ``hasIcon(name)`` first (through the bridge), so a missing icon never reaches the image
provider. IconTheme follows GNOME's ``icon-theme`` setting; each change bumps its revision, which is
part of the image URL, so Qt Quick asks for every icon again instead of keeping the old theme's.

Pixmaps, not images: QIcon draws on the GUI thread, which is where Qt Quick asks for pixmaps.
"""

from __future__ import annotations

import logging
import os
import re

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtQuick import QQuickImageProvider

log = logging.getLogger(__name__)

PROVIDER_ID = "icon"
NAME = re.compile(r"^[A-Za-z0-9_+-][A-Za-z0-9_.+-]{0,127}$")
# What the provider is asked for: a plain name, and optionally the theme revision QML added.
REQUEST = re.compile(r"^([A-Za-z0-9_+-][A-Za-z0-9_.+-]{0,127})(?:\?v=[0-9]{1,9})?$")
MAX_SIZE = 256
DEFAULT_SIZE = 48
INTERFACE = "org.gnome.desktop.interface"
DEFAULT_THEME = "Adwaita"


def icon_name(name) -> str:
    """The name if it is a plain icon name, else ""."""
    return name if isinstance(name, str) and NAME.match(name) else ""


def requested_name(id_) -> str:
    """The icon name in an image provider id ("name" or "name?v=3"), else ""."""
    m = REQUEST.match(id_) if isinstance(id_, str) else None
    return m.group(1) if m else ""


def icon_size(requested: QSize | None) -> QSize:
    """The requested size, or the default, never more than MAX_SIZE on a side."""
    w = requested.width() if requested is not None and requested.isValid() else 0
    h = requested.height() if requested is not None and requested.isValid() else 0
    if w <= 0 and h <= 0:
        w = h = DEFAULT_SIZE
    w, h = w if w > 0 else h, h if h > 0 else w
    return QSize(min(w, MAX_SIZE), min(h, MAX_SIZE))


def search_paths() -> list[str]:
    """Where icon themes live, as the XDG spec says. Qt's GNOME theme uses the same list, but other
    platform plugins (offscreen, some sandboxes) start with none."""
    home = os.path.expanduser("~")
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    dirs = [d for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    out = [os.path.join(home, ".icons"), os.path.join(data_home, "icons")] + [os.path.join(d, "icons") for d in dirs]
    return [p for i, p in enumerate(out) if os.path.isabs(p) and p not in out[:i]]


class ThemeIconProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id_, size, requested_size):  # noqa: N802 - Qt's name
        name = requested_name(id_)
        want = icon_size(requested_size)
        if size is not None:
            size.setWidth(want.width())
            size.setHeight(want.height())
        if not name or not QIcon.hasThemeIcon(name):
            return QPixmap()
        icon = QIcon.fromTheme(name)
        if icon.isNull():
            return QPixmap()
        return icon.pixmap(want)


class IconTheme(QObject):
    """The person's icon theme: GNOME's choice, followed live. ``revision`` changes with it."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None, *, follow: bool = True):
        super().__init__(parent)
        self._revision = 0
        self._settings = None
        self._handler = 0
        have = QIcon.themeSearchPaths()
        QIcon.setThemeSearchPaths(have + [p for p in search_paths() if p not in have])
        if "/usr/share/pixmaps" not in QIcon.fallbackSearchPaths():   # apps that ship a bare icon
            QIcon.setFallbackSearchPaths(QIcon.fallbackSearchPaths() + ["/usr/share/pixmaps"])
        QIcon.setFallbackThemeName("hicolor")
        name = ""
        if follow:
            try:
                from gi.repository import Gio
                source = Gio.SettingsSchemaSource.get_default()
                schema = source.lookup(INTERFACE, True) if source else None
                if schema is not None and schema.has_key("icon-theme"):
                    self._settings = Gio.Settings.new(INTERFACE)
                    self._handler = self._settings.connect("changed::icon-theme", lambda *_: self._apply())
                    name = icon_name(self._settings.get_string("icon-theme"))
            except Exception:  # noqa: BLE001 - a look detail, never a reason not to start
                log.debug("GNOME's icon theme setting can't be read", exc_info=True)
        if name:
            QIcon.setThemeName(name)
        elif not QIcon.themeName() or QIcon.themeName() == "hicolor":
            QIcon.setThemeName(DEFAULT_THEME)

    @property
    def revision(self) -> int:
        return self._revision

    def _apply(self) -> None:
        name = icon_name(self._settings.get_string("icon-theme")) if self._settings is not None else ""
        if name and name != QIcon.themeName():
            QIcon.setThemeName(name)
            self._revision += 1
            self.changed.emit()

    def has(self, name) -> bool:
        name = icon_name(name)
        return bool(name) and QIcon.hasThemeIcon(name)

    def close(self) -> None:
        if self._settings is not None and self._handler:
            self._settings.disconnect(self._handler)
        self._settings, self._handler = None, 0


def install(engine) -> ThemeIconProvider:
    """Add the provider to a QML engine (the engine owns it from then on)."""
    provider = ThemeIconProvider()
    engine.addImageProvider(PROVIDER_ID, provider)
    return provider
