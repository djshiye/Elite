"""Window header bars: height and how see-through they are.

Appended to the GTK 4 and GTK 3 stylesheets. Both controls default to
"leave GNOME's look alone", so nothing is written until the user moves them.

Height. libadwaita 1.9 builds a 47 px bar from 6 + 34 + 7: box padding around
34 px tall buttons (24 px min-height + 5 px padding). Taller bars only grow the
padding; bars under 40 px also slim the buttons to 30 px so they still fit.
Apps that stack bars in a toolbar view (Files, Text Editor) get 3 px of extra
padding around the stack, which the rules take back off the bar itself.
Dialogs with nothing but a close button (.default-decoration) keep their own
small bar.

See-through. GTK 4 paints the window background under the header bar, so a
bar can never be clearer than the window by painting the bar. Instead the
window background itself becomes two bands: the header colour for the top
`height` px and the normal window colour below. That only lines up because
the height control fixes every header bar to the same height, which is why
the see-through control turns the height rules on too. GTK 3 header bars
paint their own background, so there the bar simply takes the colour.
Ptyxis paints its window and top bar from its own style sheet, which outranks
ours, so its bar gets the same glass through the palette's TitlebarBackground
(see ptyxis_titlebar). Its height follows the header bar rules like any app.

Running apps keep the style sheet they started with. Terminal quits a few
seconds after its last window closes; Files stays running in the background,
so it shows changes only once it is quit (`nautilus -q`) and reopened.
"""

from __future__ import annotations

from ..palette import Tokens
from ..settings import Settings
from .glass import WINDOW_CEILING

GNOME_HEIGHT = 47       # libadwaita's own header bar height
_BUTTON = 34            # libadwaita header bar button height
_SLIM_BUTTON = 30       # button height used for bars under 40 px
_COLLAPSE = 3           # padding libadwaita puts above and below bars in a .collapse-spacing box

COMMENT = "/* ---- header bars: height and glass (Fedora Glass settings) ---- */\n"


# White title text on a header bar keeps at least this contrast: WCAG AA (4.5:1)
# with a little room, since the lens edge at the top lets a touch more through.
TEXT_CONTRAST = 5.0


def readable_alpha(t: Tokens) -> float:
    """The least header fill that keeps white title text readable on dark glass.

    The window glass under a dark window may get as bright as WINDOW_CEILING (a
    white or orange wallpaper). The window body's own fill darkens that further,
    but a clearer header bar shows more of it: at 10 % a bright wallpaper came
    through as a mustard bar (3.5:1) over a calm smoked body. So the header fill
    never goes below the share that brings the brightest glass down to 5:1.
    GTK and Mutter blend in display values (gamma 2.2), so the sum is done there.
    Light glass and windows without glass have no ceiling: 0."""
    if not t.dark or not t.blur_app_windows or t.blur_radius <= 0:
        return 0.0
    g = 1 / 2.2
    glass = WINDOW_CEILING ** g
    target = (1.05 / TEXT_CONTRAST - 0.05) ** g
    c = t.window
    fill = (0.2126 * c.r ** 2.2 + 0.7152 * c.g ** 2.2 + 0.0722 * c.b ** 2.2) ** g
    if glass <= target or glass <= fill:
        return 0.0
    return round(min(1.0, (glass - target) / (glass - fill)), 3)


def header_alpha(s: Settings, t: Tokens) -> float:
    """How solid the header bar is: the user's choice, but never less readable than readable_alpha."""
    return max(s.header_opacity, readable_alpha(t))


def header_color(s: Settings, t: Tokens):
    """The header bar colour for one scheme, or None to keep the window glass."""
    if s.header_opacity is None or s.reduce_transparency:
        return None
    return t.window.with_alpha(header_alpha(s, t))


def active(s: Settings) -> bool:
    return s.header_height != GNOME_HEIGHT or (s.header_opacity is not None and not s.reduce_transparency)


def _padding(height: int, border: int = 0) -> tuple[int, int, int]:
    """(top, bottom, button padding) for a bar of `height` px. GTK 3 buttons add a
    1 px border top and bottom (`border=2`)."""
    button, button_pad = (_SLIM_BUTTON, 3) if height < 40 else (_BUTTON, 5)
    room = max(0, height - button - border)
    top = room // 2
    return top, room - top, button_pad


def _height_rules(height: int, gtk3: bool) -> str:
    top, bottom, bpad = _padding(height, border=2 if gtk3 else 0)
    bar = "headerbar:not(.default-decoration)"
    if gtk3:
        # GTK 3 centres header bar contents with margins on each child (8 px in Adwaita),
        # not padding, so those margins are what sets the height.
        rows = [f"{bar} {{ min-height: {height}px; padding-top: 0; padding-bottom: 0; }}",
                f"{bar} button, {bar} entry, {bar} spinbutton, {bar} separator, {bar} switch, "
                f"{bar} combobox, {bar} stackswitcher {{ margin-top: {top}px; margin-bottom: {bottom}px; }}",
                f"{bar} stackswitcher button, {bar} combobox button {{ margin-top: 0; margin-bottom: 0; }}"]
    else:
        # Bars stacked in a toolbar view sit in a .collapse-spacing box that adds 3 px above
        # and below (libadwaita 1.9), so those bars give the 6 px back to keep the total.
        rows = [f"{bar} {{ min-height: {height}px; }}",
                f"{bar} > windowhandle > box {{ padding-top: {top}px; padding-bottom: {bottom}px; }}",
                f".collapse-spacing {bar} {{ min-height: {height - 2 * _COLLAPSE}px; }}",
                f".collapse-spacing {bar} > windowhandle > box {{ padding-top: {top - _COLLAPSE}px; "
                f"padding-bottom: {bottom - _COLLAPSE}px; }}"]
    if bpad != 5:
        rows.append(f"{bar} button, {bar} menubutton > button, {bar} splitbutton > button, "
                    f"{bar} splitbutton > menubutton > button {{ min-height: 24px; padding-top: {bpad}px; padding-bottom: {bpad}px; }}")
        rows.append(f"{bar} entry, {bar} spinbutton, {bar} dropdown > button {{ min-height: {_SLIM_BUTTON}px; }}")
        # Files: path buttons keep their own flat 24 px and sit closer to the path bar's edge.
        rows.append(f"{bar} .nautilus-path-button {{ padding-top: 0; padding-bottom: 0; margin-top: 1px; margin-bottom: 1px; }}")
    if height < GNOME_HEIGHT:
        # Files: the hidden search field's filter button adds 5 px above and below.
        rows.append(f"{bar} .nautilus-query-editor > menubutton > button {{ margin-top: 0; margin-bottom: 0; }}")
    return "\n".join(rows) + "\n"


def gtk4_css(s: Settings, dark: Tokens, light: Tokens | None = None) -> str:
    if not active(s):
        return ""
    s = s.normalized()
    out = [COMMENT, _height_rules(s.header_height, gtk3=False)]
    if header_color(s, dark) is not None:
        h = s.header_height
        if light is not None:
            for name, t in (("light", light), ("dark", dark)):
                out.append(f"@media (prefers-color-scheme: {name}) {{\n:root {{ --lg-header-bg: {header_color(s, t).css}; }}\n}}\n")
        else:
            out.append(f":root {{ --lg-header-bg: {header_color(s, dark).css}; }}\n")
        # Two bands: header glass on top, the usual window glass below.
        band = (f"linear-gradient(to bottom, var(--lg-header-bg) {h}px, "
                f"var(--window-bg-color) {h}px)")
        out.append(f"window.background:not(.popup):not(.tooltip) {{ background-color: transparent; background-image: {band}; }}\n")
        # Windows that have no header bar at the top would show the band, so they keep one colour.
        out.append("window.background.dialog.message, window.background.solid-csd { "
                   "background-image: none; background-color: var(--window-bg-color); }\n")
    return "".join(out)


def ssd_frame_css(s: Settings) -> str:
    """Title bars GNOME draws itself, for X11 apps (Steam, Wine and Java apps, Qt apps with
    "Qt apps get the same title bar", Electron apps on X11 with their system title bar).

    GNOME draws them in a small helper, mutter-x11-frames, a libadwaita app that reads this
    style sheet like any other. It builds each frame from a header bar with the
    .default-decoration class, which libadwaita keeps for dialogs with only a close button:
    a 37 px bar with 30 px buttons. Next to the 47 px bars of every other app those windows
    looked like they came from a different desktop, so the frames get the normal bar: the
    same height (the user's header height, if they set one) and the same 34 px buttons.
    Real dialogs are untouched: only the frames window carries .ssd-frame. Always written,
    since GNOME's own frame never matches the other bars."""
    h = s.normalized().header_height
    top, bottom, bpad = _padding(h)
    bar = "window.ssd-frame headerbar.default-decoration"
    return ("/* ---- title bars GNOME draws for X11 apps: the same bar as every other app ---- */\n"
            f"{bar} {{ min-height: {h}px; }}\n"
            f"{bar} > windowhandle > box {{ padding: {top}px 7px {bottom}px 7px; }}\n"
            f"{bar} windowcontrols > button {{ min-height: 24px; min-width: 24px; padding: {bpad}px 5px; }}\n"
            f"{bar} windowcontrols > button > image {{ padding: 4px; }}\n")


# Coloured dots: close, minimize, maximize, in the colours people know window buttons by.
DOT_COLOURS = {"close": "#ff5f57", "minimize": "#febc2e", "maximize": "#28c840"}
_DOT_GLYPH = "rgba(0, 0, 0, 0.6)"        # the glyph on a dot, shown while the pointer is on it


def window_buttons_css(s: Settings, gtk3: bool = False) -> str:
    """The style the user picked for window buttons (Settings.window_buttons), on top of the
    sheet's own flat buttons with a rounded square tile on hover ("square").

    round: the same, with a circle for the tile, as GNOME's own window buttons are round.
    sharp: the same, with a plain square tile (no rounded corners).
    dots: no tile; each button is a 16 px dot in its colour with its glyph hidden, the glyph
    showing while the pointer is on the button; grey dots while the window isn't focused.
    The button keeps its full size, so it is as easy to hit as before.
    GNOME's frames for X11 apps read the GTK 4 sheet, so they follow too."""
    style = s.normalized().window_buttons
    if style == "square":
        return ""
    radius = "0" if style == "sharp" else "9999px"
    if gtk3:
        btn = ".titlebutton, headerbar .titlebutton, .titlebar .titlebutton"
        out = ["/* ---- window buttons: the style picked in Fedora Glass ---- */",
               f"{btn} {{ border-radius: {radius}; }}"]
        if style == "dots":
            for cls, colour in DOT_COLOURS.items():
                sel = ", ".join(f"{p} .titlebutton.{cls}{state}" for p in ("headerbar", ".titlebar")
                                for state in ("", ":hover", ":active"))
                out.append(f"{sel} {{ background-color: {colour}; background-clip: content-box; "
                           "box-shadow: none; padding: 4px; -gtk-icon-transform: scale(0.625); }")
                rest = ", ".join(f"{p} .titlebutton.{cls}" for p in ("headerbar", ".titlebar"))
                out.append(f"{rest} {{ color: transparent; }}")
                # The glyph shows on the button under the pointer; as strong as the rest rule
                # plus a state, so it wins.
                hover = ", ".join(f"{p} .titlebutton.{cls}{state}" for p in ("headerbar", ".titlebar")
                                  for state in (":hover", ":active"))
                out.append(f"{hover} {{ color: {_DOT_GLYPH}; }}")
            out.append("headerbar .titlebutton:backdrop:not(:hover), .titlebar .titlebutton:backdrop:not(:hover) "
                       "{ background-color: alpha(@headerbar_fg_color, 0.25); }")
        return "\n".join(out) + "\n"
    out = ["/* ---- window buttons: the style picked in Fedora Glass ---- */",
           f"windowcontrols > button {{ border-radius: {radius}; }}"]
    if style == "dots":
        out.append("windowcontrols > button, windowcontrols > button:hover, windowcontrols > button:active, "
                   "windowcontrols > button.close:hover, windowcontrols > button.close:active "
                   "{ background-color: transparent; box-shadow: none; }")
        for cls, colour in DOT_COLOURS.items():
            sel = ", ".join(f"windowcontrols > button.{cls}{state} > image" for state in ("", ":hover", ":active"))
            out.append(f"{sel} {{ background-color: {colour}; border-radius: 9999px; padding: 3px; "
                       "-gtk-icon-size: 10px; }")
            out.append(f"windowcontrols > button.{cls} > image {{ color: transparent; }}")
            out.append(f"windowcontrols > button.{cls}:hover > image, windowcontrols > button.{cls}:active > image "
                       f"{{ color: {_DOT_GLYPH}; }}")
        out.append("windowcontrols > button:backdrop:not(:hover) > image "
                   "{ background-color: color-mix(in srgb, currentColor 25%, transparent); }")
    return "\n".join(out) + "\n"


def gtk3_css(s: Settings, t: Tokens, least: float = 0.0) -> str:
    """least: the bar's fill is never clearer than this. readable_alpha's sum is for glass
    as dark or light as the sheet itself. A GTK 3 theme the user kept can be dark on a light
    desktop or light on a dark one: there the caller passes the window's own fill, or the
    title would stand in the sheet's text colour on the other kind of glass (1.4:1 to 1.7:1)."""
    if not active(s):
        return ""
    s = s.normalized()
    out = [COMMENT, _height_rules(s.header_height, gtk3=True)]
    c = header_color(s, t)
    if c is not None:
        c = c.with_alpha(max(c.a, least))
        out.append(f"headerbar, .titlebar, headerbar:backdrop, .titlebar:backdrop {{ background-color: {c.css}; }}\n")
    return "".join(out)


def ptyxis_titlebar(s: Settings, t: Tokens, window_opacity: float):
    """Colour for Ptyxis's top bar, so it reads as the same glass as other header bars.

    Ptyxis draws the bar over its window background, which already has the terminal's
    opacity, so the bar adds just enough to land on the header's alpha (or the
    window glass alpha when the user hasn't set one)."""
    s = s.normalized()
    target = t.window.a if s.header_opacity is None or s.reduce_transparency else header_alpha(s, t)
    if window_opacity >= 1.0:
        alpha = 0.0
    else:
        alpha = max(0.0, 1.0 - (1.0 - target) / (1.0 - window_opacity))
    return t.window.with_alpha(round(alpha, 3))

