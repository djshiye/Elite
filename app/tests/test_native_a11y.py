"""QuietPages' checks and its switch (native/a11y.py); the hook itself is tested in a real Qt Quick scene
in integration/test_quiet_pages.py."""
import PySide6.QtGui  # noqa: F401 - Qt's GUI library loaded, as in the app

from elite_app.native import a11y
from elite_app.native.a11y import INSTALL, UPDATE, QuietPages


class FakeLoader:
    def __init__(self, version="6.10.2", missing=()):
        self.version, self.missing = version, set(missing)
        self.installs = []

    def qt_version(self):
        return self.version

    def function(self, lib, name, argtypes, restype):
        if name in self.missing:
            return None
        if name == INSTALL:
            def install(handler):
                self.installs.append(handler)
                return 0x5150 if len(self.installs) == 1 else None
            return install
        if name == UPDATE:
            return lambda ev: None
        return None


def test_turned_off():
    q = QuietPages(allow=False, active=lambda: True)
    assert not q.available and "turned off" in q.notes[0]


def test_only_on_a_qt_we_tested():
    q = QuietPages(loader=FakeLoader(version="6.9.3"), active=lambda: True)
    assert not q.available and "6.9 is not one we tested" in q.notes[0]


def test_needs_the_hook():
    for name in (INSTALL, UPDATE):
        q = QuietPages(loader=FakeLoader(missing=[name]), active=lambda: True)
        assert not q.available and "not available" in q.notes[0]


def test_layout_is_checked_on_real_objects(monkeypatch):
    assert QuietPages(loader=FakeLoader(), active=lambda: True).available
    monkeypatch.setattr(a11y, "PARENT", 24)
    q = QuietPages(loader=FakeLoader(), active=lambda: True)
    assert not q.available and "layout" in q.notes[0]


def test_in_qts_hook_exactly_while_accessibility_is_on():
    on = [False]
    loader = FakeLoader()
    q = QuietPages(loader=loader, active=lambda: on[0])
    q._pages = 1                       # attached (a real scene is in the integration test)
    q.prepare()
    assert not q.installed and loader.installs == []
    on[0] = True
    q.prepare()
    q.prepare()
    assert q.installed and loader.installs == [q._handler_ptr]
    on[0] = False
    q.prepare()
    assert not q.installed and loader.installs[-1] == 0x5150      # the hook that was there before is back
    on[0] = True
    q.prepare()
    q.close()
    assert not q.installed and loader.installs[-1] is None


def test_nothing_before_it_is_attached():
    loader = FakeLoader()
    q = QuietPages(loader=loader, active=lambda: True)
    q.prepare()
    assert not q.installed and loader.installs == []
