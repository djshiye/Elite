"""SystemLook against fixture GNOME schemas, an in-memory settings backend and a temp config folder."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCHEMAS = HERE / "fixtures/gnome-schemas"

# Must be set before the first Gio.Settings or default schema source exists in this process.
_SCHEMA_TMP = Path(os.environ.get("TMPDIR", "/tmp")) / f"elite-gnome-schemas-{os.getpid()}"
_SCHEMA_TMP.mkdir(exist_ok=True)
for _f in SCHEMAS.glob("*.xml"):
    (_SCHEMA_TMP / _f.name).write_bytes(_f.read_bytes())
subprocess.run(["glib-compile-schemas", "--strict", str(_SCHEMA_TMP)], check=True, timeout=30)
os.environ["GSETTINGS_SCHEMA_DIR"] = str(_SCHEMA_TMP)
os.environ["GSETTINGS_BACKEND"] = "memory"

from gi.repository import Gio, GLib  # noqa: E402
from PySide6.QtCore import QCoreApplication, QUrl  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402

from elite_app.bridge.system import GLASS_UUID, SystemLook  # noqa: E402

IFACE, BG, SHELL = "org.gnome.desktop.interface", "org.gnome.desktop.background", "org.gnome.shell"


@pytest.fixture(scope="session", autouse=True)
def _app():
    app = QCoreApplication.instance() or QCoreApplication([])
    yield app
    import shutil

    shutil.rmtree(_SCHEMA_TMP, ignore_errors=True)


def spin(until=None, timeout=2.0):
    """Run GLib's loop until `until()` is true (or a short time passes when it is None)."""
    end = time.monotonic() + (timeout if until else 0.05)
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if until and until():
            return True
        time.sleep(0.002)
    return until() if until else True


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for sid in ("org.gnome.desktop.wm.preferences", IFACE, "org.gnome.desktop.a11y.interface", BG, SHELL):
        s = Gio.Settings.new(sid)
        for key in s.props.settings_schema.list_keys():
            s.reset(key)
    made = []

    def make(**kw):
        look = SystemLook(tmp_path, **kw)
        made.append(look)
        return look

    yield tmp_path, make
    for look in made:
        look.close()


def record(look):
    seen = []
    look.changed.connect(lambda name: seen.append((name, getattr(look, name))))
    return seen


def setting(sid, key, value):
    s = Gio.Settings.new(sid)
    if isinstance(value, bool):
        s.set_boolean(key, value)
    elif isinstance(value, float):
        s.set_double(key, value)
    elif isinstance(value, list):
        s.set_strv(key, value)
    else:
        s.set_string(key, value)


def glass_dir(root):
    d = root / "liquid-glass"
    d.mkdir(exist_ok=True)
    return d


def tokens(**kw):
    return json.dumps({"version": 1, "dark": True, "window": "#2c2f36c7", **kw})


def enable_glass():
    setting(SHELL, "enabled-extensions", [GLASS_UUID])


# ---- GNOME settings -------------------------------------------------------------------------------


def test_defaults(env):
    _, make = env
    look = make()
    assert (look.dark, look.accentName, look.buttonLayout, look.textScale) == (False, "blue", "appmenu:close", 1.0)
    assert (look.reduceMotion, look.highContrast, look.fedoraGlass, look.glass) == (False, False, False, False)
    assert look.glassTokens is None


@pytest.mark.parametrize(
    ("sid", "key", "value", "prop", "expected"),
    [
        ("org.gnome.desktop.wm.preferences", "button-layout", "close,minimize,maximize:", "buttonLayout", "close,minimize,maximize:"),
        (IFACE, "color-scheme", "prefer-dark", "dark", True),
        (IFACE, "accent-color", "purple", "accentName", "purple"),
        (IFACE, "text-scaling-factor", 1.5, "textScale", 1.5),
        (IFACE, "text-scaling-factor", 9.0, "textScale", 3.0),
        (IFACE, "text-scaling-factor", 0.1, "textScale", 0.5),
        (IFACE, "enable-animations", False, "reduceMotion", True),
        ("org.gnome.desktop.a11y.interface", "high-contrast", True, "highContrast", True),
        (BG, "picture-options", "centered", "wallpaperOptions", "centered"),
        (BG, "primary-color", "#112233", "wallpaperColor", "#112233"),
        (BG, "secondary-color", "#445566", "wallpaperColor2", "#445566"),
        (BG, "color-shading-type", "vertical", "wallpaperShading", "vertical"),
        (SHELL, "enabled-extensions", [GLASS_UUID], "fedoraGlass", True),
    ],
)
def test_live_change(env, sid, key, value, prop, expected):
    _, make = env
    look = make()
    seen = record(look)
    setting(sid, key, value)
    assert spin(lambda: any(n == prop for n, _ in seen))
    assert (prop, expected) in seen


def test_only_emits_on_real_change(env):
    _, make = env
    look = make()
    seen = record(look)
    setting(IFACE, "accent-color", "blue")  # same as now
    setting(IFACE, "color-scheme", "prefer-light")  # still not dark
    spin()
    assert seen == []


def test_missing_schema_is_skipped_with_a_note(env, monkeypatch):
    _, make = env
    real = Gio.SettingsSchemaSource.get_default().lookup

    class Fake:
        def lookup(self, sid, recursive):
            return None if sid == "org.gnome.shell" else real(sid, recursive)

    monkeypatch.setattr(Gio.SettingsSchemaSource, "get_default", staticmethod(lambda: Fake()))
    look = make()
    assert any("org.gnome.shell" in n for n in look.notes)
    assert look.fedoraGlass is False


# ---- Fedora Glass ---------------------------------------------------------------------------------


def test_fedora_glass_on_and_off(env):
    root, make = env
    look = make()
    seen = record(look)
    enable_glass()
    assert spin(lambda: look.fedoraGlass)
    assert look.glass is True  # no settings.json: Fedora Glass's default
    setting(SHELL, "enabled-extensions", [])
    assert spin(lambda: not look.fedoraGlass)
    assert look.glass is False
    assert [n for n, _ in seen if n in ("fedoraGlass", "glass")] == ["fedoraGlass", "glass", "fedoraGlass", "glass"]


def test_blur_app_windows_false_means_no_glass(env):
    root, make = env
    (glass_dir(root) / "settings.json").write_text('{"blur_app_windows": false}')
    enable_glass()
    look = make()
    assert look.fedoraGlass is True
    assert look.glass is False


@pytest.mark.parametrize("content", ["{", "[]", '{"blur_app_windows": "no"}', "{}"])
def test_settings_json_unusable_means_glass_on(env, content):
    root, make = env
    (glass_dir(root) / "settings.json").write_text(content)
    enable_glass()
    assert make().glass is True


def test_settings_json_fifo_refused(env):
    root, make = env
    os.mkfifo(glass_dir(root) / "settings.json")
    enable_glass()
    t = time.monotonic()
    look = make()
    assert time.monotonic() - t < 1 and look.glass is True
    assert any("ordinary file" in n for n in look.notes)


# ---- tokens ---------------------------------------------------------------------------------------


def test_per_scheme_file_picked(env):
    root, make = env
    d = glass_dir(root)
    (d / "tokens-dark.json").write_text(tokens(window="#000000ff"))
    (d / "tokens-light.json").write_text(tokens(window="#ffffffff", dark=False))
    enable_glass()
    look = make()
    assert look.glassTokens["window"] == "#ffffffff"
    seen = record(look)
    setting(IFACE, "color-scheme", "prefer-dark")
    assert spin(lambda: look.glassTokens and look.glassTokens["window"] == "#000000ff")
    assert ("glassTokens", look.glassTokens) in seen


def test_no_tokens_without_fedora_glass(env):
    root, make = env
    (glass_dir(root) / "tokens-light.json").write_text(tokens(dark=False))
    assert make().glassTokens is None


def test_fallback_to_tokens_json_when_scheme_matches(env):
    root, make = env
    (glass_dir(root) / "tokens.json").write_text(tokens(dark=False, window="#abcdef12"))
    enable_glass()
    assert make().glassTokens["window"] == "#abcdef12"


def test_fallback_refused_when_scheme_differs(env):
    root, make = env
    (glass_dir(root) / "tokens.json").write_text(tokens(dark=True))
    enable_glass()
    assert make().glassTokens is None


def test_bad_per_scheme_file_does_not_fall_back(env):
    root, make = env
    d = glass_dir(root)
    (d / "tokens-light.json").write_text("{")
    (d / "tokens.json").write_text(tokens(dark=False))
    enable_glass()
    look = make()
    assert look.glassTokens is None
    assert any("valid JSON" in n for n in look.notes)


@pytest.mark.parametrize("version", [2, "1", True, None])
def test_wrong_version(env, version):
    root, make = env
    (glass_dir(root) / "tokens-light.json").write_text(json.dumps({"version": version, "dark": False, "window": "#00000000"}))
    enable_glass()
    look = make()
    assert look.glassTokens is None
    assert any("version" in n for n in look.notes)


def test_oversized_file(env):
    root, make = env
    (glass_dir(root) / "tokens-light.json").write_text(tokens(dark=False, pad="x" * 300_000))
    enable_glass()
    look = make()
    assert look.glassTokens is None
    assert any("larger" in n for n in look.notes)


def test_fifo_and_symlink_to_fifo_refused(env):
    root, make = env
    d = glass_dir(root)
    os.mkfifo(d / "fifo")
    os.symlink(d / "fifo", d / "tokens-light.json")
    enable_glass()
    t = time.monotonic()
    look = make()
    assert time.monotonic() - t < 1
    assert look.glassTokens is None
    assert any("ordinary file" in n for n in look.notes)
    (d / "tokens-light.json").unlink()
    os.mkfifo(d / "tokens-light.json")
    look.close()
    assert make().glassTokens is None


@pytest.mark.parametrize("content", ["{not json", "[1, 2]", '"text"', ""])
def test_malformed_json(env, content):
    root, make = env
    (glass_dir(root) / "tokens-light.json").write_text(content)
    enable_glass()
    assert make().glassTokens is None


def test_types_ranges_and_unknown_keys(env):
    root, make = env
    body = {
        "version": 1, "dark": False, "frost": 7, "radius": -3, "radius_small": 12.5, "panel_blur": 999,
        "blur_radius": float("inf"), "window_radius": "12", "menu_radius": True,
        "window": "#2c2f36c7", "chrome": "#2c2f36", "view": 12, "card": "#GGGGGGGG", "fg": "#FFFFFFFF",
        "blur_app_windows": 1, "parts": {"panel": {"frost": 1}}, "unknown": "#00000000", "accent": {"a": 1},
    }
    (glass_dir(root) / "tokens-light.json").write_text(json.dumps(body))  # json.dumps writes Infinity
    enable_glass()
    got = make().glassTokens
    assert got == {"dark": False, "frost": 1, "radius": 0, "radius_small": 12.5, "panel_blur": 200,
                   "window": "#2c2f36c7", "fg": "#FFFFFFFF"}


def test_live_reload_after_rewrite(env):
    root, make = env
    d = glass_dir(root)
    (d / "tokens-light.json").write_text(tokens(dark=False, window="#11111111"))
    enable_glass()
    look = make()
    seen = record(look)
    tmp = d / "tmp"
    tmp.write_text(tokens(dark=False, window="#22222222"))
    tmp.replace(d / "tokens-light.json")  # an atomic rewrite, as Fedora Glass does
    assert spin(lambda: look.glassTokens["window"] == "#22222222")
    assert ("glassTokens", look.glassTokens) in seen


def test_live_reload_when_folder_appears_later(env):
    root, make = env
    enable_glass()
    look = make()
    assert look.glassTokens is None
    d = glass_dir(root)
    (d / "tokens-light.json").write_text(tokens(dark=False))
    assert spin(lambda: look.glassTokens is not None)
    (d / "settings.json").write_text('{"blur_app_windows": false}')
    assert spin(lambda: look.glass is False)


# ---- wallpaper ------------------------------------------------------------------------------------


def uri(path):
    return Path(path).as_uri()


def png(path):
    img = QImage(2, 2, QImage.Format.Format_RGB32)
    img.fill(0x336699)
    assert img.save(str(path), "PNG")
    return path


def test_valid_png_accepted(env):
    root, make = env
    p = png(root / "w.PNG")
    setting(BG, "picture-uri", uri(p))
    look = make()
    assert look.wallpaper == QUrl.fromLocalFile(str(p))
    p2 = png(root / "w2.png")
    setting(BG, "picture-uri", uri(p2))
    assert spin(lambda: look.wallpaper == QUrl.fromLocalFile(str(p2)))


def test_wallpaper_fifo_and_symlink_to_fifo_refused(env):
    root, make = env
    os.mkfifo(root / "pipe.png")
    os.symlink(root / "pipe.png", root / "link.png")
    for name in ("pipe.png", "link.png"):
        setting(BG, "picture-uri", uri(root / name))
        look = make()
        assert look.wallpaper == QUrl(), name
        assert look.notes
        look.close()


@pytest.mark.parametrize("value", ["http://example.com/a.png", "https://example.com/a.jpg", "file:///tmp/x/a.svg", "/tmp/a.png", ""])
def test_wallpaper_bad_uri_refused(env, value):
    _, make = env
    setting(BG, "picture-uri", value)
    assert make().wallpaper == QUrl()


def test_svg_that_exists_is_refused(env):
    root, make = env
    (root / "a.svg").write_text("<svg/>")
    setting(BG, "picture-uri", uri(root / "a.svg"))
    assert make().wallpaper == QUrl()


def test_missing_file_refused(env):
    root, make = env
    setting(BG, "picture-uri", uri(root / "nope.png"))
    assert make().wallpaper == QUrl()


def test_directory_named_png_refused(env):
    root, make = env
    (root / "dir.png").mkdir()
    setting(BG, "picture-uri", uri(root / "dir.png"))
    assert make().wallpaper == QUrl()


def test_picture_options_none_gives_empty_url(env):
    root, make = env
    setting(BG, "picture-uri", uri(png(root / "w.png")))
    look = make()
    assert look.wallpaper != QUrl()
    setting(BG, "picture-options", "none")
    assert spin(lambda: look.wallpaper == QUrl())
    assert look.wallpaperOptions == "none"


def test_dark_uses_dark_uri_with_fallback(env):
    root, make = env
    light, dark = png(root / "light.png"), png(root / "dark.jpg")
    setting(BG, "picture-uri", uri(light))
    setting(BG, "picture-uri-dark", uri(dark))
    look = make()
    assert look.wallpaper == QUrl.fromLocalFile(str(light))
    setting(IFACE, "color-scheme", "prefer-dark")
    assert spin(lambda: look.wallpaper == QUrl.fromLocalFile(str(dark)))
    setting(BG, "picture-uri-dark", "")
    assert spin(lambda: look.wallpaper == QUrl.fromLocalFile(str(light)))
    setting(IFACE, "color-scheme", "default")
    setting(BG, "picture-uri-dark", uri(dark))
    assert spin(lambda: look.wallpaper == QUrl.fromLocalFile(str(light)))


def test_wallpaper_other_keys_validated(env):
    _, make = env
    setting(BG, "primary-color", "red")
    setting(BG, "secondary-color", "#12345")
    look = make()
    assert (look.wallpaperColor, look.wallpaperColor2) == ("#023c88", "#5789ca")
    assert look.wallpaperOptions == "zoom" and look.wallpaperShading == "solid"
