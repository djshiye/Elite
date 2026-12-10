"""Terminal colours derived from tokens, shared by every terminal-like target.

One 16-colour palette is derived per scheme so Ptyxis, GNOME Terminal, btop,
micro and the editor terminals all agree. Hues are fixed (a terminal needs red
to look red) but nudged towards the accent, and lightness is solved against the
background so text stays legible whatever the frost slider does.
"""

from __future__ import annotations

import colorsys
import functools
import re
from dataclasses import dataclass
from typing import Any

from ..color import Color, ensure_contrast, from_hsl as _from_hsl
from ..palette import Tokens

ANSI_NAMES = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")

# Hue in degrees for ANSI 1..6 (red, green, yellow, blue, magenta, cyan).
_HUES = (4, 140, 42, 214, 284, 184)


@dataclass(frozen=True)
class TermPalette:
    bg: Color            # opaque; the window's opacity is applied separately
    fg: Color
    cursor: Color
    cursor_fg: Color
    selection_bg: Color
    selection_fg: Color
    ansi: tuple[Color, ...]   # 16 entries: 0-7 normal, 8-15 bright
    dim: Color           # comments, autosuggestions, inactive text
    accent: Color

    def named(self) -> dict[str, Color]:
        out = {}
        for i, n in enumerate(ANSI_NAMES):
            out[n] = self.ansi[i]
            out["bright_" + n] = self.ansi[i + 8]
        return out


def _chip_grey(bg: Color, fg: Color, white: Color) -> Color:
    """Bright black on dark glass. Prompts such as starship and powerline use it as the
    background of their segments, with normal and white text on it; it is also dim text
    (comments, suggestions) on the terminal's own background. A grey between the two:
    the lightest one that still carries normal text at 4.5:1 and white at 3:1, and never
    below 2.8:1 on the background. 1.5.0 used a mid grey for dim text only (4.3:1), so
    the text inside segments read at about 2:1."""
    best, score = fg.mix(bg, 0.6), -1.0
    for i in range(101):
        c = fg.mix(bg, 0.40 + 0.005 * i)
        s = min(fg.contrast(c) / 4.5, white.contrast(c) / 3.0, c.contrast(bg) / 2.8)
        if s > score:
            best, score = c, s
    return best


def _hue_of(c: Color) -> float:
    return colorsys.rgb_to_hls(c.r, c.g, c.b)[0]


def derive(t: Tokens) -> TermPalette:
    return _derive(t.dark, t.parts["terminal"]["view"].with_alpha(1.0), t.fg.with_alpha(1.0),
                   t.accent.with_alpha(1.0), t.accent_text.with_alpha(1.0))


# One Apply derives the same palette for each of a dozen terminals and editors, and the
# search for each colour is most of their render time. The palette depends on these five
# values alone, and is frozen, so the same one is handed to all of them.
@functools.lru_cache(maxsize=8)
def _derive(dark: bool, bg: Color, fg: Color, accent: Color, accent_text: Color) -> TermPalette:
    acc_h = _hue_of(accent)

    def hue_shift(h: float) -> float:
        # Pull each hue 10% of the way round towards the accent hue.
        d = ((acc_h - h / 360 + 0.5) % 1.0) - 0.5
        return h / 360 + d * 0.10

    if dark:
        normal, bright = (0.64, 0.58), (0.76, 0.78)       # (lightness, saturation)
    else:
        normal, bright = (0.36, 0.72), (0.28, 0.80)

    ansi: list[Color] = [Color(0, 0, 0)] * 16
    for i, h in enumerate(_HUES, start=1):
        hh = hue_shift(h)
        ansi[i] = ensure_contrast(_from_hsl(hh, normal[1], normal[0]), bg, 4.6)
        ansi[i + 8] = ensure_contrast(_from_hsl(hh, bright[1], bright[0]), bg, 5.6)

    if dark:
        ansi[0] = ensure_contrast(bg.mix(fg, 0.20), bg, 2.4)
        ansi[7] = fg.mix(bg, 0.12)
        ansi[8] = _chip_grey(bg, fg, ansi[7])
        ansi[15] = fg
    else:
        ansi[0] = fg.mix(bg, 0.10)
        ansi[7] = ensure_contrast(bg.mix(fg, 0.30), bg, 3.0)
        ansi[8] = ensure_contrast(fg.mix(bg, 0.50), bg, 4.2)
        ansi[15] = fg.mix(bg, 0.0)
    sel = bg.mix(accent, 0.36 if dark else 0.28)
    return TermPalette(
        bg=bg, fg=fg, cursor=accent_text, cursor_fg=bg,
        selection_bg=sel, selection_fg=fg, ansi=tuple(ansi),
        dim=ansi[8], accent=ensure_contrast(accent_text, bg, 4.5),
    )


# ---- Ptyxis ---------------------------------------------------------------
PTYXIS_PALETTE_NAME = "Fedora Glass"


def _ptyxis_section(name: str, p: TermPalette, titlebar: Color | None = None) -> str:
    lines = [f"[{name}]", f"Background={p.bg.hex6}", f"Foreground={p.fg.hex6}",
             f"Cursor={p.cursor.hex6}"]
    if titlebar is not None:
        # Ptyxis paints its top bar from these, above our gtk.css, and keeps their alpha.
        lines += [f"TitlebarBackground={titlebar.hex8}", f"TitlebarForeground={p.fg.hex6}"]
    lines += [f"Color{i}={c.hex6}" for i, c in enumerate(p.ansi)]
    return "\n".join(lines) + "\n"


def ptyxis_palette(dark: Tokens, light: Tokens, titlebar: dict[str, Color] | None = None) -> str:
    """A .palette file for ~/.local/share/org.gnome.Ptyxis/palettes/ with both schemes.
    `titlebar` maps "dark"/"light" to the top bar colour (with alpha)."""
    tb = titlebar or {}
    head = f"[Palette]\nName={PTYXIS_PALETTE_NAME}\n"
    return (head + "\n" + _ptyxis_section("Light", derive(light), tb.get("light"))
            + "\n" + _ptyxis_section("Dark", derive(dark), tb.get("dark")))


# ---- GNOME Terminal ---------------------------------------------------------
def gvariant_str_list(colors: list[str]) -> str:
    return "[" + ", ".join(f"'{c}'" for c in colors) + "]"


# ---- btop ---------------------------------------------------------------------
def _grad(a: Color, b: Color, c: Color) -> tuple[str, str, str]:
    return a.hex6, b.hex6, c.hex6


def btop_theme(t: Tokens) -> str:
    p = derive(t)
    n = p.named()
    dim = p.dim
    meter_bg = p.bg.mix(p.fg, 0.16)
    rows: list[tuple[str, str]] = [
        ("main_bg", p.bg.hex6),     # unused while theme_background is false
        ("main_fg", p.fg.hex6),
        ("title", p.fg.hex6),
        ("hi_fg", p.accent.hex6),
        ("selected_bg", p.selection_bg.hex6),
        ("selected_fg", p.selection_fg.hex6),
        ("inactive_fg", dim.mix(p.bg, 0.25).hex6),
        ("graph_text", dim.hex6),
        ("meter_bg", meter_bg.hex6),
        ("proc_misc", n["cyan"].hex6),
        ("cpu_box", p.accent.mix(p.bg, 0.25).hex6),
        ("mem_box", n["green"].mix(p.bg, 0.25).hex6),
        ("net_box", n["magenta"].mix(p.bg, 0.25).hex6),
        ("proc_box", n["blue"].mix(p.bg, 0.25).hex6),
        ("div_line", p.fg.mix(p.bg, 0.78).hex6),
    ]
    grads = {
        "temp": (n["cyan"], n["yellow"], n["red"]),
        "cpu": (n["green"], n["yellow"], n["red"]),
        "free": (n["red"], n["yellow"], n["green"]),
        "cached": (n["blue"], n["cyan"], n["bright_cyan"]),
        "available": (n["green"], n["bright_green"], n["bright_cyan"]),
        "used": (n["cyan"], n["blue"], n["magenta"]),
        "download": (n["blue"], n["cyan"], n["bright_cyan"]),
        "upload": (n["magenta"], n["bright_magenta"], n["red"]),
        "process": (n["green"], n["yellow"], n["red"]),
    }
    for k, (a, b, c) in grads.items():
        rows += [(f"{k}_start", a.hex6), (f"{k}_mid", b.hex6), (f"{k}_end", c.hex6)]
    body = "\n".join(f'theme[{k}]="{v}"' for k, v in rows)
    return f"# Fedora Glass for btop\n{body}\n"


# ---- micro --------------------------------------------------------------------
def micro_colorscheme(t: Tokens) -> str:
    p = derive(t)
    n = p.named()
    cl = p.bg.mix(p.fg, 0.07)       # current line
    bar = p.bg.mix(p.fg, 0.12)

    def fb(fg: Color, bg: Color | None = None, attr: str = "") -> str:
        s = fg.hex6 + (f",{bg.hex6}" if bg else "")
        return f'"{attr + " " if attr else ""}{s}"'

    links = [
        ("default", fb(p.fg)),            # no background: the terminal's glass shows through
        ("comment", fb(p.dim, attr="italic")),
        ("identifier", fb(n["blue"])),
        ("identifier.class", fb(n["bright_cyan"])),
        ("identifier.var", fb(p.fg)),
        ("constant", fb(n["yellow"])),
        ("constant.number", fb(n["yellow"])),
        ("constant.string", fb(n["green"])),
        ("constant.string.char", fb(n["green"])),
        ("constant.specialChar", fb(n["bright_green"])),
        ("symbol", fb(n["cyan"])),
        ("symbol.operator", fb(n["cyan"])),
        ("symbol.brackets", fb(p.fg.mix(p.bg, 0.2))),
        ("type", fb(n["bright_cyan"])),
        ("type.keyword", fb(n["magenta"])),
        ("statement", fb(n["magenta"], attr="bold")),
        ("preproc", fb(n["red"])),
        ("special", fb(n["bright_blue"])),
        ("underlined", fb(p.accent, attr="underline")),
        ("error", fb(n["bright_red"], attr="bold")),
        ("todo", fb(n["bright_yellow"], attr="bold")),
        ("diff-added", fb(n["green"])),
        ("diff-modified", fb(n["yellow"])),
        ("diff-deleted", fb(n["red"])),
        ("gutter-error", fb(n["bright_red"])),
        ("gutter-warning", fb(n["yellow"])),
        ("line-number", fb(p.dim)),
        ("current-line-number", fb(p.accent, attr="bold")),
        ("indent-char", fb(p.dim.mix(p.bg, 0.5))),
        ("cursor-line", fb(cl)),          # micro takes just the line colour here
        ("color-column", fb(bar)),
        ("statusline", fb(p.fg, bar)),
        ("tabbar", fb(p.fg, bar)),
        ("tabbar.active", fb(p.accent, bar, "bold")),
        ("scrollbar", fb(p.accent.mix(p.bg, 0.4))),
        ("divider", fb(p.dim.mix(p.bg, 0.5))),
        ("match-brace", fb(p.bg, p.accent)),
        ("tab-error", fb(p.fg, n["red"].mix(p.bg, 0.6))),
        ("trailingws", fb(p.fg, n["red"].mix(p.bg, 0.6))),
        ("message", fb(p.fg, bar)),
        ("selection", fb(p.selection_fg, p.selection_bg)),
    ]
    body = "\n".join(f"color-link {k} {v}" for k, v in links)
    return f"# Fedora Glass for micro\n{body}\n"


# ---- terminals with an include line (Kitty, Ghostty, Alacritty, Foot, WezTerm) --------------
# Each gets a file of its own with the colours and opacity, and (except WezTerm) one marked
# block in the user's own settings that points at it. Restore takes exactly that block away.
BLOCK_BEGIN = "Fedora Glass: begin"
BLOCK_END = "Fedora Glass: end"
_BLOCK_NOTE = " (Restore original in Fedora Glass takes these lines away)"
_HEAD = "# Fedora Glass colours for {name}. Written by Fedora Glass; Restore original takes it away.\n"


def _fmt_opacity(o: float) -> str:
    return f"{o:g}"


def kitty_conf(p: TermPalette, opacity: float) -> str:
    rows = [("foreground", p.fg.hex6), ("background", p.bg.hex6),
            ("selection_foreground", p.selection_fg.hex6), ("selection_background", p.selection_bg.hex6),
            ("cursor", p.cursor.hex6), ("cursor_text_color", p.cursor_fg.hex6)]
    rows += [(f"color{i}", c.hex6) for i, c in enumerate(p.ansi)]
    rows.append(("background_opacity", _fmt_opacity(opacity)))
    return _HEAD.format(name="Kitty") + "".join(f"{k} {v}\n" for k, v in rows)


def ghostty_conf(p: TermPalette, opacity: float) -> str:
    rows = [("background", p.bg.hex6), ("foreground", p.fg.hex6),
            ("cursor-color", p.cursor.hex6), ("cursor-text", p.cursor_fg.hex6),
            ("selection-background", p.selection_bg.hex6), ("selection-foreground", p.selection_fg.hex6)]
    rows += [("palette", f"{i}={c.hex6}") for i, c in enumerate(p.ansi)]
    rows.append(("background-opacity", _fmt_opacity(opacity)))
    return _HEAD.format(name="Ghostty") + "".join(f"{k} = {v}\n" for k, v in rows)


def alacritty_toml(p: TermPalette, opacity: float) -> str:
    names = ANSI_NAMES

    def table(title: str, rows: list[tuple[str, str]]) -> str:
        return f"[{title}]\n" + "".join(f'{k} = "{v}"\n' for k, v in rows) + "\n"

    return (_HEAD.format(name="Alacritty")
            + "\n" + table("colors.primary", [("background", p.bg.hex6), ("foreground", p.fg.hex6)])
            + table("colors.cursor", [("text", p.cursor_fg.hex6), ("cursor", p.cursor.hex6)])
            + table("colors.selection", [("text", p.selection_fg.hex6), ("background", p.selection_bg.hex6)])
            + table("colors.normal", [(n, p.ansi[i].hex6) for i, n in enumerate(names)])
            + table("colors.bright", [(n, p.ansi[i + 8].hex6) for i, n in enumerate(names)])
            + f"[window]\nopacity = {_fmt_opacity(opacity)}\n")


def foot_ini(p: TermPalette, opacity: float) -> str:
    def h(c: Color) -> str:
        return c.hex6.lstrip("#")

    rows = [("alpha", _fmt_opacity(opacity)), ("foreground", h(p.fg)), ("background", h(p.bg))]
    rows += [(f"regular{i}", h(p.ansi[i])) for i in range(8)]
    rows += [(f"bright{i}", h(p.ansi[i + 8])) for i in range(8)]
    rows += [("selection-foreground", h(p.selection_fg)), ("selection-background", h(p.selection_bg))]
    return (_HEAD.format(name="Foot") + "[colors]\n" + "".join(f"{k}={v}\n" for k, v in rows)
            + f"\n[cursor]\ncolor={h(p.cursor_fg)} {h(p.cursor)}\n")


WEZTERM_SCHEME_NAME = "Fedora Glass"


def wezterm_scheme(p: TermPalette) -> str:
    def lst(cs) -> str:
        return "[" + ", ".join(f'"{c.hex6}"' for c in cs) + "]"

    return (_HEAD.format(name="WezTerm") + "[colors]\n"
            f'foreground = "{p.fg.hex6}"\nbackground = "{p.bg.hex6}"\n'
            f'cursor_bg = "{p.cursor.hex6}"\ncursor_fg = "{p.cursor_fg.hex6}"\ncursor_border = "{p.cursor.hex6}"\n'
            f'selection_fg = "{p.selection_fg.hex6}"\nselection_bg = "{p.selection_bg.hex6}"\n'
            f"ansi = {lst(p.ansi[:8])}\nbrights = {lst(p.ansi[8:])}\n\n"
            f'[metadata]\nname = "{WEZTERM_SCHEME_NAME}"\n')


def with_block(text: str, body: list[str], where: str = "top") -> str:
    """`text` with one marked block of `body` lines, replacing any block of ours already in it.
    The user's own lines are kept exactly, with their line endings; `where` is "top" or "end"."""
    from .apps import without_block
    rest = without_block(text, BLOCK_BEGIN, BLOCK_END)
    nl = "\r\n" if "\r\n" in rest else "\n"
    block = nl.join([f"# {BLOCK_BEGIN}{_BLOCK_NOTE}", *body, f"# {BLOCK_END}"]) + nl
    if where == "top":
        return block + rest
    if rest and not rest.endswith(("\n", "\r")):
        rest += nl
    return rest + block


# The general table and its import key, in every way TOML lets a name be written: general,
# "general" and 'general' are the same name, with spaces allowed around it and around a dot.
# A second table, or a second import, would be an error, and Alacritty then drops the whole file.
_G = r"""(?:general|"general"|'general')"""
_I = r"""(?:import|"import"|'import')"""
_GENERAL = re.compile(rf"^\s*\[\s*{_G}\s*\]\s*(#.*)?$")
_IMPORT = re.compile(rf"^\s*(?:{_G}\s*\.\s*)?{_I}\s*=")
_GENERAL_DOTTED = re.compile(rf"^\s*{_G}\s*\.")
_GENERAL_INLINE = re.compile(rf"^\s*{_G}\s*=")


def toml_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _toml(text: str) -> dict | None:
    """`text` as TOML says it, or None when it is not valid TOML."""
    import tomllib
    try:
        return tomllib.loads(text.removeprefix("\ufeff"))
    except (ValueError, RecursionError):
        return None


def _same_toml(a: Any, b: Any) -> bool:
    import json
    return json.dumps(a, sort_keys=True, default=repr) == json.dumps(b, sort_keys=True, default=repr)


def alacritty_has_import(text: str) -> bool:
    """The user's Alacritty settings (our own block aside) have an import list of their own,
    however it is written. alacritty_with_import leaves such a file alone; it also leaves one
    alone that has none, when the line cannot be added safely."""
    from .apps import without_block
    rest = without_block(text, BLOCK_BEGIN, BLOCK_END)
    if any(_IMPORT.match(ln) for ln in rest.removeprefix("\ufeff").splitlines()):
        return True
    said = _toml(rest)
    if said is None:
        return False
    general = said.get("general")
    return "import" in said or (isinstance(general, dict) and "import" in general)


def alacritty_with_import(text: str, path: str) -> str | None:
    """Alacritty's settings with `import = [path]` in the [general] table (made at the end when
    there is none). None when the user already has an import list of their own: two of
    them would be an error, so that file is left alone. None too when the line cannot be
    added without breaking the file.

    The place for the line is found by reading the text line by line, and that can be fooled
    (a header inside a string, a name spelled in a way nobody thought of). So when the user's
    file is valid TOML the result is read back: it has to be valid too, and say what the
    user's file said plus the import. A place that fails that is not used."""
    from .apps import without_block
    rest = without_block(text, BLOCK_BEGIN, BLOCK_END)
    if any(_IMPORT.match(ln) for ln in rest.removeprefix("\ufeff").splitlines()):
        return None
    before = _toml(rest)
    want: dict | None = None
    if before is not None:
        general = before.get("general", {})
        if "import" in before or not isinstance(general, dict) or "import" in general:
            return None     # an import of their own however it is written, or no table to add to
        want = {**before, "general": {**general, "import": [path]}}

    def good(out: str) -> bool:
        return before is None or _same_toml(_toml(out), want)

    nl = "\r\n" if "\r\n" in rest else "\n"
    imp = f"import = [{toml_string(path)}]"
    lines = rest.splitlines(keepends=True)
    # What each line says: without its line ending, and without a byte order mark before the first.
    says = [ln.rstrip("\r\n") for ln in lines]
    if says:
        says[0] = says[0].removeprefix("\ufeff")
    for i, ln in enumerate(lines):
        if _GENERAL.match(says[i]):
            new = list(lines)
            if not ln.endswith(("\n", "\r")):
                new[i] += nl
            block = nl.join([f"# {BLOCK_BEGIN}{_BLOCK_NOTE}", imp, f"# {BLOCK_END}"]) + nl
            new.insert(i + 1, block)
            if good(out := "".join(new)):
                return out
            # else: not the table's header after all (it stands inside a string): look further
    # General keys written without a [general] header (dotted, or one inline table) already make
    # the table: a second [general] would be an error and Alacritty would drop the whole file.
    dotted = False
    for ln in says:
        if ln.lstrip().startswith("["):
            break
        if _GENERAL_INLINE.match(ln):
            return None
        if _GENERAL_DOTTED.match(ln):
            dotted = True
            break
    at_top = with_block(rest, [f"general.{imp}"], "top")
    at_end = with_block(rest, ["[general]", imp], "end")
    return next((out for out in ((at_top, at_end) if dotted else (at_end, at_top)) if good(out)), None)
