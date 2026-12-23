"""The verdict of the check that starts all ten modules together (tests/smoke/all-ten/check.py)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("all_ten_check", HERE / "smoke/all-ten/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

MODS = [{"id": "a", "name": "Aa", "uuid": "a@x", "own": True}, {"id": "b", "name": "Bb", "uuid": "b@x", "own": False}]
OK = {"state": 1.0, "error": "", "log": "", "installed": True, "version": "1"}
BAD = {**OK, "state": 3.0, "error": "Error: x"}


def quiet(func, *args):
    out = io.StringIO()
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
    with contextlib.redirect_stdout(out), mock.patch.object(check.base, "modules", lambda: MODS), \
            mock.patch.object(check.time, "sleep"), mock.patch.dict(os.environ, env, clear=True):
        return func(*args), out.getvalue()


class Why(unittest.TestCase):
    def test_every_way_not_to_work_has_words(self):
        self.assertEqual(check.why(OK), "")
        for r, words in (({**OK, "log": "JS ERROR: y"}, "JS ERROR: y"), (BAD, "Error: x"),
                         ({**OK, "state": 4.0}, "doesn't say it supports"), ({**OK, "state": 2.0}, "left it off"),
                         ({**OK, "state": 99.0}, "state 99"), ({**OK, "state": None}, "doesn't know it"),
                         ({**OK, "state": None, "installed": False}, "isn't installed")):
            with self.subTest(words):
                self.assertIn(words, check.why(r))


class Verdict(unittest.TestCase):
    def report(self, module="", **looks):
        """The exit status and what was said, for NAME={module: result} or None for a login without an answer."""
        with tempfile.TemporaryDirectory() as tmp:
            for name, mods in looks.items():
                data = {"answered": mods is not None, "modules": mods or {}}
                (Path(tmp) / f"{name.replace('_', '-')}.json").write_text(json.dumps(data))
            return quiet(check.report, "GNOME Shell 51.2", Path(tmp), module)

    def test_the_daily_check_fails_on_any_broken_module(self):
        self.assertEqual(self.report(before={"a": OK, "b": OK})[0], 0)
        rc, said = self.report(before={"a": OK, "b": BAD}, alone_b={"b": OK})
        self.assertEqual(rc, 1)
        self.assertIn("Only with the others", said)

    def test_a_release_waits_when_its_module_is_broken(self):
        for before in (OK, BAD):
            rc, said = self.report("a", before={"a": before, "b": OK}, after={"a": BAD, "b": OK})
            self.assertEqual(rc, 1)
            self.assertIn("The new Aa doesn't work", said)

    def test_a_release_waits_when_it_breaks_another(self):
        rc, said = self.report("a", before={"a": OK, "b": OK}, after={"a": OK, "b": BAD})
        self.assertEqual(rc, 1)
        self.assertIn("Bb stopped working with this release", said)

    def test_a_release_is_not_held_back_by_what_was_broken_before(self):
        rc, said = self.report("a", before={"a": BAD, "b": BAD}, after={"a": OK, "b": BAD})
        self.assertEqual(rc, 0)
        self.assertIn("::warning title=Bb", said)

    def test_no_answer_is_never_a_pass(self):
        fine = {"a": OK, "b": OK}
        for module, looks in (("", {}), ("", {"before": None}), ("a", {"before": fine}), ("a", {"after": fine}),
                              ("a", {"before": fine, "after": None})):
            with self.subTest(module=module, looks=list(looks)):
                rc, said = self.report(module, **looks)
                self.assertEqual(rc, 1)
                self.assertIn("no answer", said)


class Fetch(unittest.TestCase):
    def fetch(self, get):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(check.base, "get", get):
            rc, said = quiet(check.fetch, "51", Path(tmp))
            return rc, said, sorted(p.name for p in Path(tmp).iterdir())

    def test_asks_for_the_version_this_gnome_gets(self):
        asked = []
        rc, _, files = self.fetch(lambda url, limit: asked.append(url) or b"zip")
        self.assertEqual((rc, files, len(asked)), (0, ["b@x.zip"], 1))
        self.assertTrue(asked[0].endswith("b%40x.shell-extension.zip?shell_version=51"))

    def test_a_missing_version_is_told_apart_from_a_site_that_is_down(self):
        def fail(code):
            def get(url, limit):
                raise urllib.error.HTTPError(url, code, "no", None, None)
            return get
        rc, said, files = self.fetch(fail(404))
        self.assertEqual((rc, files), (0, []))
        self.assertIn("has no version for GNOME 51", said)
        rc, said, files = self.fetch(fail(503))
        self.assertEqual((rc, files), (1, []))
        self.assertIn("right now", said)


if __name__ == "__main__":
    unittest.main()
