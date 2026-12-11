"""Jobs the GTK app did, done by the Qt app (the parity checklist's items that no other test covered), in the
real app in demo mode: modules that aren't installed, can't be read or are off for a reason; Elite with no
modules at all; and the takeover sheet, the login-glass question, a colour typed as a code, Back to Elite
defaults with Undo, a setting's key, About's developer line and an old update check. The child,
parity_child.py, says what it saw."""
import json
import subprocess
import sys
from pathlib import Path

from .test_app_boot import _env, _noise, schemas  # noqa: F401 - schemas is a fixture

CHILD = Path(__file__).with_name("parity_child.py")


def _run(schemas, tmp_path, scenario, **extra):  # noqa: F811 - the fixture's value
    log = tmp_path / "app.log"
    out = subprocess.run(["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" "$2" 2>"$3"',
                          sys.executable, str(CHILD), scenario, str(log)], env=_env(schemas, tmp_path, **extra),
                         capture_output=True, text=True, timeout=180)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {out.returncode})\n{log.read_text() if log.exists() else ''}\n{out.stderr[-3000:]}"
    r = json.loads(line[7:])
    assert r["started"] and "error" not in r, r
    assert r["messages"] == [], "\n".join(r["messages"])
    assert _noise(log.read_text()) == []
    return r


def test_modules_not_installed_unreadable_or_off_for_a_reason_say_so(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "states", ELITE_DEMO_STATES=(
        "spawn=not-installed;clipperino=unknown:The status service didn't answer.;"
        "wheelguard=off:Another extension that does the same job is also on: Mouse Lock."))
    # The Overview no longer says everything is on and working.
    assert r["sentence"].startswith("Spawn and Clipperino need attention."), r["sentence"]
    assert "Spawn isn’t installed" in r["overviewCards"]
    assert "Elite can’t tell how Clipperino is doing" in r["overviewCards"]
    pages = r["modulePages"]
    assert pages["spawn"]["cards"]["notInstalledCard"]["title"] == "Spawn isn’t installed"
    assert pages["spawn"]["switchEnabled"] is False
    unknown = pages["clipperino"]["cards"]["unknownCard"]
    assert unknown["body"] == "The status service didn't answer." and pages["clipperino"]["switchEnabled"] is False
    off = pages["wheelguard"]["cards"]["offCard"]                  # the GTK app's banner showed the reason too
    assert off["note"] == "Another extension that does the same job is also on: Mouse Lock."
    assert pages["wheelguard"]["switchEnabled"] is True


def test_no_modules_at_all_says_so_without_a_warning(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "empty")
    assert r["modules"] == 0 and r["noModulesCard"] is True
    assert r["sentence"] == "No Elite modules were found."


def test_what_the_gtk_app_did_by_hand(schemas, tmp_path):  # noqa: F811
    r = _run(schemas, tmp_path, "actions", ELITE_DEMO_TAKEOVER="1", ELITE_DEMO_LOGIN_GLASS="1",
             ELITE_DEMO_LOGIN_GLASS_WAIT="1.5")
    # The takeover sheet closed with Escape counts as seen, as the GTK dialog's closing did.
    assert r["takeoverSeenBefore"] is False and r["takeoverOpen"] is True
    assert r["takeoverSeenAfterEscape"] is True and r["overlayAfterEscape"] == ""
    # While Fedora Glass asks for the password, No thanks waits; then the card says it once, no toast.
    assert r["loginGlassPhaseDuring"] == "working"
    assert r["loginGlassButtonsDuring"] == {"No thanks": False, "Turn on": True}
    assert r["loginGlassAfter"] == "on" and "Turned back on" in r["loginGlassTitles"]
    assert r["loginGlassToasts"] == []
    # Any colour, typed as its code; a code that isn't one is flagged and not applied.
    assert r["colourBefore"] == "#8fa8c8"
    assert r["colour"] == {"badFlagged": True, "stored": "#3584e4", "paletteClosed": True}
    # Back to Elite defaults, then Undo.
    assert r["resetToast"] == "Wheelguard is back to Elite’s defaults"
    assert r["afterReset"] != 450 and r["afterUndo"] == 450
    # A setting's own key shows when its name is pointed at.
    tip = r["keyTip"]
    assert "error" not in tip and tip["shown"] == [tip["key"]], tip
    assert r["aboutDeveloper"] == "Made by Dino"
    # Updates opened with a check two hours old: it checks again.
    assert r["phaseBeforeOpening"] == "idle" and r["phaseOnOpening"] == "checking"
