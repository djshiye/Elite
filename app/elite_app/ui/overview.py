"""The home page: how the desktop stands at a glance, and every module as a card."""

from __future__ import annotations

from gi.repository import Adw, GLib, Gtk

from .widgets import StatusPill, tile


class StatCard(Gtk.Box):
    def __init__(self, icon: str, css: str):
        super().__init__(spacing=14, hexpand=True)
        self.add_css_class("card")
        self.add_css_class("stat-card")
        badge = Gtk.Box(valign=Gtk.Align.CENTER, hexpand=False)
        badge.add_css_class("stat-icon")
        badge.add_css_class(css)
        img = Gtk.Image.new_from_icon_name(icon)
        img.set_hexpand(True)
        badge.append(img)
        badge.set_size_request(40, 40)
        self.append(badge)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, spacing=2, hexpand=True)
        self.value = Gtk.Label(xalign=0)
        self.value.add_css_class("stat-value")
        self.label = Gtk.Label(xalign=0, wrap=True)
        self.label.add_css_class("caption")
        self.label.add_css_class("dim-label")
        col.append(self.value)
        col.append(self.label)
        self.append(col)

    def set(self, value: str, label: str):
        self.value.set_label(value)
        self.label.set_label(label)


class ModuleCard(Gtk.Button):
    def __init__(self, window, module):
        super().__init__()
        self.window, self.module = window, module
        self.add_css_class("card")
        self.add_css_class("module-card")
        self.set_tooltip_text(f"Open {module.name}")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        top = Gtk.Box(spacing=12)
        top.append(tile(module, 44))
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True, spacing=2)
        name = Gtk.Label(label=module.name, xalign=0, ellipsize=3)
        name.add_css_class("heading")
        self.pill = StatusPill()
        self.pill.set_halign(Gtk.Align.START)
        names.append(name)
        names.append(self.pill)
        top.append(names)
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch.update_property([Gtk.AccessibleProperty.LABEL], [f"Turn {module.name} on or off"])
        self.switch.connect("state-set", self._on_switch)
        self._syncing = False
        if module.toggles:
            top.append(self.switch)
        summary = Gtk.Label(label=module.summary, xalign=0, yalign=0, wrap=True, lines=2, ellipsize=3)
        summary.set_max_width_chars(30)
        summary.add_css_class("dim-label")
        summary.add_css_class("card-summary")
        box.append(top)
        box.append(summary)
        self.set_child(box)
        self.connect("clicked", lambda *_: window.show_module(module.id))

    def refresh(self, status):
        self._syncing = True
        self.switch.set_active(status.on)
        self.switch.set_state(status.on)
        self._syncing = False
        self.switch.set_sensitive(status.installed and status.state != "outdated")
        self.pill.set_state(status.state)

    def _on_switch(self, _sw, on):
        if not self._syncing:
            self.window.set_module_enabled(self.module, on)
        return False


class OverviewPage(Adw.NavigationPage):
    def __init__(self, window):
        super().__init__(title="Overview", tag="overview")
        self.window = window
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        self.banner = Adw.Banner(revealed=False, button_label="See updates")
        self.banner.connect("button-clicked", lambda *_: window.show_page("updates"))
        view.add_top_bar(self.banner)
        # Said once: the extensions someone already had are now Elite's, with their settings kept.
        self.takeover_banner = Adw.Banner(revealed=False, button_label="Details", use_markup=False)
        self.takeover_banner.connect("button-clicked", lambda *_: window.show_takeover())
        view.add_top_bar(self.takeover_banner)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=18, margin_bottom=36,
                        margin_start=24, margin_end=24)
        hello = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.greeting = Gtk.Label(xalign=0)
        self.greeting.add_css_class("title-1")
        sub = Gtk.Label(label="Every part of your desktop, in one place. Changes apply right away.", xalign=0, wrap=True)
        sub.add_css_class("dim-label")
        hello.append(self.greeting)
        hello.append(sub)
        outer.append(hello)

        # Once, on Arch: the switch from the fedora-glass package may have turned the glass login screen off.
        from .loginglass import LoginGlassCard
        glass = next((m for m in window.modules if m.id == "fedora-glass"), None)
        if glass is not None:
            icon = tile(glass, 44)
        else:
            icon = Gtk.Box(valign=Gtk.Align.START)
            icon.add_css_class("stat-icon")
            icon.add_css_class("stat-blue")
            icon.set_size_request(44, 44)
            img = Gtk.Image.new_from_icon_name("system-lock-screen-symbolic")
            img.set_hexpand(True)
            icon.append(img)
        icon.set_valign(Gtk.Align.START)
        self.login_glass = LoginGlassCard(window, icon)
        outer.append(self.login_glass)

        stats = Gtk.Box(spacing=12, homogeneous=True)
        self.stat_on = StatCard("emblem-ok-symbolic", "stat-green")
        self.stat_updates = StatCard("software-update-available-symbolic", "stat-blue")
        self.stat_changed = StatCard("document-edit-symbolic", "stat-purple")
        for s in (self.stat_on, self.stat_updates, self.stat_changed):
            stats.append(s)
        self.stats = stats
        outer.append(stats)

        head = Gtk.Label(label="Modules", xalign=0)
        head.add_css_class("heading")
        outer.append(head)
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                column_spacing=12, row_spacing=12, min_children_per_line=1,
                                max_children_per_line=3)
        self.cards: dict[str, ModuleCard] = {}
        for m in window.modules:
            card = ModuleCard(window, m)
            self.cards[m.id] = card
            child = Gtk.FlowBoxChild(child=card, focusable=False)
            self.flow.append(child)
        outer.append(self.flow)

        clamp = Adw.Clamp(maximum_size=1000, tightening_threshold=700, child=outer)
        view.set_content(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.set_child(view)
        self._set_greeting()

    def _set_greeting(self):
        h = GLib.DateTime.new_now_local().get_hour()
        part = "morning" if 5 <= h < 12 else ("afternoon" if h < 18 else "evening")
        self.greeting.set_label(f"Good {part}")

    def set_narrow(self, narrow: bool):
        self.stats.set_orientation(Gtk.Orientation.VERTICAL if narrow else Gtk.Orientation.HORIZONTAL)

    def refresh(self):
        w = self.window
        taken = w.takeover_unseen()
        if taken:
            from .takeover import summary
            self.takeover_banner.set_title(summary(taken))
        self.takeover_banner.set_revealed(bool(taken))
        n_on = sum(1 for m in w.modules if w.statuses.get(m.id) and w.statuses[m.id].on)
        self.stat_on.set(f"{n_on} of {len(w.modules)}", "modules are on")
        for m in w.modules:
            if m.id in w.statuses:
                self.cards[m.id].refresh(w.statuses[m.id])
        changed = w.changed_count()
        self.stat_changed.set(str(changed) if changed is not None else "–",
                              "settings changed since setup" if changed != 1 else "setting changed since setup")
        up = w.updater
        if not up.available:
            self.stat_updates.set("–", "updates are checked by the elite command")
            self.banner.set_revealed(False)
        elif up.report is None:
            self.stat_updates.set("…", "checking for updates")
        elif up.report.unknown and not up.report.has_update and up.report.method == "file":
            self.stat_updates.set("Manual", "installed from a package file")
            self.banner.set_revealed(False)
        elif up.report.unknown and not up.report.has_update:
            self.stat_updates.set("System", "updates come with your system updates")
            self.banner.set_revealed(False)
        elif up.report.has_update:
            n = max(len(up.report.pending), 1)
            self.stat_updates.set(str(n), "update ready" if n == 1 else "updates ready")
            self.banner.set_title("An Elite update is ready to install.")
            self.banner.set_revealed(True)
        else:
            self.stat_updates.set("Up to date", "everything is current")
            self.banner.set_revealed(False)
