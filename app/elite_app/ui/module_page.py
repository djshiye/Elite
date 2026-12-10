"""One module: its switch, its status, and every one of its settings, natively."""

from __future__ import annotations

from gi.repository import Adw, Gio, GLib, GObject, Gtk

from .rows import SettingRow
from .widgets import StatusPill, tile


class ModulePage(Adw.NavigationPage):
    def __init__(self, window, module):
        super().__init__(title=module.name, tag=module.id)
        self.window, self.module = window, module
        self.shell = window.shell
        self.store = None
        self.rows: list[SettingRow] = []
        self.groups: list[tuple[Adw.PreferencesGroup, list[SettingRow]]] = []
        self._built = False
        self._syncing = False

        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.search_button = Gtk.ToggleButton(icon_name="system-search-symbolic", tooltip_text="Search settings")
        header.pack_end(self.search_button)
        view.add_top_bar(header)

        self.search_bar = Gtk.SearchBar(show_close_button=False)
        self.search = Gtk.SearchEntry(placeholder_text=f"Search {module.name} settings", hexpand=True)
        clamp_s = Adw.Clamp(maximum_size=520, child=self.search)
        self.search_bar.set_child(clamp_s)
        self.search_bar.connect_entry(self.search)
        self.search_button.bind_property("active", self.search_bar, "search-mode-enabled",
                                         GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        self.search.connect("search-changed", self._on_search)
        view.add_top_bar(self.search_bar)

        self.banner = Adw.Banner(revealed=False, use_markup=False)
        self.banner.connect("button-clicked", lambda *_: self.window.use_elite_copy(self.module))
        view.add_top_bar(self.banner)

        self.page = Adw.PreferencesPage()
        view.set_content(self.page)
        self.set_child(view)

        self._build_hero()
        self.empty = Adw.StatusPage(icon_name="system-search-symbolic", title="No matching settings",
                                    description="Try another word, or clear the search.", visible=False)
        self.empty.add_css_class("compact")
        empty_group = Adw.PreferencesGroup()
        empty_group.add(self.empty)
        self.page.add(empty_group)
        self.connect("map", lambda *_: self._ensure_built())
        self.refresh_status()

    # ------------------------------------------------------------- hero
    def _build_hero(self):
        m = self.module
        group = Adw.PreferencesGroup()
        hero = Gtk.Box(spacing=18, margin_bottom=6)
        hero.add_css_class("hero")
        hero.append(tile(m, 72))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER, hexpand=True)
        name = Gtk.Label(label=m.name, xalign=0)
        name.add_css_class("title-1")
        summary = Gtk.Label(label=m.summary, xalign=0, wrap=True)
        summary.add_css_class("dim-label")
        meta = Gtk.Box(spacing=8)
        self.pill = StatusPill()
        meta.append(self.pill)
        bits = [b for b in (f"Version {m.version}" if m.version else "", m.author_line) if b]
        if bits:
            ml = Gtk.Label(label="  ·  ".join(bits), xalign=0)
            ml.add_css_class("caption")
            ml.add_css_class("dim-label")
            meta.append(ml)
        text.append(name)
        text.append(summary)
        text.append(meta)
        hero.append(text)
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch.add_css_class("hero-switch")
        self.switch.update_property([Gtk.AccessibleProperty.LABEL], [f"Turn {m.name} on or off"])
        self.switch.connect("state-set", self._on_switch)
        if m.toggles:
            hero.append(self.switch)
        group.add(hero)
        self.hero_group = group
        self.page.add(group)

        actions = self.actions = Adw.PreferencesGroup()
        if m.has_prefs:
            row = Adw.ActionRow(title="Open full settings", activatable=True,
                                subtitle=f"{m.name}'s own settings window, with its previews and extras")
            row.add_prefix(Gtk.Image.new_from_icon_name("preferences-system-symbolic"))
            row.add_suffix(Gtk.Image.new_from_icon_name("adw-external-link-symbolic"))
            row.connect("activated", self._open_prefs)
            actions.add(row)
        self.reset_row = Adw.ActionRow(title="Back to Elite defaults", activatable=True,
                                       subtitle="Your setup as Elite installs it")
        self.reset_row.add_prefix(Gtk.Image.new_from_icon_name("edit-undo-symbolic"))
        self.reset_row.connect("activated", self._confirm_reset_all)
        actions.add(self.reset_row)
        if m.homepage:
            row = Adw.ActionRow(title="Project page", subtitle=m.homepage.replace("https://", ""), activatable=True)
            row.add_prefix(Gtk.Image.new_from_icon_name("web-browser-symbolic"))
            row.add_suffix(Gtk.Image.new_from_icon_name("adw-external-link-symbolic"))
            row.connect("activated", lambda *_: Gtk.UriLauncher.new(m.homepage).launch(self.window, None, None))
            actions.add(row)
        self.page.add(actions)

    # ------------------------------------------------------------- settings
    def _ensure_built(self):
        if self._built:
            return
        self._built = True
        self.store = self.window.store_for(self.module)
        self.store.connect("changed", self._on_store_changed)
        self.store.connect("problem", lambda _s, msg: self.window.toast(msg))
        if not self.store.available:
            if self.store.problem_text:
                note = Adw.PreferencesGroup(title="Settings")
                sp = Adw.ActionRow(title="Settings aren't available", subtitle=self.store.problem_text)
                sp.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
                note.add(sp)
                self.page.add(note)
            self.reset_row.set_visible(False)
            self.search_button.set_visible(False)
            return
        current_title, current_group, members = None, None, []
        for spec in self.store.specs():
            if spec.group != current_title:
                current_title = spec.group
                current_group = Adw.PreferencesGroup(title=GLib.markup_escape_text(spec.group))
                members = []
                self.groups.append((current_group, members))
                self.page.add(current_group)
            r = SettingRow(self.store, spec, self.window.toast)
            current_group.add(r.row)
            members.append(r)
            self.rows.append(r)
        self._update_reset_row()

    def _on_store_changed(self, _store, key):
        for r in self.rows:
            if r.spec.key == key:
                r.refresh()
        self._update_reset_row()
        self.window.on_settings_changed(self.module)

    def _update_reset_row(self):
        if not self.store or not self.store.available:
            return
        n = len(self.store.changed_keys())
        self.reset_row.set_sensitive(n > 0)
        self.reset_row.set_subtitle(
            "Matches your Elite setup" if n == 0 else
            f"{n} setting{'s' if n != 1 else ''} changed since Elite set it up")

    def _on_search(self, entry):
        q = entry.get_text().strip()
        any_shown = False
        for group, members in self.groups:
            shown = 0
            for r in members:
                ok = r.matches(q)
                r.row.set_visible(ok)
                shown += ok
            group.set_visible(shown > 0)
            any_shown |= shown > 0
        self.empty.set_visible(bool(self.rows) and not any_shown)
        self.actions.set_visible(not q)
        self.hero_group.set_visible(not q)

    def _confirm_reset_all(self, *_):
        keys = self.store.changed_keys() if self.store else []
        if not keys:
            return
        d = Adw.AlertDialog(heading=f"Reset {self.module.name}?",
                            body=f"{len(keys)} setting{'s' if len(keys) != 1 else ''} go back to how Elite set "
                                 "them up. You can undo this right after.")
        d.add_response("cancel", "Cancel")
        d.add_response("reset", "Reset")
        d.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_default_response("cancel")
        d.connect("response", lambda _d, r: self._reset_all(keys) if r == "reset" else None)
        d.present(self.window)

    def _reset_all(self, keys):
        saved = {k: self.store.get(k) for k in keys}
        for k in keys:
            try:
                self.store.reset(k)
            except (OSError, GLib.Error) as err:
                self.window.toast(str(err))
        for r in self.rows:
            r.refresh()
        self._update_reset_row()

        def undo(*_):
            for k, v in saved.items():
                try:
                    self.store.set(k, v)
                except (ValueError, OSError, GLib.Error):
                    pass
            for r in self.rows:
                r.refresh()
            self._update_reset_row()

        self.window.toast(f"{self.module.name} is back to the Elite defaults", "Undo", undo)

    # ------------------------------------------------------------- status
    def refresh_status(self):
        st = self.window.statuses.get(self.module.id)
        if st is None:
            return
        self._syncing = True
        self.switch.set_active(st.on)
        self.switch.set_state(st.on)
        self._syncing = False
        self.switch.set_sensitive(st.installed and st.state not in ("outdated",))
        self.pill.set_state(st.state)
        own = getattr(st, "own_copy", False) and hasattr(self.shell, "use_elite_copy")
        self.banner.set_button_label("Use Elite's Copy" if own else None)
        if st.detail and (st.state != "on" or own):
            self.banner.set_title(st.detail)
            self.banner.set_revealed(True)
        else:
            self.banner.set_revealed(False)

    def _on_switch(self, _sw, on):
        if self._syncing:
            return False
        self.window.set_module_enabled(self.module, on)
        return False

    def _open_prefs(self, *_):
        m = self.module
        try:
            if hasattr(self.shell, "open_module_settings"):
                self.shell.open_module_settings(m)
            elif m.has_extension_prefs:
                self.shell.open_prefs(m.uuid)
            elif m.desktop_id:
                info = Gio.DesktopAppInfo.new(m.desktop_id)
                if info is None:
                    raise RuntimeError(f"{m.name} isn't installed yet.")
                info.launch([], None)
        except (GLib.Error, RuntimeError) as err:
            self.window.toast(getattr(err, "message", None) or str(err))

