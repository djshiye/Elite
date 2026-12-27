"""Two real copies of Elite, each on a home folder and a session bus of its own, follow each other through a synced
folder: the app as it is installed (no demo mode), GNOME's settings in a file for each, and a sync app between them."""
import json
import os
import select
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from elite_app.bridge import samefolder

from .._bridge_fixtures import Home
from .test_app_boot import _noise, pytestmark  # noqa: F401 - what it needs to run

CHILD = Path(__file__).with_name("two_child.py")
BAR, GLASS = "everbar", "fedora-glass"
SHEET = "mainMenuButton", "menu-same"


class Computer(Home):
    """A home folder with the real app running on it."""

    def __init__(self, path: Path, name: str):
        path.mkdir()
        super().__init__(path)
        self.name, self.app, self.log = name, None, path / "app.log"
        self.synced = path / "Nextcloud"
        self.synced.mkdir()
        # Nothing of this machine is touched: what the app would start is a stand-in that notes it.
        self.bin = path / "bin"
        self.bin.mkdir()
        for tool in ("systemctl", "fedora-glass", "fedora-glass-login"):
            (self.bin / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> "{path}/ran"\n')
            (self.bin / tool).chmod(0o755)
        (path / "run").mkdir(mode=0o700)

    def ran(self) -> list[str]:
        return (self.path / "ran").read_text().splitlines() if (self.path / "ran").exists() else []

    def start(self, **env) -> None:
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.path), "XDG_STATE_HOME": str(self.path / "state"),
               "XDG_CONFIG_HOME": str(self.path / "config"), "XDG_DATA_HOME": str(self.path / "data"),
               "XDG_DATA_DIRS": f"{self.path}/usr/share:/usr/share",
               "XDG_CACHE_HOME": str(self.path / "cache"), "XDG_RUNTIME_DIR": str(self.path / "run"),
               "GSETTINGS_BACKEND": "keyfile", "GSETTINGS_SCHEMA_DIR": str(self.path / "schemas"),
               "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/nonexistent", "QT_QPA_PLATFORM": "offscreen", "LANG": "C.UTF-8",
               "ELITE_TEST_SOON": "1", **env}
        # The log is the app's own output only: services that the bus starts for it (portals) print to the bus's.
        self.app = subprocess.Popen(["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" "$2" 2>>"$3"', sys.executable,
                                     str(CHILD), self.name, str(self.log)], env=env, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=self.path)
        self.until(lambda: self.ask("shows", "mainMenuButton"), 30)

    def ask(self, what: str, *args):
        self.app.stdin.write(json.dumps([what, *args]).encode() + b"\n")
        self.app.stdin.flush()
        ready, _, _ = select.select([self.app.stdout], [], [], 30)
        line = self.app.stdout.readline() if ready else b""
        assert line, f"{self.name} says nothing to {what} (rc {self.app.poll()})\n{self.log.read_text()[-3000:]}"
        answer = json.loads(line)
        assert "error" not in answer and answer["messages"] == [], answer
        return answer["is"]

    def press(self, *names: str) -> None:
        """Click each of these as soon as it is there."""
        for name in names:
            self.until(lambda name=name: self.ask("shows", name))
            time.sleep(0.4)                          # a sheet that is still coming in takes no clicks
            self.ask("press", name)

    def until(self, ready, seconds: float = 15) -> float:
        start = time.monotonic()
        while not ready():
            assert time.monotonic() - start < seconds, f"{self.name}: it never happened. {self.ask('same')}"
            time.sleep(0.05)
        return time.monotonic() - start

    def close(self) -> None:
        if self.app is not None and self.app.poll() is None:
            self.ask("quit")
            assert self.app.wait(20) == 0, self.log.read_text()[-3000:]
        self.app = None

    def kill(self) -> None:
        if self.app is not None:
            self.app.stdin.close()                   # the app ends with it, and its bus with the app
            try:
                self.app.wait(10)
            except subprocess.TimeoutExpired:
                self.app.kill()
                self.app.wait()


class Sync(threading.Thread):
    """What a sync app does: what changes in one folder is in the other a moment later, first under a passing name."""

    def __init__(self, *folders: Path):
        super().__init__(daemon=True)
        self.folders, self.known, self.conflicts, self.ended, self.paused = folders, {}, [], threading.Event(), False

    @staticmethod
    def files(folder: Path) -> dict:
        out = {}
        for p in folder.rglob("*"):
            try:
                if p.is_file() and not p.name.startswith("."):
                    st = p.stat()
                    out[str(p.relative_to(folder))] = st.st_mtime_ns, st.st_size
            except FileNotFoundError:
                pass
        return out

    def run(self) -> None:
        while not self.ended.wait(0.1):
            if not self.paused:
                self.once()

    def once(self) -> None:
        one, two = (self.files(f) for f in self.folders)
        for name in sorted(one.keys() | two.keys() | self.known.keys()):
            there, known = (one.get(name), two.get(name)), self.known.get(name)
            if there[0] == there[1]:
                self.known[name] = there[0]
                continue
            if known not in there:
                self.conflicts.append(name)          # both changed it: a real one keeps both and asks someone
            source = 0 if there[1] == known else 1
            src, dest = (f / name for f in (self.folders[source], self.folders[1 - source]))
            try:
                if there[source] is None:
                    dest.unlink()
                else:
                    dest.parent.mkdir(exist_ok=True)
                    passing = dest.with_name(f".{dest.name}.~5f3a")
                    shutil.copy2(src, passing)
                    os.replace(passing, dest)
                self.known[name] = there[source]
            except FileNotFoundError:
                pass                                 # changed again meanwhile: the next round has it


@pytest.fixture
def two(tmp_path):
    studio, laptop = Computer(tmp_path / "studio", "studio"), Computer(tmp_path / "laptop", "laptop")
    sync = Sync(studio.synced, laptop.synced)
    sync.start()
    yield studio, laptop, sync
    sync.ended.set()
    sync.join()
    for pc in (studio, laptop):
        pc.kill()


def test_two_computers_follow_each_other(two):
    studio, laptop, sync = two
    studio.set(Home.TWEAKS, "panel-size", 40)
    studio.write_json("liquid-glass/settings.json", frost=0.33)
    laptop.set(Home.TWEAKS, "panel-size", 64)
    laptop.set(Home.TWEAKS, "animation", 3)
    for pc in two[:2]:
        pc.start()

    # The studio picks the folder first, so its setup is the shared one.
    studio.press(*SHEET, "sameUse-0")
    studio.until(lambda: studio.ask("same")["mode"] == "on")
    assert [p.name for p in (studio.synced / "Elite").iterdir()] == [f"elite-{own_id(studio)}.json"]
    assert "systemctl --user restart elite-same-setup.path elite-same-setup.timer" in studio.ran()
    studio.press("sameDone")

    # The laptop picks its own copy of it, sees what would change, and joins.
    laptop.until(lambda: list(laptop.synced.glob("Elite/elite-*.json")))
    laptop.press(*SHEET, "sameUse-0")
    laptop.until(lambda: laptop.ask("asked"))
    assert laptop.ask("title") == "Whose setup should they share?"
    assert laptop.ask("texts", "samePlan") == ["Everglass", "Sets Frost", "Everbar", "Sets Panel size",
                                               "Puts Animation back to Elite’s default"]
    assert laptop.get(Home.TWEAKS, "panel-size") == "64"
    laptop.press("sameTheirs")
    laptop.until(lambda: laptop.ask("same")["mode"] == "on")
    assert laptop.get(Home.TWEAKS, "panel-size") == "40" and laptop.get(Home.TWEAKS, "animation") is None
    assert laptop.read_json("liquid-glass/settings.json")["frost"] == 0.33
    laptop.until(lambda: laptop.ask("toast") == "This computer now matches studio")
    studio.until(lambda: studio.ask("same")["names"] == "laptop")
    assert studio.ask("texts", "setupCard")[0] == "Kept the same as laptop"

    # A change in Elite, one made elsewhere (GNOME, the module's own window), and a module switched off.
    studio.ask("set", BAR, "desktop-tweaks.panel-size", 52)
    laptop.until(lambda: laptop.get(Home.TWEAKS, "panel-size") == "52" and "panel" in laptop.ask("toast").lower())
    assert laptop.ask("value", BAR, "desktop-tweaks.panel-size") == 52
    laptop.set(Home.TWEAKS, "animation", 4)
    studio.until(lambda: studio.get(Home.TWEAKS, "animation") == "4")
    laptop.ask("turn", BAR, False)
    studio.until(lambda: studio.ask("is_on", BAR) is False)
    assert Home.UUID in studio.get("org/gnome/shell", "disabled-extensions")

    # Both change things at the same moment, and one of them is the same setting.
    sync.paused = True
    studio.ask("set", GLASS, "frost", 0.5)
    studio.ask("set", BAR, "desktop-tweaks.panel-size", 30)
    laptop.ask("set", GLASS, "frost", 0.9)
    laptop.ask("set", BAR, "desktop-tweaks.animation", 2)
    for pc in two[:2]:
        pc.until(lambda pc=pc: said(pc, GLASS, "frost") == pc.ask("value", GLASS, "frost"))
    sync.paused = False
    frost = [pc.path / "config/liquid-glass/settings.json" for pc in two[:2]]
    laptop.until(lambda: laptop.get(Home.TWEAKS, "panel-size") == "30" and studio.get(Home.TWEAKS, "animation") == "2")
    laptop.until(lambda: len({json.loads(p.read_text())["frost"] for p in frost}) == 1)
    assert json.loads(frost[0].read_text())["frost"] == 0.9                                 # changed last

    # Undo on one takes it back on both.
    studio.press(*SHEET, "sameUndo", "sameDone")
    laptop.until(lambda: laptop.read_json("liquid-glass/settings.json")["frost"] == 0.5)

    # A change right before the app closes still goes out, and one that comes while it is closed is brought in by systemd's step.
    laptop.ask("set", BAR, "desktop-tweaks.panel-size", 44)
    laptop.close()
    studio.until(lambda: studio.get(Home.TWEAKS, "panel-size") == "44")
    studio.ask("set", BAR, "desktop-tweaks.panel-size", 48)
    laptop_copy = laptop.synced / "Elite" / f"elite-{own_id(studio)}.json"
    studio.until(lambda: json.loads(laptop_copy.read_text())["modules"][BAR]["settings"]["desktop-tweaks.panel-size"]["v"] == 48)
    assert "1 setting now matches studio" in laptop.run("--same-setup").stdout and laptop.get(Home.TWEAKS, "panel-size") == "48"
    laptop.start()
    assert laptop.ask("value", BAR, "desktop-tweaks.panel-size") == 48
    assert laptop.ask("texts", "setupCard")[0] == "Kept the same as studio"

    # The laptop stops: its file leaves both copies of the folder, its settings stay, and the studio goes on alone.
    gone = f"elite-{own_id(laptop)}.json"
    laptop.press(*SHEET, "sameStop")
    laptop.until(lambda: laptop.ask("same")["mode"] == "off")
    studio.until(lambda: not (studio.synced / "Elite" / gone).exists() and studio.ask("same")["names"] == "")
    assert laptop.get(Home.TWEAKS, "panel-size") == "48" and laptop.ran()[-1].startswith("systemctl --user stop elite-same-setup.path")
    assert sync.conflicts == []
    for pc in two[:2]:
        pc.close()
        assert _noise(pc.log.read_text()) == []


def test_two_that_started_before_the_sync_app_brought_the_files(two):
    """Neither saw the other one, so each shares a setup of its own. The one that started last asks, and nothing is mixed."""
    studio, laptop, sync = two
    sync.paused = True
    studio.set(Home.TWEAKS, "panel-size", 40)
    laptop.set(Home.TWEAKS, "animation", 3)
    for pc in two[:2]:
        (pc.synced / "Elite").mkdir()                # the same folder on both, still empty
        pc.start()
        pc.press(*SHEET, "sameUse-0")
        pc.until(lambda pc=pc: pc.ask("same")["mode"] == "on")
        pc.press("sameDone")
    sync.paused = False
    laptop.until(lambda: laptop.ask("same")["mode"] == "asking")
    studio.until(lambda: [c["waits"] for c in studio.ask("same")["computers"]] == [True])
    studio.ask("set", BAR, "desktop-tweaks.panel-size", 44)
    laptop.ask("set", BAR, "desktop-tweaks.animation", 4)
    studio.until(lambda: said(studio, BAR, "desktop-tweaks.panel-size") == 44)
    time.sleep(0.5)
    assert laptop.get(Home.TWEAKS, "panel-size") is None and studio.get(Home.TWEAKS, "animation") is None
    assert said(laptop, BAR, "desktop-tweaks.animation") == 3
    laptop.press(*SHEET, "sameTheirs")
    laptop.until(lambda: laptop.ask("same")["mode"] == "on" and laptop.get(Home.TWEAKS, "panel-size") == "44")
    assert laptop.get(Home.TWEAKS, "animation") is None
    laptop.ask("set", BAR, "desktop-tweaks.animation", 5)
    studio.until(lambda: studio.get(Home.TWEAKS, "animation") == "5" and studio.ask("same")["names"] == "laptop")
    assert sync.conflicts == []
    for pc in two[:2]:
        pc.close()
        assert _noise(pc.log.read_text()) == []


def own_id(pc: Computer) -> str:
    return samefolder.load_state(pc.state)["id"]


def said(pc: Computer, mid: str, key: str):
    """What this computer's file says of a setting."""
    doc = json.loads((pc.synced / "Elite" / f"elite-{own_id(pc)}.json").read_text())
    return doc["modules"][mid]["settings"].get(key, {}).get("v")
