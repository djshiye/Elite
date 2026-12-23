#!/usr/bin/python3
# SPDX-License-Identifier: Apache-2.0
"""All ten modules together: what run.sh and session.sh ask, and the verdict.

    check.py own                        Dino's six, one id a line
    check.py uuid ID                    a module's extension
    check.py fetch MAJOR DIR [ZIPS]     the other four, as extensions.gnome.org gives them to GNOME MAJOR
    check.py same VERSION FILE          is VERSION, now installed, the one in the package FILE?
    check.py look PART LOG OUT [ID]     inside the session: how the modules in PART ("look": all) are doing
    check.py broken FILE                the modules in a look's result that don't work
    check.py report GNOME DIR [ID]      the result as a table; exit 1 when a release has to wait

Without a module's new package, anything that doesn't work fails. With one, it fails when the new package
doesn't work itself, when something that worked before stopped working with it, or when the test couldn't
tell. What was already broken without it is said, but it never holds back a release that has no part in it:
that release may be the one that mends something else.
Standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gnome_next_check", HERE.parent / "gnome-next/check.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

WORKS, BROKEN, UNKNOWN = "works", "broken", "not tested"


def fetch(major: str, dest: Path, zips: Path | None = None) -> int:
    """What GNOME Shell MAJOR gets when it asks. One the site has nothing for is left out, and then
    counts as broken, because people don't get it either; a site that doesn't answer ends the test."""
    for m in base.modules():
        if m["own"]:
            continue
        uuid = urllib.parse.quote(m["uuid"])
        url = f"{base.EGO}/download-extension/{uuid}.shell-extension.zip?shell_version={major}"
        for attempt in range(4):
            try:
                data = (zips / f"{m['uuid']}.zip").read_bytes() if zips else base.get(url, base.MAX_ZIP)
                break
            except urllib.error.HTTPError as err:
                if err.code == 404:
                    data = b""
                    print(f"  {m['name']}: extensions.gnome.org has no version for GNOME {major}")
                    break
                problem = err
            except OSError as err:
                problem = err
            time.sleep(10 * (attempt + 1))
        else:
            print(f"::error::extensions.gnome.org doesn't give {m['name']} right now ({problem}). Run this again.")
            return 1
        if data:
            (dest / f"{m['uuid']}.zip").write_bytes(data)
            print(f"  {m['name']}: {len(data) // 1024} KiB")
    return 0


# ---------------------------------------------------------------- inside the session
def settle(present: list[dict], seconds: float = 25) -> dict[str, dict]:
    """Each module's state, once every one has started or failed (or the time is up)."""
    end = time.monotonic() + seconds
    while True:
        infos = {m["id"]: base.shell_info(m["uuid"]) for m in present}
        if all(i.get("state") in (base.ACTIVE, base.ERROR) for i in infos.values()) or time.monotonic() > end:
            return infos
        time.sleep(0.5)


def look(part: str, log: Path, out: Path, module: str = "") -> int:
    wanted = [m for m in base.modules() if part in ("look", m["id"])]
    settle(wanted)
    time.sleep(2)
    seen = base.use(log)
    if module:                         # a module that is being released also goes off and on once
        uuid = next(m["uuid"] for m in wanted if m["id"] == module)
        for what in ("DisableExtension", "EnableExtension"):
            base.call(f"org.gnome.Shell.Extensions.{what}", uuid)
            time.sleep(1.5)
    infos = settle(wanted, 10)
    text = log.read_text(encoding="utf-8", errors="replace")
    result = {}
    for m in wanted:
        i = infos[m["id"]]
        result[m["id"]] = {"state": i.get("state"), "error": str(i.get("error") or "")[:300],
                           "log": base.trouble(text, m["uuid"]) or base.idle(m["id"], seen),
                           "installed": base.installed(m["uuid"]) is not None,
                           "version": str(i.get("version-name") or i.get("version") or "")}
    text = json.dumps({"answered": any(infos.values()), "seen": seen, "modules": result}, indent=1)
    out.write_text(text, encoding="utf-8")
    print(f"  used: {seen['windows']} window(s); menus opened: {seen['menus']}")
    bad = [f"{k}: {why(v)}" for k, v in result.items() if why(v)]
    print("  " + ("\n  ".join(bad) if bad else f"{'all ' if len(result) > 1 else ''}{len(result)} on and working"))
    return 0


# ---------------------------------------------------------------- the verdict
STATES = {2: "GNOME Shell left it off.", 3: "It stopped with an error.", 4: "It doesn't say it supports this GNOME.",
          6: "GNOME Shell never started it."}


def why(r: dict) -> str:
    """What is wrong with a module, or "" when it works."""
    if r["state"] == base.ACTIVE and not r["error"]:
        return r["log"]
    if r["state"] is None:
        return "GNOME Shell doesn't know it." if r["installed"] else "It isn't installed."
    return r["error"] or r["log"] or STATES.get(int(r["state"]), f"GNOME Shell left it in state {r['state']:.0f}.")


def read(path: Path) -> dict[str, dict] | None:
    """A look's result; None when the session gave none, or GNOME Shell never answered."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data["modules"] if data["answered"] else None


def broken(path: Path) -> list[str]:
    return [k for k, r in (read(path) or {}).items() if why(r)]


def verdict(mods: list[dict], before: dict | None, after: dict | None, alone: dict[str, dict | None], module: str = ""
            ) -> tuple[list[dict], list[str]]:
    """A row for each module, and the reasons this has to fail."""
    now = after if module else before
    rows, stop = [], []
    if now is None or before is None:
        return [], ["GNOME Shell gave no answer" + (" with the new package." if module and before is not None else ".")]
    for m in mods:
        problem = why(now[m["id"]])
        old = why(before[m["id"]])
        note = problem
        if problem and alone.get(m["id"]) is not None and not why(alone[m["id"]][m["id"]]):
            note = f"Only with the others: {problem}"
        if module and problem and old and m["id"] != module:
            note += " It is the same without this release."
        elif problem and m["id"] == module:
            stop.append(f"The new {m['name']} doesn't work: {problem}")
        elif problem and module:
            stop.append(f"{m['name']} stopped working with this release: {problem}")
        elif problem:
            stop.append(f"{m['name']} doesn't work: {problem}")
        rows.append({**m, "result": BROKEN if problem else WORKS, "why": note, "version": now[m["id"]]["version"]})
    return rows, stop


def table(rows: list[dict], gnome: str, module: str = "") -> str:
    def cell(s):
        return s.replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")
    name = next((m["name"] for m in rows if m["id"] == module), "")
    out = [f"## All ten modules on {gnome}" + (f", with the new {name}" if name else ""), "",
           "| Module | Version | Result | Details |", "| --- | --- | --- | --- |"]
    out += [f"| {r['name']}{' (new)' if r['id'] == module else ''} | {cell(r['version'])} | "
            f"{'✅ Works' if r['result'] == WORKS else '❌ Broken'} | {cell(r['why'])} |" for r in rows]
    return "\n".join(out) + "\n"


def report(gnome: str, work: Path, module: str = "") -> int:
    mods = base.modules()
    alone = {m["id"]: read(work / f"alone-{m['id']}.json") for m in mods}
    rows, stop = verdict(mods, read(work / "before.json"), read(work / "after.json"), alone, module)
    text = table(rows, gnome, module) if rows else f"## All ten modules on {gnome}\n\nNothing could be tested.\n"
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    for r in rows:
        if r["result"] == BROKEN and not any(r["name"] in s for s in stop):
            print(f"::warning title={r['name']} doesn't work::{' '.join(r['why'].split())}")
    for s in stop:
        print(f"::error title=All ten modules together::{' '.join(s.split())}")
    return 1 if stop else 0


def main(argv: list[str]) -> int:
    what, args = argv[1], argv[2:]
    if what == "own":
        print("\n".join(m["id"] for m in base.modules() if m["own"]))
        return 0
    if what == "uuid":
        print(next(m["uuid"] for m in base.modules() if m["id"] == args[0]))
        return 0
    if what == "fetch":
        return fetch(args[0], Path(args[1]), Path(args[2]) if len(args) > 2 and args[2] else None)
    if what == "same":
        if f"{args[0]}-" in args[1]:
            return 0
        print(f"{args[1]} was to be installed, but {args[0]} is")
        return 1
    if what == "look":
        return look(args[0], Path(args[1]), Path(args[2]), args[3] if len(args) > 3 else "")
    if what == "broken":
        print("\n".join(broken(Path(args[0]))))
        return 0
    if what == "report":
        return report(args[0], Path(args[1]), args[2] if len(args) > 2 else "")
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
