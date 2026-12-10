"""Updates: what's new for Elite and its modules, installed in one go."""

from __future__ import annotations

from gi.repository import Adw, Gdk, GLib, Gtk

from .widgets import tile


class UpdatesPage(Adw.NavigationPage):
    def __init__(self, window):
        super().__init__(title="Updates", tag="updates")
        self.window = window
        self.updater = window.updater
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.refresh_button = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Check again")
        self.refresh_button.connect("clicked", lambda *_: self.updater.check())
        header.pack_end(self.refresh_button)
        view.add_top_bar(header)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        view.set_content(self.stack)
        self.set_child(view)

        self.no_cli = Adw.StatusPage(
            icon_name="software-update-available-symbolic", title="Updates come with Elite",
            description="Install Elite from its package to get updates here. Each update is checked "
                        "and installed by your system's package manager.")
        self.stack.add_named(self.no_cli, "no-cli")

        busy_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, valign=Gtk.Align.CENTER)
        spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32)
        self.busy_label = Gtk.Label(label="Checking for updates…")
        self.busy_label.add_css_class("title-3")
        busy_box.append(spinner)
        busy_box.append(self.busy_label)
        self.stack.add_named(busy_box, "busy")

        self.page = Adw.PreferencesPage()
        self.stack.add_named(self.page, "report")
        self._groups = []

        self.updater.connect("notify::busy", lambda *_: self.refresh())
        self.refresh()

    def _clear(self):
        for g in self._groups:
            self.page.remove(g)
        self._groups = []

    def _add(self, g):
        self.page.add(g)
        self._groups.append(g)

    def refresh(self):
        up = self.updater
        self.refresh_button.set_sensitive(up.available and not up.busy)
        if not up.available:
            self.stack.set_visible_child_name("no-cli")
            return
        if up.busy or up.report is None:
            self.stack.set_visible_child_name("busy")
            return
        self._clear()
        r = up.report
        hero = Adw.PreferencesGroup()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=12, margin_bottom=6)
        icon = Gtk.Image.new_from_icon_name(
            "software-update-available-symbolic" if r.has_update else
            ("dialog-question-symbolic" if r.unknown else "emblem-ok-symbolic"))
        icon.set_pixel_size(64)
        icon.add_css_class("update-hero-icon")
        icon.add_css_class("accent" if r.has_update else ("dim-label" if r.unknown else "success"))
        title = Gtk.Label(label="An update is ready" if r.has_update else
                          ("Can't check for updates" if r.unknown and r.method == "file" else
                           "Updates come with your system" if r.unknown else "Elite is up to date"))
        title.add_css_class("title-1")
        when = up.checked_at.format("%H:%M") if up.checked_at else ""
        if r.has_update and r.bundle.available and r.bundle.available != "?":
            line = f"Elite {r.bundle.installed} → {r.bundle.available}"
        else:
            line = f"Elite {r.bundle.installed}" if r.bundle.installed else ""
        sub = Gtk.Label(label="  ·  ".join(b for b in (line, f"Checked at {when}" if when else "") if b))
        sub.add_css_class("dim-label")
        box.append(icon)
        box.append(title)
        box.append(sub)
        if r.unknown and r.message:
            msg = Gtk.Label(label=r.message, wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=60)
            msg.add_css_class("dim-label")
            box.append(msg)
        if r.has_update or (r.unknown and r.command):
            if r.command:
                cmd_box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, margin_top=12)
                lbl = Gtk.Label(label=r.command, selectable=True)
                lbl.add_css_class("monospace")
                lbl.add_css_class("command-label")
                copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copy")
                copy.add_css_class("flat")
                copy.connect("clicked", lambda *_: (Gdk.Display.get_default().get_clipboard().set(r.command),
                                                    self.window.toast("Copied. Paste it in a terminal to update.")))
                cmd_box.append(lbl)
                cmd_box.append(copy)
                note = Gtk.Label(label="Your system updates Elite with this command.", margin_top=4)
                note.add_css_class("caption")
                note.add_css_class("dim-label")
                box.append(cmd_box)
                box.append(note)
            else:
                btn = Gtk.Button(label="Update now", halign=Gtk.Align.CENTER, margin_top=12)
                btn.add_css_class("pill")
                btn.add_css_class("suggested-action")
                btn.connect("clicked", self._install)
                box.append(btn)
        hero.add(box)
        self._add(hero)

        by_id = {m.id: m for m in self.window.modules}
        pending = [u for u in r.pending if u.id in by_id]
        if pending:
            g = Adw.PreferencesGroup(title="What's new", description="These modules change in this update.")
            for u in pending:
                m = by_id[u.id]
                row = Adw.ActionRow(title=GLib.markup_escape_text(m.name),
                                    subtitle=GLib.markup_escape_text(u.notes or "Fixes and improvements"))
                row.add_prefix(tile(m, 32))
                ver = Gtk.Label(label=f"{u.installed} → {u.available}", valign=Gtk.Align.CENTER)
                ver.add_css_class("version-chip")
                ver.add_css_class("numeric")
                row.add_suffix(ver)
                g.add(row)
            self._add(g)

        current = [m for m in self.window.modules if m.id not in {u.id for u in pending}]
        if current:
            g = Adw.PreferencesGroup(title="Up to date" if pending else "Installed")
            for m in current:
                info = r.modules.get(m.id)
                version = (info.installed if info else "") or m.version
                row = Adw.ActionRow(title=GLib.markup_escape_text(m.name))
                row.add_prefix(tile(m, 32))
                v = Gtk.Label(label=version or "–", valign=Gtk.Align.CENTER)
                v.add_css_class("dim-label")
                v.add_css_class("numeric")
                row.add_suffix(v)
                g.add(row)
            self._add(g)
        self.stack.set_visible_child_name("report")

    def _install(self, *_):
        self.busy_label.set_label("Installing the update…")
        self.updater.install()
