"""Theme icons for QML (image://icon/<name>): plain names only, capped sizes, empty for unknown names."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import QSize, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QIcon, QImage  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from elite_app.bridge import icons  # noqa: E402

from ._bridge_fixtures import gui_app, qspin  # noqa: E402


@pytest.mark.parametrize("name", ["slack", "org.gnome.Nautilus", "input-mouse-symbolic", "nm-signal-75", "a+b", "x_1"])
def test_plain_names(name):
    assert icons.icon_name(name) == name


@pytest.mark.parametrize("name", ["", "../etc/passwd", "/usr/share/icons/x.png", ".hidden", "..", "a/b", "a b",
                                  "a?size=9", "x" * 200, None, 7, "é"])
def test_other_names_are_refused(name):
    assert icons.icon_name(name) == ""


@pytest.mark.parametrize("w,h,want", [(-1, -1, (48, 48)), (0, 0, (48, 48)), (32, 32, (32, 32)), (4000, 10, (256, 10)),
                                      (0, 20, (20, 20)), (24, 0, (24, 24))])
def test_sizes(w, h, want):
    s = icons.icon_size(QSize(w, h))
    assert (s.width(), s.height()) == want
    assert icons.icon_size(None) == QSize(48, 48)


@pytest.fixture
def theme(tmp_path):
    """A one-icon theme, so the test doesn't depend on the computer's icons."""
    app = gui_app()
    root = tmp_path / "icons"
    d = root / "elitetest/48x48/apps"
    d.mkdir(parents=True)
    (root / "elitetest/index.theme").write_text(
        "[Icon Theme]\nName=elitetest\nDirectories=48x48/apps\n\n[48x48/apps]\nSize=48\nType=Fixed\n")
    img = QImage(48, 48, QImage.Format.Format_ARGB32)
    img.fill(QColor("#e01b24"))
    assert img.save(str(d / "elite-test-icon.png"))
    old_paths, old_name = QIcon.themeSearchPaths(), QIcon.themeName()
    QIcon.setThemeSearchPaths([str(root)])
    QIcon.setThemeName("elitetest")
    yield app
    QIcon.setThemeSearchPaths(old_paths)
    QIcon.setThemeName(old_name)


def test_provider_directly(theme):
    p = icons.ThemeIconProvider()
    size = QSize()
    pix = p.requestPixmap("elite-test-icon", size, QSize(32, 32))
    assert not pix.isNull() and pix.width() == 32 and size == QSize(32, 32)
    assert p.requestPixmap("no-such-icon", QSize(), QSize(32, 32)).isNull()
    assert p.requestPixmap("../elitetest/48x48/apps/elite-test-icon", QSize(), QSize(32, 32)).isNull()


PAGE = """
import QtQuick
Item {
    property var shown: [known.status, known.implicitWidth, unknown.status, path.status, big.status, big.implicitWidth]
    Image { id: known; source: "image://icon/elite-test-icon"; sourceSize: Qt.size(32, 32) }
    Image { id: unknown; source: "image://icon/no-such-icon" }
    Image { id: path; source: "image://icon/../../etc/passwd" }
    Image { id: big; source: "image://icon/elite-test-icon"; sourceSize: Qt.size(4000, 4000) }
}
"""


def test_provider_in_qml(theme, tmp_path):
    engine = QQmlApplicationEngine()
    icons.install(engine)
    page = tmp_path / "Icons.qml"
    page.write_text(PAGE)
    engine.load(QUrl.fromLocalFile(str(page)))
    root = engine.rootObjects()[0]
    shown = lambda: root.property("shown").toVariant()  # noqa: E731
    assert qspin(lambda: all(s in (1, 3) for s in shown()[0:5:2] + [shown()[3]]))
    known, known_w, unknown, path, big, big_w = shown()
    assert (known, known_w) == (1, 32)                 # Ready, at the size asked for
    assert unknown == 3 and path == 3                  # Error: the page shows its own stand-in
    assert big == 1 and big_w <= icons.MAX_SIZE        # capped (the theme's icon is 48 pixels)
