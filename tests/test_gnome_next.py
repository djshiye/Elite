"""The verdict of the weekly test on the next GNOME (tests/smoke/gnome-next/check.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gnome_next_check", HERE / "smoke/gnome-next/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

MODS = [{"id": "a", "name": "A", "uuid": "a@x", "own": True}]
OK = {"state": 1.0, "error": "", "log": "", "version": "1"}


def one(alone=OK, together=OK, shells=("51",), gnome="GNOME Shell 52.alpha"):
    (row,) = check.verdict(MODS, {"a": alone} if alone else {}, {"a": together} if together else {},
                           {"a": list(shells)} if shells is not None else {}, gnome)
    return row


def test_newer_than_what_elite_supports():
    top = max(int(s) for s in check.supported())
    assert check.newer(f"GNOME Shell {top + 1}.alpha") and check.newer(f"{top + 1}.0")
    assert not check.newer(f"GNOME Shell {top}.4")
    with pytest.raises(ValueError):
        check.newer("GNOME Shell")


def test_every_module_is_tried():
    assert len(check.modules()) == 10 and sum(m["own"] for m in check.modules()) == 6


def test_works_and_whether_it_says_so():
    assert one()["result"] == "works" and one()["declares"] is False
    assert one(shells=("51", "52"))["declares"] is True
    assert "will turn them off" in check.table([one()], "GNOME Shell 52.alpha")


@pytest.mark.parametrize("bad", [{**OK, "state": 3.0, "error": "Error: x"}, {**OK, "log": "JS ERROR: y"},
                                 {**OK, "state": 2.0}])
def test_broken_alone_or_with_the_others(bad):
    assert one(alone=bad)["result"] == "broken"
    row = one(together=bad)
    assert row["result"] == "broken" and row["why"].startswith("Only with the others")


@pytest.mark.parametrize("kw", [{"shells": None}, {"alone": None}, {"alone": {**OK, "state": None}},
                                {"together": None}])
def test_what_was_not_tried_is_never_a_pass(kw):
    assert one(**kw)["result"] == "not tested"


def test_the_exit_status(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(check, "modules", lambda: MODS)
    assert check.report("GNOME Shell 52.0", tmp_path) == 1 and "Nothing was tested" in capsys.readouterr().out
    (tmp_path / "declares.json").write_text(json.dumps({"a": ["52"]}))
    for part in ("a", "all"):
        (tmp_path / f"{part}.json").write_text(json.dumps({"a": OK}))
    assert check.report("GNOME Shell 52.0", tmp_path) == 0
    (tmp_path / "all.json").write_text(json.dumps({"a": {**OK, "error": "a|b\nc"}}))
    assert check.report("GNOME Shell 52.0", tmp_path) == 1 and "a\\|b c" in capsys.readouterr().out


def test_errors_are_found_in_the_shells_log():
    log = ("(gnome-shell:9): Gjs-CRITICAL **: 10:00:00.1: JS ERROR: TypeError: x is undefined\nenable@file:///home/u/.local/share/"
           "gnome-shell/extensions/a@x/extension.js:3:1\n")
    assert check.trouble(log, "a@x") == "JS ERROR: TypeError: x is undefined"
    assert check.trouble(log, "b@x") == ""


def test_downloads_only_from_gnome():
    with pytest.raises(ValueError):
        check.get("http://extensions.gnome.org/x", 10)
    assert check.newest({"shell_version_map": {"50": {"pk": 5}, "51": {"pk": 9}, "x": None}}) == 9
