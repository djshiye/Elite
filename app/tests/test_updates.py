import pytest

from elite_app.backends.updates import parse_report


def test_parse_report():
    r = parse_report('{"bundle": {"installed": "1.0", "available": "1.1"}, "modules": ['
                     '{"id": "spawn", "installed": "1.8.0", "available": "1.9.0", "notes": "n"},'
                     '{"id": "clipperino", "installed": "2.0.2"}], "command": "sudo pacman -Syu elite"}')
    assert r.has_update and [u.id for u in r.pending] == ["spawn"]
    assert r.command == "sudo pacman -Syu elite"


def test_up_to_date():
    r = parse_report('{"bundle": {"installed": "1.0"}, "modules": []}')
    assert not r.has_update


@pytest.mark.parametrize("text", ["nope", '{"modules": 3}', '"x"'])
def test_garbage(text):
    with pytest.raises(ValueError):
        parse_report(text)
