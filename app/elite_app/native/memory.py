"""Gives freed heap memory back to the system.

The app makes many short-lived objects at start-up (every page made ahead, the stages drawn once to warm
the graphics driver) and when a long page is let go. glibc keeps the memory they freed for the process to
reuse, so it still counts against the app. malloc_trim(0) hands the free pages back. Called while the app
is idle; elsewhere than glibc (musl has no malloc_trim) it does nothing."""
import ctypes
import logging

log = logging.getLogger(__name__)
_trim = None
_looked = False


def give_back() -> bool:
    """Returns True when glibc gave memory back."""
    global _trim, _looked
    if not _looked:
        _looked = True
        try:
            fn = ctypes.CDLL(None).malloc_trim       # the process's own C library, never a path
            fn.argtypes = [ctypes.c_size_t]
            fn.restype = ctypes.c_int
            _trim = fn
        except (OSError, AttributeError):
            log.debug("malloc_trim is not available: freed memory stays with the process")
    return bool(_trim(0)) if _trim is not None else False
