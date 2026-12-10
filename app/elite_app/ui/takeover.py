"""What Elite did with the extensions someone already had: shown once, with a way back for each.

Elite never leaves two copies of an extension: at login it moves a separate copy in the home folder
aside, so its own copy runs (elite.takeover). Settings and on/off choices stay as they were. This
dialog says so in plain words, lists each copy with its old and new version, and can put any one
of them back (which Elite then leaves alone).
"""

from __future__ import annotations

from gi.repository import Adw, Gio, GLib, Gtk

from .widgets import tile


def _summary(entries: list[dict]) -> str:
    n = len(entries)
    return (f"Elite took over {n} extension{'s' if n != 1 else ''} you already had. "
            "Your settings were kept.")


class TakeoverDialog(Adw.Dialog):
    def __init__(self, window, entries: list[dict]):
        super().__init__(title="Extensions You Already Had", content_width=560, content_height=640)
        self.window = window
        by_id = {m.id: m for m in window.modules}

        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        page = Adw.PreferencesPage()

        intro = Adw.PreferencesGroup(
            description="Elite now runs its own copy of each of these, so there is only one and it updates with "
                        "Elite. Your settings, and which ones are on, stayed as they were. Your old copies are "
                        "saved in case you want one back.")
        page.add(intro)

        group = Adw.PreferencesGroup(title="Taken Over")
        for e in entries:
            m = by_id.get(e.get("module_id"))
            if m is None:
                continue
            row = Adw.ActionRow(title=m.name, subtitle=self._versions(e), use_markup=False)
            row.add_prefix(tile(m, 32))
            if e.get("can_restore", True):
                button = Gtk.Button(label="Put Back", valign=Gtk.Align.CENTER,
                                    tooltip_text=f"Use your own copy of {m.name} again instead of Elite's")
                button.add_css_class("flat")
                button.connect("clicked", self._put_back, m, row)
                row.add_suffix(button)
            group.add(row)
        page.add(group)

        folder = self._backup_folder()
        if folder is not None:
            where = Adw.PreferencesGroup()
            row = Adw.ActionRow(title="Saved Copies", subtitle=str(folder), use_markup=False,
                                subtitle_selectable=True)
            open_button = Gtk.Button(label="Open", valign=Gtk.Align.CENTER, tooltip_text="Open the folder")
            open_button.add_css_class("flat")
            open_button.connect("clicked", self._open_folder, folder)
            row.add_suffix(open_button)
            where.add(row)
            page.add(where)

        # Done stays in view below the list, however long it is.
        done = Gtk.Button(label="Done", halign=Gtk.Align.CENTER, margin_top=12, margin_bottom=18)
        done.add_css_class("pill")
        done.add_css_class("suggested-action")
        done.connect("clicked", lambda *_: self.close())
        view.add_bottom_bar(done)

        view.set_content(page)
        self.set_child(view)
        self.set_default_widget(done)

    @staticmethod
    def _versions(e: dict) -> str:
        old, new = e.get("version"), e.get("elite_version")
        if old and old == new:
            return f"Your copy {old}  →  Elite's, the same version"
        mine = f"Your copy {old}" if old else "Your copy"
        theirs = f"Elite's {new}" if new else "Elite's copy"
        return f"{mine}  →  {theirs}"

    def _backup_folder(self):
        fn = getattr(self.window.shell, "takeover_backup_folder", None)
        try:
            return fn() if fn else None
        except Exception:  # noqa: BLE001 - only a convenience
            return None

    def _put_back(self, button, module, row):
        try:
            self.window.shell.put_back_own_copy(module)
        except (RuntimeError, GLib.Error) as err:
            self.window.toast(getattr(err, "message", None) or str(err))
            return
        row.remove(button)
        row.set_subtitle("Your own copy is back from your next login. Elite leaves it alone.")
        self.window.toast(f"Your own copy of {module.name} is back from your next login")
        self.window.refresh_statuses()

    def _open_folder(self, _button, folder):
        try:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(str(folder), None), None)
        except GLib.Error as err:
            self.window.toast(err.message)


def summary(entries: list[dict]) -> str:
    return _summary(entries)


def merge_entries(unseen: list[dict], restorable: list[dict]) -> list[dict]:
    """One row per module: what the person hasn't seen yet, and every copy that can still be put back
    (can_restore=True), oldest first."""
    by_module = {e["module_id"]: dict(e, can_restore=False) for e in unseen}
    for e in restorable:
        by_module[e["module_id"]] = dict(e, can_restore=True)
    return sorted(by_module.values(), key=lambda e: e.get("at") or "")
