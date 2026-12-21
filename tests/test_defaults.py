"""Tests for Elite's out-of-box defaults: import, override, and the per-user setup steps.

    python3 -I -m unittest discover -s tests -v
"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


imp = load("import_defaults", "tools/import-defaults.py")
ovr = load("make_override", "packaging/make-override.py")
dfl = load("elite_defaults", "core/elite/defaults.py")


class ImportDefaults(unittest.TestCase):
    SNAP = """[dash-to-panel]
panel-sizes='{"DP-1":44}'
extension-version=74
prefs-opened=false

[deja-window]
show-indicator=false
known-window-titles=['Secret meeting']
window-app-states='{}'

[arcmenu]
menu-layout='arcmenu'

[spawn/folders/abc]
name='Games'

[spawn/other/x]
name='nope'
### enabled
['a@b']
### wheelguard
{"enabled": false}
### glass
{"radius": 15}
"""

    def test_keeps_preferences_drops_state_and_foreign_sections(self):
        blocks = imp.split_snapshot(self.SNAP)
        kept, dropped = imp.filter_dconf(imp.parse_dconf(blocks["dconf"]))
        self.assertEqual(kept["dash-to-panel"]["panel-sizes"],
                         "'" + json.dumps({str(i): 44 for i in range(6)}, separators=(",", ":")) + "'")
        self.assertEqual(kept["deja-window"], {"show-indicator": "false"})
        self.assertIn("spawn/folders/abc", kept)
        self.assertNotIn("spawn/other/x", kept)      # only the listed sub-paths
        self.assertNotIn("arcmenu", kept)
        self.assertTrue(any("known-window-titles" in d for d in dropped))

    def test_dash_to_panel_monitors_keyed_by_screen_index(self):
        # Monitor ids (vendor + serial number, or connector) match nobody else's desk and must not
        # reach the public repository: the import keys them by screen index and sets fallbacks.
        snap = (
            "[dash-to-panel]\n"
            "panel-sizes='{\"SAM-ABC123\":44,\"DP-2\":44,\"DP-1\":40}'\n"
            "panel-positions='{\"SAM-ABC123\":\"TOP\"}'\n"
            "panel-anchors='{\"DP-1\":\"MIDDLE\"}'\n"
            "panel-element-positions='{\"SAM-ABC123\":[{\"element\":\"taskbar\",\"visible\":true,"
            "\"position\":\"stackedTL\"}]}'\n"
            "primary-monitor='SAM-ABC123'\n"
        )
        kept, dropped = imp.filter_dconf(imp.parse_dconf(snap))
        dtp = kept["dash-to-panel"]
        self.assertNotIn("SAM-", "".join(dtp.values()))
        self.assertNotIn("DP-", "".join(dtp.values()))
        self.assertNotIn("primary-monitor", dtp)
        self.assertIn("[dash-to-panel] primary-monitor", dropped)
        sizes = json.loads(imp._gvariant_str(dtp["panel-sizes"]))
        self.assertEqual(sizes, {str(i): 44 for i in range(6)})      # the most common value
        self.assertEqual(dtp["panel-size"], "44")
        self.assertEqual(dtp["panel-position"], "'TOP'")
        elems = json.loads(imp._gvariant_str(dtp["panel-element-positions"]))
        self.assertEqual(elems["5"][0]["element"], "taskbar")

    def test_shipped_dash_to_panel_defaults_name_no_monitor(self):
        text = (ROOT / "modules/dash-to-panel/defaults.ini").read_text()
        for line in text.splitlines():
            key = line.split("=", 1)[0]
            if key in imp.DTP_MONITOR_KEYS:
                keys = json.loads(imp._gvariant_str(line.split("=", 1)[1]))
                self.assertEqual(sorted(keys), [str(i) for i in range(6)], key)
        self.assertNotIn("primary-monitor=", text)

    def test_writes_module_files(self):
        with tempfile.TemporaryDirectory() as t:
            snap = Path(t) / "snap.txt"
            snap.write_text(self.SNAP)
            out = Path(t) / "modules"
            imp.main([str(snap), "--out", str(out)])
            spawn = (out / "spawn/defaults.ini").read_text()
            self.assertIn("# path: /org/gnome/shell/extensions/spawn/", spawn)
            self.assertIn("[folders/abc]", spawn)
            self.assertEqual(json.loads((out / "wheelguard/defaults/config.json").read_text()),
                             {"enabled": False})
            self.assertEqual(json.loads((out / "fedora-glass/defaults/settings.json").read_text()),
                             {"radius": 15})
            self.assertNotIn("Secret", "".join(p.read_text() for p in out.rglob("*.ini")))


class CommittedDefaults(unittest.TestCase):
    """The repository is public: the defaults in it must hold preferences only."""

    def test_no_state_keys_in_committed_defaults(self):
        denied = set().union(*imp.DROP_KEYS.values())
        for ini in ROOT.glob("modules/*/defaults.ini"):
            for keys in dfl.read_defaults_ini(ini.read_text()).values():
                self.assertFalse(denied & set(keys), f"{ini}: {denied & set(keys)}")

    def test_every_defaults_ini_parses(self):
        inis = list(ROOT.glob("modules/*/defaults.ini"))
        self.assertGreaterEqual(len(inis), 6)
        for ini in inis:
            self.assertTrue(dfl.read_defaults_ini(ini.read_text()))

    def test_every_defaults_ini_is_declared(self):
        """A defaults.ini the manifest doesn't name is never installed and never applied: setup would
        leave that module on upstream's settings (Elite 0.2.0's four extensions.gnome.org modules)."""
        inis = list(ROOT.glob("modules/*/defaults.ini"))
        for ini in inis:
            manifest = json.loads((ini.parent / "module.json").read_text())
            self.assertEqual((manifest.get("defaults") or {}).get("dconf"), "defaults.ini", ini.parent.name)

    def test_json_defaults_parse(self):
        for f in ROOT.glob("modules/*/defaults/*.json"):
            json.loads(f.read_text())


class Parser(unittest.TestCase):
    def test_needs_a_safe_path(self):
        for bad in ("", "# path: /etc/\n[/]\na=1\n", "# path: /org/gnome/shell/extensions/../x/\n"):
            with self.assertRaises(ValueError):
                dfl.read_defaults_ini(bad)

    def test_refuses_climbing_sections(self):
        with self.assertRaises(ValueError):
            dfl.read_defaults_ini("# path: /org/gnome/shell/extensions/a/\n[../b]\nk=1\n")

    def test_sections_become_absolute(self):
        got = dfl.read_defaults_ini("# path: /org/gnome/shell/extensions/a/\n[/]\nk=1\n[f/x]\nn='y'\n")
        self.assertEqual(got, {"/org/gnome/shell/extensions/a/": {"k": "1"},
                               "/org/gnome/shell/extensions/a/f/x/": {"n": "'y'"}})


class Override(unittest.TestCase):
    def test_fixed_paths_only_and_unknown_keys_left_out(self):
        schemas = {"/org/gnome/shell/extensions/a/": ("org.a", {"k"})}
        defaults = {"/org/gnome/shell/extensions/a/": {"k": "1", "gone": "2"},
                    "/org/gnome/shell/extensions/a/f/x/": {"n": "'y'"}}
        override, skipped = ovr.build(defaults, schemas)
        self.assertEqual(override, {"org.a": {"k": "1"}})
        self.assertEqual(skipped, ["org.a gone"])
        self.assertEqual(ovr.fmt(override), "[org.a]\nk=1\n")


class FakeDconf:
    def __init__(self, fixed, existing=()):
        self.fixed, self.existing, self.loaded = set(fixed), set(existing), {}

    def fixed_paths(self):
        return self.fixed

    def is_empty(self, path):
        return path not in self.existing

    def load(self, path, body):
        self.loaded[path] = body


class Setup(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.dir = Path(self.t.name) / "mod"
        self.dir.mkdir()
        (self.dir / "defaults.ini").write_text(
            "# path: /org/gnome/shell/extensions/s/\n[/]\nk=1\n[folders/a]\nname='A'\n[folders/b]\nname='B'\n")
        (self.dir / "defaults").mkdir()
        (self.dir / "defaults/config.json").write_text('{"x": 1}\n')
        self.home = Path(self.t.name) / "config"
        os.environ["XDG_CONFIG_HOME"] = str(self.home)
        self.mod = {"dir": str(self.dir), "defaults": {
            "dconf": "defaults.ini", "files": [{"src": "defaults/config.json", "dest": "app/config.json"}]}}

    def tearDown(self):
        os.environ.pop("XDG_CONFIG_HOME", None)
        self.t.cleanup()

    def test_relocatable_only_where_empty(self):
        fake = FakeDconf(fixed={"/org/gnome/shell/extensions/s/"},
                         existing={"/org/gnome/shell/extensions/s/folders/b/"})
        loaded = dfl.apply_relocatable(self.mod, dconf=fake)
        self.assertEqual(loaded, ["/org/gnome/shell/extensions/s/folders/a/"])
        self.assertEqual(fake.loaded["/org/gnome/shell/extensions/s/folders/a/"], "[/]\nname='A'\n")

    def test_relocatable_fills_missing_keys_and_keeps_the_users(self):
        # Since Elite 0.2.0 a third-party extension's schema is out of the override's reach, so a
        # person who had some keys of their own still gets Dino's value for every other key.
        (self.dir / "defaults.ini").write_text(
            "# path: /org/gnome/shell/extensions/p/\n[/]\nsize=48\nposition='TOP'\nanimate=true\n")

        class KeyDconf(FakeDconf):
            def present_keys(self, path):
                return {"size"} if path == "/org/gnome/shell/extensions/p/" else set()

        fake = KeyDconf(fixed=(), existing={"/org/gnome/shell/extensions/p/"})
        self.assertEqual(dfl.apply_relocatable(self.mod, dconf=fake), ["/org/gnome/shell/extensions/p/"])
        body = fake.loaded["/org/gnome/shell/extensions/p/"]
        self.assertIn("position='TOP'", body)
        self.assertIn("animate=true", body)
        self.assertNotIn("size", body)

        class FullDconf(FakeDconf):
            def present_keys(self, path):
                return {"size", "position", "animate"}

        self.assertEqual(dfl.apply_relocatable(self.mod, dconf=FullDconf(fixed=())), [])

    def test_files_copied_once_never_over_the_users(self):
        self.assertEqual(dfl.install_files(self.mod), ["app/config.json"])
        dest = self.home / "app/config.json"
        self.assertEqual(json.loads(dest.read_text()), {"x": 1})
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        dest.write_text('{"mine": true}')
        self.assertEqual(dfl.install_files(self.mod), [])
        self.assertEqual(json.loads(dest.read_text()), {"mine": True})

    def test_files_refuse_paths_outside(self):
        for f in ({"src": "../../etc/passwd", "dest": "x"}, {"src": "defaults/config.json", "dest": "/tmp/x"},
                  {"src": "defaults/config.json", "dest": "../x"}):
            self.mod["defaults"]["files"] = [f]
            with self.assertRaises(ValueError):
                dfl.install_files(self.mod)

    def test_no_defaults_is_fine(self):
        self.assertEqual(dfl.apply_relocatable({"dir": str(self.dir)}, dconf=FakeDconf(())), [])
        self.assertEqual(dfl.install_files({"dir": str(self.dir)}), [])


if __name__ == "__main__":
    unittest.main()
