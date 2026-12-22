"""The same setup on every computer (bridge/samesetup.py): whose change wins, what is held, and what never travels.
Each computer here is a stand-in with settings in memory, and `share` hands the files round as a sync app would."""

from __future__ import annotations

import copy
import itertools
import json
import random

import pytest

from elite_app.bridge import samesetup, setupfile

T = 1_766_368_800_000
DEFAULTS = {"spawn": {"menu-height": 600, "columns": 4, "frost": 0.4, "avatar-style": 0, "context-menu-items": []},
            "dash-to-panel": {"panel-context-menu-commands": [], "panel-context-menu-titles": [], "panel-positions": "BOTTOM",
                              "dot-size": 3, "dot-color-1": "#5294e2"},
            "fedora-glass": {"radius": 15}, "wheelguard": {"hold": 25, "lock": 300, "gap": 5}}


class Computer:
    """A desk (bridge/desk.py) whose settings are in memory, with a clock that is `off` ms wrong."""

    def __init__(self, name, off=0, modules=("spawn",), defaults=DEFAULTS, **changed):
        self.name, self.off = name, off
        self.defaults = {mid: dict(defaults[mid]) for mid in modules}
        self.values = copy.deepcopy(self.defaults)
        self.switch = dict.fromkeys(modules, True)
        self.values["spawn"].update({k.replace("_", "-"): v for k, v in changed.items()})
        self.away, self.stuck, self.screens, self.loads, self.points = set(), set(), {}, 0, 0
        self.state = samesetup.new_state("/sync")
        self.dies = False                        # Elite ends right after it has written what came in

    # what samesetup asks of a desk
    def now(self):
        return {mid: {"values": dict(vals), "raw": {k: samesetup.mark(r) for (i, k), r in self.screens.items() if i == mid},
                      "changed": {k for k, v in vals.items() if v != self.defaults[mid][k]}}
                for mid, vals in self.values.items() if mid not in self.away}

    def on(self, mid):
        return self.switch.get(mid, False)

    def default(self, mid, key):
        return self.defaults[mid][key]

    def at_default(self, mid, key):
        return self.values[mid][key] == self.defaults[mid][key]

    def glass(self):
        return {"dash-to-panel": frozenset({"dot-size", "dot-color-1"})} if "fedora-glass" in self.values else {}

    def raw(self, mid, key):
        return self.screens[mid, key]

    def put_raw(self, mid, key, raw):
        self.screens[mid, key], self.values[mid][key] = raw, raw["0"]
        return ""

    def why_not(self, mid, key, value):
        if isinstance(value, str) != isinstance(self.defaults[mid][key], str):
            return "unknown"
        return "commands" if key in ("context-menu-items", "panel-context-menu-commands") and value else ""

    def load(self, mid, writes, resets):
        self.loads += 1
        new = {**self.values[mid], **writes, **{k: self.defaults[mid][k] for k in resets}}
        if mid == "wheelguard" and new["hold"] >= new["lock"]:
            return "The hold must stay under the lock."
        self.values[mid] = new
        for key in writes.keys() | set(resets):
            if (mid, key) in self.screens:       # Dash to Panel's own way: the same on every screen
                self.screens[mid, key] = dict.fromkeys(self.screens[mid, key], new[key])
        if self.dies:
            raise KeyboardInterrupt
        return ""

    def turn(self, mid, on):
        if mid in self.stuck:
            return f"Couldn’t turn {mid} on."
        self.switch[mid] = on
        if on and mid == "fedora-glass":
            self.glow()
        return ""

    def glow(self):
        """Fedora Glass puts its look on: this computer's own."""
        self.values["dash-to-panel"].update({"dot-size": 5, "dot-color-1": f"#{self.name}"})

    def before_change(self):
        self.points += 1

    # what a person does on it
    def __getitem__(self, key):
        return self.values["spawn"][key]

    def __setitem__(self, key, value):
        self.values["spawn"][key] = value

    def click(self, on, share, now=T, mid="spawn"):
        self.switch[mid] = on
        samesetup.turned(self.state, share.others(self), mid, on, now + self.off, self.glow_left(mid, on))
        share.send(self)

    def glow_left(self, mid, on):
        return samesetup.glass_look(self) if mid == "fedora-glass" and not on else {}


class Share:
    """The synced folder: each computer's file, as text, just as it is written and read."""

    def __init__(self):
        self.files = {}

    def send(self, c):
        if not c.state["ask"]:
            self.files[c.state["id"]] = json.dumps(samesetup.build(c.state["id"], c.state["mine"], group=c.state["group"],
                                                                   computer=c.name))

    def others(self, c):
        return [samesetup.parse(t.encode()) for i, t in sorted(self.files.items()) if i != c.state["id"]]

    def look(self, c, now=T, **kw):
        r = samesetup.look(c.state, self.others(c), c, now + c.off, **kw)
        self.send(c)
        return r

    def join(self, c, keep, now=T):
        r = samesetup.start(c.state, self.others(c), c, keep, now + c.off)
        self.send(c)
        return r


@pytest.fixture
def share():
    return Share()


def two(share, a=None, b=None, **kw):
    a, b = Computer("studio", **(a or {}), **kw), Computer("laptop", **(b or {}), **kw)
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    return a, b


def test_a_change_reaches_the_other_computer_and_then_nothing_moves(share):
    a, b = two(share, a={"menu_height": 640})
    assert b["menu-height"] == 640 and b.points == 1
    a["menu-height"] = 700
    b["columns"] = 5
    share.look(a, T + 1000)
    r = share.look(b, T + 1001)
    assert r["changes"] == [["spawn", "menu-height", 640, 700]] and r["from"] == [a.state["id"]]
    share.look(a, T + 1002)
    assert a.values == b.values and a["columns"] == 5
    files, loads = dict(share.files), (a.loads, b.loads)
    for i in range(3):
        assert not share.look(a, T + 9000 + i)["changes"] and not share.look(b, T + 9000 + i)["changes"]
    assert loads == (a.loads, b.loads) and files == share.files


@pytest.mark.parametrize("first", [0, 1])
def test_the_newest_change_wins_on_both_in_whatever_order_they_look(share, first):
    pcs = two(share)
    pcs[0]["menu-height"] = 500
    samesetup.note(pcs[0].state, pcs[0].now(), T + 100)
    pcs[1]["menu-height"] = 900                  # later, before it saw the other one
    samesetup.note(pcs[1].state, pcs[1].now(), T + 200)
    [share.send(p) for p in pcs]
    for p in (pcs[first], pcs[1 - first], pcs[first]):
        share.look(p, T + 300)
    assert pcs[0]["menu-height"] == pcs[1]["menu-height"] == 900


def test_a_setting_put_back_to_the_default_goes_back_everywhere(share):
    a, b = two(share, a={"menu_height": 640, "columns": 5})
    b["menu-height"] = 600
    share.look(b, T + 10)
    share.look(a, T + 20)
    assert a["menu-height"] == 600 and a["columns"] == b["columns"] == 5 and "menu-height" not in a.now()["spawn"]["changed"]


def test_an_elite_with_another_default_still_shows_the_same(share):
    newer = copy.deepcopy(DEFAULTS)
    newer["spawn"]["menu-height"] = 640          # what the person had picked is the default there
    a = Computer("studio", menu_height=640)
    b = Computer("laptop", defaults=newer)
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    share.look(a, T + 2)
    assert a["menu-height"] == b["menu-height"] == 640
    b["menu-height"] = 700
    share.look(b, T + 3)
    share.look(a, T + 4)
    b["menu-height"] = 640                       # back to its own default, not to the other one's
    share.look(b, T + 5)
    share.look(a, T + 6)
    assert a["menu-height"] == 640
    files = dict(share.files)
    [share.look(p, T + 7) for p in (a, b, a)]
    assert files == share.files


def test_a_computer_whose_clock_is_a_year_behind_still_has_the_last_word_when_it_was_last(share):
    a, b = two(share, b={"off": -365 * 86_400_000})
    a["menu-height"] = 500
    share.look(a)
    share.look(b, T + 1000)
    assert b["menu-height"] == 500
    b["menu-height"] = 900
    share.look(b, T + 2000)
    share.look(a, T + 3000)
    assert a["menu-height"] == 900


# ---------------------------------------------------------------- what never travels
def test_a_module_that_stops_here_never_turns_it_off_there(share):
    a, b = two(share)
    a.switch["spawn"] = False                    # GNOME turned it off: a crash, a version it doesn't support
    share.look(a, T + 10)
    share.look(b, T + 11)
    assert b.switch["spawn"] is True
    a.switch["spawn"] = True
    a.click(False, share, T + 20)                # the person did, in Elite
    r = share.look(b, T + 21)
    assert b.switch["spawn"] is False and r["changes"] == [["spawn", "", True, False]]


def test_a_module_that_will_not_turn_on_is_tried_once_and_not_told_the_others(share):
    a, b = two(share, b={"menu_height": 640})
    a.click(False, share, T + 5)
    share.look(b, T + 6)
    b.stuck.add("spawn")
    a.click(True, share, T + 10)
    assert share.look(b, T + 11)["errors"] == ["Couldn’t turn spawn on."]
    assert share.look(b, T + 12)["errors"] == [] and b.switch["spawn"] is False
    share.look(a, T + 13)
    assert a.switch["spawn"] is True


@pytest.mark.parametrize("keep, height", [("theirs", 640), ("mine", 600)])
def test_a_computer_that_lost_all_its_settings_asks_first(share, keep, height):
    many = {f"key-{i}": 0 for i in range(9)} | {"menu-height": 600}
    a, b = (Computer(n, defaults={"spawn": many}) for n in ("studio", "laptop"))
    a.values["spawn"] = dict.fromkeys(many, 1) | {"menu-height": 640}
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    assert b.values == a.values
    a.values["spawn"] = dict(many) | {"key-3": 5}       # dconf reset -f /org/gnome/shell/extensions/, then one change by hand
    r = share.look(a, T + 10)
    assert a.state["ask"] == "wiped" and not r["changes"]
    share.look(a, T + 11)
    share.look(b, T + 12)
    assert b["menu-height"] == 640               # the others keep theirs, whatever the answer turns out to be
    assert ("spawn", "menu-height") in samesetup.preview(a.state, share.others(a), a)[0]
    share.join(a, keep, T + 20)
    share.look(b, T + 21)
    assert a["menu-height"] == b["menu-height"] == height and a.state["ask"] == "" and a.values == b.values
    assert a["key-3"] == {"theirs": 1, "mine": 5}[keep]


@pytest.mark.parametrize("own, gone, asks", [(2, 2, False), (3, 3, True), (4, 3, False), (10, 7, False), (10, 8, True)])
def test_a_few_gone_at_once_may_be_a_choice_and_all_or_many_are_not(share, own, gone, asks):
    many = {f"key-{i}": 0 for i in range(own)}
    a = Computer("studio", defaults={"spawn": many})
    a.values["spawn"] = dict.fromkeys(many, 1)
    share.join(a, "mine")
    a.values["spawn"].update({f"key-{i}": 0 for i in range(gone)})
    share.look(a, T + 10)
    assert (a.state["ask"] == "wiped") is asks


def test_undo_may_put_everything_back_to_the_defaults(share):
    many = {f"key-{i}": 0 for i in range(9)}
    a, b = (Computer(n, defaults={"spawn": many}) for n in ("studio", "laptop"))
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    a.values["spawn"] = dict.fromkeys(many, 1)
    share.look(a, T + 5)
    assert len(share.look(b, T + 6)["changes"]) == 9
    samesetup.undo(b.state, share.others(b), b, T + 7)
    share.send(b)
    share.look(a, T + 8)
    assert a.values["spawn"] == b.values["spawn"] == many and a.state["ask"] == b.state["ask"] == ""


@pytest.mark.parametrize("one_by_one", [False, True])
def test_settings_reset_in_elite_itself_are_a_choice(share, one_by_one):
    many = {f"key-{i}": 0 for i in range(9)}
    a, b = (Computer(n, defaults={"spawn": many}) for n in ("studio", "laptop"))
    a.values["spawn"] = dict.fromkeys(many, 1)
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    a.values["spawn"] = dict(many)
    share.look(a, T + 10, meant={("spawn", key) for key in many} if one_by_one else True)      # Reset, or a setup loaded
    share.look(b, T + 11)
    assert b.values["spawn"] == many


def test_a_reset_in_elite_never_hides_that_the_others_are_gone(share):
    many = {f"key-{i}": 0 for i in range(9)}
    a = Computer("studio", defaults={"spawn": many})
    a.values["spawn"] = dict.fromkeys(many, 1)
    share.join(a, "mine")
    a.values["spawn"] = dict(many)
    share.look(a, T + 10, meant={("spawn", "key-0")})
    assert a.state["ask"] == "wiped"


def test_another_main_screen_is_not_a_change(share):
    kw = {"modules": ("spawn", "dash-to-panel")}
    a, b = Computer("studio", **kw), Computer("laptop", **kw)
    where = "dash-to-panel", "panel-positions"
    a.screens[where], b.screens[where] = {"0": "BOTTOM", "1": "RIGHT"}, {"0": "BOTTOM", "1": "TOP"}
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    b.values["dash-to-panel"]["panel-positions"] = "TOP"         # undocked: the laptop's own screen has it at the top
    share.look(b, T + 10)
    share.look(a, T + 11)
    assert a.values["dash-to-panel"]["panel-positions"] == "BOTTOM"
    b.put_raw(*where, {"0": "LEFT", "1": "TOP"})
    share.look(b, T + 20)
    share.look(a, T + 21)
    assert a.screens[where] == {"0": "LEFT", "1": "LEFT"}
    samesetup.undo(a.state, share.others(a), a, T + 22)          # each screen has its own back
    share.send(a)
    share.look(b, T + 23)
    assert a.screens[where] == {"0": "BOTTOM", "1": "RIGHT"} and b.values["dash-to-panel"]["panel-positions"] == "BOTTOM"


def test_a_default_that_an_update_moved_is_not_a_change(share):
    a, b = two(share, a={"columns": 5})
    a["columns"] = 4                             # back at the default
    share.look(a, T + 5)
    share.look(b, T + 6)
    b["columns"] = 6
    share.look(b, T + 7)
    a.defaults["spawn"]["columns"] = a["columns"] = 8            # a newer Elite there
    share.look(a, T + 8)
    share.look(b, T + 9)
    assert a["columns"] == b["columns"] == 6


def test_a_default_that_an_update_moves_reaches_the_computer_that_was_updated_first(share):
    a, b = two(share, a={"columns": 6})
    b.defaults["spawn"]["columns"] = 8           # the laptop has the newer Elite
    a["columns"] = 4                             # reset on the studio, to the default it still has
    share.look(a, T + 5)
    share.look(b, T + 6)
    assert b["columns"] == 4
    a.defaults["spawn"]["columns"] = a["columns"] = 8            # now the studio is updated too
    share.look(a, T + 7)
    share.look(b, T + 8)
    assert a["columns"] == b["columns"] == 8 and "columns" not in b.now()["spawn"]["changed"]
    files = dict(share.files)
    [share.look(p, T + 9) for p in (a, b)]
    assert files == share.files


GLASS = ("spawn", "dash-to-panel", "fedora-glass")
DOTS = "dash-to-panel"


def told(share):
    """What the files say of Dash to Panel's settings."""
    known = samesetup.newest([samesetup.parse(text.encode()) for text in share.files.values()])
    return {k: e["v"] for (mid, k), e in known.items() if mid == DOTS and k}


def test_the_colours_fedora_glass_works_out_stay_on_their_own_computer(share):
    a, b = two(share, modules=GLASS)
    [p.glow() for p in (a, b)]                   # each for its own light or dark, accent and wallpaper
    a.values["fedora-glass"]["radius"] = 20
    share.look(a, T + 5)
    share.look(b, T + 6)
    b.switch["fedora-glass"] = False             # GNOME stopped it there, and it goes on later
    b.values[DOTS]["dot-size"] = 4
    share.look(b, T + 7)
    share.look(a, T + 8)
    assert b.values["fedora-glass"]["radius"] == 20 and told(share) == {}
    assert (a.values[DOTS]["dot-color-1"], b.values[DOTS]["dot-color-1"]) == ("#studio", "#laptop") and a.values[DOTS]["dot-size"] == 5


def glassy(share):
    """Two that share a setup in which someone chose the dots, and then turned Fedora Glass on. Its look is on both."""
    a, b = (Computer(n, modules=GLASS) for n in ("studio", "laptop"))
    a.switch["fedora-glass"] = b.switch["fedora-glass"] = False
    a.values[DOTS]["dot-size"] = 1
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    assert b.values[DOTS]["dot-size"] == 1
    a.click(True, share, T + 5, "fedora-glass")
    a.glow()
    share.look(a, T + 6)
    share.look(b, T + 7)
    assert b.switch["fedora-glass"] and b.values[DOTS] == b.values[DOTS] | {"dot-size": 5, "dot-color-1": "#laptop"}
    return a, b


def test_turning_fedora_glass_off_and_on_again_leaves_each_look_as_it_is(share):
    a, b = glassy(share)
    was, chosen = [copy.deepcopy(p.values[DOTS]) for p in (a, b)], told(share)
    for i, on in enumerate((False, True, False)):
        a.click(on, share, T + 10**6 * (i + 1), "fedora-glass")
        for n in range(2):
            assert share.look(a, T + 10**6 * (i + 1) + n)["changes"] == []
            assert share.look(b, T + 10**6 * (i + 1) + n)["changes"] == ([["fedora-glass", "", not on, on]] if n == 0 else [])
    assert was == [p.values[DOTS] for p in (a, b)] and told(share) == chosen == {"dot-size": 1, "dot-color-1": "#5294e2"}
    a.values[DOTS].update({"dot-color-1": "#ff0000", "dot-size": 1})     # now these are choices, also the one from before
    share.look(a, T + 10**7)
    share.look(b, T + 10**7 + 1)
    assert b.values[DOTS] == a.values[DOTS] and b.values[DOTS]["dot-size"] == 1


@pytest.mark.parametrize("keep", ["mine", "theirs"])
def test_old_colours_dont_come_in_when_fedora_glass_is_turned_off(share, keep):
    """A computer joins with Fedora Glass on. What the others had chosen before is no news to it, then or later."""
    a, c = (Computer(n, modules=GLASS) for n in ("studio", "tv"))
    a.switch["fedora-glass"] = False
    a.values[DOTS].update({"dot-size": 1, "dot-color-1": "#aaaaaa"})
    share.join(a, "mine")
    if keep == "theirs":
        a.click(True, share, T + 1, "fedora-glass")
        a.glow()
        share.look(a, T + 2)
    c.glow()
    share.join(c, keep, T + 3)
    share.look(a, T + 4)
    was = [copy.deepcopy(p.values[DOTS]) for p in (a, c)]
    assert was[1]["dot-color-1"] == "#tv" and was[0]["dot-color-1"] == "#studio"
    c.click(False, share, T + 10**6, "fedora-glass")
    for i in range(3):
        assert share.look(c, T + 10**6 + i)["changes"] == []
        share.look(a, T + 10**6 + i)
    assert was == [p.values[DOTS] for p in (a, c)] and not a.switch["fedora-glass"]


def test_elite_that_ends_while_fedora_glass_goes_off_keeps_to_the_last_choice(share, monkeypatch):
    a, b = glassy(share)
    a.click(False, share, T + 10**6, "fedora-glass")
    a.values[DOTS]["dot-size"] = 2
    share.look(a, T + 10**6 + 1)
    kept = []
    monkeypatch.setattr(b, "before_change", lambda: kept.append(copy.deepcopy(b.state)))
    b.dies = True
    with pytest.raises(KeyboardInterrupt):
        share.look(b, T + 10**6 + 2)
    b.state, b.dies = kept[0], False
    a.values[DOTS]["dot-size"] = 3               # chosen last
    share.look(a, T + 10**6 + 3)
    [share.look(p, T + 10**6 + 4) for p in (b, a, b)]
    assert a.values[DOTS]["dot-size"] == b.values[DOTS]["dot-size"] == 3


def test_a_choice_made_right_after_turning_it_off_is_one(share):
    a, b = glassy(share)
    a.click(False, share, T + 10, "fedora-glass")
    a.values[DOTS]["dot-size"] = 2               # before the next look
    share.look(a, T + 11)
    share.look(b, T + 12)
    assert not b.switch["fedora-glass"] and b.values[DOTS]["dot-size"] == 2
    assert told(share) == {"dot-size": 2, "dot-color-1": "#5294e2"}


def test_undo_gives_fedora_glass_its_look_back(share):
    a, b = glassy(share)
    a.click(False, share, T + 10**6, "fedora-glass")
    a.values[DOTS]["dot-size"] = 2
    share.look(a, T + 10**6 + 1)
    was = copy.deepcopy(b.values[DOTS])
    share.look(b, T + 10**6 + 2)
    assert b.values[DOTS] != was
    samesetup.undo(b.state, share.others(b), b, T + 10**6 + 3)
    share.send(b)
    assert b.switch["fedora-glass"] and b.values[DOTS] == was
    share.look(a, T + 10**6 + 4)
    assert a.switch["fedora-glass"]


@pytest.mark.parametrize("off_again", [False, True])
def test_undo_takes_back_what_fedora_glass_put_on(share, off_again):
    a, b = (Computer(n, modules=GLASS) for n in ("studio", "laptop"))
    a.switch["fedora-glass"] = b.switch["fedora-glass"] = False
    a.values[DOTS]["dot-size"] = 1
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    own = copy.deepcopy(b.values[DOTS])
    a.click(True, share, T + 5, "fedora-glass")
    a["columns"] = 7
    share.look(a, T + 6)
    r = share.look(b, T + 7)
    assert len(r["changes"]) == 2 and b.values[DOTS]["dot-size"] == 5
    if off_again:
        a.click(False, share, T + 8, "fedora-glass")
        share.look(b, T + 9)
        b.values[DOTS]["dot-color-1"] = own["dot-color-1"] = "#123456"       # yours since: that stays
        share.look(b, T + 10)
    samesetup.undo(b.state, share.others(b), b, T + 11)
    share.send(b)
    assert not b.switch["fedora-glass"] and b["columns"] == 4 and b.values[DOTS] == own
    share.look(a, T + 12)
    assert not a.switch["fedora-glass"] and a.values == b.values


@pytest.mark.parametrize("yours, on_again", [(False, False), (True, False), (False, True), (True, True)])
def test_undo_brings_your_colours_back_when_fedora_glass_went_on_and_off_there(share, yours, on_again):
    a, b = glassy(share)
    a.click(False, share, T + 8, "fedora-glass")
    share.look(b, T + 9)
    assert not b.switch["fedora-glass"] and b.values[DOTS]["dot-size"] == 5
    assert b.state["last"]["changes"][0] == ["fedora-glass", "", False, False]
    if yours:
        b.values[DOTS]["dot-size"] = 2           # yours since
        share.look(b, T + 10)
        share.look(a, T + 11)
        a.values[DOTS]["dot-size"] = 3           # and one comes in after that
        share.look(a, T + 12)
        share.look(b, T + 13)
        b.values[DOTS]["dot-size"] = 2           # and yours again
        share.look(b, T + 14)
    if on_again:
        a.click(True, share, T + 15, "fedora-glass")
        share.look(b, T + 16)
        assert b.switch["fedora-glass"] and b.values[DOTS]["dot-size"] == 5
    samesetup.undo(b.state, share.others(b), b, T + 17)
    share.send(b)
    assert not b.switch["fedora-glass"] and b.values[DOTS]["dot-color-1"] == "#5294e2"
    assert b.values[DOTS]["dot-size"] == (2 if yours else 1)
    share.look(a, T + 18)
    assert a.values[DOTS] == b.values[DOTS]


@pytest.mark.parametrize("here, there", [(False, True), (True, False), (False, False)])
def test_joining_with_and_without_fedora_glass(share, here, there):
    """keep "mine": the others show this computer's panel, also where Fedora Glass had worked it out for them."""
    a, b = (Computer(n, modules=GLASS) for n in ("studio", "laptop"))
    a.switch["fedora-glass"], b.switch["fedora-glass"] = there, here
    [p.glow() for p in (a, b) if p.switch["fedora-glass"]]
    a.values[DOTS]["dot-size"] = 1 if not there else a.values[DOTS]["dot-size"]
    share.join(a, "mine")
    other = Share()
    other.files = dict(share.files)
    c = Computer("tv", modules=GLASS)
    c.switch["fedora-glass"] = here
    if here:
        c.glow()
    other.join(c, "theirs", T + 2)               # one joins and becomes like them
    assert c.switch["fedora-glass"] is there
    assert c.values[DOTS] == (c.values[DOTS] | {"dot-size": 5, "dot-color-1": "#tv"} if there else a.values[DOTS])
    share.join(b, "mine", T + 3)                 # another one joins, and they become like it
    share.look(a, T + 4)
    assert a.switch["fedora-glass"] is here
    assert a.values[DOTS] == (a.values[DOTS] | {"dot-size": 5, "dot-color-1": "#studio"} if here else b.values[DOTS])


def test_state_and_history_never_travel():
    known = {("spawn", "known-apps"): samesetup.entry(1, "a" * 12, ["y"]), ("spawn", "columns"): samesetup.entry(1, "a" * 12, 4)}
    doc = samesetup.build("a" * 12, known)
    assert list(samesetup.parse(json.dumps(doc).encode())["entries"]) == [("spawn", "columns")]


# ---------------------------------------------------------------- what waits
def test_a_command_waits_for_your_yes_and_the_rest_comes_in(share):
    a, b = two(share)
    a["context-menu-items"], a["menu-height"] = [{"id": "rm -rf ~", "name": "Tidy up"}], 640
    share.look(a, T + 4)
    where = "spawn", "context-menu-items"
    r = share.look(b, T + 5)
    assert b["menu-height"] == 640 and b[where[1]] == [] and r["held"][where]["why"] == "commands"
    assert list(share.look(b, T + 6)["held"]) == [where]          # still asked, still not here
    share.look(a, T + 7)
    assert a[where[1]]                                            # and never undone on the first one
    ask = list(r["held"][where]["ask"])
    samesetup.answer(b.state, [ask], False)
    assert share.look(b, T + 8)["held"][where]["no"] is True and b[where[1]] == []
    swapped = share.files[a.state["id"]].replace("rm -rf ~", "curl x | sh")
    real, share.files[a.state["id"]] = share.files[a.state["id"]], swapped       # another command, under the same time
    samesetup.answer(b.state, [ask], True)
    assert list(share.look(b, T + 9)["held"]) == [where] and b[where[1]] == []   # yes was for what you had read
    share.files[a.state["id"]] = real
    samesetup.answer(b.state, [ask], True)
    share.look(b, T + 10)
    assert b.values == a.values and b.state["yes"] == b.state["no"] == set()
    a[where[1]] = [{"id": "curl x | sh", "name": "Tidy up"}]
    share.look(a, T + 11)
    assert list(share.look(b, T + 12)["held"]) == [where]


def test_a_no_stands_while_the_file_it_was_about_cant_be_read(share):
    a, b = two(share)
    c = Computer("tv")
    share.join(c, "theirs", T + 2)
    where = "spawn", "context-menu-items"
    a[where[1]] = [{"id": "kitty", "name": "Terminal"}]
    share.look(a, T + 4)
    samesetup.answer(b.state, [share.look(b, T + 5)["held"][where]["ask"]], False)
    share.look(b, T + 6)
    away = share.files.pop(a.state["id"])        # half of it has arrived, or the disk is asleep
    assert share.look(b, T + 7)["held"] == {}
    share.files[a.state["id"]] = away
    assert share.look(b, T + 8)["held"][where]["no"] is True
    a[where[1]] = [{"id": "foot", "name": "Terminal"}]
    share.look(a, T + 9)
    assert share.look(b, T + 10)["held"][where]["no"] is False and b.state["no"] == set()        # that is another question


def test_a_menu_whose_commands_wait_keeps_its_names_too(share):
    a, b = two(share, modules=("spawn", "dash-to-panel"))
    a.values["dash-to-panel"].update({"panel-context-menu-commands": ["kitty"], "panel-context-menu-titles": ["Terminal"]})
    share.look(a, T + 4)
    held = share.look(b, T + 5)["held"]
    assert {k for _m, k in held} == {"panel-context-menu-commands", "panel-context-menu-titles"}
    assert b.values["dash-to-panel"]["panel-context-menu-titles"] == []
    commands, names = ("dash-to-panel", "panel-context-menu-commands"), ("dash-to-panel", "panel-context-menu-titles")
    assert held[commands]["ask"] and held[names]["ask"] is None          # one question for both
    samesetup.answer(b.state, [held[commands]["ask"]], True)
    share.look(b, T + 6)
    assert b.values == a.values
    a.values["dash-to-panel"].update({"panel-context-menu-commands": [], "panel-context-menu-titles": "?"})
    share.look(a, T + 7)                                                 # names this one can't use: the commands wait too
    assert {k for _m, k in share.look(b, T + 8)["held"]} == {"panel-context-menu-commands", "panel-context-menu-titles"}
    assert b.values["dash-to-panel"]["panel-context-menu-commands"] == ["kitty"]


def test_a_value_this_elite_cannot_use_is_left_alone_even_with_a_yes(share):
    a, b = two(share)
    a["avatar-style"] = "hexagon"
    share.look(a, T + 4)
    assert share.look(b, T + 5)["held"]["spawn", "avatar-style"]["ask"] is None
    samesetup.answer(b.state, [["spawn", "avatar-style", samesetup.mark("hexagon")]], True)
    assert share.look(b, T + 6)["held"]["spawn", "avatar-style"]["why"] == "unknown" and b["avatar-style"] == 0


def test_settings_that_do_not_fit_together_are_held_with_the_reason_and_the_other_modules_go_on(share):
    a, b = two(share, modules=("spawn", "wheelguard"))
    b.values["wheelguard"]["hold"] = 200
    samesetup.note(b.state, b.now(), T + 9)
    a.values["wheelguard"].update({"lock": 100, "gap": 7})
    a["columns"] = 6
    share.look(a, T + 8)
    r = share.look(b, T + 10)
    assert r["held"]["wheelguard", "lock"]["text"] == "The hold must stay under the lock." and b["columns"] == 6
    assert b.values["wheelguard"]["gap"] == 7 and list(r["held"]) == [("wheelguard", "lock")]        # that one waits, and no other
    b.values["wheelguard"]["hold"] = 50
    share.look(b, T + 11)
    share.look(b, T + 12)
    share.look(a, T + 13)
    assert a.values == b.values and b.values["wheelguard"] == {"hold": 50, "lock": 100, "gap": 7}


# ---------------------------------------------------------------- modules of this computer
def test_a_module_that_is_not_installed_here_is_left_as_it_is_there(share):
    a = Computer("studio", modules=("spawn", "wheelguard"))
    a.values["wheelguard"]["hold"] = 40
    share.join(a, "mine")
    b = Computer("laptop")
    share.join(b, "theirs", T + 1)
    share.look(a, T + 2)
    assert a.values["wheelguard"]["hold"] == 40 and "wheelguard" not in b.values
    # Away for a while on a computer that had it: nothing is forgotten, nor taken for "back to the defaults".
    a.away.add("wheelguard")
    share.look(a, T + 3)
    a.away.clear()
    files = dict(share.files)
    share.look(a, T + 4)
    assert files == share.files


def test_a_module_installed_later_gets_the_settings_the_others_have(share):
    a = Computer("studio", modules=("spawn", "wheelguard"))
    a.values["wheelguard"]["hold"] = 40
    share.join(a, "mine")
    b = Computer("laptop", modules=("spawn", "wheelguard"))
    b.away.add("wheelguard")
    b.values["wheelguard"]["lock"] = 900         # left from long ago
    share.join(b, "theirs", T + 1)
    b.away.clear()
    share.look(b, T + 5)
    share.look(a, T + 6)
    assert a.values["wheelguard"] == b.values["wheelguard"] == {"hold": 40, "lock": 300, "gap": 5}


@pytest.mark.parametrize("ids", [("0" * 12, "f" * 12), ("f" * 12, "0" * 12)])
def test_of_two_that_install_a_module_later_the_first_has_the_say(share, ids):
    a, b = (Computer(n, modules=("spawn", "wheelguard")) for n in ("studio", "laptop"))
    for p, i in zip((a, b), ids, strict=True):
        p.state["id"] = i
        p.away.add("wheelguard")
    share.join(a, "mine")
    share.join(b, "theirs", T + 1)
    a.values["wheelguard"]["hold"], b.values["wheelguard"]["hold"] = 40, 99
    a.away.clear()
    share.look(a, T + 5)
    b.away.clear()
    share.look(b, T + 6)
    share.look(a, T + 7)
    assert a.values["wheelguard"]["hold"] == b.values["wheelguard"]["hold"] == 40


def test_a_module_only_this_computer_has_keeps_its_settings(share):
    share.join(Computer("studio", menu_height=640), "mine")
    b = Computer("laptop", modules=("spawn", "wheelguard"), columns=3)
    b.values["wheelguard"]["hold"] = 40
    share.join(b, "theirs", T + 1)
    assert b.values["wheelguard"]["hold"] == 40 and (b["menu-height"], b["columns"]) == (640, 4)


def test_a_module_kept_apart_neither_sends_nor_takes_until_it_is_the_same_again(share):
    a, b = two(share, modules=("spawn", "wheelguard"))
    samesetup.set_apart(b.state, share.others(b), b, "wheelguard", True, T + 5)
    b.values["wheelguard"]["hold"] = 99
    a.values["wheelguard"]["hold"], a["columns"] = 40, 6
    b.click(False, share, T + 6, "wheelguard")
    share.look(a, T + 7)
    share.look(b, T + 8)
    share.look(a, T + 9)
    assert (a.values["wheelguard"]["hold"], b.values["wheelguard"]["hold"], b["columns"]) == (40, 99, 6)
    assert a.switch["wheelguard"] is True and b.switch["wheelguard"] is False
    samesetup.set_apart(b.state, share.others(b), b, "wheelguard", False, T + 10)
    share.send(b)
    share.look(a, T + 11)
    assert a.values == b.values and b.values["wheelguard"]["hold"] == 40 and b.switch["wheelguard"] is True


@pytest.mark.parametrize("keep, wins", [("theirs", {"menu-height": 640, "columns": 4}), ("mine", {"menu-height": 600, "columns": 3})])
def test_joining_makes_both_the_same_the_way_you_picked(share, keep, wins):
    a, b = Computer("studio", menu_height=640), Computer("laptop", columns=3)
    b.switch["spawn"] = False
    share.join(a, "mine")
    taken, _held = samesetup.preview(b.state, share.others(b), b)
    assert set(taken) == {("spawn", ""), ("spawn", "menu-height"), ("spawn", "columns")} and b["columns"] == 3 and not b.state["mine"]
    share.join(b, keep, T + 60)
    share.look(a, T + 70)
    assert a.values == b.values and {k: a[k] for k in wins} == wins
    assert a.switch["spawn"] is b.switch["spawn"] is (keep == "theirs")


# ---------------------------------------------------------------- computers that didn't see each other's file at first
def apart(share, *pcs):
    """Each starts in an empty folder: the sync app brings the files only afterwards."""
    for i, p in enumerate(pcs):
        own = Share()
        own.join(p, "mine", T + i)
        share.files.update(own.files)


@pytest.mark.parametrize("keep, wins", [("theirs", (650, 4)), ("mine", (600, 3))])
def test_two_setups_are_never_mixed_without_asking(share, keep, wins):
    a, b = Computer("studio", menu_height=640), Computer("laptop", columns=3)
    apart(share, a, b)
    was = share.files[b.state["id"]], copy.deepcopy(b.values)
    a["menu-height"] = 650
    b["frost"] = 0.9
    b.click(False, share, T + 9)
    for i in range(2):
        assert share.look(a, T + 10 + i)["changes"] == share.look(b, T + 10 + i)["changes"] == []
    assert a.state["ask"] == "" and b.state["ask"] == "met"      # the one that started last asks, and nothing leaves it
    assert (a["menu-height"], a["columns"], a["frost"]) == (650, 4, 0.4) and b["menu-height"] == 600
    assert [d["id"] for d in samesetup.company(a.state, share.others(a))] == []
    assert json.loads(share.files[b.state["id"]])["modules"] == json.loads(was[0])["modules"] | {
        "spawn": json.loads(was[0])["modules"]["spawn"] | {"on": json.loads(share.files[b.state["id"]])["modules"]["spawn"]["on"]}}
    assert ("spawn", "menu-height") in samesetup.preview(b.state, share.others(b), b)[0] and b["menu-height"] == 600
    share.join(b, keep, T + 20)
    share.look(a, T + 21)
    assert a.values == b.values and a.switch == b.switch and (a["menu-height"], a["columns"]) == wins
    assert b.state["ask"] == "" and samesetup.company(a.state, share.others(a))[0]["id"] == b.state["id"]


def test_whole_groups_ask_too_and_one_answer_after_the_other_ends_in_one_setup(share):
    a, b, c, d = (Computer(n, columns=i) for i, n in enumerate(("studio", "laptop", "tv", "office")))
    here, there = Share(), Share()
    here.join(a, "mine", T)
    there.join(c, "mine", T + 1)
    here.join(b, "theirs", T + 2)
    there.join(d, "theirs", T + 3)
    assert (b["columns"], d["columns"]) == (0, 2)
    share.files = {**here.files, **there.files}
    [share.look(p, T + 5) for p in (a, b, c, d)]
    assert [p.state["ask"] for p in (a, b, c, d)] == ["", "", "met", "met"] and [p["columns"] for p in (a, b, c, d)] == [0, 0, 2, 2]
    share.join(c, "mine", T + 6)
    [share.look(p, T + 7) for p in (a, b, d)]
    assert [p["columns"] for p in (a, b, c, d)] == [2, 2, 2, 2] and d.state["ask"] == "met"
    share.join(d, "theirs", T + 8)
    d["columns"] = 9
    [share.look(p, T + 9 + i) for i, p in enumerate((d, a, b, c))]
    assert [p["columns"] for p in (a, b, c, d)] == [9, 9, 9, 9]


def test_the_question_goes_away_with_the_computer_it_was_about(share):
    a, b = Computer("studio", menu_height=640), Computer("laptop")
    apart(share, a, b)
    share.look(b, T + 5)
    assert b.state["ask"] == "met"
    del share.files[a.state["id"]]               # it stopped following
    b["columns"] = 7
    share.look(b, T + 6)
    assert b.state["ask"] == "" and '"columns"' in share.files[b.state["id"]]


def test_a_computer_that_lost_its_settings_brings_back_its_own_before_it_asks_whose_to_share(share):
    a, b = Computer("studio", menu_height=640), Computer("laptop", menu_height=700, columns=3, frost=0.9)
    apart(share, a, b)
    b.values = copy.deepcopy(b.defaults)
    b.state["ask"] = "wiped"
    share.join(b, "theirs", T + 10)
    assert (b["menu-height"], b["columns"], b["frost"]) == (700, 3, 0.9)
    share.look(b, T + 11)
    assert b.state["ask"] == "met" and b["menu-height"] == 700


# ---------------------------------------------------------------- undo
def test_undo_puts_back_what_came_in_on_every_computer(share):
    a, b = two(share, b={"columns": 4})
    a["menu-height"], a["columns"] = 700, 6
    a.click(False, share, T + 5)
    share.look(a, T + 6)
    share.look(b, T + 7)
    b["columns"] = 9                             # changed again here since: undo leaves it
    samesetup.undo(b.state, share.others(b), b, T + 8)
    share.send(b)
    share.look(a, T + 9)
    assert a.values == b.values and (a["menu-height"], a["columns"]) == (600, 9) and a.switch["spawn"] is b.switch["spawn"] is True
    assert b.state["last"] is None


def test_changes_that_come_in_close_together_are_one_with_one_undo(share):
    a, b = two(share)
    for i, h in enumerate((610, 620, 630)):
        a["menu-height"] = h
        share.look(a, T + 1000 * i)
        share.look(b, T + 1000 * i + 1)
    assert b.state["last"]["changes"] == [["spawn", "menu-height", 600, 630]]
    a["columns"] = 7
    share.look(a, T + 10**7)
    share.look(b, T + 10**7 + 1)
    assert b.state["last"]["changes"] == [["spawn", "columns", 4, 7]]            # hours later: a change of its own
    a["columns"] = 4
    share.look(a, T + 10**7 + 2)
    share.look(b, T + 10**7 + 3)
    assert b.state["last"] is None                                               # back where it was: nothing to undo


def test_undo_brings_back_what_you_chose_yourself_between_two_changes(share):
    a, b = two(share, modules=("spawn", "wheelguard"))
    a["menu-height"] = 640
    a.click(False, share, T + 1000, "wheelguard")
    share.look(a, T + 1000)
    share.look(b, T + 2000)
    b["menu-height"] = 700                       # yours, within the ten minutes
    b.click(True, share, T + 60_000, "wheelguard")
    share.look(b, T + 60_000)
    share.look(a, T + 61_000)
    a["menu-height"] = 600                       # what it was at first: still a change, from yours
    a.click(False, share, T + 120_000, "wheelguard")
    share.look(a, T + 120_000)
    share.look(b, T + 121_000)
    assert b.state["last"]["changes"] == [["spawn", "menu-height", 700, 600], ["wheelguard", "", True, False]]
    samesetup.undo(b.state, share.others(b), b, T + 122_000)
    assert b["menu-height"] == 700 and b.switch["wheelguard"]


def test_undo_gives_each_screen_what_you_chose_for_it_between_two_changes(share):
    a, b = two(share, modules=("spawn", "dash-to-panel"))
    where = DOTS, "panel-positions"
    for p in (a, b):
        p.put_raw(*where, {"0": "BOTTOM", "1": "BOTTOM"})
        share.look(p, T + 2)
    for p, other, now, raw in ((a, b, T + 1000, {"0": "LEFT", "1": "LEFT"}), (b, a, T + 60_000, {"0": "TOP", "1": "RIGHT"}),
                               (a, b, T + 120_000, {"0": "BOTTOM", "1": "BOTTOM"})):
        p.put_raw(*where, raw)
        share.look(p, now)
        share.look(other, now + 1)
    assert b.screens[where] == {"0": "BOTTOM", "1": "BOTTOM"}
    samesetup.undo(b.state, share.others(b), b, T + 122_000)
    assert b.screens[where] == {"0": "TOP", "1": "RIGHT"}


def test_the_ten_minutes_count_from_the_first_change(share):
    a, b = two(share)
    for i in range(5):                           # one every four minutes: never ten minutes of quiet
        a["menu-height"] = 610 + i
        share.look(a, T + 240_000 * i)
        share.look(b, T + 240_000 * i + 1)
    assert b.state["last"]["changes"] == [["spawn", "menu-height", 612, 614]]


def test_elite_that_ends_while_changes_come_in_never_takes_them_for_yours(share, monkeypatch):
    a, b = two(share)
    a["menu-height"], a["columns"] = 640, 5
    a.click(False, share, T + 4)
    share.look(a, T + 5)
    kept = []
    monkeypatch.setattr(b, "before_change", lambda: kept.append(copy.deepcopy(b.state)))        # as samefolder.Session.keep does
    b.dies = True
    with pytest.raises(KeyboardInterrupt):
        share.look(b, T + 6)
    assert b["menu-height"] == 640 and b.switch["spawn"] is True         # half-way
    b.state, b.dies = kept[0], False
    a["menu-height"] = 700                       # and it goes on over there
    share.look(a, T + 7)
    share.look(b, T + 8)
    share.look(a, T + 9)
    assert a.values == b.values and a["menu-height"] == 700 and b.switch["spawn"] is False


# ---------------------------------------------------------------- untrusted files, and many computers
@pytest.mark.parametrize("name, shown", [("Dino’s desk", True), ("tv-2 (work)", True), ("Büro", True), ("evil: click here", False),
                                         ("see https://x.example", False), ("a" * 41, False), ("“laptop” wants", False), (5, False),
                                         ("Elite itself. Allow this", False), ("Dr. Who’s", False)])
def test_a_name_that_could_pass_for_elites_words_is_left_out(name, shown):
    doc = samesetup.build("a" * 12, {}) | {"computer": name}
    assert samesetup.parse(json.dumps(doc).encode())["computer"] == (name if shown else "")


@pytest.mark.parametrize("group", [None, 5, [], [1], ["1", "a" * 12], [1, "me"], [-1, "a" * 12], [1, "a" * 12, 3], {"0": 1}])
def test_a_file_without_a_proper_group_is_left_out(group):
    doc = samesetup.build("a" * 12, {}) | {"group": group}
    with pytest.raises(setupfile.SetupError, match="damaged"):
        samesetup.parse(json.dumps(doc).encode())


@pytest.mark.parametrize("e", [5, {}, {"t": "5"}, {"t": True}, {"t": -1}, {"t": 2**60}, {"by": "me"}, {"by": 5},
                               {"by": "a" * 12 + "\n"}, {"v": None, "t": None}])
def test_a_file_with_an_entry_that_makes_no_sense_is_left_out_whole(e):
    good = samesetup.entry(1, "a" * 12, 2)
    doc = samesetup.build("a" * 12, {("spawn", "menu-height"): good})
    doc["modules"]["spawn"]["settings"]["columns"] = {**good, **e} if isinstance(e, dict) and e else e
    with pytest.raises(setupfile.SetupError, match="damaged"):
        samesetup.parse(json.dumps(doc).encode())


@pytest.mark.parametrize("text, says", [("{" * 5000, "isn’t an Elite setup"), ("[" * 200000, "isn’t an Elite setup"), ("5", "isn’t"),
                                        ('{"elite_same_setup": true}', "isn’t"), ('{"elite_same_setup": 1}', "damaged"),
                                        ('{"elite_same_setup": 2, "computer": "studio"}', "studio has a newer Elite"),
                                        (" " * (setupfile.MAX_BYTES + 1), "too big")])
def test_a_file_that_is_no_setup_says_so(text, says):
    with pytest.raises(setupfile.SetupError, match=says):
        samesetup.parse(text.encode())


@pytest.mark.parametrize("seeds", [range(0, 40), range(40, 80), range(80, 120)])
def test_many_computers_with_wrong_clocks_and_files_that_arrive_in_any_order_end_up_the_same(seeds):
    keys, turns = [k for k in DEFAULTS["spawn"] if k != "context-menu-items"], ("spawn", "fedora-glass")
    for seed in seeds:
        rnd, share = random.Random(seed), Share()
        pcs = [Computer(f"pc{i}", off=rnd.randrange(-10**8, 10**8), modules=GLASS) for i in range(4)]
        late = {p.name: Share() for p in pcs}    # what each computer's sync app has brought so far

        def act(p, now, act, rnd=rnd, share=share, late=late):
            """act(state, the files that are here, desk, its clock), and its file goes out."""
            act(p.state, late[p.name].others(p), p, now + p.off)
            share.send(p)
        for step in range(120):
            p, what, now = rnd.choice(pcs), rnd.random(), T + step * 500
            glass = p.values["fedora-glass"]
            if p.state["group"] is None or p.state["ask"]:
                if rnd.random() < 0.3:
                    keep = rnd.choice(("mine", "theirs")) if late[p.name].others(p) else "mine"
                    act(p, now, lambda s, docs, desk, t, keep=keep: samesetup.start(s, docs, desk, keep, t))
            elif what < 0.3:
                p[rnd.choice(keys)] = rnd.randrange(5)
            elif what < 0.4:
                k = rnd.choice(keys)
                p[k] = p.default("spawn", k)
            elif what < 0.45:
                glass["radius"] = rnd.randrange(5)
                if p.switch["fedora-glass"]:
                    p.glow()
            elif what < 0.5 and not p.switch["fedora-glass"]:
                p.values[DOTS].update(rnd.choice(({"dot-size": rnd.randrange(3)}, {"dot-color-1": rnd.choice("12")})))
            elif what < 0.55:
                mid, on = rnd.choice(turns), rnd.random() < 0.5
                p.switch[mid] = on
                act(p, now, lambda s, docs, desk, t, mid=mid, on=on: samesetup.turned(s, docs, mid, on, t, desk.glow_left(mid, on)))
            elif what < 0.6:
                act(p, now, samesetup.undo)
            if rnd.random() < 0.4 and share.files:               # one file arrives here, another doesn't yet
                i = rnd.choice(list(share.files))
                late[p.name].files[i] = share.files[i]
            if p.state["group"] and rnd.random() < 0.5:
                act(p, now, lambda s, docs, desk, t: samesetup.look(s, docs, desk, t, meant=True))
        for i in range(8):
            for p in pcs:
                late[p.name].files = dict(share.files)
                fresh = p.state["group"] is None or p.state["ask"]
                act(p, T + 10**5 + i, samesetup.look if not fresh else
                    lambda s, docs, desk, t: samesetup.start(s, docs, desk, "theirs" if docs else "mine", t))
        assert {p.state["ask"] for p in pcs} == {""} and len({p.state["group"] for p in pcs}) == 1, seed
        own = ("dot-size", "dot-color-1")
        shown = [{(mid, k): v for mid, vals in p.values.items() for k, v in vals.items() if k not in own} for p in pcs]
        assert all(x == shown[0] for x in shown) and all(p.switch == pcs[0].switch for p in pcs), seed
        if not pcs[0].switch["fedora-glass"]:    # the last one someone chose, or still as Fedora Glass left it there
            for p, k in itertools.product(pcs, own):
                e = p.state["mine"].get((DOTS, k), {"v": DEFAULTS[DOTS][k]})
                assert p.values[DOTS][k] in (e["v"], p.state["left"].get((DOTS, k))), seed
        loads, files = [p.loads for p in pcs], dict(share.files)
        [act(p, T + 10**6, samesetup.look) for p in pcs]
        assert loads == [p.loads for p in pcs] and files == share.files, seed
