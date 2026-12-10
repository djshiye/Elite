"""Icons from the person's icon theme for QML: ``image://icon/<name>``.

The lists that name apps and tray icons (Tray Icons' known icons, installed apps) show each with its
own icon from the theme. Only plain icon names are looked up: a name is letters, digits and ``_ . + -``,
never a path (Qt would read an absolute path as a file) and never hidden (a leading dot). Sizes are
capped, and a name the theme doesn't have gives an empty image, so the page shows its own stand-in.

Pixmaps, not images: QIcon draws on the GUI thread, which is where Qt Quick asks for pixmaps.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtQuick import QQuickImageProvider

PROVIDER_ID = "icon"
NAME = re.compile(r"^[A-Za-z0-9_+-][A-Za-z0-9_.+-]{0,127}$")
MAX_SIZE = 256
DEFAULT_SIZE = 48


def icon_name(name) -> str:
    """The name if it is a plain icon name, else ""."""
    return name if isinstance(name, str) and NAME.match(name) else ""


def icon_size(requested: QSize | None) -> QSize:
    """The requested size, or the default, never more than MAX_SIZE on a side."""
    w = requested.width() if requested is not None and requested.isValid() else 0
    h = requested.height() if requested is not None and requested.isValid() else 0
    if w <= 0 and h <= 0:
        w = h = DEFAULT_SIZE
    w, h = w if w > 0 else h, h if h > 0 else w
    return QSize(min(w, MAX_SIZE), min(h, MAX_SIZE))


class ThemeIconProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id_, size, requested_size):  # noqa: N802 - Qt's name
        name = icon_name(id_)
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


def install(engine) -> ThemeIconProvider:
    """Add the provider to a QML engine (the engine owns it from then on)."""
    provider = ThemeIconProvider()
    engine.addImageProvider(PROVIDER_ID, provider)
    return provider
