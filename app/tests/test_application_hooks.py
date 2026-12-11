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
