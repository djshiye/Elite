"""The one-time reminder on Arch: switching from the fedora-glass package may have turned the glass login
screen off. Turn On runs Fedora Glass's own code (elite.loginglass), so it is one password prompt and the
same glass, with the same safety, as Fedora Glass's own button."""

from __future__ import annotations

from gi.repository import Gtk

TITLE = "Turn the glass login screen back on?"
WHY = "If you had it on, switching to Elite turned it off."
HOW = "Turn it back on with the look you last applied in Fedora Glass."
TURN_ON_TIP = "Asks for your password, then turns on the glass login screen. You'll see it the next time you restart."
DONE_TITLE = "Turned back on"
WAITING = "Fedora Glass is asking for your password…"


class LoginGlassCard(Gtk.Box):
    def __init__(self, window, icon: Gtk.Widget):
        super().__init__(spacing=16, visible=False)
        self.window = window
        self.add_css_class("card")
        self.add_css_class("notice-card")
        self.icon_slot = Gtk.Box(valign=Gtk.Align.START, hexpand=False)
        self.icon = icon
        self.icon_slot.append(icon)
        done_icon = Gtk.Image.new_from_icon_name("object-select-symbolic")
        done_icon.set_pixel_size(22)
        done_icon.set_halign(Gtk.Align.CENTER)
        done_icon.set_valign(Gtk.Align.CENTER)
        self.done_badge = Gtk.CenterBox(valign=Gtk.Align.START, hexpand=False, visible=False, center_widget=done_icon)
        self.done_badge.add_css_class("stat-icon")
        self.done_badge.add_css_class("stat-green")
        self.done_badge.set_size_request(44, 44)
        self.icon_slot.append(self.done_badge)
        self.append(self.icon_slot)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        self.title = Gtk.Label(xalign=0, wrap=True)
        self.title.add_css_class("heading")
        self.body = Gtk.Label(xalign=0, wrap=True)
        self.body.add_css_class("dim-label")
        self.note = Gtk.Label(xalign=0, wrap=True, visible=False, margin_top=4)
        self.note.add_css_class("caption")
        col.append(self.title)
        col.append(self.body)
        col.append(self.note)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10)
        self.no = Gtk.Button(label="No Thanks")
        self.no.connect("clicked", lambda *_: window.dismiss_login_glass())
        self.turn_on = Gtk.Button(tooltip_text=TURN_ON_TIP)
        self.turn_on.add_css_class("suggested-action")
        on_box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner(visible=False)
        self.on_label = Gtk.Label(label="Turn On")
        on_box.append(self.spinner)
        on_box.append(self.on_label)
        self.turn_on.set_child(on_box)
        self.turn_on.update_property([Gtk.AccessibleProperty.LABEL], ["Turn on the glass login screen"])
        self.turn_on.connect("clicked", lambda *_: window.turn_on_login_glass())
        self.done = Gtk.Button(label="Done", visible=False)
        self.done.connect("clicked", lambda *_: self.set_visible(False))
        for b in (self.no, self.turn_on, self.done):
            b.set_valign(Gtk.Align.CENTER)
            buttons.append(b)
        col.append(buttons)
        self.append(col)

    def _note(self, text: str = "", warn: bool = False) -> None:
        self.note.set_label(text)
        self.note.set_visible(bool(text))
        (self.note.add_css_class if warn else self.note.remove_css_class)("warning")
        (self.note.remove_css_class if warn else self.note.add_css_class)("dim-label")

    def ask(self, note: str = "", warn: bool = False) -> None:
        """The question, with what happened last time (a closed password prompt, say) under it."""
        self.title.set_label(TITLE)
        self.body.set_label(f"{WHY} {HOW}")
        self._note(note, warn)
        self.icon.set_visible(True)
        self.done_badge.set_visible(False)
        self.spinner.set_visible(False)
        self.spinner.stop()
        self.on_label.set_label("Turn On")
        for b in (self.no, self.turn_on):
            b.set_visible(True)
            b.set_sensitive(True)
        self.done.set_visible(False)
        self.set_visible(True)

    def busy(self) -> None:
        self._note(WAITING)
        self.spinner.set_visible(True)
        self.spinner.start()
        self.on_label.set_label("Turning On…")
        self.no.set_sensitive(False)
        self.turn_on.set_sensitive(False)

    def finished(self, message: str) -> None:
        self.title.set_label(DONE_TITLE)
        self.body.set_label(message)
        self._note()
        self.icon.set_visible(False)
        self.done_badge.set_visible(True)
        self.spinner.stop()
        self.no.set_visible(False)
        self.turn_on.set_visible(False)
        self.done.set_visible(True)
        self.done.grab_focus()
