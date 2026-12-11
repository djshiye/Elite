#!/usr/bin/env python3
"""Render the app in demo mode and save PNG screenshots of its main pages.

    ELITE_SCHEMA_DIR=<dir with gschemas.compiled> xvfb-run -a python3 tools/gtk_screenshot.py OUT_DIR

Runs the real UI on stand-in backends (see elite_app/demo.py); nothing on the desktop
changes. Pass --dark for the dark style.
"""

import os
import sys
from pathlib import Path

os.environ["ELITE_DEMO"] = "1"
os.environ.setdefault("GSK_RENDERER", "cairo")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Graphene, Gtk  # noqa: E402

from elite_app.ui.gtk_application import EliteApplication  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "screenshots")
DARK = "--dark" in sys.argv
SUFFIX = "-dark" if DARK else ""


def snap(win, name):
    w, h = win.get_width(), win.get_height()
    paintable = Gtk.WidgetPaintable.new(win)
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, w, h)
    node = snapshot.to_node()
    if node is None:
        print("nothing to render for", name)
        return
    renderer = win.get_renderer()
    rect = Graphene.Rect().init(0, 0, w, h)
    texture = renderer.render_texture(node, rect)
    OUT.mkdir(parents=True, exist_ok=True)
    texture.save_to_png(str(OUT / f"{name}{SUFFIX}.png"))
    print("saved", OUT / f"{name}{SUFFIX}.png")


def main():
    app = EliteApplication()
    steps = []

    def on_activate(_app):
        if DARK:
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        win = app.window
        win.set_default_size(1180, 800)
        # A few settings changed since setup, so the overview and reset rows show it.
        st = win.store_for(next(m for m in win.modules if m.id == "dash-to-panel"))
        if st.available:
            st.set("panel-size", 44)
            st.set("trans-use-custom-opacity", True)
        st = win.store_for(next(m for m in win.modules if m.id == "spawn"))
        if st.available:
            st.set("show-user-avatar", False)

        def go(tag):
            return lambda: win.show_page(tag)

        def search(text):
            def f():
                page = win.module_pages["dash-to-panel"]
                page.search_button.set_active(True)
                page.search.set_text(text)
            return f

        def narrow():
            win.set_default_size(400, 820)

        def wide():
            win.set_default_size(1180, 800)

        steps.extend([
            (go("overview"), "overview"),
            (go("dash-to-panel"), "module-dash-to-panel"),
            (search("transparen"), "module-search"),
            (go("fedora-glass"), "module-fedora-glass"),
            (go("wheelguard"), "module-wheelguard"),
            (go("trayicons"), "module-trayicons"),
            (go("updates"), "updates"),
            (lambda: (narrow(), win.show_page("overview")), "narrow-overview"),
            (lambda: (narrow(), win.show_page("spawn")), "narrow-module"),
            (wide, None),
        ])
        GLib.timeout_add(1200, run_next)

    def run_next():
        win = app.window
        if not steps:
            app.quit()
            return False
        action, name = steps.pop(0)
        action()

        def take():
            if name:
                snap(win, name)
            GLib.timeout_add(150, run_next)
            return False

        GLib.timeout_add(900, take)
        return False

    app.connect_after("activate", on_activate)
    app.run([])


if __name__ == "__main__":
    main()
