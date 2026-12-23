"""The verdict of the weekly test on the next GNOME (tests/smoke/gnome-next/check.py)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class Verdict(unittest.TestCase):
    def test_newer_than_what_elite_supports(self):
        top = max(int(s) for s in check.supported())
        self.assertTrue(check.newer(f"GNOME Shell {top + 1}.alpha") and check.newer(f"{top + 1}.0"))
        self.assertFalse(check.newer(f"GNOME Shell {top}.4"))
        with self.assertRaises(ValueError):
            check.newer("GNOME Shell")

    def test_every_module_is_tried(self):
        self.assertEqual((len(check.modules()), sum(m["own"] for m in check.modules())), (10, 6))

    def test_works_and_whether_it_says_so(self):
        self.assertEqual((one()["result"], one()["declares"]), ("works", False))
        self.assertTrue(one(shells=("51", "52"))["declares"])
        self.assertIn("will turn them off", check.table([one()], "GNOME Shell 52.alpha"))

    def test_broken_alone_or_with_the_others(self):
        for bad in ({**OK, "state": 3.0, "error": "Error: x"}, {**OK, "log": "JS ERROR: y"}, {**OK, "state": 2.0}):
            with self.subTest(bad):
                self.assertEqual(one(alone=bad)["result"], "broken")
                row = one(together=bad)
                self.assertEqual(row["result"], "broken")
                self.assertTrue(row["why"].startswith("Only with the others"))

    def test_what_was_not_tried_is_never_a_pass(self):
        for kw in ({"shells": None}, {"alone": None}, {"alone": {**OK, "state": None}}, {"together": None}):
            with self.subTest(kw):
                self.assertEqual(one(**kw)["result"], "not tested")

    def test_the_exit_status(self):
        def report(folder):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                return check.report("GNOME Shell 52.0", folder), out.getvalue()
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(check, "modules", lambda: MODS), \
                mock.patch.dict(os.environ, env, clear=True):
            d = Path(tmp)
            rc, said = report(d)
            self.assertEqual(rc, 1)
            self.assertIn("Nothing was tested", said)
            (d / "declares.json").write_text(json.dumps({"a": ["52"]}))
            for part in ("a", "all"):
                (d / f"{part}.json").write_text(json.dumps({"a": OK}))
            self.assertEqual(report(d)[0], 0)
            (d / "all.json").write_text(json.dumps({"a": {**OK, "error": "a|b\nc"}}))
            rc, said = report(d)
            self.assertEqual(rc, 1)
            self.assertIn("a\\|b c", said)

    def test_a_missing_declaration_fails_once_it_is_due(self):
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
        for own, passes in ((True, ("52.alpha",)), (False, ("52.alpha", "52.beta"))):
            mods = [{**MODS[0], "own": own}]
            for version in ("52.alpha", "52.beta", "52.rc", "52.0", "52.1"):
                with self.subTest(own=own, version=version), tempfile.TemporaryDirectory() as tmp, \
                        mock.patch.object(check, "modules", lambda mods=mods: mods), \
                        mock.patch.dict(os.environ, env, clear=True), \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    for part in ("a", "all"):
                        (Path(tmp) / f"{part}.json").write_text(json.dumps({"a": OK}))
                    (Path(tmp) / "declares.json").write_text(json.dumps({"a": ["51"]}))
                    self.assertEqual(check.report(f"GNOME Shell {version}", Path(tmp)), int(version not in passes))
                    self.assertEqual("doesn't say it supports" in out.getvalue(), version not in passes)

    def test_errors_are_found_in_the_shells_log(self):
        log = ("(gnome-shell:9): Gjs-CRITICAL **: 10:00:00.1: JS ERROR: TypeError: x is undefined\n"
               "enable@file:///home/u/.local/share/gnome-shell/extensions/a@x/extension.js:3:1\n")
        self.assertEqual(check.trouble(log, "a@x"), "JS ERROR: TypeError: x is undefined")
        self.assertEqual(check.trouble(log, "b@x"), "")

    def test_an_error_ends_where_the_next_line_of_the_log_begins(self):
        frames = "".join(f"_f{n}@resource:///org/gnome/shell/ui/panel.js:{n}:1\n" for n in range(20))
        log = ("(gnome-shell:9): Gjs-CRITICAL **: 10:00:00.1: JS ERROR: Exception in callback for x: Error: far\n"
               f"{frames}enable@file:///usr/share/gnome-shell/extensions/a@x/extension.js:3:1\n"
               "(gnome-shell:9): Gjs-WARNING **: 10:00:00.2: b@x says hello\n")
        self.assertTrue(check.trouble(log, "a@x").endswith("Error: far"))
        self.assertEqual(check.trouble(log, "b@x"), "")

    def test_a_missing_tray_icon_is_noticed(self):
        self.assertTrue(check.idle("trayicons", {"menus": ["dateMenu"]}))
        for module, menus in (("trayicons", ["trayicons-0"]), ("spawn", ["dateMenu"]), ("trayicons", None)):
            self.assertEqual(check.idle(module, {"menus": menus}), "")

    def test_downloads_only_from_gnome(self):
        with self.assertRaises(ValueError):
            check.get("http://extensions.gnome.org/x", 10)
        self.assertEqual(check.newest({"shell_version_map": {"50": {"pk": 5}, "51": {"pk": 9}, "x": None}}), 9)


if __name__ == "__main__":
    unittest.main()
