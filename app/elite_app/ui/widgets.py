"""Small shared pieces: module icon tiles and status pills."""

from __future__ import annotations

from gi.repository import Gdk, Gtk

STATE_LABELS = {
    "on": "On", "off": "Off", "error": "Needs attention", "outdated": "Needs an update",
    "not-installed": "Not installed", "needs-relogin": "Log out to finish", "unknown": "Unknown",
}
STATE_CLASSES = {
    "on": "pill-on", "off": "pill-off", "error": "pill-error", "outdated": "pill-warn",
    "not-installed": "pill-off", "needs-relogin": "pill-warn", "unknown": "pill-off",
}


def _mix(hex_color: str, other: tuple[int, int, int], amount: float) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (round(c + (o - c) * amount) for c, o in zip((r, g, b), other, strict=True))
    return f"#{r:02x}{g:02x}{b:02x}"


def install_module_css(modules) -> None:
    """One gradient tile style per module, from its accent colour."""
    css = []
    for m in modules:
        top, bottom = _mix(m.accent, (255, 255, 255), 0.18), _mix(m.accent, (0, 0, 0), 0.12)
        css.append(f".tile-{m.id} {{ background-image: linear-gradient(160deg, {top}, {bottom}); }}")
        css.append(f".accent-{m.id} {{ color: {m.accent}; }}")
    provider = Gtk.CssProvider()
    provider.load_from_string("\n".join(css)) if hasattr(provider, "load_from_string") else \
        provider.load_from_data("\n".join(css).encode(), -1)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def tile(module, size: int = 32) -> Gtk.Widget:
    """The module's icon on a rounded tile in its accent colour."""
    img = Gtk.Image.new_from_icon_name(module.icon)
    img.set_pixel_size(max(16, round(size * 0.5)))
    box = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=False, vexpand=False)
    box.set_size_request(size, size)
    box.add_css_class("tile")
    box.add_css_class(f"tile-{module.id}")
    box.add_css_class("tile-large" if size >= 56 else ("tile-medium" if size >= 40 else "tile-small"))
    img.set_hexpand(True)
    img.set_vexpand(True)
    box.append(img)
    box.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
    return box


class StatusPill(Gtk.Label):
    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER)
        self.add_css_class("pill")
        self._cls = None

    def set_state(self, state: str):
        if self._cls:
            self.remove_css_class(self._cls)
        self._cls = STATE_CLASSES.get(state, "pill-off")
        self.add_css_class(self._cls)
        self.set_label(STATE_LABELS.get(state, state))


class StatusDot(Gtk.Box):
    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER)
        self.add_css_class("dot")
        self.set_size_request(8, 8)
        self._cls = None

    def set_state(self, state: str):
        if self._cls:
            self.remove_css_class(self._cls)
        self._cls = {"on": "dot-on", "error": "dot-error", "outdated": "dot-warn", "needs-relogin": "dot-warn"}.get(state, "dot-off")
        self.add_css_class(self._cls)
        self.set_tooltip_text(STATE_LABELS.get(state, state))
