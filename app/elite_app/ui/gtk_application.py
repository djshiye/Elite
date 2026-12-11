"""Today's GTK app (ELITE_UI=gtk), kept only until the Qt Quick app reaches parity."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import APP_ID, __version__  # noqa: E402
from ..backends.select import demo_backends, real_backends  # noqa: E402
from ..registry import DATA_DIR  # noqa: E402

HERE = Path(__file__).resolve().parent.parent


class EliteApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        GLib.set_application_name("Elite")
        self.window = None
        self._add_action("about", self._about)
        self._add_action("quit", lambda *_: self.quit(), ["<primary>q"])
        self._add_action("check-updates", self._check_updates)
        self.set_accels_for_action("win.close", ["<primary>w"])

    def _add_action(self, name, cb, accels=None):
        a = Gio.SimpleAction.new(name, None)
        a.connect("activate", cb)
        self.add_action(a)
        if accels:
            self.set_accels_for_action(f"app.{name}", accels)

    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        theme = Gtk.IconTheme.get_for_display(display)
        theme.add_search_path(str(DATA_DIR / "icons"))
        css = Gtk.CssProvider()
        css.load_from_path(str(HERE / "style.css"))
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        if self.window is None:
            from .window import EliteWindow
            if os.environ.get("ELITE_DEMO") == "1":
                shell, updater, modules, problems = demo_backends()
            else:
                shell, updater, modules, problems = real_backends()
            self.window = EliteWindow(self, modules, shell, updater, problems)
            if not modules:
                self.window.toast("No Elite modules were found. Reinstall Elite to bring them back.")
            if updater.available:
                updater.check()
        self.window.present()

    def _check_updates(self, *_):
        if self.window:
            self.window.show_page("updates")
            self.window.updater.check()

    def _about(self, *_):
        about = Adw.AboutDialog(
            application_name="Elite", application_icon=APP_ID, version=__version__,
            developer_name="Dino", website="https://github.com/djshiye/Elite",
            issue_url="https://github.com/djshiye/Elite/issues", license_type=Gtk.License.APACHE_2_0,
            comments="Your GNOME desktop setup, in one app: Fedora Glass, Dash to Panel, Just Perfection, "
                     "Spawn, Clipperino, Wheelguard, Extension List, Deja Window and Tray Icons.")
        about.present(self.window)


def main(argv=None) -> int:
    return EliteApplication().run(argv if argv is not None else sys.argv)
