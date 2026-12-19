import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from helpers import MODULES, REPO, load_registry  # noqa: F401  (sets up the environment first)

from elite import registry
from elite.registry import RegistryError, build_registry, check_module_files, validate_manifest

SHA = "0123456789abcdef0123456789abcdef01234567"


def manifest(mid="panel"):
    return json.loads((MODULES / mid / "module.json").read_text())


class ValidManifests(unittest.TestCase):
    def test_fixtures_are_valid_for_every_supported_gnome(self):
        for major in ("50", "51"):
            reg = build_registry(MODULES, major)
            self.assertEqual([m["id"] for m in reg["modules"]], ["glass", "mouse", "panel", "tray", "windows"])

    def test_sha256_commit_ids_are_accepted(self):
        m = manifest()
        m["upstream"]["ref"] = "f" * 64
        self.assertEqual(validate_manifest(m, dir_name="panel"), [])

    def test_vendoring_fields(self):
        m = manifest()
        m["upstream"].update(tag_pattern=r"^v(\d+)$", exclude=["screenshots/*", "**/*.png", ".github"],
                             license_file="COPYING", license_sha256="c" * 64, branch="main")
        self.assertEqual(validate_manifest(m, dir_name="panel"), [])
        t = manifest("tray")
        t["upstream"]["tag_pattern"] = r"^{major}\.\d+$"
        t["upstream"]["license_file"] = "COPYING"
        for var in t["upstream"]["variants"].values():
            var["license_sha256"] = "d" * 64
            var["exclude"] = ["docs/*"]
        self.assertEqual(validate_manifest(t, dir_name="tray"), [])
        reg = registry.resolve_variant(t, "51")
        self.assertEqual(reg["upstream"]["license_sha256"], "d" * 64)
        for bad, why in ((dict(exclude=["../x"]), "exclude"), (dict(exclude=["/etc/*"]), "exclude"),
                         (dict(license_file="/COPYING"), "license_file"), (dict(license_sha256="x"), "license_sha256"),
                         (dict(tag_pattern="v(("), "tag_pattern")):
            m = manifest()
            m["upstream"].update(bad)
            problems = validate_manifest(m, dir_name="panel")
            self.assertTrue(any(why in p for p in problems), (bad, problems))

    def test_icon_name_or_file(self):
        m = manifest()
        for icon in ("io.github.djshiye.Wheelguard", "view-app-grid-symbolic", "icon.svg", "icons/x.png"):
            m["icon"] = icon
            self.assertEqual(validate_manifest(m, dir_name="panel"), [], icon)
        for icon in ("/usr/share/icons/x.svg", "../x.svg", "a b", ""):
            m["icon"] = icon
            self.assertTrue(validate_manifest(m, dir_name="panel"), icon)


class InvalidManifests(unittest.TestCase):
    def check(self, mutate, expected, mid="panel"):
        m = manifest(mid)
        mutate(m)
        problems = validate_manifest(m, dir_name=mid)
        self.assertTrue(any(expected in p for p in problems), f"{expected!r} not in {problems}")

    def test_unknown_field(self):
        self.check(lambda m: m.update(run_this="rm -rf /"), "unknown field 'run_this'")

    def test_unknown_nested_field(self):
        self.check(lambda m: m["extension"].update(exec="x"), "unknown field extension.exec")

    def test_manifest_version(self):
        self.check(lambda m: m.update(manifest_version=2), "manifest_version must be 1")
        self.check(lambda m: m.update(manifest_version=True), "manifest_version must be 1")

    def test_id_must_match_folder(self):
        self.check(lambda m: m.update(id="other"), "must match its folder name")

    def test_bad_id(self):
        self.check(lambda m: m.update(id="Bad_Id"), "id must be")

    def test_missing_required(self):
        self.check(lambda m: m.pop("enabled_by_default"), "missing required field 'enabled_by_default'")

    def test_supported_gnome_required(self):
        self.check(lambda m: m.update(shell_versions=["49"]), "shell_versions must include a GNOME Elite supports")

    def test_module_for_one_gnome_only(self):
        """A module for GNOME 51 only (SoundMix) is valid, and only the GNOME 51 build carries it."""
        m = manifest()
        m["shell_versions"] = ["51"]
        self.assertEqual(validate_manifest(m, dir_name="panel"), [])
        t = manifest("tray")
        t["shell_versions"] = ["51"]
        del t["upstream"]["variants"]["50"]
        self.assertEqual(validate_manifest(t, dir_name="tray"), [])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "windows").mkdir()
            w = manifest("windows")
            w["shell_versions"] = ["51"]
            (root / "windows" / "module.json").write_text(json.dumps(w))
            self.assertEqual([x["id"] for x in build_registry(root, "51")["modules"]], ["windows"])
            self.assertEqual(build_registry(root, "50")["modules"], [])

    def test_setup_command_must_be_absolute_usr(self):
        self.check(lambda m: m.update(setup_command=["fedora-glass", "apply"]), "absolute path under /usr")
        self.check(lambda m: m.update(setup_command=["/home/x/run"]), "absolute path under /usr")
        self.check(lambda m: m.update(setup_command=["/usr/../tmp/x"]), "absolute path under /usr")
        self.check(lambda m: m.update(setup_command="/usr/bin/x apply"), "list of strings")

    def test_prefs_ui_needs_prefs(self):
        self.check(lambda m: m["extension"].update(prefs=False), "needs an extension with \"prefs\": true")

    def test_app_ui_needs_app(self):
        self.check(lambda m: m.update(settings_ui="app"), "settings_ui \"app\" needs an app")

    def test_only_user_services(self):
        def mutate(m):
            m["service"] = {"unit": "evil.service", "scope": "system"}
        self.check(mutate, "service.scope must be \"user\"")

    def test_cannot_replace_itself(self):
        self.check(lambda m: m["replaces"].append("panel@test.example"), "cannot replace its own extension")

    def test_dconf_defaults_need_schemas(self):
        self.check(lambda m: m["extension"].update(schemas=[]), "defaults.dconf needs an extension")

    def test_schemas_are_ids_not_paths(self):
        self.check(lambda m: m["extension"].update(schemas=["schemas/org.x.gschema.xml"]), "schema ids")

    def test_default_file_paths_stay_inside(self):
        self.check(lambda m: m["defaults"].update(files=[{"src": "a.json", "dest": "/etc/passwd"}]),
                   "dest must be a relative path", mid="panel")
        self.check(lambda m: m["defaults"].update(files=[{"src": "../../x", "dest": "a/b.json"}]),
                   "src must be a relative path", mid="panel")
        self.check(lambda m: m["defaults"].update(files=[{"src": "a", "dest": "x/../../.bashrc"}]),
                   "dest must be a relative path", mid="panel")

    def test_installed_by_app_needs_app_and_command(self):
        self.check(lambda m: m["extension"].update(installed_by="app"), "installed_by \"app\" needs")

    def test_variants_must_cover_supported_majors(self):
        self.check(lambda m: m["upstream"]["variants"].pop("51"), "no entry for GNOME 51", mid="tray")

    def test_variants_exclude_top_level_pin(self):
        self.check(lambda m: m["upstream"].update(ref=SHA), "must not be set together", mid="tray")

    def test_pin_needs_full_commit(self):
        self.check(lambda m: m["upstream"].update(ref="v74"), "full commit id")
        self.check(lambda m: m["upstream"].update(tree_sha256="abc"), "tree_sha256")

    def test_https_only(self):
        self.check(lambda m: m["upstream"].update(repo="http://example.org/x.git"), "upstream.repo must be an https")
        self.check(lambda m: m.update(homepage="git@github.com:x/y"), "homepage must be an https")

    def test_needs_a_part(self):
        def mutate(m):
            m.pop("extension")
            m.pop("defaults")
            m["settings_ui"] = "none"
            m["replaces"] = []
        self.check(mutate, "at least one of extension, app or service")


class Files(unittest.TestCase):
    def test_missing_and_escaping_files(self):
        with tempfile.TemporaryDirectory() as d:
            mod = Path(d) / "panel"
            mod.mkdir()
            outside = Path(d) / "secret.ini"
            outside.write_text("x")
            (mod / "defaults.ini").symlink_to(outside)
            m = manifest()
            problems = check_module_files(m, mod)
            self.assertTrue(any("points outside" in p for p in problems), problems)
            self.assertTrue(any("icon" in p and "does not exist" in p for p in problems), problems)


class Registry(unittest.TestCase):
    def test_variants_are_resolved_per_gnome(self):
        r50, r51 = load_registry("50"), load_registry("51")
        self.assertEqual(r50.get("tray").version, "50.2")
        self.assertEqual(r51.get("tray").version, "51.1")
        self.assertEqual(r51.get("tray").upstream["ref"], "1" * 40)
        self.assertEqual(r51.get("tray").upstream["variant"], "51")
        self.assertNotIn("variants", r51.get("tray").upstream)

    def test_typed_view(self):
        reg = load_registry()
        panel = reg.get("panel")
        self.assertEqual(panel.parts, ("extension",))
        self.assertEqual(panel.icon, panel.module_dir / "icon.svg")
        self.assertEqual(panel.defaults_dconf, panel.dir / "defaults.ini")
        self.assertEqual(panel.defaults, {"dconf": "defaults.ini"})
        self.assertEqual(reg.get("tray").icon_name, "user-available-symbolic")
        glass = reg.get("glass")
        self.assertEqual(glass.extension.installed_by, "app")
        self.assertEqual(glass.setup_command, ("/usr/bin/true", "apply"))
        self.assertEqual(glass.default_files[0].dest, "test-glass/settings.json")
        self.assertEqual(reg.by_uuid("mouse@test.example").id, "mouse")
        with self.assertRaises(KeyError):
            reg.get("nope")

    def test_installed_module_dirs(self):
        data = build_registry(MODULES, "51", module_dir_prefix=Path("/usr/share/elite/modules"))
        self.assertEqual(data["modules"][0]["module_dir"], "/usr/share/elite/modules/glass")

    def test_round_trip_and_load(self):
        data = build_registry(MODULES, "51")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "registry.json"
            path.write_text(json.dumps(data))
            reg = registry.load(path)
            self.assertEqual(reg.ids(), ["glass", "mouse", "panel", "tray", "windows"])
            os.environ["ELITE_REGISTRY"] = str(path)
            try:
                self.assertEqual(registry.load().source, str(path))
            finally:
                del os.environ["ELITE_REGISTRY"]
            self.assertEqual(registry.from_dict(reg.to_dict()).ids(), reg.ids())

    def test_damaged_registry_is_refused(self):
        data = build_registry(MODULES, "51")
        bad = copy.deepcopy(data)
        bad["modules"][0]["setup_command"] = ["/tmp/evil"]
        with self.assertRaises(RegistryError):
            registry.from_dict(bad)
        bad = copy.deepcopy(data)
        bad["registry_version"] = 9
        with self.assertRaises(RegistryError):
            registry.from_dict(bad)
        bad = copy.deepcopy(data)
        bad["modules"].append(copy.deepcopy(bad["modules"][0]))
        with self.assertRaisesRegex(RegistryError, "two modules have the id"):
            registry.from_dict(bad)

    def test_cross_checks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for mid in ("panel", "windows"):
                (root / mid).mkdir()
                (root / mid / "module.json").write_text((MODULES / mid / "module.json").read_text())
            (root / "panel" / "defaults.ini").write_text("[/]\n")
            (root / "panel" / "icon.svg").write_text("<svg/>")
            w = json.loads((root / "windows" / "module.json").read_text())
            w["extension"]["uuid"] = "panel@test.example"
            (root / "windows" / "module.json").write_text(json.dumps(w))
            with self.assertRaisesRegex(RegistryError, "use the same extension"):
                build_registry(root, "51")
            w["extension"]["uuid"] = "windows@test.example"
            w["replaces"] = ["panel@test.example"]
            (root / "windows" / "module.json").write_text(json.dumps(w))
            with self.assertRaisesRegex(RegistryError, "which is Elite's own module"):
                build_registry(root, "51")


class JsonSchema(unittest.TestCase):
    schema = json.loads((REPO / "schema" / "module.schema.json").read_text())

    def test_same_fields_as_the_validator(self):
        self.assertEqual(set(self.schema["properties"]), registry._TOP_KEYS)
        self.assertEqual(set(self.schema["properties"]["upstream"]["properties"]), registry._UPSTREAM_KEYS)
        self.assertEqual(set(self.schema["required"]), set(registry._REQUIRED_KEYS))

    def test_fixtures_validate_against_the_json_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is not installed")
        for mf in sorted(MODULES.glob("*/module.json")):
            jsonschema.validate(json.loads(mf.read_text()), self.schema)
        bad = manifest()
        bad["setup_command"] = ["relative"]
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(bad, self.schema)


if __name__ == "__main__":
    unittest.main()
