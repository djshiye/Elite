"""The documents people read: every link leads somewhere, and every version says what changed.

Run from anywhere: python3 -I -m unittest discover -s tests
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import release_bump  # noqa: E402
import release_notes  # noqa: E402

DOCS = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), ROOT / "app/README.md", *(ROOT / "tests").rglob("*.md"),
        *(ROOT / "tools").rglob("*.md")]
BLOB = "https://github.com/djshiye/Elite/blob/main/"


def anchors(text: str) -> set[str]:
    """The names GitHub gives a page's headings."""
    text = re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)
    return {re.sub(r"[^\w\- ]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h).lower()).strip().replace(" ", "-")
            for h in re.findall(r"^#{1,6} (.+)$", text, re.M)}


class Links(unittest.TestCase):
    def test_every_link_and_picture_is_there(self):
        for page in DOCS:
            text = page.read_text(encoding="utf-8")
            found = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset|href)="([^"]+)"', text)
            for link in found:
                here = page.parent
                if link.startswith(BLOB):
                    link, here = link[len(BLOB):], ROOT
                elif re.match(r"[a-z]+:", link):
                    continue
                name, _, anchor = link.partition("#")
                target = (here / name) if name else page
                with self.subTest(page=str(page.relative_to(ROOT)), link=link):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target.read_text(encoding="utf-8")))

    def test_issue_forms_point_at_pages_that_are_there(self):
        for form in (ROOT / ".github/ISSUE_TEMPLATE").glob("*.yml"):
            for path in re.findall(re.escape(BLOB) + r"([\w./-]+\w)", form.read_text(encoding="utf-8")):
                self.assertTrue((ROOT / path).exists(), f"{form.name}: {path}")


class Changelog(unittest.TestCase):
    def test_every_version_says_what_changed(self):
        meta = (ROOT / "app/data/io.github.djshiye.Elite.metainfo.xml").read_text()
        versions = re.findall(r'<release version="([\d.]+)"', meta)
        self.assertEqual(versions[0], (ROOT / "VERSION").read_text().strip())
        for v in versions:
            self.assertIn("\n- ", "\n" + release_notes.notes(v), v)

    def test_a_version_without_a_section_stops_the_release(self):
        r = subprocess.run([sys.executable, "-I", ROOT / "tools/release_notes.py", "99.0.0"], capture_output=True,
                           text=True, check=False)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("says nothing about 99.0.0", r.stderr)

    def test_only_that_version_is_in_its_notes(self):
        text = "## [Unreleased]\n\n- Later\n\n## [1.1.0] - 2027-01-02\n\n### Fixed\n\n- One\n  thing\n- Two\n\n" \
               "## [1.0.0] - 2027-01-01\n\n- First\n\n[1.0.0]: https://example.org\n"
        self.assertEqual(release_notes.section("1.1.0", text), "### Fixed\n\n- One thing\n- Two")
        self.assertEqual(release_notes.section("1.0.0", text), "- First")

    def test_a_bump_moves_what_was_waiting(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "CHANGELOG.md"
            shutil.copy(ROOT / "CHANGELOG.md", p)
            p.write_text(re.sub(r"(?s)(## \[Unreleased\]\n).*?(?=## \[)", r"\1\n### Fixed\n\n- Waiting\n\n",
                                p.read_text(encoding="utf-8"), count=1), encoding="utf-8")
            self.assertEqual(release_bump.waiting(p.read_text(encoding="utf-8")), ["Waiting"])
            release_bump.changelog(p, "99.0.0", ["Added now"], dt.date(2027, 1, 2))
            text = p.read_text(encoding="utf-8")
            self.assertEqual(release_notes.section("99.0.0", text), "### Fixed\n\n- Waiting\n\n### Also\n\n- Added now")
            with self.assertRaises(ValueError):
                release_notes.section("Unreleased", text)
            self.assertIn("[Unreleased]: https://github.com/djshiye/Elite/compare/v99.0.0...main\n[99.0.0]: ", text)


if __name__ == "__main__":
    unittest.main()
