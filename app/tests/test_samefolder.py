"""The folder that keeps your computers the same (bridge/samefolder.py): picking it, reading files nobody vouches for,
one look at a time, and the step systemd runs, on two home folders that share one."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from elite_app.bridge import restorepoints, samefolder, samesetup, setupfile

from ._bridge_fixtures import Home

A, B, C = "aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"


def entries(by=B, t=5, **values):
    return {("spawn", k): samesetup.entry(t, by, v) for k, v in values.items()}


def put(folder, own_id=B, name="laptop", t=5, at=0, **values):
    doc = samesetup.build(own_id, entries(own_id, t, **(values or {"columns": 5})), group=(1, B), computer=name, at=at)
    (folder / samefolder.file_name(own_id)).write_text(json.dumps(doc))
    return doc


def started(folder, own_id=A, **known):
    """What a computer remembers that has just started in this folder."""
    return samesetup.new_state(str(folder), own_id) | {"group": (1, B), **known}


def send(state, computer="studio"):
    """As Session.close does. Returns whether there was anything to say."""
    doc = samefolder.to_send(state, computer=computer, elite="0.4.0")
    if doc:
        restorepoints.write(Path(state["folder"]) / samefolder.file_name(state["id"]), doc, 0o600)
    return doc is not None


# ---------------------------------------------------------------- picking it
def test_elite_makes_a_folder_of_its_own_in_the_one_you_pick(tmp_path):
    chosen = samefolder.choose(str(tmp_path))
    assert chosen == tmp_path / "Elite" and chosen.stat().st_mode & 0o777 == 0o700
    assert samefolder.choose(str(chosen)) == chosen == samefolder.choose(str(tmp_path))      # on the next computer, either one
    assert list(chosen.iterdir()) == []                                                      # nothing is left behind
    other = tmp_path / "Shared"
    other.mkdir()
    put(other)
    assert samefolder.choose(str(other)) == other             # Elite's files are in it already
    link = tmp_path / "link"
    link.symlink_to(other)
    assert samefolder.choose(str(link)) == other


@pytest.mark.parametrize("trouble", ["gone", "file", "link", "anyone", "renames"])
def test_a_folder_that_cant_be_used_says_why(tmp_path, monkeypatch, trouble):
    picked, says = tmp_path / "Sync", {"file": "in the way", "link": "in the way", "anyone": "only you can write to",
                                       "renames": "keep their names"}.get(trouble, "can’t keep files")
    if trouble != "gone":
        picked.mkdir()
    if trouble == "file":
        (picked / "Elite").write_text("mine")
        says = "can’t keep files"
    elif trouble == "link":
        (picked / "Elite").symlink_to(tmp_path)
    elif trouble == "anyone":
        (picked / "Elite").mkdir()
        (picked / "Elite").chmod(0o777)
    elif trouble == "renames":
        real = os.listdir
        monkeypatch.setattr(samefolder.os, "listdir", lambda p: ["17xyz" for _ in real(p)])
    with pytest.raises(setupfile.SetupError, match=says):
        samefolder.choose(str(picked))
    assert not [p for p in picked.rglob(".elite-*")] if picked.exists() else True


def test_a_computer_is_called_what_you_named_it(tmp_path, monkeypatch):
    machine, chassis = tmp_path / "machine-info", tmp_path / "chassis_type"
    monkeypatch.setattr(samefolder, "MACHINE", machine)
    monkeypatch.setattr(samefolder, "CHASSIS", chassis)

    def called(host):
        monkeypatch.setattr(os, "uname", lambda: SimpleNamespace(nodename=host))
        return samefolder.computer_name()
    assert called("studio.home.arpa") == "studio" and called("fedora") == "fedora"
    chassis.write_text("10\n")
    assert called("fedora") == "fedora laptop" and called("localhost-live") == "localhost-live laptop" and called("studio") == "studio"
    chassis.write_text("3\n")
    assert called("fedora") == "fedora desktop"
    chassis.write_text("1\n")                      # a virtual machine
    assert called("fedora") == "fedora"
    machine.write_text('PRETTY_HOSTNAME="Dino\u2019s\u202e desk"\nCHASSIS=desktop\n')
    assert called("fedora") == "Dino\u2019s desk"


def test_folders_to_offer_are_the_ones_a_sync_app_keeps(tmp_path):
    assert samefolder.suggestions(tmp_path) == []
    for name in ("Nextcloud", "Documents", "Sync/.stfolder", ".hidden/.stfolder", "Photos"):
        (tmp_path / name).mkdir(parents=True)
    assert [s["name"] for s in samefolder.suggestions(tmp_path)] == ["Nextcloud", "Sync (Syncthing)"]
    assert samefolder.suggestions(tmp_path)[1]["path"] == str(tmp_path / "Sync")
    assert samefolder.suggestions(tmp_path / "gone") == []


# ---------------------------------------------------------------- the files in it
def test_only_real_files_of_other_computers_are_read(tmp_path):
    put(tmp_path, A)
    put(tmp_path, B)
    (tmp_path / "elite-dddddddddddd.json").write_text("{")
    (tmp_path / "elite-eeeeeeeeeeee.json").write_text((tmp_path / f"elite-{B}.json").read_text())       # a copy
    os.symlink(tmp_path / f"elite-{B}.json", tmp_path / "elite-ffffffffffff.json")
    os.mkfifo(tmp_path / "elite-111111111111.json")
    (tmp_path / "elite-222222222222.json").write_bytes(b" " * (samefolder.FILE_BYTES + 1))
    (tmp_path / "elite-333333333333.json").write_text("[" * 200_000)
    for odd in (f"elite-{B} (conflicted copy).json", f"elite-{B}.sync-conflict-20261222.json", f".elite-{B}.json.tmp", "notes.txt"):
        (tmp_path / odd).write_text("mine")
    docs, problems = samefolder.read_others(tmp_path, A)
    assert [d["id"] for d in docs] == [B] and problems == ["One computer’s file can’t be read, so it is left out."]
    newer = json.loads((tmp_path / f"elite-{B}.json").read_text()) | {"elite_same_setup": 2}
    (tmp_path / f"elite-{B}.json").write_text(json.dumps(newer))
    docs, problems = samefolder.read_others(tmp_path, A)
    assert docs == [] and "laptop has a newer Elite. Update Elite here to follow it." in problems


def test_folders_and_pipes_with_such_a_name_stop_nothing(tmp_path, monkeypatch):
    put(tmp_path, B)
    for i in range(3):
        (tmp_path / f"elite-{i:012x}.json").mkdir()
    pipe = tmp_path / f"elite-{C}.json"
    os.mkfifo(pipe)
    ends = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK), os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)      # someone holds it open
    try:
        before = len(os.listdir("/proc/self/fd"))
        assert samefolder.read_others(tmp_path, A)[1] == [samefolder.UNREADABLE]         # nothing in the pipe
        os.write(ends[1], json.dumps(samesetup.build(C, entries(C, columns=9), group=(1, B))).encode())
        for _ in range(3):
            docs, problems = samefolder.read_others(tmp_path, A)
            assert [d["id"] for d in docs] == [B] and problems == [samefolder.UNREADABLE]
        assert len(os.listdir("/proc/self/fd")) == before
    finally:
        [os.close(fd) for fd in ends]
    parse = samesetup.parse
    monkeypatch.setattr(samesetup, "parse", lambda data, **kw: 1 / 0 if b"tv" in data else parse(data, **kw))
    put(tmp_path, "9" * 12, name="tv")           # whatever it is that nobody thought of
    assert [d["id"] for d in samefolder.read_others(tmp_path, A)[0]] == [B]


def test_all_the_files_together_have_a_limit_too(tmp_path):
    """Each takes 25 times its size in memory while it is read, and 32 of them can be there."""
    for i in range(20):
        doc = samesetup.build(f"{i:012x}", entries(columns=[[]] * (samefolder.FILE_BYTES // 5)), group=(1, B))
        (tmp_path / f"elite-{i:012x}.json").write_text(json.dumps(doc, separators=(",", ":")))
    size = (tmp_path / f"elite-{0:012x}.json").stat().st_size
    docs, problems = samefolder.read_others(tmp_path, A)
    assert len(docs) == samefolder.ALL_BYTES // size == 13 and problems == [samefolder.UNREADABLE]


def test_more_computers_than_anyone_has_cost_nothing(tmp_path):
    for i in range(samefolder.MAX_COMPUTERS + 9):
        put(tmp_path, f"{i:012x}")
    assert len(samefolder.read_others(tmp_path, A)[0]) == samefolder.MAX_COMPUTERS


def test_a_file_is_written_only_when_it_says_something_new(tmp_path):
    folder, state_dir = tmp_path / "Elite", tmp_path / "state"
    folder.mkdir()
    samefolder.Session(state_dir, started(folder, mine=entries(A, columns=5))).close(save=True)
    file = folder / samefolder.file_name(A)
    first = file.stat()
    assert first.st_mode & 0o777 == 0o600 and samesetup.parse(file.read_bytes())["entries"] == entries(A, columns=5)
    samefolder.Session(state_dir).close(save=True)
    assert file.stat().st_ino == first.st_ino                 # the same file: nothing for the sync app to do
    session = samefolder.Session(state_dir)
    session.state["mine"] |= entries(A, t=6, columns=6)
    session.close(save=False)
    assert file.stat().st_ino == first.st_ino
    session = samefolder.Session(state_dir)
    session.state["mine"] |= entries(A, t=6, columns=6)
    session.close(save=True)
    assert file.stat().st_ino != first.st_ino and [p.name for p in folder.iterdir()] == [file.name]
    assert samesetup.parse(file.read_bytes())["at"] == samefolder.load_state(state_dir)["sent"] > 0


@pytest.mark.parametrize("copied", ["laptop", "studio"])
@pytest.mark.parametrize("changed_first", [False, True])
def test_a_copied_home_folder_takes_an_id_of_its_own(tmp_path, copied, changed_first):
    """Two computers with one id, and maybe one name: neither may lose its changes, and they don't go back and forth."""
    first = started(tmp_path, mine=entries(A, t=4, columns=5))
    assert send(first)
    second = {**first, "mine": dict(first["mine"])}            # the home folder is copied over
    if changed_first:
        first["mine"] |= entries(A, t=6, columns=7)
        assert send(first)
    second["mine"] |= entries(A, t=5, rows=3)
    assert send(second, copied) and [first["id"], second["id"]].count(A) == (1 if changed_first else 2)
    first["mine"] |= entries(A, t=8, frost=0.5)
    assert send(first) and [first["id"], second["id"]].count(A) == 1
    docs = {d["id"]: d for d in samefolder.read_others(tmp_path, "")[0]}
    for state, name in ((first, "studio"), (second, copied)):
        doc = docs.pop(state["id"])
        assert doc["entries"] == state["mine"] and doc["computer"] == name
    assert docs == {} and not send(first) and not send(second, copied)


def test_a_computer_that_went_back_in_time_keeps_its_id(tmp_path):
    """A backup of the home folder was put back, or another disk's copy: the file in the folder is newer, but its own."""
    state = started(tmp_path, mine=entries(A, t=4, columns=5))
    send(state)
    back = {**state, "mine": dict(state["mine"])}
    state["sent"] -= 1000                                     # what it remembers is older than its file
    assert not send(state) and state["id"] == A
    state["mine"] |= entries(A, t=9, columns=8)
    assert send(state) and state["id"] == A
    assert [d["id"] for d in samefolder.read_others(tmp_path, "")[0]] == [A] and back["id"] == A


@pytest.mark.parametrize("days, left_out", [(-3650, False), (300, False), (400, True)])
def test_a_computer_whose_clock_is_far_ahead_is_left_out_and_said(tmp_path, days, left_out):
    """Else its changes would win over everything you do here for as long as that takes."""
    t = samefolder.now_ms() + days * 86_400_000
    put(tmp_path, B, t=t)
    put(tmp_path, C, "tv", t=9)
    docs, problems = samefolder.read_others(tmp_path, A)
    assert [d["id"] for d in docs] == ([C] if left_out else [B, C])
    assert problems == (["The dates on this computer and on laptop are more than a year apart. Set the wrong one right, "
                         "and they go on."] if left_out else [])


def test_a_clock_that_was_far_ahead_here_is_forgotten(tmp_path):
    state_dir, folder, ahead = tmp_path / "state", tmp_path / "Elite", samefolder.now_ms() + 900 * 86_400_000
    folder.mkdir()
    samefolder.Session(state_dir, started(folder, mine=entries(A, t=ahead, columns=5) | entries(A, t=7, rows=3))).close(save=True)
    assert samefolder.load_state(state_dir)["mine"] == entries(A, t=7, rows=3)


def test_a_setup_that_is_too_big_for_the_others_is_said_and_kept(tmp_path):
    state_dir, folder = tmp_path / "state", tmp_path / "Elite"
    folder.mkdir()
    state = started(folder, mine=entries(A, columns=5))
    samefolder.Session(state_dir, state).close(save=True)
    told, session = (folder / f"elite-{A}.json").read_text(), samefolder.Session(state_dir)
    session.state["mine"] |= entries(A, t=9, note="x" * setupfile.MAX_BYTES)
    with pytest.raises(setupfile.SetupError, match="too much room"):
        session.close(save=True)
    assert (folder / f"elite-{A}.json").read_text() == told
    assert samefolder.load_state(state_dir)["mine"]["spawn", "note"]["t"] == 9


# ---------------------------------------------------------------- what this computer remembers
def test_what_a_computer_remembers_comes_back_as_it_was(tmp_path):
    folder, state_dir = tmp_path / "Elite", tmp_path / "state"
    folder.mkdir()
    put(folder, at=77)
    where = "everbar", "panel-sizes"
    state = started(folder)
    state.update(mine=entries(A, columns=5), taking=entries(B, t=6, rows=3), yes={("spawn", "pinned-apps", "0" * 32)},
                 no={("spawn", "context-menu-items", "1" * 32)}, apart={"wheelguard"}, raw={where: "0123"},
                 kept={("everbar", "dot-size")}, left={("everbar", "dot-size"): 5},
                 last={"since": 7, "t": 9, "from": [B], "changes": [["spawn", "columns", 4, 5]], "raw": [[*where, {"0": 40}]]})
    assert samefolder.load_state(state_dir) is None
    samefolder.Session(state_dir, state).close(save=True, elite="0.4.0")
    assert samefolder.load_state(state_dir) == state and state["sent"] > 0
    assert state["others"] == [{"id": B, "computer": "laptop", "at": 77, "group": (1, B)}]
    state["ask"] = "met"
    samefolder.Session(state_dir, state).close(save=True)
    assert samefolder.load_state(state_dir)["ask"] == "met"
    assert (state_dir / samefolder.STATE).stat().st_mode & 0o777 == 0o600
    assert (state_dir / samefolder.LINK).resolve() == folder         # what systemd watches
    for damage in ("", "{}", "[1]", '{"folder": "relative"}', "[" * 100_000):
        (state_dir / samefolder.STATE).write_text(damage)
        assert samefolder.load_state(state_dir) is None


def test_a_module_you_switched_is_kept_until_it_is_told(tmp_path):
    turned = [{"id": "fedora-glass", "on": False, "at": 7, "left": {("everbar", "dot-size"): 5, ("spawn", "tint"): "#ff0000"}},
              {"id": "spawn", "on": True, "at": 9, "left": {}}]
    assert samefolder.load_turned(tmp_path) == []
    samefolder.keep_turned(tmp_path, turned)
    assert samefolder.load_turned(tmp_path) == turned
    for damage in ("", "{}", "5", '[{"id": "spawn"}]', "[5]", '[{"id": "spawn", "on": true, "at": "x", "left": []}]'):
        (tmp_path / samefolder.TURNED).write_text(damage)
        assert samefolder.load_turned(tmp_path) == []
    samefolder.keep_turned(tmp_path, [])
    samefolder.keep_turned(tmp_path, [])
    assert list(tmp_path.iterdir()) == []
    samefolder.keep_turned(tmp_path / "gone", turned)       # a problem is only logged


@pytest.mark.parametrize("ago, wins", [(5_000, True), (2 * 3_600_000, False)])
def test_a_switch_counts_from_when_you_made_it(tmp_path, ago, wins):
    """Told at once, it is later than anything in the folder. One that was left over isn't: the laptop switched since."""
    folder, now, where = tmp_path / "Elite", samefolder.now_ms(), ("spawn", samesetup.ON)
    folder.mkdir()
    there = samesetup.entry(now - 3_600_000 if not wins else now + 60_000, B, True)        # an hour ago; or its clock is ahead
    doc = samesetup.build(B, {where: there}, group=(1, B), computer="laptop")
    (folder / samefolder.file_name(B)).write_text(json.dumps(doc))
    session = samefolder.Session(tmp_path / "state", started(folder, mine={where: samesetup.entry(5, B, True)}))
    session.tell([{"id": "spawn", "on": False, "at": now - ago, "left": {}}])
    session.close(save=False)
    mine = session.state["mine"][where]
    assert (mine["v"], mine["by"]) == (False, A) and samesetup.is_newer(mine, there) is wins and mine["t"] >= now - ago


def test_stopping_takes_this_computers_file_away_and_nothing_else(tmp_path):
    folder, state_dir = tmp_path / "Elite", tmp_path / "state"
    folder.mkdir()
    put(folder, B)
    samefolder.Session(state_dir, started(folder)).close(save=True)
    samefolder.keep_turned(state_dir, [{"id": "spawn", "on": True, "at": 9, "left": {}}])
    assert len(list(folder.iterdir())) == 2
    session = samefolder.Session(state_dir)
    session.stop()
    session.close(save=True)
    assert [p.name for p in folder.iterdir()] == [f"elite-{B}.json"]
    assert [p.name for p in state_dir.iterdir()] == [samefolder.LOCK] and samefolder.Session(state_dir).state is None


def test_a_folder_that_isnt_there_is_waited_for(tmp_path):
    folder, state_dir = tmp_path / "Elite", tmp_path / "state"
    folder.mkdir()
    samefolder.Session(state_dir, started(folder)).close(save=True)
    folder.rename(tmp_path / "away")
    session = samefolder.Session(state_dir)
    assert session.missing and session.docs == [] and not session.moved()
    session.state["mine"] = entries(A, columns=6)
    session.close(save=True)                                  # what changed here is remembered, and no folder is made
    assert not folder.exists() and samefolder.load_state(state_dir)["mine"] == entries(A, columns=6)
    (tmp_path / "away").rename(folder)
    samefolder.Session(state_dir).close(save=True)
    assert samesetup.parse((folder / f"elite-{A}.json").read_bytes())["entries"] == entries(A, columns=6)


def test_two_looks_never_overlap(tmp_path, monkeypatch):
    first, seen = samefolder.Session(tmp_path), []

    def second():
        samefolder.Session(tmp_path).close(save=False)
        seen.append("second")
    t = threading.Thread(target=second)
    t.start()
    time.sleep(0.15)
    seen.append("first")
    first.close(save=False)
    t.join(5)
    assert seen == ["first", "second"]
    monkeypatch.setattr(samefolder, "LOCK_WAIT_S", 0.1)
    held = samefolder.Session(tmp_path)
    with pytest.raises(TimeoutError, match="still busy"):
        samefolder.Session(tmp_path)
    held.close(save=False)


def test_moved_sees_only_what_others_wrote(tmp_path):
    folder, state_dir = tmp_path / "Elite", tmp_path / "state"
    folder.mkdir()
    put(folder, B)
    samefolder.Session(state_dir, started(folder)).close(save=True)
    session = samefolder.Session(state_dir)
    session.state["mine"] = entries(A, columns=9)
    session.close(save=True)
    assert not session.moved()
    put(folder, B, columns=6, rows=2)
    assert session.moved()


def test_removing_a_computer_touches_only_its_file(tmp_path):
    put(tmp_path, A)
    put(tmp_path, B)
    state = started(tmp_path)
    for bad in ("../x", A, "", "bbbbbbbbbbb*"):
        samefolder.forget(state, bad)
    assert len(list(tmp_path.iterdir())) == 2
    samefolder.forget(state, B)
    samefolder.forget(state, C)
    assert [p.name for p in tmp_path.iterdir()] == [f"elite-{A}.json"]


# ---------------------------------------------------------------- the step systemd runs, on two computers
TWEAKS, UUID, SHELL, GLASS = Home.TWEAKS, Home.UUID, "org/gnome/shell", "liquid-glass/settings.json"


@pytest.fixture
def pair(tmp_path):
    """Two home folders with one folder between them. The first has settings of its own."""
    folder = tmp_path / "Sync/Elite"
    folder.mkdir(parents=True)
    homes = []
    for name in ("studio", "laptop"):
        (tmp_path / name).mkdir()
        homes.append(Home(tmp_path / name))
    homes[0].set(TWEAKS, "panel-size", 40)
    homes[0].write_json(GLASS, frost=0.33)
    for home, own_id in zip(homes, (A, B), strict=True):
        samefolder.Session(home.state, started(folder, own_id)).close(save=True)
    return *homes, folder


def step(home, *, ok=0, **env):
    r = home.run("--same-setup", **env)
    assert r.stdout.splitlines()[-1:] == [f"no qt {ok}"], r.stdout + r.stderr
    return r.stdout + r.stderr


def test_two_computers_while_the_app_is_closed(pair):
    studio, laptop, folder = pair
    step(studio)
    step(laptop)
    studio.set(TWEAKS, "panel-size", 44)
    studio.write_json(GLASS, frost=0.5, radius=30)
    step(studio)
    assert "3 settings now match" in step(laptop)
    assert laptop.get(TWEAKS, "panel-size") == "44" and laptop.read_json(GLASS) == {"frost": 0.5, "radius": 30}
    (_, point), = restorepoints.points(laptop.state)
    assert point["reason"] == "same" and "desktop-tweaks.panel-size" not in point["modules"]["everbar"]["settings"]
    assert restorepoints.points(studio.state) == []           # nothing came in there
    # Back to Elite's default on one is the default on the other too, and then nothing moves.
    laptop.set(TWEAKS, "panel-size", None)
    laptop.write_json(GLASS, frost=0.5)
    step(laptop)
    assert "2 settings now match" in step(studio)
    assert studio.get(TWEAKS, "panel-size") is None and studio.read_json(GLASS) == {"frost": 0.5, "radius": 15}
    files = {p.name: p.stat().st_mtime_ns for p in folder.iterdir()}
    for home in (studio, laptop, studio):
        assert "now match" not in step(home)
    assert files == {p.name: p.stat().st_mtime_ns for p in folder.iterdir()}


def test_a_module_switched_on_the_other_computer(pair):
    studio, laptop, folder = pair
    step(studio)
    step(laptop)
    studio.set(SHELL, "enabled-extensions", "[]")             # GNOME stopped it, or you did outside Elite: it stays here
    step(studio)
    step(laptop)
    assert UUID in laptop.get(SHELL, "enabled-extensions")
    doc = json.loads((folder / f"elite-{A}.json").read_text())
    doc["modules"]["everbar"]["on"] = {"t": samefolder.now_ms() + 10, "by": A, "v": False}       # switched in Elite
    (folder / f"elite-{A}.json").write_text(json.dumps(doc))
    step(laptop)
    assert UUID not in (laptop.get(SHELL, "enabled-extensions") or "")


def test_a_switch_that_elite_couldnt_tell_any_more_goes_out_while_it_is_closed(pair):
    studio, laptop, _folder = pair
    step(studio)
    step(laptop)
    studio.set(SHELL, "enabled-extensions", "[]")             # switched in Elite, which then ended before the folder answered
    samefolder.keep_turned(studio.state, [{"id": "everbar", "on": False, "at": samefolder.now_ms(), "left": {}}])
    step(studio)
    assert not (studio.state / samefolder.TURNED).exists()
    step(laptop)
    assert UUID not in (laptop.get(SHELL, "enabled-extensions") or "")


def test_a_wiped_computer_waits_for_you(pair):
    studio, laptop, folder = pair
    for key, value in {"panel-size": 40, "panel-icon-size": 20, "panel-corner-size": 5, "clock-menu-position-offset": 3,
                       "dash-icon-size": 32, "panel-button-padding-size": 5, "panel-indicator-padding-size": 6,
                       "workspace-background-corner-size": 12, "alt-tab-icon-size": 64}.items():
        studio.set(TWEAKS, key, value)
    step(studio)
    step(laptop)
    assert laptop.get(TWEAKS, "panel-size") == "40"
    studio.keyfile.write_text(f"[{SHELL}]\nenabled-extensions=['{UUID}']\n")
    before = (folder / f"elite-{A}.json").read_text()
    step(studio)
    step(laptop)
    assert samefolder.load_state(studio.state)["ask"] == "wiped" and (folder / f"elite-{A}.json").read_text() == before
    assert laptop.get(TWEAKS, "panel-size") == "40"


def test_settings_that_are_kept_nowhere_are_never_compared(pair):
    studio, _laptop, folder = pair
    step(studio)
    before = (folder / f"elite-{A}.json").read_text()
    assert "can't be reached" in step(studio, ok=1, GSETTINGS_BACKEND="memory")
    assert (folder / f"elite-{A}.json").read_text() == before


def test_the_units_watch_what_this_module_writes():
    """systemd's side of it (core/data) names the same files, and the app starts and stops the units that are there."""
    data = Path(__file__).resolve().parents[2] / "core/data"
    units = {p.name: p.read_text() for p in data.glob("elite-same-setup.*")}
    assert sorted(units) == sorted([*samefolder.UNITS, "elite-same-setup.service"])
    for text in units.values():
        assert f"\nConditionPathExists=%S/elite/{samefolder.STATE}\n" in text
    assert f"\nPathChanged=%S/elite/{samefolder.LINK}\n" in units["elite-same-setup.path"]


def test_the_step_rests_while_no_folder_is_followed_or_the_app_is_open(tmp_path):
    home = Home(tmp_path)
    t = time.monotonic()
    step(home)
    assert not home.state.exists() and time.monotonic() - t < samefolder.QUIET_S      # it didn't even wait


def test_the_app_itself_looks_while_it_is_open(pair, tmp_path):
    """With Elite's name taken on the session bus, the step leaves the folder to it."""
    studio, _laptop, folder = pair
    code = ("import sys, gi\ngi.require_version('Gio', '2.0')\nfrom gi.repository import Gio, GLib\nloop = GLib.MainLoop()\n"
            "Gio.bus_own_name(Gio.BusType.SESSION, 'io.github.djshiye.Elite', 0, None,\n"
            "                 lambda *_: print('ready', flush=True), lambda *_: sys.exit(1))\nloop.run()\n")
    bus = subprocess.Popen(["dbus-daemon", "--session", "--print-address=1", "--nofork"], stdout=subprocess.PIPE, text=True)
    try:
        address = bus.stdout.readline().strip()
        app = subprocess.Popen([sys.executable, "-c", code], env={**os.environ, "DBUS_SESSION_BUS_ADDRESS": address},
                               stdout=subprocess.PIPE, text=True)
        try:
            assert app.stdout.readline().strip() == "ready"
            before = {p.name: p.read_text() for p in folder.iterdir()}
            step(studio, bus=address)
            assert before == {p.name: p.read_text() for p in folder.iterdir()}
        finally:
            app.kill()
            app.wait()
        step(studio, bus=address)
        assert before != {p.name: p.read_text() for p in folder.iterdir()}
    finally:
        bus.kill()
        bus.wait()
