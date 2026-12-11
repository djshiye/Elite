"""Tests for Elite's patches to vendored modules (tools/elite_build.py apply_patch).

    python3 -I -m unittest discover -s tests -v
"""
from __future__ import annotations

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("elite_build", ROOT / "tools/elite_build.py")
eb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eb)

PATCH = """Change b.

--- a/src/f.txt
+++ b/src/f.txt
@@ -1,3 +1,3 @@
 a
-b
+B
 c
"""


class ApplyPatch(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t)
        (self.t / "p.patch").write_text(PATCH)

    def test_applies_with_strip(self):
        (self.t / "ext").mkdir()
        (self.t / "ext/f.txt").write_text("a\nb\nc\n")
        eb.apply_patch(self.t / "p.patch", self.t / "ext", strip="src/")
        self.assertEqual((self.t / "ext/f.txt").read_text(), "a\nB\nc\n")

    def test_refuses_a_hunk_that_no_longer_fits(self):
        (self.t / "src").mkdir()
        (self.t / "src/f.txt").write_text("a\nx\nc\n")
        with self.assertRaises(SystemExit):
            eb.apply_patch(self.t / "p.patch", self.t)

    def test_refuses_a_path_outside_the_tree(self):
        (self.t / "p.patch").write_text(PATCH.replace("src/f.txt", "../../etc/f.txt"))
        (self.t / "tree").mkdir()
        with self.assertRaises(SystemExit):
            eb.apply_patch(self.t / "p.patch", self.t / "tree")


class DejaWindowPatches(unittest.TestCase):
    def test_every_patch_fits_the_vendored_upstream(self):
        src = ROOT / "vendor/deja-window/src"
        with tempfile.TemporaryDirectory() as t:
            shutil.copy(src / "extension.js", Path(t) / "extension.js")
            applied = eb.apply_patches(ROOT / "modules/deja-window", Path(t), strip="src/")
            self.assertIn("0001-fit-restore-to-work-area.patch", applied)
            text = (Path(t) / "extension.js").read_text()
            self.assertIn("targetW = Math.min(targetW, workArea.width);", text)
            self.assertNotEqual(text, (src / "extension.js").read_text())


if __name__ == "__main__":
    sys.exit(unittest.main())
