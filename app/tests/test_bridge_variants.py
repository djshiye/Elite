"""Structured GSettings values to and from what QML holds, strictly by the key's type."""

import pytest
from gi.repository import GLib

from elite_app.bridge import variants
from elite_app.bridge.variants import ValueMismatch, from_json, from_text, is_jsonable, to_json, to_text

# Every structured type the vendored extensions use, with a value as GSettings holds it and as QML gets it.
CASES = [
    ("a{sd}", {"SIMPLE": 1.0, "RIPPLE": 1.25}, {"SIMPLE": 1.0, "RIPPLE": 1.25}),
    ("a{su}", {"firefox.desktop": 3}, {"firefox.desktop": 3}),
    ("a{si}", {"a": -2, "b": 7}, {"a": -2, "b": 7}),
    ("aa{ss}", [{"id": "files", "name": "Files"}, {}], [{"id": "files", "name": "Files"}, {}]),
    ("a(ib)", [(0, True), (2, False)], [[0, True], [2, False]]),
    ("a{sx}", {"org.gnome.Nautilus": 1765400000000}, {"org.gnome.Nautilus": 1765400000000}),
    ("(bi)", (True, 12), [True, 12]),
    ("(bs)", (False, "#3584e4"), [False, "#3584e4"]),
    ("aas", [["a", "b"], []], [["a", "b"], []]),
]


@pytest.mark.parametrize("t,held,plain", CASES)
def test_round_trip(t, held, plain):
    v = GLib.Variant(t, held)
    assert is_jsonable(t)
    assert to_json(v) == plain
    assert from_json(t, plain).equal(v)


def test_numbers_from_javascript_are_floats():
    # A JavaScript number arrives as a float; whole ones are fine for integer types.
    assert from_json("a{si}", {"a": 2.0}).unpack() == {"a": 2}
    assert from_json("(bi)", [True, 36.0]).unpack() == (True, 36)
    assert from_json("a{sd}", {"x": 1}).unpack() == {"x": 1.0}
    # Integer dictionary keys come back from JavaScript objects as text.
    assert from_json("a{id}", {"3": 0.5}).unpack() == {3: 0.5}


@pytest.mark.parametrize("t,value,sentence", [
    ("(bi)", [True], "Expected 2 values together."),
    ("a{si}", {"a": 1.5}, "Expected a whole number."),
    ("a(ib)", [[0, "x"]], "Expected on or off."),
    ("aa{ss}", [{"id": 3}], "Expected text."),
    ("a{su}", {"a": -1}, "That number is out of range."),
    ("a{si}", {"a": True}, "Expected a number."),
    ("a{sd}", {"a": float("nan")}, "Expected a finite number."),
    ("a{sd}", [1.0], "Expected a list of named values."),
    ("aas", "a", "Expected a list."),
    ("(bs)", [True, "a\x00b"], "That text has a character settings can't hold."),
    ("a{sx}", {"a": 2**60}, "That number is out of range."),
])
def test_refusals_are_sentences(t, value, sentence):
    with pytest.raises(ValueMismatch) as err:
        from_json(t, value)
    assert str(err.value) == sentence


def test_limits():
    with pytest.raises(ValueMismatch, match="too long"):
        from_json("as", ["x"] * (variants.MAX_ITEMS + 1))
    with pytest.raises(ValueMismatch, match="too long"):
        from_json("(bs)", [True, "x" * (variants.MAX_TEXT + 1)])
    deep = "a" * 20 + "s"
    value = "x"
    for _ in range(20):
        value = [value]
    with pytest.raises(ValueMismatch, match="nested too deeply"):
        from_json(deep, value)


def test_types_without_a_plain_form_go_as_text():
    for t in ("a{sv}", "mi", "v", "(sv)", "h"):
        assert not is_jsonable(t)
        with pytest.raises(ValueMismatch):
            from_json(t, {})
    v = from_text("a{sv}", "{'a': <1>, 'b': <'x'>}")
    assert v.get_type_string() == "a{sv}" and to_text(v) == "{'a': <1>, 'b': <'x'>}"
    with pytest.raises(ValueMismatch, match="Check brackets and quotes"):
        from_text("a{sv}", "{'a': <1>")
    with pytest.raises(ValueMismatch, match="Check brackets and quotes"):
        from_text("(bs)", "(1, 'x')")       # text must fit the key's type too
    assert not is_jsonable("a{s")          # broken types are never converted
