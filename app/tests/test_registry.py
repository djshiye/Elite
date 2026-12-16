import json

import pytest

from elite_app.registry import ManifestError, load_modules, parse_manifest

from .conftest import HERE

BASE = {"manifest_version": 1, "id": "demo", "name": "Demo", "summary": "s",
        "extension": {"uuid": "demo@example.org", "schemas": ["org.example.demo"], "prefs": True}}


def test_fixture_modules_load_in_order():
    mods, problems = load_modules([HERE / "fixtures/modules"])
    assert problems == []
    assert [m.id for m in mods] == ["fedora-glass", "dash-to-panel", "just-perfection", "spawn", "clipperino",
                                    "wheelguard", "extension-list", "deja-window", "trayicons", "soundmix"]
    wg = next(m for m in mods if m.id == "wheelguard")
    assert [t.type for t in wg.toggles] == ["extension", "systemd-user"]
    assert wg.settings.backend == "json" and wg.desktop_id == "io.github.djshiye.Wheelguard.desktop"
    dtp = next(m for m in mods if m.id == "dash-to-panel")
    assert dtp.settings.schema == "org.gnome.shell.extensions.dash-to-panel"
    assert "prefs-opened" in dtp.settings.hidden and dtp.has_extension_prefs


def test_registry_file(tmp_path):
    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps({"modules": [BASE]}))
    mods, problems = load_modules([reg])
    assert [m.id for m in mods] == ["demo"] and not problems


@pytest.mark.parametrize("patch", [
    {"id": "../etc"}, {"manifest_version": 2}, {"extension": {"uuid": "no-at-sign"}},
    {"service": {"unit": "evil; rm -rf ~"}}, {"app": {"desktop_id": "../../x"}},
    {"extension": {"uuid": "a@b", "schemas": ["bad schema"]}},
])
def test_bad_manifests_are_refused(patch):
    with pytest.raises(ManifestError):
        parse_manifest({**BASE, **patch}, "test", {})


def test_bad_manifest_is_skipped_not_fatal(tmp_path):
    (tmp_path / "good").mkdir()
    (tmp_path / "good/module.json").write_text(json.dumps(BASE))
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad/module.json").write_text("{not json")
    mods, problems = load_modules([tmp_path])
    assert [m.id for m in mods] == ["demo"] and len(problems) == 1


def test_json_settings_path_must_stay_in_home():
    pres = {"demo": {"json_settings": {"path": "/etc/passwd", "keys": []}}}
    with pytest.raises(ManifestError):
        parse_manifest(BASE, "test", pres)
    pres = {"demo": {"json_settings": {"path": "~/.config/../../etc/x", "keys": []}}}
    with pytest.raises(ManifestError):
        parse_manifest(BASE, "test", pres)


def test_schema_given_as_a_source_path():
    m = parse_manifest({**BASE, "extension": {"uuid": "a@b.c", "prefs": True,
                        "schemas": ["build/schemas/org.gnome.shell.extensions.spawn.gschema.xml"]}}, "t", {})
    assert m.settings.schema == "org.gnome.shell.extensions.spawn"


def test_integration_branch_manifests_parse():
    """The manifests the integration work ships (fedora-glass: extension + app + watcher service)."""
    fg = {"manifest_version": 1, "id": "fedora-glass", "name": "Fedora Glass", "summary": "s",
          "extension": {"uuid": "liquid-glass@djshiye.github.io", "schemas": [], "prefs": False, "installed_by": "app"},
          "app": {"desktop_id": "io.github.djshiye.LiquidGlass.desktop"},
          "service": {"unit": "liquid-glass-watch.service", "scope": "user"},
          "setup_command": ["/usr/bin/fedora-glass", "apply"]}
    m = parse_manifest(fg, "t")
    assert [t.target for t in m.toggles] == ["liquid-glass@djshiye.github.io", "liquid-glass-watch.service"]
    assert m.settings.backend == "json" and m.desktop_id == "io.github.djshiye.LiquidGlass.desktop"


def test_install_layout(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("app_install", HERE.parent / "install.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    files = mod.install(tmp_path, "/usr")
    root = tmp_path / "usr"
    assert (root / "share/elite/app/elite_app/application.py").is_file()
    assert (root / "share/elite/app/elite_app/data/presentation.json").is_file()
    assert (root / "share/applications/io.github.djshiye.Elite.desktop").is_file()
    assert (root / "bin/elite-app").stat().st_mode & 0o111
    assert not any("__pycache__" in str(f) or "/tests/" in str(f) for f in files)


def test_default_files_resolve_inside_the_module(tmp_path):
    d = {**BASE, "defaults": {"files": [{"src": "defaults/settings.json", "dest": "demo/settings.json"},
                                        {"src": "../../etc/passwd", "dest": "x.json"},
                                        {"src": "ok.json", "dest": "../outside.json"}]}}
    m = parse_manifest(d, "t", {}, tmp_path)
    assert m.default_files == ((str((tmp_path / "defaults/settings.json").resolve()), "demo/settings.json"),)
