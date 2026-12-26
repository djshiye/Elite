"""What run.sh checks: two computers share a folder; the first one's Elite is closed and systemd has its units."""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "core")]

from elite_app.bridge import samefolder, samesetup  # noqa: E402
from tests._bridge_fixtures import Home  # noqa: E402

work = Path(sys.argv[1])
folder = work / "Sync/Elite"
TWEAKS, GLASS = Home.TWEAKS, "liquid-glass/settings.json"
SERVICE = "elite-same-setup.service"


def systemctl(*args) -> str:
    r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=60, check=False)
    return r.stdout.strip()


def states() -> str:
    return " ".join(systemctl("is-active", f"elite-same-setup.{unit}") for unit in ("path", "timer"))


def resting() -> bool:
    return systemctl("is-active", SERVICE) in ("inactive", "failed")


def check(what: str, ready, seconds: float = 20) -> None:
    """Fails when ready() isn't true in time. Says how long it took."""
    start = time.monotonic()
    while not ready():
        if time.monotonic() - start > seconds:
            sys.exit(f"FAIL: {what}: not within {seconds:g} s\n{states()}\n{systemctl('status', SERVICE)}")
        time.sleep(0.05)
    print(f"{what}: {time.monotonic() - start:.1f} s", flush=True)


def computer(name: str, own_id: str) -> tuple[Home, Path]:
    """A home folder, and the file this computer writes in the folder they share."""
    (work / name).mkdir()
    return Home(work / name), folder / samefolder.file_name(own_id)


def follow(home: Home, file: Path) -> None:
    """You picked the folder there; on the second one, you also said that it takes over the setup of the first."""
    state = samesetup.new_state(str(folder), samefolder.FILE.match(file.name)[1])
    samefolder.Session(home.state, state | {"group": (1, "a" * 12)}).close(save=True)


folder.mkdir(parents=True)
studio, studio_file = computer("studio", "a" * 12)
laptop, laptop_file = computer("laptop", "b" * 12)
studio.set(TWEAKS, "panel-size", 40)

systemctl("start", "elite-test-session.target")
check("at login with no folder picked, both rest", lambda: states() == "inactive inactive", 2)
follow(studio, studio_file)
samefolder.units(True)                           # what the app does when you picked a folder
check("a folder is picked: both watch", lambda: states() == "active active", 5)
systemctl("start", SERVICE)
check("this computer's setup is in the folder", lambda: '"desktop-tweaks.panel-size"' in studio_file.read_text(), 5)

follow(laptop, laptop_file)
laptop.run("--same-setup")
assert laptop.get(TWEAKS, "panel-size") == "40", laptop.get(TWEAKS, "panel-size")
laptop.set(TWEAKS, "panel-size", 52)
laptop.write_json(GLASS, frost=0.7)
laptop.run("--same-setup")
check("two changes on the laptop are here",
      lambda: studio.get(TWEAKS, "panel-size") == "52" and studio.read_json(GLASS)["frost"] == 0.7)
check("and the step has ended", resting)

laptop.set(TWEAKS, "panel-size", 53)
laptop.run("--same-setup")
check("the next one starts it again", lambda: not resting())
laptop.set(TWEAKS, "panel-size", 54)                 # arrives while it looks
laptop.run("--same-setup")
check("a change that arrives while it looks is here too", lambda: studio.get(TWEAKS, "panel-size") == "54")
check("and the step has ended", resting)
assert systemctl("show", SERVICE, "-p", "Result") == "Result=success", systemctl("status", SERVICE)

systemctl("stop", "elite-test-session.target")
check("at logout both stop", lambda: states() == "inactive inactive", 5)
systemctl("start", "elite-test-session.target")
check("at the next login both watch from the start", lambda: states() == "active active", 5)

samefolder.Session(studio.state).stop()
samefolder.units(False)
check("this computer stops following: both rest", lambda: states() == "inactive inactive", 5)
log = (work / "log").read_text()
runs = log.count("NoNewPrivs:\t1\nSeccomp:\t2\n")
assert runs >= 3 and runs == log.count("NoNewPrivs:"), log
print(f"each of its {runs} looks ran with no way to more rights and a system-call filter")
