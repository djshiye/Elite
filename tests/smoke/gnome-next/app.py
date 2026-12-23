#!/usr/bin/python3
# SPDX-License-Identifier: Apache-2.0
"""An app like any other for the modules to deal with: a window, a tray icon with a menu, and a copied text.
Without one, a taskbar has no window to show and Tray Icons nothing to draw, and both look fine whatever they do."""

import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QSystemTrayIcon

signal.signal(signal.SIGTERM, signal.SIG_DFL)
app = QApplication(sys.argv)
QGuiApplication.setDesktopFileName("io.github.djshiye.Elite")   # an app GNOME knows, so it has an icon
picture = QPixmap(64, 64)
picture.fill(QColor("#3584e4"))
window = QLabel("Elite test window")
window.resize(640, 400)
window.show()
menu = QMenu()
menu.addAction("First")
menu.addAction("Second")
tray = QSystemTrayIcon(QIcon(picture))
tray.setToolTip("Elite test tray icon")
tray.setContextMenu(menu)
tray.show()
QTimer.singleShot(2000, lambda: QGuiApplication.clipboard().setText("Elite test text"))
sys.exit(app.exec())
