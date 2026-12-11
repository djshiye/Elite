import ctypes

import pytest

from elite_app.native import wayland
from elite_app.native.wayland import HANDLE, MARGINS, THUNK, TILING, QtWaylandPrivate


class FakeLoader:
    """Stands in for Qt: `missing` hides symbols, `thunks` are the exported offsets."""

    def __init__(self, platform="wayland", version="6.10.2", thunks=(16,), missing=(), handle=0x1000, tiling=5):
        self.platform, self.version, self.thunks, self.missing = platform, version, set(thunks), set(missing)
        self.handle, self.tiling_value = handle, tiling
        self.margin_calls, self.tiling_calls = [], []

    def platform_name(self):
        return self.platform

    def qt_version(self):
        return self.version

    def address(self, window):
        return window

    def function(self, lib, name, argtypes, restype):
        if name in self.missing:
            return None
        if name == HANDLE:
            return lambda w: self.handle
        if name == MARGINS:
            return lambda w, m: self.margin_calls.append((w, list((ctypes.c_int * 4).from_address(m))))
        if name == TILING:
            return lambda this: self.tiling_calls.append(this) or self.tiling_value
        if name in {THUNK.format(n) for n in self.thunks}:
            return lambda: None
        return None


def make(**kw):
    loader = FakeLoader(**kw)
    return loader, QtWaylandPrivate(loader=loader)


def test_everything_on():
    loader, wl = make()
    assert wl.margins_available and wl.tiling_available and wl.offset == 16 and wl.notes == []
    assert wl.set_margins(7, 20) is True
    assert loader.margin_calls == [(7, [20, 20, 20, 20])]


def test_allow_false_turns_everything_off():
    wl = QtWaylandPrivate(allow=False, loader=FakeLoader())
    assert not wl.margins_available and not wl.tiling_available and len(wl.notes) == 1
    assert wl.set_margins(1, 20) is False and wl.tiling(1) is None


def test_not_wayland():
    loader, wl = make(platform="xcb")
    assert not wl.margins_available and not wl.tiling_available
    assert len(wl.notes) == 1 and "xcb" in wl.notes[0]


@pytest.mark.parametrize("version", ["6.10.0", "6.10.2", "6.11.1", "6.12.0"])
def test_tested_versions_on(version):
    _, wl = make(version=version)
    assert wl.margins_available and wl.tiling_available


@pytest.mark.parametrize("version", ["6.13.0", "6.9.3", "6.1.0", "7.0.0", "5.15.2"])
def test_untested_versions_off(version):
    _, wl = make(version=version)
    assert not wl.margins_available and not wl.tiling_available
    assert len(wl.notes) == 1 and version[:3] in wl.notes[0]


def test_allowlist_is_exactly_what_ci_tests():
    assert wayland.TESTED_QT == ("6.10", "6.11", "6.12")


def test_missing_handle_turns_all_off():
    _, wl = make(missing=[HANDLE])
    assert not wl.margins_available and not wl.tiling_available and len(wl.notes) == 1


def test_missing_margins_symbol_keeps_tiling():
    _, wl = make(missing=[MARGINS])
    assert not wl.margins_available and wl.tiling_available and len(wl.notes) == 1


def test_missing_tiling_symbol_keeps_margins():
    _, wl = make(missing=[TILING])
    assert wl.margins_available and not wl.tiling_available and wl.offset is None and len(wl.notes) == 1


def test_thunk_missing():
    _, wl = make(thunks=())
    assert wl.margins_available and not wl.tiling_available and wl.offset is None and len(wl.notes) == 1


def test_thunk_ambiguous():
    _, wl = make(thunks=(8, 16))
    assert wl.margins_available and not wl.tiling_available and wl.offset is None
    assert "ambiguous" in wl.notes[0]


@pytest.mark.parametrize("offset", [8, 24, 128])
def test_other_offsets_are_read_not_assumed(offset):
    loader, wl = make(thunks=(offset,))
    assert wl.offset == offset
    wl.tiling(1)
    assert loader.tiling_calls == [0x1000 - offset]


def test_tiling_pointer_arithmetic_and_value():
    loader, wl = make(handle=0x7F0000001010, thunks=(16,), tiling=13)
    assert wl.tiling(1) == 13
    assert loader.tiling_calls == [0x7F0000001010 - 16]


def test_tiling_zero_is_floating_not_unknown():
    _, wl = make(tiling=0)
    assert wl.tiling(1) == 0


def test_null_handle_never_calls_margins():
    loader, wl = make(handle=None)
    assert wl.set_margins(1, 20) is False
    assert loader.margin_calls == []
    assert wl.tiling(1) is None and loader.tiling_calls == []
    # one note per kind, however often it is asked
    wl.set_margins(1, 20)
    wl.tiling(1)
    assert len(wl.notes) == 2


def test_handle_zero_counts_as_null():
    loader, wl = make(handle=0)
    assert wl.set_margins(1, 0) is False and loader.margin_calls == []


def test_margins_value_is_passed_for_all_sides():
    loader, wl = make()
    wl.set_margins(3, 0)
    assert loader.margin_calls[-1][1] == [0, 0, 0, 0]
