import pytest

pytest.importorskip("PySide6.QtCore")

from elite_app.native.window import start_size  # noqa: E402


# Expected numbers come from the prototype's own start_size (tools/run_window.py).
@pytest.mark.parametrize("avail, card", [
    ((1920, 1200), (1180, 700)),    # roomy screen: the full card
    ((1280, 800), (1103, 654)),
    ((1366, 768), (1115, 662)),
    ((1536, 928), (1180, 700)),     # 1920 x 1200 at 125%
    ((1280, 768), (1079, 640)),     # 1920 x 1152 at 150%
])
def test_start_size_table(avail, card):
    assert start_size(*avail) == card


def test_start_size_never_below_minimum():
    assert start_size(400, 300) == (640, 520)
    assert start_size(0, 0) == (640, 520)
    # Each side is clamped on its own.
    assert start_size(800, 600) == (747, 520)


def test_start_size_grows_on_bigger_screens():
    assert start_size(1920, 1080) == (1180, 700)
    assert start_size(2560, 1440) == (1638, 881)       # more room for the Overview
    assert start_size(10000, 10000) == (1770, 933)     # never more than 1.5 times as wide
