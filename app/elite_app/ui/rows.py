"""One preferences row per setting, built from its KeySpec and kept in step with the store."""

from __future__ import annotations

from gi.repository import Adw, Gdk, GLib, Gtk

from ..backends.store import KeySpec, Store


def _rgba(text: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    if not c.parse(text or ""):
        c.parse("#000000")
    return c


def _rgba_text(c: Gdk.RGBA) -> str:
    r, g, b = (round(x * 255) for x in (c.red, c.green, c.blue))
    if c.alpha >= 0.999:
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"rgba({r},{g},{b},{round(c.alpha, 3)})"


class SettingRow:
    """Wraps the Adw row for one key: builds it, writes changes, follows outside changes."""

    def __init__(self, store: Store, spec: KeySpec, on_error):
        self.store, self.spec, self.on_error = store, spec, on_error
        self._updating = False
        self.row = self._build()
        self.row.set_tooltip_text(spec.key)
        self._reset = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                                 tooltip_text="Back to the Elite default")
        self._reset.add_css_class("flat")
        self._reset.add_css_class("circular")
        self._reset.add_css_class("reset-button")
        self._reset.update_property([Gtk.AccessibleProperty.LABEL], [f"Reset {spec.title}"])
        self._reset.connect("clicked", self._on_reset)
        if isinstance(self.row, Adw.EntryRow):
            self.row.add_suffix(self._reset)
        else:
            self.row.add_suffix(self._reset)
        self.refresh()

    # ------------------------------------------------------------- building
    def _build(self):
        s = self.spec
        kind = s.kind
        if kind == "bool":
            row = Adw.SwitchRow(title=s.title, subtitle=s.subtitle)
            row.connect("notify::active", lambda r, _p: self._write(r.get_active()))
        elif kind == "choice":
            row = Adw.ComboRow(title=s.title, subtitle=s.subtitle)
            row.set_model(Gtk.StringList.new([c[1] for c in s.choices]))
            row.connect("notify::selected", self._on_choice)
        elif kind in ("int", "double") and not (kind == "double" and s.max - s.min <= 2):
            adj = Gtk.Adjustment(lower=s.min, upper=s.max, step_increment=s.step,
                                 page_increment=s.step * 10)
            row = Adw.SpinRow(title=s.title, subtitle=s.subtitle, adjustment=adj, digits=s.digits)
            row.connect("notify::value", lambda r, _p: self._write(
                int(r.get_value()) if kind == "int" else round(r.get_value(), max(s.digits, 2))))
        elif kind == "double":
            row = Adw.ActionRow(title=s.title, subtitle=s.subtitle)
            self._scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, s.min, s.max, s.step)
            self._scale.set_size_request(180, -1)
            self._scale.set_valign(Gtk.Align.CENTER)
            self._scale.set_draw_value(False)
            self._scale.update_property([Gtk.AccessibleProperty.LABEL], [s.title])
            self._value_label = Gtk.Label(width_chars=4, xalign=1)
            self._value_label.add_css_class("dim-label")
            self._value_label.add_css_class("numeric")
            self._scale.connect("value-changed", self._on_scale)
            row.add_suffix(self._value_label)
            row.add_suffix(self._scale)
        elif kind == "string":
            row = Adw.EntryRow(title=s.title, show_apply_button=True)
            row.connect("apply", lambda r: self._write(r.get_text()))
            if s.subtitle:
                row.set_tooltip_text(s.subtitle)
        elif kind == "color":
            row = Adw.ActionRow(title=s.title, subtitle=s.subtitle)
            self._color = Gtk.ColorDialogButton(valign=Gtk.Align.CENTER, dialog=Gtk.ColorDialog(with_alpha=True))
            self._color.connect("notify::rgba", lambda b, _p: self._write(_rgba_text(b.get_rgba())))
            row.add_suffix(self._color)
        else:  # strv and anything with a structured type
            row = Adw.ActionRow(title=s.title, activatable=True)
            row.set_subtitle_lines(2) if hasattr(row, "set_subtitle_lines") else None
            edit = Gtk.Image.new_from_icon_name("go-next-symbolic")
            row.add_suffix(edit)
            row.connect("activated", self._open_editor)
        return row

    # ------------------------------------------------------------- syncing
    def refresh(self):
        self._updating = True
        try:
            v = self.store.get(self.spec.key)
            k, r = self.spec.kind, self.row
            if k == "bool":
                r.set_active(bool(v))
            elif k == "choice":
                vals = [c[0] for c in self.spec.choices]
                r.set_selected(vals.index(v) if v in vals else Gtk.INVALID_LIST_POSITION)
            elif k in ("int", "double") and isinstance(r, Adw.SpinRow):
                r.set_value(v if v is not None else 0)
            elif k == "double":
                self._scale.set_value(v if v is not None else 0)
                self._value_label.set_label(self._fmt(v))
            elif k == "string":
                r.set_text(v or "")
            elif k == "color":
                self._color.set_rgba(_rgba(v))
            elif k == "strv":
                items = list(v or [])
                r.set_subtitle(_summarize(items, self.spec.subtitle))
            else:
                text = v.print_(False) if isinstance(v, GLib.Variant) else str(v)
                r.set_subtitle(GLib.markup_escape_text(text if len(text) < 90 else text[:87] + "…"))
        finally:
            self._updating = False
        self._reset.set_visible(not self.store.is_default(self.spec.key))

    @staticmethod
    def _fmt(v):
        try:
            return f"{float(v):.2f}"
        except (TypeError, ValueError):
            return "–"

    def _write(self, value):
        if self._updating:
            return
        try:
            self.store.set(self.spec.key, value)
        except (ValueError, OSError, GLib.Error) as err:
            self.on_error(f"{self.spec.title}: {getattr(err, 'message', None) or err}")
            self.refresh()
            return
        self._reset.set_visible(not self.store.is_default(self.spec.key))

    def _on_choice(self, row, _p):
        i = row.get_selected()
        if i != Gtk.INVALID_LIST_POSITION and i < len(self.spec.choices):
            self._write(self.spec.choices[i][0])

    def _on_scale(self, scale):
        v = round(scale.get_value(), max(self.spec.digits, 2))
        self._value_label.set_label(self._fmt(v))
        self._write(v)

    def _on_reset(self, _b):
        try:
            self.store.reset(self.spec.key)
        except (OSError, GLib.Error) as err:
            self.on_error(str(err))
        self.refresh()

    def _open_editor(self, row):
        if self.spec.kind == "strv":
            ListEditor(self).present(row)
        else:
            VariantEditor(self).present(row)

    def matches(self, query: str) -> bool:
        q = query.casefold()
        return not q or any(q in t.casefold() for t in (self.spec.title, self.spec.subtitle, self.spec.key,
                                                    self.spec.group))


def _summarize(items: list[str], fallback: str) -> str:
    if not items:
        return GLib.markup_escape_text(fallback or "Empty")
    shown = ", ".join(items[:3]) + (f" and {len(items) - 3} more" if len(items) > 3 else "")
    return GLib.markup_escape_text(shown)


class ListEditor(Adw.Dialog):
    """Edit a list of text values: one entry per line item, add and remove."""

    def __init__(self, setting: SettingRow):
        super().__init__(title=setting.spec.title, content_width=460, content_height=520)
        self.setting = setting
        self.items = list(setting.store.get(setting.spec.key) or [])
        view = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        save.connect("clicked", self._save)
        header.pack_start(cancel)
        header.pack_end(save)
        view.add_top_bar(header)
        page = Adw.PreferencesPage()
        self.group = Adw.PreferencesGroup(description=setting.spec.subtitle or None)
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add an item", valign=Gtk.Align.CENTER)
        add.add_css_class("flat")
        add.connect("clicked", self._add)
        self.group.set_header_suffix(add)
        page.add(self.group)
        view.set_content(page)
        self.set_child(view)
        self.rows = []
        for it in self.items:
            self._append(it)

    def _append(self, text=""):
        row = Adw.EntryRow(title="Item", text=text)
        rm = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Remove")
        rm.add_css_class("flat")
        rm.connect("clicked", lambda *_: (self.group.remove(row), self.rows.remove(row)))
        row.add_suffix(rm)
        self.group.add(row)
        self.rows.append(row)
        return row

    def _add(self, *_):
        self._append().grab_focus()

    def _save(self, *_):
        values = [r.get_text() for r in self.rows if r.get_text().strip()]
        self.setting._write(values)
        self.setting.refresh()
        self.close()


class VariantEditor(Adw.Dialog):
    """Edit any structured value as GVariant text, checked against the key's type."""

    def __init__(self, setting: SettingRow):
        super().__init__(title=setting.spec.title, content_width=520, content_height=420)
        self.setting = setting
        view = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        self.save = Gtk.Button(label="Save")
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", self._save)
        header.pack_start(cancel)
        header.pack_end(self.save)
        view.add_top_bar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=18,
                      margin_start=18, margin_end=18)
        hint = Gtk.Label(wrap=True, xalign=0,
                         label=(setting.spec.subtitle + "\n\n" if setting.spec.subtitle else "")
                         + f"Advanced setting, written as a GVariant value of type {setting.spec.type_string}.")
        hint.add_css_class("dim-label")
        self.buffer = Gtk.TextBuffer()
        v = setting.store.get(setting.spec.key)
        self.buffer.set_text(v.print_(False) if isinstance(v, GLib.Variant) else str(v))
        tv = Gtk.TextView(buffer=self.buffer, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                          top_margin=10, bottom_margin=10, left_margin=10, right_margin=10)
        tv.add_css_class("card")
        sw = Gtk.ScrolledWindow(child=tv, vexpand=True)
        self.error = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.error.add_css_class("error")
        box.append(hint)
        box.append(sw)
        box.append(self.error)
        view.set_content(box)
        self.set_child(view)

    def _save(self, *_):
        text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), False)
        try:
            v = GLib.Variant.parse(GLib.VariantType.new(self.setting.spec.type_string), text, None, None)
        except GLib.Error:
            self.error.set_label("That isn't a valid value for this setting. Check brackets and quotes.")
            self.error.set_visible(True)
            return
        self.setting._write(v)
        self.setting.refresh()
        self.close()
