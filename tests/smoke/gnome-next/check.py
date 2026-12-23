#!/usr/bin/python3
# SPDX-License-Identifier: Apache-2.0
"""Elite's modules on the GNOME that isn't out yet: what run.sh and session.sh ask, and the verdict.

    check.py newer VERSION            is this GNOME Shell newer than the ones Elite supports?
    check.py fetch DIR [ZIPS]         download the extensions.gnome.org modules' newest versions into DIR
    check.py parts                    the modules to try, one id a line
    check.py session PART LOG OUT     inside the session: how each module in PART ("all" or one id) is doing
    check.py report VERSION OUT       every result as a table; exit 1 when a module doesn't work,
                                      or still doesn't say it supports this GNOME when that is due

Three different things are never mixed up: a module that GNOME loads and that runs ("works"), one that
GNOME refuses or that stops with an error ("broken"), and one that couldn't be tried at all ("not
tested": a download or an install failed). Whether a module already says it supports the new GNOME is
told apart too, because GNOME turns off the ones that don't, however well they would run.
Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EGO = "https://extensions.gnome.org"
MAX_ZIP = 40 * 1024 * 1024
ACTIVE, ERROR = 1, 3            # GNOME Shell's ExtensionState
SYSTEM = Path("/usr/share/gnome-shell/extensions")
USER = Path.home() / ".local/share/gnome-shell/extensions"


def modules() -> list[dict]:
    """id, name, uuid and whether it is one of Dino's own packages, from Elite's module list."""
    out = []
    for path in sorted((ROOT / "modules").glob("*/module.json")):
        m = json.loads(path.read_text(encoding="utf-8"))
        uuid = (m.get("extension") or {}).get("uuid")
        if uuid:
            out.append({"id": m["id"], "name": m["name"], "uuid": uuid, "own": m["origin"] == "own"})
    return out


def supported() -> tuple[str, ...]:
    text = (ROOT / "core/elite/__init__.py").read_text(encoding="utf-8")
    return tuple(re.findall(r'"(\d+)"', re.search(r"^SUPPORTED_SHELLS = \((.*?)\)", text, re.M).group(1)))


def major(version: str) -> str:
    """52 from "GNOME Shell 52.alpha"."""
    m = re.search(r"\d+", version)
    if not m:
        raise ValueError(f"no GNOME version in {version!r}")
    return m.group(0)


def newer(version: str) -> bool:
    return int(major(version)) > max(int(s) for s in supported())


def due(version: str, own: bool) -> bool:
    """Does a module have to say by now that it supports this GNOME? Dino's own from the beta on, when GNOME
    stops changing what extensions use; the other four, which only their authors can change, from the
    release candidate on. docs/GNOME-VERSIONS.md has the calendar."""
    early = ("alpha",) if own else ("alpha", "beta")
    return not any(word in version for word in early)


# ---------------------------------------------------------------- the extensions.gnome.org modules
def get(url: str, limit: int) -> bytes:
    if not url.startswith(EGO + "/"):
        raise ValueError(f"not on {EGO}: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "Elite"})
    with urllib.request.urlopen(req, timeout=60) as res:  # noqa: S310 - https, checked above
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{url} is too big")
    return data


def newest(info: dict) -> int:
    """The newest upload's number: the one GNOME offers once it supports the new version."""
    uploads = (info.get("shell_version_map") or {}).values()
    tags = [v["pk"] for v in uploads if isinstance(v, dict) and isinstance(v.get("pk"), int)]
    if not tags:
        raise ValueError("no version to download")
    return max(tags)


def fetch(dest: Path, zips: Path | None = None) -> int:
    """One failed download leaves that module out; the report says it wasn't tested."""
    dest.mkdir(parents=True, exist_ok=True)
    for m in modules():
        if m["own"]:
            continue
        try:
            if zips:
                data = (zips / f"{m['uuid']}.zip").read_bytes()
            else:
                uuid = urllib.parse.quote(m["uuid"])
                info = json.loads(get(f"{EGO}/extension-info/?uuid={uuid}", 1024 * 1024))
                data = get(f"{EGO}/download-extension/{uuid}.shell-extension.zip?version_tag={newest(info)}", MAX_ZIP)
            (dest / f"{m['uuid']}.zip").write_bytes(data)
            print(f"{m['name']}: downloaded, {len(data) // 1024} KiB")
        except Exception as err:  # noqa: BLE001
            print(f"{m['name']}: not downloaded: {err}")
    return 0


# ---------------------------------------------------------------- inside the session
def installed(uuid: str) -> dict | None:
    for base in (USER, SYSTEM):
        try:
            return json.loads((base / uuid / "metadata.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def shell_info(uuid: str) -> dict:
    """State and error as GNOME Shell tells them; {} when it doesn't answer."""
    r = subprocess.run(["busctl", "--user", "--json=short", "call", "org.gnome.Shell", "/org/gnome/Shell",
                        "org.gnome.Shell.Extensions", "GetExtensionInfo", "s", uuid],
                       capture_output=True, text=True, timeout=20, check=False)
    if r.returncode:
        return {}
    data = json.loads(r.stdout)["data"][0]
    return {k: (v.get("data") if isinstance(v, dict) else v) for k, v in data.items()}


def trouble(log: str, uuid: str) -> str:
    """The first error GNOME Shell wrote with this extension in it. An error is its line and the stack
    below it, up to the next line with a time of its own."""
    lines = log.splitlines()
    for i, line in enumerate(lines):
        if not ("JS ERROR" in line or "Exception in callback" in line or "Extension " in line and "rror" in line):
            continue
        end = next((n for n in range(i + 1, len(lines)) if re.search(r"\d\d:\d\d:\d\d\.\d+: ", lines[n])), len(lines))
        if any(uuid in x for x in lines[i:end]):
            return re.sub(r"^\(.*?\): .*?\*\*: [\d:.]+: ", "", line.strip())[:300]
    return ""


def call(method: str, *args: str) -> None:
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", "/org/gnome/Shell",
                    "--method", method, *args], capture_output=True, timeout=30, check=False)


def shell_eval(code: str):
    """The value of a piece of JavaScript in GNOME Shell (session.sh starts it in its unsafe mode)."""
    r = subprocess.run(["busctl", "--user", "--json=short", "call", "org.gnome.Shell", "/org/gnome/Shell",
                        "org.gnome.Shell", "Eval", "s", code], capture_output=True, text=True, timeout=30, check=False)
    try:
        ok, value = json.loads(r.stdout)["data"]
        return json.loads(value) if ok else f"error: {value}"
    except (ValueError, KeyError):
        return None


MENUS = """(() => {
  const seen = [];
  for (const [name, button] of Object.entries(Main.panel.statusArea)) {
    const menu = button?.menu;
    if (!button?.visible || typeof menu?.open !== 'function' || menu.isDummy)
      continue;
    menu.open(false);
    menu.close(false);
    seen.push(name);
  }
  return seen;
})()"""


def use(log: Path) -> dict:
    """What anybody does in the first minute, because a module that only starts shows little: an app with a
    window and a tray icon, the overview, and every menu in the panel once."""
    with open(log.with_name(f"app-{log.name}"), "wb") as said:
        app = subprocess.Popen(["/usr/bin/python3", "-I", str(HERE / "app.py")],  # noqa: S603
                               env={**os.environ, "QT_QPA_PLATFORM": "wayland"}, stdout=subprocess.DEVNULL, stderr=said)
    time.sleep(5)
    seen = {"windows": shell_eval("global.get_window_actors().length"), "menus": shell_eval(MENUS)}
    time.sleep(1)
    for active in ("true", "false"):
        call("org.freedesktop.DBus.Properties.Set", "org.gnome.Shell", "OverviewActive", f"<{active}>")
        time.sleep(2)
    app.terminate()
    app.wait(10)
    time.sleep(1.5)
    return seen


def idle(module: str, seen: dict) -> str:
    """Tray Icons only notes in the log that it couldn't draw an app's icon, so its place is looked at."""
    menus = seen["menus"]
    if module == "trayicons" and isinstance(menus, list) and not any(str(n).startswith("trayicons-") for n in menus):
        return "The test app's tray icon isn't in the panel."
    return ""


def session(part: str, log: Path, out: Path) -> int:
    wanted = [m for m in modules() if part in ("all", m["id"])]
    present = [m for m in wanted if installed(m["uuid"])]
    result = {}
    end = time.monotonic() + 20
    while time.monotonic() < end:
        infos = {m["id"]: shell_info(m["uuid"]) for m in present}
        if all(i.get("state") in (ACTIVE, ERROR) for i in infos.values()):
            break
        time.sleep(0.5)
    time.sleep(2)
    seen = use(log)                    # what goes wrong once somebody uses it counts too
    text = log.read_text(encoding="utf-8", errors="replace")
    for m in present:
        i = shell_info(m["uuid"])
        result[m["id"]] = {"state": i.get("state"), "error": str(i.get("error") or "")[:300],
                           "log": trouble(text, m["uuid"]) or idle(m["id"], seen),
                           "version": str(i.get("version-name") or i.get("version") or "")}
    (out / f"{part}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"{part}: " + ", ".join(f"{k} no answer" if v["state"] is None else f"{k} state {v['state']:.0f}"
                                  for k, v in result.items()))
    return 0


# ---------------------------------------------------------------- the verdict
def verdict(mods: list[dict], alone: dict[str, dict], together: dict[str, dict], declares: dict[str, list[str] | None],
            gnome: str) -> list[dict]:
    """One row per module: works, broken or not tested, why, and whether it says it supports this GNOME."""
    rows = []
    for m in mods:
        shells = declares.get(m["id"])
        a, t = alone.get(m["id"]), together.get(m["id"])
        says = shells is not None and major(gnome) in [major(s) for s in shells if re.search(r"\d", s)]
        if shells is None:
            rows.append({**m, "result": "not tested", "why": "It couldn't be installed.", "declares": False})
            continue
        if a is None or a["state"] is None:
            rows.append({**m, "result": "not tested", "why": "GNOME Shell gave no answer.", "declares": says})
            continue
        why = ""
        for what, r in (("", a), ("Only with the others: ", t)):
            if r is not None and (r["state"] != ACTIVE or r["error"] or r["log"]):
                why = what + (r["error"] or r["log"] or f"GNOME Shell left it in state {r['state']}.")
                break
        if not why and (t is None or t["state"] is None):
            why = "On its own only: the session with all modules gave no answer."
            rows.append({**m, "result": "not tested", "why": why, "declares": says})
            continue
        rows.append({**m, "result": "broken" if why else "works", "why": why, "declares": says})
    return rows


def table(rows: list[dict], gnome: str) -> str:
    n = major(gnome)

    def cell(s):
        return s.replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")
    out = [f"## Elite's modules on {gnome}", "", f"| Module | On GNOME {n} | Says it supports {n} | Details |",
           "| --- | --- | --- | --- |"]
    mark = {"works": "✅ Works", "broken": "❌ Broken", "not tested": "⚠️ Not tested"}
    out += [f"| {r['name']} | {mark[r['result']]} | {'Yes' if r['declares'] else 'Not yet'} | {cell(r['why'])} |"
            for r in rows]
    waiting = [r["name"] for r in rows if r["result"] == "works" and not r["declares"]]
    if waiting:
        out += ["", f"These run, but GNOME {n} will turn them off until a new release says they support it: "
                    f"{', '.join(waiting)}."]
    return "\n".join(out) + "\n"


def report(gnome: str, out: Path) -> int:
    def read(part):
        try:
            return json.loads((out / f"{part}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    mods = modules()
    alone = {m["id"]: r for m in mods if (r := read(m["id"]).get(m["id"]))}
    # The unprivileged user's home holds the extensions.gnome.org ones; session.sh wrote down what is there.
    rows = verdict(mods, alone, read("all"), read("declares"), gnome)
    text = table(rows, gnome)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text)
    for r in rows:
        if r["result"] == "not tested":
            print(f"::warning title={r['name']} was not tested::{r['why']}")
        elif r["result"] == "broken":
            print(f"::error title={r['name']} doesn't work on GNOME {major(gnome)}::{' '.join(r['why'].split())}")
    late = [r for r in rows if r["result"] == "works" and not r["declares"] and due(gnome, r["own"])]
    for r in late:
        who = "It needs a release that says so" if r["own"] else "Only its authors can change that"
        print(f"::error title={r['name']} doesn't say it supports GNOME {major(gnome)}::It works, but GNOME will turn "
              f"it off. {who} (docs/GNOME-VERSIONS.md).")
    if all(r["result"] == "not tested" for r in rows):
        print("::error title=Nothing was tested::The test itself didn't work; this says nothing about the modules.")
        return 1
    return 1 if late or any(r["result"] == "broken" for r in rows) else 0


def main(argv: list[str]) -> int:
    what, args = argv[1], argv[2:]
    if what == "newer":
        return 0 if newer(args[0]) else 1
    if what == "parts":
        print("\n".join(m["id"] for m in modules()))
        return 0
    if what == "uuids":
        print("\n".join(m["uuid"] for m in modules() if args[0] in ("all", m["id"]) and installed(m["uuid"])))
        return 0
    if what == "own":
        print("\n".join(m["id"] for m in modules() if m["own"]))
        return 0
    if what == "fetch":
        return fetch(Path(args[0]), Path(args[1]) if len(args) > 1 and args[1] else None)
    if what == "declares":
        found = {m["id"]: [str(s) for s in meta.get("shell-version") or []] for m in modules()
                 if (meta := installed(m["uuid"]))}
        Path(args[0]).write_text(json.dumps(found), encoding="utf-8")
        return 0
    if what == "session":
        return session(args[0], Path(args[1]), Path(args[2]))
    if what == "report":
        return report(args[0], Path(args[1]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
