"""Helpers the bridge tests share: extension schemas compiled into a temp folder, GLib's loop, and a computer's home
folder for the steps systemd runs."""

from __future__ import annotations

import configparser
import json
import subprocess
import sys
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


LAPTOP = "5f0c1a2b3c4d"


class Laptop:
    """Another computer that shares its setup: its file in the synced folder, with one entry for each change. started: when
    it did, in milliseconds; before every other one if you don't say."""

    def __init__(self, folder: Path, own_id: str = LAPTOP, name: str = "laptop", *, started: int = 1):
        from elite_app.bridge import samefolder, samesetup
        self.format, self.folder, self.id, self.name = samesetup, folder, own_id, name
        self.file, self.entries, self.group = folder / samefolder.file_name(own_id), {}, (started, own_id)
        if self.file.exists():
            doc = samesetup.parse(self.file.read_bytes())
            self.entries, self.group = doc["entries"], doc["group"]

    def says(self, mid: str, key: str, value, *, default: bool = False) -> None:
        t = max([int(time.time() * 1000), *(e["t"] + 1 for e in self.entries.values())])
        self.entries[mid, key] = self.format.entry(t, self.id, value, default)
        self.write()

    def write(self) -> None:
        doc = self.format.build(self.id, self.entries, group=self.group, computer=self.name, elite="0.4.0", at=int(time.time() * 1000))
        tmp = self.folder / ".sync.tmp"          # as a sync app does: under another name until it is whole
        tmp.write_text(json.dumps(doc))
        tmp.replace(self.file)

    def heard(self) -> dict:
        """What the other computers told this one: {(module id, key): value}."""
        docs = [self.format.parse(p.read_bytes()) for p in self.folder.glob("elite-*.json") if p != self.file]
        return {where: e["v"] for d in docs for where, e in d["entries"].items()}


class Home:
    """A home folder with GNOME's settings in a file, and Just Perfection and Fedora Glass installed: what
    `elite-app --<option>` sees when systemd runs it."""

    UUID = "just-perfection-desktop@just-perfection"
    JP = "org/gnome/shell/extensions/just-perfection"

    def __init__(self, path: Path):
        self.path, self.state = path, path / "state/elite"
        ext, schemas = path / "data/gnome-shell/extensions" / self.UUID, path / "schemas"
        (ext / "schemas").mkdir(parents=True)
        (ext / "metadata.json").write_text(json.dumps({"uuid": self.UUID, "version": 34, "shell-version": ["51"]}))
        for src in (VENDOR / "just-perfection").rglob("*.gschema.xml"):
            (ext / "schemas" / src.name).write_bytes(src.read_bytes())
        schemas.mkdir()
        for src in (Path(__file__).parent / "fixtures/gnome-schemas").glob("*.xml"):
            (schemas / src.name).write_bytes(src.read_bytes())
        keys = "".join(f'<key name="{k}" type="{t}"><default>{d}</default></key>' for k, t, d in (
            ("enabled-extensions", "as", "[]"), ("disabled-extensions", "as", "[]"), ("disable-user-extensions", "b", "false")))
        (schemas / "org.gnome.shell.gschema.xml").write_text(
            f'<schemalist><schema id="org.gnome.shell" path="/org/gnome/shell/">{keys}</schema></schemalist>')
        for d in (ext / "schemas", schemas):
            subprocess.run(["glib-compile-schemas", str(d)], check=True, capture_output=True)
        glass = path / "data/gnome-shell/extensions/liquid-glass@djshiye.github.io"
        glass.mkdir()
        (glass / "metadata.json").write_text(json.dumps({"uuid": glass.name, "version": 1, "shell-version": ["51"]}))
        (path / "data/applications").mkdir()
        (path / "data/applications/io.github.djshiye.LiquidGlass.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Fedora Glass\nExec=true\n")
        self.keyfile = path / "config/glib-2.0/settings/keyfile"
        self.keyfile.parent.mkdir(parents=True)
        self.set("org/gnome/shell", "enabled-extensions", f"['{self.UUID}']")

    def _keys(self) -> configparser.ConfigParser:
        keys = configparser.ConfigParser(interpolation=None)
        keys.read(self.keyfile)
        return keys

    def set(self, group: str, key: str, value) -> None:
        """value: as GLib writes it; None puts the setting back to its default."""
        keys = self._keys()
        if not keys.has_section(group):
            keys.add_section(group)
        if value is None:
            keys.remove_option(group, key)
        else:
            keys.set(group, key, str(value))
        with self.keyfile.open("w") as f:
            keys.write(f, space_around_delimiters=False)

    def get(self, group: str, key: str) -> str | None:
        return self._keys().get(group, key, fallback=None)

    def write_json(self, name: str, **values) -> None:
        path = self.path / "config" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values))

    def read_json(self, name: str) -> dict:
        return json.loads((self.path / "config" / name).read_text())

    def run(self, option: str, *, bus: str = "unix:path=/nonexistent", **env: str) -> subprocess.CompletedProcess:
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.path), "XDG_STATE_HOME": str(self.path / "state"),
               "XDG_CONFIG_HOME": str(self.path / "config"), "XDG_DATA_HOME": str(self.path / "data"),
               "GSETTINGS_BACKEND": "keyfile", "GSETTINGS_SCHEMA_DIR": str(self.path / "schemas"),
               "DBUS_SESSION_BUS_ADDRESS": bus, **env}
        code = (f"import sys; sys.path[:0] = [{str(ROOT / 'app')!r}, {str(ROOT / 'core')!r}]\n"
                "from elite_app.bridge import samefolder\nsamefolder.QUIET_S = 0\n"           # no sync app to wait for
                f"from elite_app.application import main\nrc = main(['elite-app', {option!r}])\n"
                "print('qt' if any(m.startswith('PySide6') for m in sys.modules) else 'no qt', rc)")
        return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
