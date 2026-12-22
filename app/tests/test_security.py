"""Review amendment A1: QML and plugins only from the app's and Qt's own folders, no network from QML."""

from __future__ import annotations

import http.server
import logging
import re
import threading
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDesktopServices, QImage  # noqa: E402
from PySide6.QtNetwork import QNetworkProxy  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlEngine  # noqa: E402

from elite_app import security  # noqa: E402

from ._bridge_fixtures import gui_app, qspin  # noqa: E402

QT_QML = QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)


@pytest.fixture(scope="module")
def app():
    return gui_app()


def test_environment_switches_are_dropped():
    env = {name: "/tmp/anywhere" for name in security.UNSAFE_ENV} | {"HOME": "/home/x"}
    dropped = security.harden_environment(env)
    assert sorted(dropped) == sorted(security.UNSAFE_ENV)
    assert env == {"HOME": "/home/x", "QSG_DISTANCEFIELD_ANTIALIASING": "gray"}
    env = {"QSG_DISTANCEFIELD_ANTIALIASING": "subpixel"}
    assert security.harden_environment(env) == [] and env["QSG_DISTANCEFIELD_ANTIALIASING"] == "subpixel"


def _evil_module(root):
    """A QML module someone could drop in a folder they can write to."""
    mod = root / "Evil"
    mod.mkdir(parents=True)
    (mod / "qmldir").write_text("module Evil\nThing 1.0 Thing.qml\n")
    (mod / "Thing.qml").write_text("import QtQml\nQtObject { property bool loaded: true }\n")
    return root


def _component(engine, text, where):
    c = QQmlComponent(engine)
    c.setData(text.encode(), QUrl.fromLocalFile(str(where / "Main.qml")))
    return c


def test_import_paths_are_pinned(app, tmp_path, monkeypatch):
    evil = _evil_module(tmp_path / "evil")
    qml_dir = tmp_path / "qml"
    qml_dir.mkdir()
    monkeypatch.setenv("QML_IMPORT_PATH", str(evil))
    monkeypatch.setenv("QML2_IMPORT_PATH", str(evil))

    plain = QQmlEngine()                       # without the hardening, the variable would load Evil
    assert str(evil) in plain.importPathList()
    c = _component(plain, "import Evil\nThing {}\n", tmp_path)
    obj = c.create()
    assert obj is not None and obj.property("loaded") is True

    engine = QQmlEngine()
    factory = security.harden_engine(engine, qml_dir)
    assert engine.importPathList() == [str(qml_dir), QT_QML]
    assert engine.pluginPathList() == ["."]
    c = _component(engine, "import Evil\nThing {}\n", tmp_path)
    assert c.create() is None and "Evil" in " ".join(e.toString() for e in c.errors())
    c = _component(engine, "import QtQuick\nItem { property bool ok: true }\n", tmp_path)
    assert c.create().property("ok") is True          # Qt's own modules still load
    assert factory is not None


def test_words_from_elsewhere_are_never_read_as_markup():
    """An app, an extension or a command from a setup file can be named anything. Qt's Text reads tags in it (one
    could hide the rest of a command, or load a picture) unless it is told not to: each says so."""
    def blocks(src):
        for m in re.finditer(r"(?<![\w.])Text \{", src):
            depth, quoted, i = 1, False, m.end()
            while depth:
                c = src[i]
                if c == "\\":
                    i += 1
                elif c == '"':
                    quoted = not quoted
                elif not quoted:
                    depth += {"{": 1, "}": -1}.get(c, 0)
                i += 1
            yield src.count("\n", 0, m.start()) + 1, src[m.end():i - 1]
    own_words = re.compile(r'(?:^|[\s;])text: *(?:qsTr\()?"(?:[^"\\]|\\.)*"\)? *(?:;|\n|$)')
    files = sorted((Path(__file__).resolve().parents[1] / "elite_app/qml").rglob("*.qml"))
    found = [(p.name, line) for p in files for line, body in blocks(p.read_text(encoding="utf-8"))
             if re.search(r"(?:^|[\s;])text:", body) and not own_words.search(body) and "textFormat: Text.PlainText" not in body]
    assert found == []


def test_library_paths_are_qts_own(app):
    paths = security.harden_library_paths()
    assert QCoreApplication.libraryPaths() == paths == [QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)]


class _Recorder(http.server.BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self):  # noqa: N802
        _Recorder.hits.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"reached")

    def log_message(self, *_args):
        pass


@pytest.fixture
def server():
    _Recorder.hits = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()
    QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.DefaultProxy))


SCENE = """
import QtQuick
Item {
    property var xhr: ({})
    property var fileXhr: null
    property int remote: remoteImage.status
    property int local: localImage.status
    property int localWidth: localImage.implicitWidth
    Image { id: remoteImage; source: "%(base)s/pixel.png" }
    Image { id: localImage; source: "%(file)s" }
    Component.onCompleted: {
        function done(name, status, text, thrown) {
            var all = xhr; all[name] = { status: status, text: text, thrown: thrown }; xhr = all
        }
        function get(name, url) {
            var x = new XMLHttpRequest()
            x.onreadystatechange = function() {
                if (x.readyState === XMLHttpRequest.DONE) done(name, x.status, x.responseText, false)
            }
            try {
                x.open("GET", url)
                x.send()
            } catch (e) {
                done(name, 0, "", true)
            }
        }
        get("http", "%(base)s/data.txt")
        var f = new XMLHttpRequest()       // Qt refuses it without a callback: it never finishes
        f.open("GET", "%(secret)s")
        try { f.send() } catch (e) {}
        fileXhr = f
    }
}
"""


def _scene(engine, tmp_path, base):
    """Load the page as the app does: QQmlApplicationEngine.load() (Python's lock is let go meanwhile)."""
    png = tmp_path / "ok.png"
    img = QImage(8, 8, QImage.Format.Format_ARGB32)
    img.fill(QColor("#3584e4"))
    assert img.save(str(png))
    secret = tmp_path / "secret.txt"
    secret.write_text("not for QML")
    page = tmp_path / "Scene.qml"
    page.write_text(SCENE % {"base": base, "file": QUrl.fromLocalFile(str(png)).toString(),
                             "secret": QUrl.fromLocalFile(str(secret)).toString()})
    engine.load(QUrl.fromLocalFile(str(page)))
    roots = engine.rootObjects()
    assert roots, "the page didn't load"
    return roots[0]


def _settled(obj):
    xhr = obj.property("xhr").toVariant()
    return obj.property("remote") in (1, 3) and obj.property("local") in (1, 3) and "http" in xhr


def test_qml_reaches_no_network(app, tmp_path, server, caplog):
    engine = QQmlApplicationEngine()
    keep = security.harden_engine(engine, tmp_path)
    with caplog.at_level(logging.WARNING, logger="elite.security"):
        obj = _scene(engine, tmp_path, server)
        assert qspin(lambda: _settled(obj), timeout=10)
    xhr = obj.property("xhr").toVariant()
    assert obj.property("local") == 1 and obj.property("localWidth") == 8     # file: images load
    assert obj.property("remote") == 3                                     # http images don't
    assert xhr["http"]["status"] == 0 and xhr["http"]["text"] == ""        # nor XMLHttpRequest
    qspin(timeout=0.3)
    f = obj.property("fileXhr")                                            # nor reading local files
    assert f.property("readyState").toInt() != 4 and f.property("responseText").toString() == ""
    assert _Recorder.hits == []                                            # nothing reached the server
    assert any("refused a http request" in r.getMessage() for r in caplog.records)
    del keep


def test_the_network_check_would_notice(app, tmp_path, server):
    """Control: the same page on an engine without the factory does reach the server."""
    engine = QQmlApplicationEngine()
    obj = _scene(engine, tmp_path, server)
    assert qspin(lambda: _settled(obj), timeout=10)
    assert "/data.txt" in _Recorder.hits


def test_links_from_qml_open_nothing(app):
    receiver = security.block_external_urls()
    try:
        before = len(receiver.refused)
        assert QDesktopServices.openUrl(QUrl("https://example.invalid/")) is True
        assert QDesktopServices.openUrl(QUrl.fromLocalFile("/etc/hostname")) is True
        assert receiver.refused[before:] == ["https", "file"]
    finally:
        for scheme in security.EXTERNAL_SCHEMES:
            QDesktopServices.unsetUrlHandler(scheme)
