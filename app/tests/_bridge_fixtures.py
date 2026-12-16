"""Helpers the bridge tests share: extension schemas compiled into a temp folder, and GLib's loop."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from gi.repository import GLib

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor"
MODULES = ROOT / "modules"

# The vendored extensions' schemas (Extension List's is a template its build fills in).
VENDOR_SCHEMAS = (
    "dash-to-panel/schemas/org.gnome.shell.extensions.dash-to-panel.gschema.xml",
    "trayicons/trayicons@djshiye.github.io/schemas/org.gnome.shell.extensions.trayicons.gschema.xml",
    "spawn/schemas/org.gnome.shell.extensions.spawn.gschema.xml",
    "clipperino/extension/schemas/org.gnome.shell.extensions.clipperino.gschema.xml",
    "soundmix/extension/soundmix@djshiye.github.io/schemas/org.gnome.shell.extensions.soundmix.gschema.xml",
    "just-perfection/src/schemas/org.gnome.shell.extensions.just-perfection.gschema.xml",
    "deja-window/src/schemas/org.gnome.shell.extensions.deja-window.gschema.xml",
)
EXTENSION_LIST = "extension-list/50/res/schema/schemas.gschema.xml.in"


def compile_schemas(dest: Path, extra: dict[str, str] | None = None) -> Path:
    """Copy the vendored schemas (and any extra ones, name -> XML) into dest and compile them."""
    for rel in VENDOR_SCHEMAS:
        src = VENDOR / rel
        if src.is_file():
            (dest / src.name).write_bytes(src.read_bytes())
    tmpl = VENDOR / EXTENSION_LIST
    if tmpl.is_file():
        xml = (tmpl.read_text(encoding="utf-8")
               .replace("@rdnn@", "org.gnome.shell.extensions.extension-list")
               .replace("@path@", "/org/gnome/shell/extensions/extension-list/")
               .replace("@gettext@", "extension-list"))
        (dest / "org.gnome.shell.extensions.extension-list.gschema.xml").write_text(xml, encoding="utf-8")
    for name, xml in (extra or {}).items():
        (dest / name).write_text(xml, encoding="utf-8")
    subprocess.run(["glib-compile-schemas", str(dest)], check=True, timeout=60)
    return dest


def spin(until=None, timeout: float = 3.0) -> bool:
    """Run GLib's main loop (Qt's own on Linux) until until() is true, or briefly when it is None."""
    end = time.monotonic() + (timeout if until else 0.05)
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if until is not None and until():
            return True
        time.sleep(0.002)
    return bool(until()) if until is not None else True


def gui_app():
    """The process's QGuiApplication, made off screen when there is none yet."""
    import pytest
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QGuiApplication

    app = QCoreApplication.instance()
    if app is None:
        app = QGuiApplication(["elite-tests", "-platform", "offscreen"])
    if not isinstance(app, QGuiApplication):
        pytest.skip("a Qt application without graphics already runs in this process")
    return app


def qspin(until=None, timeout: float = 3.0) -> bool:
    """Like spin(), and Qt's own events too (images load on Qt's threads and report back)."""
    from PySide6.QtCore import QCoreApplication

    end = time.monotonic() + (timeout if until else 0.05)
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        while ctx.iteration(False):
            pass
        if until is not None and until():
            return True
        time.sleep(0.005)
    return bool(until()) if until is not None else True


def reset_schemas(dest: Path) -> None:
    """Every key of every schema compiled in dest back to its default (the in-memory backend keeps
    values for the whole test run)."""
    from gi.repository import Gio

    src = Gio.SettingsSchemaSource.new_from_directory(str(dest), Gio.SettingsSchemaSource.get_default(), False)
    ids, _relocatable = src.list_schemas(False)
    for sid in ids:
        schema = src.lookup(sid, False)
        if schema is None or not schema.get_path():
            continue
        s = Gio.Settings.new_full(schema, None, None)
        for k in schema.list_keys():
            s.reset(k)
