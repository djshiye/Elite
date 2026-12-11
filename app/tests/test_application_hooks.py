"""The test drivers' switches (--state, --frames, --quit-after): off unless ELITE_TEST_HOOKS=1, and
their output only ever an ordinary file of the person's own."""

from __future__ import annotations

import logging
import os
import stat

from elite_app import application


def test_hooks_are_off_without_the_switch(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv(application.TEST_HOOKS, raising=False)
    out = tmp_path / "state.jsonl"
    with caplog.at_level(logging.WARNING, logger="elite"):
        # No window, card or shell: with the switch off, nothing of them is touched.
        assert application._test_hooks({"state": str(out), "quit-after": "10"}, None, None, None) is None
    assert not out.exists()
    assert "need ELITE_TEST_HOOKS=1" in caplog.text


def test_hook_output_is_an_ordinary_file_of_yours(tmp_path):
    out = tmp_path / "frames.jsonl"
    f = application._hook_file(str(out))
    assert f is not None
    f.write("one\n")
    f.close()
    assert out.read_text() == "one\n" and stat.S_IMODE(out.stat().st_mode) == 0o600
    f = application._hook_file(str(out))        # appends, never truncates
    f.write("two\n")
    f.close()
    assert out.read_text() == "one\ntwo\n"


def test_hook_output_refuses_links_pipes_and_folders(tmp_path, caplog):
    target = tmp_path / "elsewhere"
    target.write_text("keep\n")
    link = tmp_path / "link"
    link.symlink_to(target)
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    with caplog.at_level(logging.WARNING, logger="elite"):
        assert application._hook_file(str(link)) is None
        assert application._hook_file(str(pipe)) is None          # no reader: never waits for one
        assert application._hook_file(str(tmp_path)) is None
    assert target.read_text() == "keep\n"


def test_quitting_finishes_what_qml_is_still_making(tmp_path):
    # Close pressed while a page was being made in the background: the engine went with an object half made
    # and Qt warned "There are still 1 items in the process of being created at engine destruction".
    import pytest
    qml = pytest.importorskip("PySide6.QtQml")
    from PySide6.QtCore import QByteArray, QUrl
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")      # no display needed
    app = QGuiApplication.instance() or QGuiApplication(["test"])  # noqa: F841 - QML needs one
    engine = qml.QQmlEngine()
    ctrl = qml.QQmlIncubationController()
    engine.setIncubationController(ctrl)
    comp = qml.QQmlComponent(engine)
    comp.setData(QByteArray(b"import QtQuick\nItem { Repeater { model: 200; Item {} } }"),
                 QUrl.fromLocalFile(str(tmp_path / "Page.qml")))
    inc = qml.QQmlIncubator(qml.QQmlIncubator.IncubationMode.Asynchronous)
    comp.create(inc)
    assert ctrl.incubatingObjectCount() == 1           # still being made
    assert application.finish_incubation(engine) == 0
    assert inc.isReady()
    assert application.finish_incubation(qml.QQmlEngine()) == 0      # no controller: nothing to do
