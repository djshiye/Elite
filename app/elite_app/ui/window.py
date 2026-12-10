"""The main window: a sidebar of pages and modules, and the page that is open."""

from __future__ import annotations

import threading

from gi.repository import Adw, GLib, GObject, Gtk

from ..backends.updates import Updater
from .module_page import ModulePage
from .overview import OverviewPage
from .updates_page import UpdatesPage
from .widgets import StatusDot, install_module_css, tile


class SidebarRow(Gtk.ListBoxRow):
    def __init__(self, tag: str, title: str, prefix: Gtk.Widget, suffix: Gtk.Widget | None = None):
        super().__init__()
        self.tag = tag
        box = Gtk.Box(spacing=12, margin_top=2, margin_bottom=2)
        box.append(prefix)
        label = Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3)
        box.append(label)
        if suffix:
            box.append(suffix)
        self.set_child(box)
        self.update_property([Gtk.AccessibleProperty.LABEL], [title])


class EliteWindow(Adw.ApplicationWindow):
    def __init__(self, app, modules, shell, updater: Updater, problems=()):
        super().__init__(application=app, title="Elite", default_width=1120, default_height=760)
        self.set_size_request(360, 480)
        self.modules = modules
        self.shell = shell
        self.updater = updater
        self.statuses = {}
        self.module_pages: dict[str, ModulePage] = {}
        self._stores = {}
        install_module_css(modules)

        self.toasts = Adw.ToastOverlay()
        self.split = Adw.NavigationSplitView(min_sidebar_width=250, max_sidebar_width=300, sidebar_width_fraction=0.26)
        self.toasts.set_child(self.split)
        self.set_content(self.toasts)

        # ---- sidebar
        sb_view = Adw.ToolbarView()
        sb_header = Adw.HeaderBar()
        menu = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Main menu", primary=True)
        from gi.repository import Gio
        m = Gio.Menu()
        m.append("Check for updates", "app.check-updates")
        # Only when Elite took over copies the person had: where to see them again and put one back.
        if self.takeover_entries():
            show = Gio.SimpleAction.new("show-takeover", None)
            show.connect("activate", lambda *_: self.show_takeover())
            self.add_action(show)
            m.append("Extensions You Already Had", "win.show-takeover")
        m.append("Keyboard shortcuts", "win.show-help-overlay")
        m.append("About Elite", "app.about")
        menu.set_menu_model(m)
        sb_header.pack_end(menu)
        sb_view.add_top_bar(sb_header)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.listbox.add_css_class("navigation-sidebar")
        self.listbox.set_header_func(self._header_func)
        self.listbox.connect("row-activated", self._on_row)
        self.rows: dict[str, SidebarRow] = {}
        self.dots: dict[str, StatusDot] = {}

        self._add_row(SidebarRow("overview", "Overview", self._sym("user-home-symbolic")))
        self.update_badge = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        self.update_badge.add_css_class("badge")
        self._add_row(SidebarRow("updates", "Updates", self._sym("software-update-available-symbolic"),
                                 self.update_badge))
        for mod in modules:
            dot = StatusDot()
            self.dots[mod.id] = dot
            self._add_row(SidebarRow(mod.id, mod.name, tile(mod, 28), dot))
        sb_view.set_content(Gtk.ScrolledWindow(child=self.listbox, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.split.set_sidebar(Adw.NavigationPage(title="Elite", child=sb_view, tag="sidebar"))

        # ---- content
        self.overview = OverviewPage(self)
        self.updates_page = UpdatesPage(self)
        self.split.set_content(self.overview)

        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 640sp"))
        bp.add_setter(self.split, "collapsed", True)
        bp.connect("apply", lambda *_: self.overview.set_narrow(True))
        bp.connect("unapply", lambda *_: self.overview.set_narrow(False))
        self.add_breakpoint(bp)

        shell.connect("changed", lambda *_: self.refresh_statuses())
        if GObject.signal_lookup("message", type(shell)):
            shell.connect("message", lambda _s, msg: self.toast(msg))
        updater.connect("finished", self._on_update_finished)
        self.refresh_statuses()
        self.listbox.select_row(self.rows["overview"])
        for p in problems[:3]:
            GLib.idle_add(lambda p=p: self.toast(f"Skipped a module: {p}") and False)
        self._check_login_glass()

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _sym(name):
        img = Gtk.Image.new_from_icon_name(name)
        img.set_size_request(28, 28)
        return img

    def _add_row(self, row):
        self.rows[row.tag] = row
        self.listbox.append(row)

    def _header_func(self, row, before):
        if before is not None and before.tag == "updates":
            lbl = Gtk.Label(label="Modules", xalign=0, margin_start=12, margin_top=14, margin_bottom=4)
            lbl.add_css_class("sidebar-heading")
            row.set_header(lbl)
        else:
            row.set_header(None)

    def toast(self, text: str, button: str | None = None, callback=None):
        t = Adw.Toast(title=GLib.markup_escape_text(text), timeout=5 if button else 3)
        if button:
            t.set_button_label(button)
            t.connect("button-clicked", callback)
        self.toasts.add_toast(t)
        return False

    # ------------------------------------------------------------- navigation
    def _on_row(self, _lb, row):
        self.show_page(row.tag)

    def show_page(self, tag: str):
        if tag == "overview":
            page = self.overview
        elif tag == "updates":
            page = self.updates_page
            if self.updater.available and self.updater.report is None and not self.updater.busy:
                self.updater.check()
        else:
            page = self.module_pages.get(tag)
            if page is None:
                mod = next(m for m in self.modules if m.id == tag)
                page = self.module_pages[tag] = ModulePage(self, mod)
        if self.split.get_content() is not page:
            self.split.set_content(page)
        self.split.set_show_content(True)
        row = self.rows.get(tag)
        if row is not None and self.listbox.get_selected_row() is not row:
            self.listbox.select_row(row)

    def show_module(self, mid: str):
        self.show_page(mid)

    # ------------------------------------------------------------- state
    def refresh_statuses(self):
        for m in self.modules:
            try:
                self.statuses[m.id] = self.shell.module_status(m)
            except Exception as err:  # a broken module must not take the window down
                from ..backends.shell import Status
                self.statuses[m.id] = Status(installed=False, state="unknown", detail=str(err))
            self.dots[m.id].set_state(self.statuses[m.id].state)
        for p in self.module_pages.values():
            p.refresh_status()
        self.overview.refresh()

    def set_module_enabled(self, module, on: bool):
        try:
            self.shell.set_module(module, on)
        except (RuntimeError, GLib.Error) as err:
            self.toast(f"Couldn't turn {module.name} {'on' if on else 'off'}: {getattr(err, 'message', None) or err}")
        self.refresh_statuses()

    # ------------------------------------------------------------- separate copies Elite took over
    def _takeover_call(self, name) -> list[dict]:
        fn = getattr(self.shell, name, None)
        try:
            return list(fn()) if fn else []
        except Exception:  # noqa: BLE001 - a note, never a reason to fail
            return []

    def takeover_unseen(self) -> list[dict]:
        """Copies Elite took over that the person hasn't looked at yet (the overview's one-time note)."""
        return self._takeover_call("takeover_unseen")

    def takeover_entries(self) -> list[dict]:
        """One entry per module Elite took over: the unseen ones, and those that can still be put back."""
        from .takeover import merge_entries
        return merge_entries(self.takeover_unseen(), self._takeover_call("takeover_restorable"))

    def show_takeover(self):
        from .takeover import TakeoverDialog
        entries = self.takeover_entries()
        if not entries:
            self.toast("Elite hasn't taken over any of your extensions.")
            return
        dialog = TakeoverDialog(self, entries)

        def closed(*_):
            fn = getattr(self.shell, "takeover_mark_seen", None)
            if fn:
                try:
                    fn()
                except Exception as err:  # noqa: BLE001
                    self.toast(str(err))
            self.overview.refresh()

        dialog.connect("closed", closed)
        dialog.present(self)

    def use_elite_copy(self, module):
        try:
            self.shell.use_elite_copy(module)
        except (RuntimeError, GLib.Error) as err:
            self.toast(getattr(err, "message", None) or str(err))
            return
        self.toast(f"{module.name} uses Elite's copy from your next login")
        self.refresh_statuses()

    # ------------------------------------------------------------- the glass login screen after the switch (Arch)
    def _in_background(self, fn, done) -> None:
        """fn() on a worker thread (it waits on other programs), then done(result) on the UI thread."""
        def work():
            try:
                result = fn()
            except Exception as err:  # noqa: BLE001 - said in the card, never a crash
                result = err
            GLib.idle_add(lambda: done(result) and False)
        threading.Thread(target=work, daemon=True).start()

    def _check_login_glass(self):
        fn = getattr(self.shell, "login_glass_pending", None)
        if fn is not None:
            self._in_background(fn, lambda r: isinstance(r, dict) and self.overview.login_glass.ask())

    def turn_on_login_glass(self):
        card = self.overview.login_glass
        card.busy()

        def done(res):
            if isinstance(res, Exception):
                res = {"ok": False, "message": f"Nothing was changed: {res}", "failed": True}
            if res.get("ok"):
                card.finished(res["message"])
            elif res.get("fallback"):
                try:
                    self.shell.login_glass_open_fedora_glass()
                    card.ask("Fedora Glass couldn't do it from here, so it is open now. On its Lock page, click "
                             "Turn on glass login screen.", warn=True)
                except Exception:  # noqa: BLE001
                    card.ask(res["message"], warn=True)
            else:
                card.ask(res["message"], warn=bool(res.get("failed")))
        self._in_background(self.shell.login_glass_turn_on, done)

    def dismiss_login_glass(self):
        try:
            self.shell.login_glass_dismiss()
        except Exception as err:  # noqa: BLE001
            self.toast(str(err))
            return
        self.overview.login_glass.set_visible(False)
        self.toast("You can turn it on any time in Fedora Glass, on its Lock page.")

    def on_settings_changed(self, _module):
        self.overview.refresh()

    def store_for(self, module):
        """One settings store per module, shared by its page and the overview."""
        from ..backends.store import open_store
        store = self._stores.get(module.id)
        if store is None:
            st = self.statuses.get(module.id)
            store = self._stores[module.id] = open_store(module, st.path if st else None)
            store.connect("changed", lambda *_: self.overview.refresh())
        return store

    def changed_count(self):
        """How many settings differ from the Elite defaults, over all modules."""
        return sum(len(s.changed_keys()) for s in (self.store_for(m) for m in self.modules) if s.available)

    def _on_update_finished(self, _u, action, error):
        if error:
            self.toast(error)
        elif action == "install":
            r = self.updater.report
            self.toast(r.message if r and r.message else "Elite is updated. Log out and back in to load the new versions.")
        r = self.updater.report
        n = (max(len(r.pending), 1) if r and r.has_update else 0)
        self.update_badge.set_label(str(n))
        self.update_badge.set_visible(n > 0)
        self.updates_page.refresh()
        self.overview.refresh()
