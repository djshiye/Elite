"""Structured GSettings values, to and from plain JSON-like values QML can show and edit.

GSettings keeps some settings as structured values: Spawn's app shortcuts are a list of
dictionaries (``aa{ss}``), Dash to Panel's hover animation is one number per style (``a{sd}``),
Spawn's menu button colours are a pair of "use it" and the colour (``(bs)``). QML gets these as
lists and objects; tuples become lists. Going back, the value is rebuilt strictly from the key's
type: anything that doesn't fit is refused with a plain sentence, never coerced into something else.

Types without a JSON form (maybe ``m``, variant ``v``, handles ``h``) are not converted; the app shows
those as GVariant text instead (``to_text`` / ``from_text``).
"""

from __future__ import annotations

import math

from gi.repository import GLib

# Integer ranges by GVariant type. 64-bit types stop at what JavaScript numbers hold exactly.
INT_RANGES = {"y": (0, 255), "n": (-2**15, 2**15 - 1), "q": (0, 2**16 - 1), "i": (-2**31, 2**31 - 1),
              "u": (0, 2**32 - 1), "x": (-2**53, 2**53), "t": (0, 2**53)}
STRING_TYPES = frozenset("sog")
MAX_ITEMS = 10_000          # a list or dictionary longer than this is not a setting anyone types in
MAX_TEXT = 64 * 1024


class ValueMismatch(ValueError):
    """A value that doesn't fit the setting's type. The message is a sentence to show."""


def _split(t: str, i: int = 0) -> tuple[str, int]:
    """The single complete type starting at t[i], and the index after it."""
    if i >= len(t):
        raise ValueError(f"incomplete type {t!r}")
    c = t[i]
    if c in "am":                       # array or maybe: one inner type follows
        inner, j = _split(t, i + 1)
        return c + inner, j
    if c == "(":
        j = i + 1
        while j < len(t) and t[j] != ")":
            _, j = _split(t, j)
        if j >= len(t):
            raise ValueError(f"unclosed tuple in {t!r}")
        return t[i:j + 1], j + 1
    if c == "{":
        _k, j = _split(t, i + 1)
        _v, j = _split(t, j)
        if j >= len(t) or t[j] != "}":
            raise ValueError(f"bad dictionary entry in {t!r}")
        return t[i:j + 1], j + 1
    return c, i + 1


def tuple_items(t: str) -> list[str]:
    """The member types of a tuple type such as ``(bs)``."""
    out, j = [], 1
    while t[j] != ")":
        item, j = _split(t, j)
        out.append(item)
    return out


def is_jsonable(t: str) -> bool:
    """True when values of this type have a JSON form (no maybe, variant or handle types)."""
    try:
        _whole, end = _split(t)
    except ValueError:
        return False
    if end != len(t):
        return False
    return not any(c in t for c in "mvh")


def to_json(value: GLib.Variant):
    """A GVariant as plain values: dictionaries with text keys, lists, numbers, text and booleans."""
    t = value.get_type_string()
    if not is_jsonable(t):
        raise ValueMismatch("This setting has no plain form.")
    return _to_json(value.unpack(), t)


def _to_json(v, t: str):
    c = t[0]
    if c == "a" and t[1] == "{":
        key_t, j = _split(t, 2)
        val_t, _ = _split(t, j)
        return {str(k): _to_json(x, val_t) for k, x in v.items()}
    if c == "a":
        return [_to_json(x, t[1:]) for x in v]
    if c == "(":
        return [_to_json(x, it) for x, it in zip(v, tuple_items(t), strict=True)]
    if c == "d":
        return float(v)
    if c in INT_RANGES:
        return int(v)
    return v


def from_json(t: str, value) -> GLib.Variant:
    """The GVariant of type ``t`` for a plain value, or ValueMismatch with a sentence to show."""
    if not is_jsonable(t):
        raise ValueMismatch("This setting can only be changed as text.")
    return GLib.Variant(t, _from_json(t, value, depth=0))


def _number(value, t: str):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueMismatch("Expected a number.")
    if not math.isfinite(value):
        raise ValueMismatch("Expected a finite number.")
    if t == "d":
        return float(value)
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueMismatch("Expected a whole number.")
        value = int(value)
    lo, hi = INT_RANGES[t]
    if not lo <= value <= hi:
        raise ValueMismatch("That number is out of range.")
    return value


def _key(t: str, key):
    """Dictionary keys arrive as text from JavaScript objects; turn them back into the key type."""
    if t in STRING_TYPES:
        if not isinstance(key, str):
            raise ValueMismatch("Expected text.")
        return key
    if t == "b":
        if key in ("true", "false"):
            return key == "true"
        raise ValueMismatch("Expected true or false.")
    try:
        n = float(key) if t == "d" else int(str(key), 10)
    except ValueError:
        raise ValueMismatch("Expected a number.") from None
    return _number(n, t)


def _from_json(t: str, value, depth: int):
    if depth > 16:
        raise ValueMismatch("That value is nested too deeply.")
    c = t[0]
    if c == "b":
        if not isinstance(value, bool):
            raise ValueMismatch("Expected on or off.")
        return value
    if c in STRING_TYPES:
        if not isinstance(value, str):
            raise ValueMismatch("Expected text.")
        if len(value) > MAX_TEXT:
            raise ValueMismatch("That text is too long.")
        if "\x00" in value:
            raise ValueMismatch("That text has a character settings can't hold.")
        if c == "o" and not GLib.Variant.is_object_path(value):
            raise ValueMismatch("Expected an object path.")
        if c == "g" and not GLib.Variant.is_signature(value):
            raise ValueMismatch("Expected a type signature.")
        return value
    if c in INT_RANGES or c == "d":
        return _number(value, c)
    if c == "a" and t[1] == "{":
        key_t, j = _split(t, 2)
        val_t, _ = _split(t, j)
        if not isinstance(value, dict):
            raise ValueMismatch("Expected a list of named values.")
        if len(value) > MAX_ITEMS:
            raise ValueMismatch("That list is too long.")
        return {_key(key_t, k): _from_json(val_t, v, depth + 1) for k, v in value.items()}
    if c == "a":
        if not isinstance(value, (list, tuple)):
            raise ValueMismatch("Expected a list.")
        if len(value) > MAX_ITEMS:
            raise ValueMismatch("That list is too long.")
        return [_from_json(t[1:], v, depth + 1) for v in value]
    if c == "(":
        items = tuple_items(t)
        if not isinstance(value, (list, tuple)) or len(value) != len(items):
            raise ValueMismatch(f"Expected {len(items)} values together.")
        return tuple(_from_json(it, v, depth + 1) for it, v in zip(items, value, strict=True))
    raise ValueMismatch("This setting can only be changed as text.")


def to_text(value: GLib.Variant) -> str:
    """GVariant text, as gsettings prints it (without type annotations)."""
    return value.print_(False)


def from_text(t: str, text: str) -> GLib.Variant:
    """Parse GVariant text against the key's type, or ValueMismatch with a sentence to show."""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueMismatch("That text is too long.")
    try:
        return GLib.Variant.parse(GLib.VariantType.new(t), text, None, None)
    except GLib.Error:
        raise ValueMismatch("That isn't a valid value for this setting. Check brackets and quotes.") from None
