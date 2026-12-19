import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import MODULES, REPO


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name) / "root"

    def tearDown(self):
        self.tmp.cleanup()

    def install(self, *extra):
        return subprocess.run([sys.executable, "-I", str(REPO / "tools" / "install.py"), "--destdir", str(self.dest),
                               "--prefix", "/usr", "--shell", "51", "--modules", str(MODULES), *extra],
                              check=False, capture_output=True, text=True)

    def test_layout_and_permissions(self):
        res = self.install()
        self.assertEqual(res.returncode, 0, res.stderr)
        usr = self.dest / "usr"
        launcher = usr / "bin" / "elite"
        self.assertEqual(stat.S_IMODE(launcher.stat().st_mode), 0o755)
        self.assertTrue(launcher.read_text().startswith("#!/usr/bin/python3 -IB\n"))
        self.assertIn("sys.path.insert(0, '/usr/share/elite/lib')", launcher.read_text())
        lib = usr / "share" / "elite" / "lib" / "elite"
        for name in ("__init__.py", "cli.py", "modules.py", "registry.py", "setup.py", "shell.py", "state.py",
                     "updates.py", "services.py", "_version.py"):
            self.assertTrue((lib / name).is_file(), name)
            self.assertEqual(stat.S_IMODE((lib / name).stat().st_mode), 0o644)
        version = (REPO / "VERSION").read_text().strip()
        self.assertEqual((lib / "_version.py").read_text(), f"VERSION = {version!r}\n")

        reg = json.loads((usr / "share" / "elite" / "registry.json").read_text())
        self.assertEqual(reg["elite_version"], version)
        self.assertEqual(reg["shell_major"], "51")
        panel = next(m for m in reg["modules"] if m["id"] == "panel")
        self.assertEqual(panel["module_dir"], "/usr/share/elite/modules/panel")
        mods = usr / "share" / "elite" / "modules"
        self.assertTrue((mods / "panel" / "defaults.ini").is_file())
        self.assertTrue((mods / "panel" / "icon.svg").is_file())
        self.assertTrue((mods / "glass" / "defaults" / "settings.json").is_file())
        self.assertFalse((mods / "panel" / "module.json").exists())
        for d in [p for p in (usr / "share" / "elite").rglob("*") if p.is_dir()]:
            self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o755, d)

    def test_installed_library_runs_from_the_staging_root(self):
        self.assertEqual(self.install().returncode, 0)
        lib = self.dest / "usr" / "share" / "elite" / "lib"
        reg = self.dest / "usr" / "share" / "elite" / "registry.json"
        env = dict(os.environ, ELITE_REGISTRY=str(reg))
        code = (f"import sys; sys.path.insert(0, {str(lib)!r}); import elite, elite.registry as r; "
                "print(elite.__version__, len(r.load().modules))")
        res = subprocess.run([sys.executable, "-I", "-c", code], check=False, capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.split(), [(REPO / "VERSION").read_text().strip(), "5"])

    def test_unsupported_gnome_is_refused(self):
        res = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "install.py"), "--destdir", str(self.dest),
                              "--shell", "49", "--modules", str(MODULES)], check=False, capture_output=True, text=True)
        self.assertEqual(res.returncode, 2)
        self.assertIn("GNOME 49 is not supported", res.stderr)

    def test_registry_check_tool(self):
        res = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "registry.py"), "--check",
                              "--modules", str(MODULES)], check=False, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("GNOME 50", res.stdout)   # GNOME 50 support ended 2026-12-19
        self.assertIn("GNOME 51: 5 modules OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
