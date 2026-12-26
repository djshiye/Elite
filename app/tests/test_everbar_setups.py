"""Setups saved while Elite still had Dash to Panel, Just Perfection, Deja Window and Extension List: read as Everbar's,
from a file, from a restore point and from another computer that hasn't updated yet."""
import json

import pytest

from elite_app.backends.store import find_schema
from elite_app.bridge import restorepoints, samesetup, setupfile

from ._bridge_fixtures import Home

A, B = "a" * 12, "b" * 12
# Settings without a place in Everbar: it has no menu of its own on an empty bar, and keeps rules for single apps in
# another form (it brings those over by itself, on the computer that has them). A file that has these says so.
LOST = {("dash-to-panel", "panel-context-menu-commands"), ("dash-to-panel", "panel-context-menu-titles"),
        ("deja-window", "window-app-configs"), ("deja-window", "window-global-defaults")}
PARTS = ("bar", "desktop-tweaks", "window-memory", "extension-menu")


def old(dtp=True, jp=True, deja=True, lists=True, **settings):
    on = {"dash-to-panel": dtp, "just-perfection": jp, "deja-window": deja, "extension-list": lists}
    return {mid: {"on": v, "settings": settings.get(mid.replace("-", "_"), {})} for mid, v in on.items() if v is not None}


def now(mods):
    return setupfile.parse(json.dumps({"elite_setup": 1, "modules": mods}).encode())["modules"]


def test_each_setting_goes_to_its_part():
    got = now({**old(dash_to_panel={"dot-size": 4}, just_perfection={"panel-size": 40},
                     deja_window={"restore-size": False, "show-window-menu": False, "show-quick-settings": False},
                     extension_list={"button-icon": 2}), "spawn": {"on": False, "settings": {"menu-height": 700}}})
    assert got == {"spawn": {"on": False, "settings": {"menu-height": 700}}, "everbar": {"on": True, "settings": {
        "dot-size": 4, "desktop-tweaks.panel-size": 40, "window-memory.restore-size": False,
        "window-memory.show-in-window-menu": False, "window-memory.show-in-quick-settings": False,
        "extension-menu.button-icon": 2}}}


def test_what_was_off_is_a_part_that_is_off_and_all_off_is_everbar_off():
    assert now(old(jp=False, lists=False))["everbar"] == {
        "on": True, "settings": {"parts.desktop-tweaks": False, "parts.extension-menu": False}}
    assert now(old(False, False, False, False))["everbar"] == {"on": False, "settings": {}}
    # Deja Window had a switch of its own as well.
    assert now(old(deja_window={"functionality-enabled": False}))["everbar"]["settings"] == {"parts.window-memory": False}


def test_a_setup_that_has_everbars_own_settings_says_it_all():
    mine = {"on": True, "settings": {"dot-size": 2}}
    assert now({**old(dash_to_panel={"dot-size": 4}), "everbar": mine}) == {"everbar": mine}


def test_names_beside_the_icons_stay():
    # Dash to Panel showed them whenever windows weren't grouped; Everbar has a switch for it.
    assert now(old(dash_to_panel={"group-apps": False}))["everbar"]["settings"] == {"group-apps": False,
                                                                                   "show-window-titles": True}
    icons = {"group-apps": False, "group-apps-label-max-width": 0}
    assert now(old(dash_to_panel=icons))["everbar"]["settings"] == icons


def test_every_new_name_is_a_setting_of_everbar(tmp_path):
    """Each setting the old four had, by its new name: one Everbar has, or one of the few it has no place for."""
    home = Home(tmp_path)
    known, lost = set(), set()
    for part, name in (("", "everbar"), *((f"{p}.", f"everbar.{p}") for p in PARTS[1:])):
        known |= {part + k for k in find_schema(f"org.gnome.shell.extensions.{name}", [home.ext / "schemas"]).list_keys()}
    for mid in setupfile.SUCCEEDED:
        schema = find_schema(f"org.gnome.shell.extensions.everbar.old-{mid}", [home.ext / "schemas"])
        for key in schema.list_keys():
            new = setupfile.new_name(mid, key)[1]
            if new not in known and not new.startswith("parts.") and not setupfile.is_state(mid, key):
                lost.add((mid, key))
    assert lost == LOST, sorted(lost ^ LOST)


def test_a_restore_point_from_before_brings_the_screens_back_too():
    mods = {mid: {**m, "screens": {}} for mid, m in old(jp=False).items()}
    mods["dash-to-panel"]["screens"] = {"panel-sizes": {"panel-sizes": '{"0":40}', "panel-size": 40}}
    point = restorepoints.build(mods, reason="manual", versions={"dash-to-panel": "74"}, updates=[], elite="0.9.3")
    bar = restorepoints.parse(setupfile.dumps(point).encode())["modules"]["everbar"]
    assert bar == {"on": True, "settings": {"parts.desktop-tweaks": False}, "screens": {
        "panel-sizes": {"panel-sizes": '{"0":40}', "panel-size": 40}}}


def said(**mods):
    """A computer's file, with (time, value) for each setting; "on" is the switch."""
    out = {}
    for mid, s in mods.items():
        e = {k: {"t": t, "by": A, "v": v} for k, (t, v) in s.items()}
        out[mid.replace("_", "-")] = {"on": e.pop("on"), "settings": e} if "on" in e else {"settings": e}
    doc = {"elite_same_setup": 1, "id": A, "computer": "studio", "elite": "0.9.3", "at": 9, "group": [1, A], "modules": out}
    got = samesetup.parse(json.dumps(doc).encode())["entries"]
    return {key: (e["t"], e["v"]) for (mid, key), e in got.items() if mid == "everbar"}


def test_another_computer_that_hasnt_updated_yet_is_understood():
    got = said(dash_to_panel={"on": (5, True), "dot-size": (7, 4)}, just_perfection={"on": (8, False), "panel-size": (6, 40)},
               deja_window={"on": (3, True)})
    assert got[samesetup.ON] == (3, True) and got["dot-size"] == (7, 4) and got["desktop-tweaks.panel-size"] == (6, 40)
    assert got["parts.desktop-tweaks"] == (8, False)           # turned off there: that part, since then
    # All of them off is Everbar off, since the last of them was turned off.
    got = said(dash_to_panel={"on": (5, False)}, just_perfection={"on": (8, False)})
    assert got == {samesetup.ON: (8, False)}


@pytest.mark.parametrize("imported, waits", [([], True), (["desktop-tweaks"], False)])
def test_until_everbar_has_brought_your_settings_over_nothing_is_said_of_it(tmp_path, imported, waits):
    """At the login of the update Elite runs before Everbar does: its settings then look as if nobody ever chose any,
    which no restore point may keep and no other computer may hear."""
    home = Home(tmp_path)
    home.set("org/gnome/shell/extensions/just-perfection", "panel-size", 40)
    home.set("org/gnome/shell/extensions/everbar", "imported", str(imported))
    home.run("--restore-point")
    (_, point), = restorepoints.points(home.state)
    assert ("everbar" not in point["modules"]) is waits and "fedora-glass" in point["modules"]


def test_a_part_without_settings_of_its_own_has_nothing_to_wait_for(tmp_path):
    home = Home(tmp_path)
    home.run("--restore-point")
    (_, point), = restorepoints.points(home.state)
    assert "everbar" in point["modules"]
