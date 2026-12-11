import ctypes

from elite_app.native import memory


def _fresh(monkeypatch):
    monkeypatch.setattr(memory, "_trim", None)
    monkeypatch.setattr(memory, "_looked", False)


def test_gives_memory_back_through_the_c_library(monkeypatch):
    _fresh(monkeypatch)
    calls = []

    class Trim:                       # a C function: ctypes sets its argument and result types
        def __call__(self, pad):
            calls.append(pad)
            return 1

    class Libc:
        malloc_trim = Trim()

    monkeypatch.setattr(ctypes, "CDLL", lambda name: Libc() if name is None else None)
    assert memory.give_back() is True
    assert memory.give_back() is True
    assert calls == [0, 0]


def test_does_nothing_without_malloc_trim(monkeypatch):
    _fresh(monkeypatch)

    class Musl:
        pass

    monkeypatch.setattr(ctypes, "CDLL", lambda name: Musl())
    assert memory.give_back() is False
    assert memory.give_back() is False


def test_real_call_is_harmless():
    # On the test system (glibc) it really runs; elsewhere it is a no-op. Either way it returns a bool.
    assert memory.give_back() in (True, False)
