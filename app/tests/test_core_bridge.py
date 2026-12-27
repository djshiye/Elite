"""The bridge to the core library. Runs when core/ is next to the app (or ELITE_CORE_DIR points at it)."""
import os
import sys
from pathlib import Path

import pytest

CORE = Path(os.environ.get("ELITE_CORE_DIR") or Path(__file__).resolve().parents[2] / "core")
if not (CORE / "elite/modules.py").is_file():
    pytest.skip("the core library isn't here", allow_module_level=True)
sys.path.insert(0, str(CORE))

from elite import modules as core_modules  # noqa: E402
from elite import registry as core_registry  # noqa: E402
from elite import updates as core_updates  # noqa: E402

from elite_app.backends.core import report_from_core, to_status  # noqa: E402
from elite_app.registry import parse_manifest  # noqa: E402


def _ms(**kw):
    base = dict(id="m", name="M", category="tools", origin="own", version="1.0", parts=("extension",),
                installed=True, enabled=True, state="active")
    return core_modules.ModuleStatus(**{**base, **kw})


def test_status_mapping():
    assert to_status(_ms()).state == "on"
    assert to_status(_ms(enabled=False, state="inactive")).state == "off"
    st = to_status(_ms(state="error", error="boom"))
    assert st.state == "error" and st.detail == "boom"
    assert to_status(_ms(state="waiting-for-login")).state == "needs-relogin"
    # It failed, and another version of it is installed by now: that one starts at the next login.
    st = to_status(_ms(state="error", error="boom", needs_relogin=True))
    assert st.state == "needs-relogin" and "boom" not in st.detail
    assert to_status(_ms(state="out-of-date", needs_relogin=True)).state == "needs-relogin"
    st = to_status(_ms(needs_relogin=True))
    assert st.state == "on" and "Log out" in st.detail
    # Which of them still runs the version from before: only the one that works.
    assert st.waits and not to_status(_ms()).waits
    assert not any(to_status(_ms(state=s, needs_relogin=True)).waits for s in ("error", "out-of-date", "waiting-for-login"))
    assert "Another extension" in to_status(_ms(clashing=["x@y"])).detail
    st = to_status(_ms(installed=False, enabled=False, state="not-installed"))
    assert st.state == "not-installed" and not st.can_install and "Reinstall Elite" in st.detail
    # A community extension Elite installs from extensions.gnome.org: offered, not "reinstall".
    st = to_status(_ms(origin="third-party", installed=False, enabled=False, state="not-installed"))
    assert st.can_install and "extensions.gnome.org" in st.detail
    # The version installed now: modules update by themselves, past the one Elite was built with.
    assert to_status(_ms(release="1.2", disk_version="1", loaded_version="1.1")).version == "1.2"
    assert to_status(_ms(release=None, disk_version="1")).version == ""      # no release number: none shown
    assert to_status(_ms(installed=False, state="not-installed", enabled=False)).version == "1.0"


def test_a_module_that_can_take_over_says_from_what():
    st = to_status(_ms(name="Everbar", enabled=False, state="inactive", offer={"names": ["A", "B", "C"], "answer": "no"}))
    assert (st.state, st.on, st.offer["answer"]) == ("off", False, "no")
    assert st.detail == "You use A, B and C. Everbar can take over."
    st = to_status(_ms(name="Everbar", state="waiting-for-login", offer={"names": ["A"], "answer": "yes"}))
    assert st.state == "needs-relogin" and st.on and st.detail == "Everbar takes over the next time you log in."


def test_update_mapping():
    r = report_from_core(core_updates.UpdateInfo("packagekit", "1.0", True, available="1.1", message="m"))
    assert r.has_update and r.bundle.available == "1.1" and not r.unknown
    r = report_from_core(core_updates.UpdateInfo("pacman", "1.0", None, command="sudo pacman -Syu"))
    assert r.unknown and not r.has_update and r.command
    r = report_from_core(core_updates.UpdateInfo("packagekit", "1.0", False))
    assert not r.has_update and not r.unknown


def test_core_fixture_registry_converts():
    fixtures = CORE.parent / "tests/core/fixtures/modules"
    if not fixtures.is_dir():
        pytest.skip("no core fixtures")
    reg = core_registry.from_dict(core_registry.build_registry(fixtures, "50"))
    mods = [parse_manifest(m.to_dict(), m.id, {}) for m in reg.modules]
    assert len(mods) == len(reg.modules) > 0


def test_installed_from_a_file():
    r = report_from_core(core_updates.UpdateInfo("file", "1.0", None, message="from a file"))
    assert r.unknown and r.method == "file" and not r.command


def test_takeover_rows():
    from elite_app.bridge.notices import merge_entries, summary
    unseen = [{"module_id": "spawn", "version": "1.8", "at": "2"}, {"module_id": "clipperino", "at": "1"}]
    restorable = [{"module_id": "spawn", "version": "1.8", "at": "2"}, {"module_id": "trayicons", "at": "0"}]
    rows = merge_entries(unseen, restorable)
    assert [(r["module_id"], r["can_restore"]) for r in rows] == [
        ("trayicons", True), ("clipperino", False), ("spawn", True)]
    assert summary(unseen) == "Elite took over 2 extensions you already had. Your settings were kept."
    assert summary(unseen[:1]) == "Elite took over 1 extension you already had. Your settings were kept."


def test_separate_and_own_copies():
    st = to_status(_ms(shadowed=True, shadow_path="/home/x/.local/share/gnome-shell/extensions/m@x"))
    assert not st.own_copy and "next login" in st.detail
    st = to_status(_ms(shadowed=True, own_copy=True))
    assert st.own_copy and "your own copy" in st.detail


def test_login_glass_bridge():
    from types import SimpleNamespace

    from elite_app.backends.core import CoreShell
    calls = []
    lg = SimpleNamespace(
        due=lambda state_path=None: calls.append(("pending", state_path)) or SimpleNamespace(to_dict=lambda: {"why": "w"}),
        turn_on=lambda state_path=None: SimpleNamespace(to_dict=lambda: {"ok": True, "message": "On trial."}),
        dismiss=lambda state_path=None: calls.append(("dismiss", state_path)),
        open_fedora_glass=lambda: calls.append("open"))
    shell = SimpleNamespace(core=SimpleNamespace(loginglass=lg), manager=SimpleNamespace(state_path="/state.json"))
    assert CoreShell.login_glass_pending(shell) == {"why": "w"}
    assert CoreShell.login_glass_turn_on(shell) == {"ok": True, "message": "On trial."}
    CoreShell.login_glass_dismiss(shell)
    CoreShell.login_glass_open_fedora_glass(shell)
    assert calls == [("pending", "/state.json"), ("dismiss", "/state.json"), "open"]
    # A core without the reminder (older): nothing to show.
    assert CoreShell.login_glass_pending(SimpleNamespace(core=SimpleNamespace(), manager=shell.manager)) is None


def test_login_glass_card():
    """What the card shows for each answer from elite.loginglass (the Qt bridge drives it from these)."""
    from elite_app.bridge.notices import (LOGIN_GLASS_FALLBACK, LOGIN_GLASS_TITLE, LOGIN_GLASS_WHY, login_glass_card,
                                          login_glass_outcome)
    assert login_glass_card(None) is None
    card = login_glass_card({"switched_at": "2026-12-10T17:52:42+0000", "notified": True})
    assert card["title"] == LOGIN_GLASS_TITLE and card["why"] == LOGIN_GLASS_WHY and card["how"] and card["tip"]
    on = login_glass_outcome({"ok": True, "message": "The glass login screen is on trial."})
    assert (on["phase"], on["message"], on["warn"]) == ("on", "The glass login screen is on trial.", False)
    cancel = login_glass_outcome({"ok": False, "failed": False, "message": "Not changed: the password wasn't given."})
    assert (cancel["phase"], cancel["note"], cancel["warn"]) == ("", "Not changed: the password wasn't given.", False)
    fail = login_glass_outcome({"ok": False, "failed": True, "message": "Nothing was changed: it could not be set up"})
    assert (fail["phase"], fail["warn"]) == ("failed", True) and fail["note"].startswith("Nothing was changed")
    fallback = login_glass_outcome({"ok": False, "failed": True, "fallback": True, "message": "x"})
    assert fallback["fallback"] is True and fallback["note"] == LOGIN_GLASS_FALLBACK and fallback["warn"] is True
    crashed = login_glass_outcome(RuntimeError("the helper is missing"))
    assert (crashed["phase"], crashed["note"]) == ("failed", "Nothing was changed: the helper is missing")
