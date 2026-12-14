"""Hardening for the Qt Quick app (review amendment A1).

The app runs QML and Python only from its own read-only folder and Qt's own folders, never from a
place the person (or anything running as them) can write to, and its QML can't reach the network:

- ``harden_environment()`` runs before Qt starts. It drops the environment switches that would make
  Qt load QML, native plugins or styles from other folders, or let QML's XMLHttpRequest read and
  write local files.
- ``harden_library_paths()`` runs right after the QGuiApplication exists: Qt's own plugin folder only.
- ``harden_engine(engine, qml_dir)`` pins the QML engine's import path list to the app's QML folder
  plus Qt's own, keeps QML plugins next to their qmldir, and installs a network access manager that
  refuses every scheme but ``file:`` and ``qrc:``.
- ``block_external_urls()`` routes Qt.openUrlExternally for web and file links to a refusal: the
  app opens links only through its bridge, which checks them first.

Qt's own compiled-QML cache in ~/.cache stays allowed (A1).
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger("elite.security")

# Environment switches that load code or styles from elsewhere, or widen what QML may touch.
UNSAFE_ENV = (
    "QML_IMPORT_PATH",               # extra QML import folders
    "QML2_IMPORT_PATH",              # the same, Qt 5 name, still read by Qt 6
    "QML_XHR_ALLOW_FILE_READ",       # XMLHttpRequest reading local files
    "QML_XHR_ALLOW_FILE_WRITE",      # ... and writing them
    "QT_QUICK_CONTROLS_CONF",        # a qtquickcontrols2.conf from anywhere
    "QT_QUICK_CONTROLS_STYLE",       # a Controls style picked from outside the app
    "QT_QUICK_CONTROLS_FALLBACK_STYLE",
    "QT_QUICK_CONTROLS_STYLE_PATH",  # Qt 5's style folder switch
    "QT_PLUGIN_PATH",                # native Qt plugins from extra folders
    "QT_QPA_PLATFORM_PLUGIN_PATH",   # the platform plugin from another folder
    "QT_NO_GLIB",                    # Qt without GLib's loop: no D-Bus signal, file monitor or worker
                                     # result would ever arrive, and pages would wait for ever
)

ALLOWED_SCHEMES = frozenset({"file", "qrc"})


def harden_environment(environ=None) -> list[str]:
    """Drop the unsafe switches; returns the names that were set. Call before Qt starts."""
    env = os.environ if environ is None else environ
    dropped = [name for name in UNSAFE_ENV if env.pop(name, None) is not None]
    # Grey text antialiasing, as GTK 4 draws every GNOME app beside Elite. Someone who wants
    # subpixel text can still set the variable.
    env.setdefault("QSG_DISTANCEFIELD_ANTIALIASING", "gray")
    if dropped:
        log.info("ignored %s: Elite loads code only from its own folders", ", ".join(dropped))
    return dropped


def harden_library_paths() -> list[str]:
    """Qt's own plugin folder only (no application folder, no QT_PLUGIN_PATH)."""
    from PySide6.QtCore import QCoreApplication, QLibraryInfo
    paths = [QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)]
    QCoreApplication.setLibraryPaths(paths)
    return paths


def qt_import_paths(qml_dir) -> list[str]:
    """The pinned import path list: the app's QML folder and Qt's own QML folder, nothing else.

    Qt's default list also has the folder of the running program (for Python, its bin folder, which
    is writable in a virtual environment) and QML_IMPORT_PATH; neither is wanted.
    """
    from PySide6.QtCore import QLibraryInfo
    return [str(qml_dir), QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)]


def _network_classes():
    from PySide6.QtCore import QUrl
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
    from PySide6.QtQml import QQmlNetworkAccessManagerFactory

    class LocalOnlyNetworkAccessManager(QNetworkAccessManager):
        """Answers file: and qrc: requests; anything else fails at once with "Protocol is unknown",
        and nothing leaves the computer."""

        def createRequest(self, op, request, outgoing_data=None):  # noqa: N802 - Qt's name
            scheme = request.url().scheme().lower()
            if scheme not in ALLOWED_SCHEMES:
                log.warning("refused a %s request from QML", scheme or "schemeless")
                request = QNetworkRequest(QUrl("blocked:"))
            return super().createRequest(op, request, outgoing_data)

    class LocalOnlyNetworkFactory(QQmlNetworkAccessManagerFactory):
        """The QML engine asks this for a manager on each thread that loads something."""

        def create(self, parent):
            return LocalOnlyNetworkAccessManager(parent)

    return LocalOnlyNetworkAccessManager, LocalOnlyNetworkFactory


def harden_engine(engine, qml_dir):
    """Pin the engine's import and plugin paths and install the local-only network factory.
    Keep the returned factory alive as long as the engine (Qt does not own it).

    Call it before loading any QML, and load with QQmlApplicationEngine.load(), which lets go of
    Python's lock while Qt builds the page: Qt asks the factory for a manager on its image thread,
    and that Python call must not wait on a main thread that holds the lock.
    """
    engine.setImportPathList(qt_import_paths(qml_dir))
    engine.setPluginPathList(["."])        # QML plugins only beside their own qmldir
    _nam, factory_cls = _network_classes()
    factory = factory_cls()
    engine.setNetworkAccessManagerFactory(factory)
    engine.networkAccessManager()          # the main thread's manager now, never later beside another thread
    return factory


EXTERNAL_SCHEMES = ("http", "https", "file", "ftp", "ftps", "sftp", "smb", "ssh", "mailto", "tel")


class _UrlRefusal:
    """Receives the links QML tries to open with Qt.openUrlExternally, and opens none of them."""

    def __init__(self):
        from PySide6.QtCore import QObject, QUrl, Slot

        class Receiver(QObject):
            refused: list[str] = []

            @Slot(QUrl)
            def refuse(self, url):
                self.refused.append(url.scheme())
                del self.refused[:-20]
                log.warning("refused to open a %s link from QML: links go through the app's bridge", url.scheme())

        self.receiver = Receiver()


_refusal: _UrlRefusal | None = None


def block_external_urls(schemes=EXTERNAL_SCHEMES):
    """Make Qt.openUrlExternally (QDesktopServices.openUrl) open nothing for these schemes; the bridge
    opens links instead, after checking them. Returns the receiver (kept alive here)."""
    global _refusal
    from PySide6.QtGui import QDesktopServices
    if _refusal is None:
        _refusal = _UrlRefusal()
    for scheme in schemes:
        QDesktopServices.setUrlHandler(scheme, _refusal.receiver, "refuse")
    return _refusal.receiver
