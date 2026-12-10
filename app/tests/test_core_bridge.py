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
    st = to_status(_ms(needs_relogin=True))
    assert st.state == "on" and "Log out" in st.detail
    assert "Another extension" in to_status(_ms(clashing=["x@y"])).detail
    assert to_status(_ms(installed=False, enabled=False, state="not-installed")).state == "not-installed"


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
    from elite_app.ui.takeover import merge_entries, summary
    unseen = [{"module_id": "spawn", "version": "1.8", "at": "2"}, {"module_id": "deja-window", "at": "1"}]
    restorable = [{"module_id": "spawn", "version": "1.8", "at": "2"}, {"module_id": "trayicons", "at": "0"}]
    rows = merge_entries(unseen, restorable)
    assert [(r["module_id"], r["can_restore"]) for r in rows] == [
        ("trayicons", True), ("deja-window", False), ("spawn", True)]
    assert summary(unseen) == "Elite took over 2 extensions you already had. Your settings were kept."
    assert summary(unseen[:1]) == "Elite took over 1 extension you already had. Your settings were kept."


def test_separate_and_own_copies():
    st = to_status(_ms(shadowed=True, shadow_path="/home/x/.local/share/gnome-shell/extensions/m@x"))
    assert not st.own_copy and "next login" in st.detail
    st = to_status(_ms(shadowed=True, own_copy=True))
    assert st.own_copy and "your own copy" in st.detail
