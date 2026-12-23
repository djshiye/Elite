#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Raise Elite's version by one patch step, everywhere it is written, with a changelog line.

    python3 tools/release_bump.py --line "Clipperino 2.0.3 (was 2.0.2): faster history menu" [--line ...]
    python3 tools/release_bump.py --docs-only     # only refresh the module version tables

It changes, all at once:

- VERSION (0.1.3 -> 0.1.4), which the RPM, .deb and Arch package versions come from;
- app/elite_app/__init__.py (__version__) and the app's metainfo <releases>;
- CHANGELOG.md: what waits under Unreleased, and the lines given here, become the new version's section;
- packaging/elite.spec %changelog (the .deb and Arch packages keep no changelog of their own);
- the "Copy in vendor/" columns of docs/modules/own-extensions.md and THIRD_PARTY_NOTICES.md, from
  each modules/<id>/module.json.

Used by hand for a release. The GitHub release's notes come from CHANGELOG.md (tools/release_notes.py).
Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGER = "Dino Klisura <115914552+djshiye@users.noreply.github.com>"

# A changelog line comes partly from upstream commit messages: keep plain text only, so it can't
# expand an RPM macro (%), break the metainfo XML, or run onto several lines.
_SAFE = re.compile(r"[^A-Za-z0-9 .,:;!?()'+/#_-]")


def clean_line(text: str, limit: int = 160) -> str:
    text = _SAFE.sub("", " ".join(str(text).split()))
    text = re.sub(r" {2,}", " ", text).strip(" -")
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def next_version(v: str) -> str:
    if not re.fullmatch(r"\d+(\.\d+)*", v):
        raise ValueError(f"VERSION must be digits and dots, got {v!r}")
    parts = v.split(".")
    while len(parts) < 3:
        parts.append("0")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


def _sub_once(text: str, pattern: str, repl: str, what: str, flags: int = 0) -> str:
    new, n = re.subn(pattern, repl, text, count=1, flags=flags)
    if n != 1:
        raise ValueError(f"could not find {what}")
    return new


def bump(lines: list[str], root: Path = ROOT, today: dt.date | None = None) -> str:
    """Raise the version and write the changelog; returns the new version."""
    today = today or dt.datetime.now(dt.UTC).date()
    log = root / "CHANGELOG.md"
    lines = [c for c in (clean_line(x) for x in lines) if c]
    spec_lines = [*waiting(log.read_text(encoding="utf-8")), *lines]
    if not spec_lines:
        raise ValueError("nothing under Unreleased in CHANGELOG.md, and no --line: what does this release change?")
    vfile = root / "VERSION"
    old = vfile.read_text().strip()
    new = next_version(old)
    vfile.write_text(new + "\n")

    init = root / "app/elite_app/__init__.py"
    init.write_text(_sub_once(init.read_text(), r'^__version__ = "[^"]*"', f'__version__ = "{new}"',
                              "__version__ in the app", re.M))

    meta = root / "app/data/io.github.djshiye.Elite.metainfo.xml"
    meta.write_text(_sub_once(meta.read_text(), r"<releases>",
                              f'<releases><release version="{new}" date="{today.isoformat()}"/>',
                              "<releases> in the metainfo"))

    spec = root / "packaging/elite.spec"
    head = f"* {today.strftime('%a %b %d %Y')} {PACKAGER} - {new}-1\n" + "".join(f"- {x}\n" for x in spec_lines)
    spec.write_text(_sub_once(spec.read_text(), r"^%changelog\n", "%changelog\n" + head.replace("\\", r"\\"),
                              "%changelog in the spec", re.M))
    changelog(log, new, lines, today)
    refresh_docs(root)
    return new


UNRELEASED = re.compile(r"^## \[Unreleased\]\n(.*?)(?=^## \[|^\[[^\]\n]+\]: |\Z)", re.M | re.S)


def waiting(text: str) -> list[str]:
    """The points under Unreleased in CHANGELOG.md, each on one plain line."""
    m = UNRELEASED.search(text)
    points = re.findall(r"^- (.*(?:\n[ \t]+\S.*)*)", m.group(1), re.M) if m else []
    return [c for c in (clean_line(p, 300) for p in points) if c]


def changelog(path: Path, version: str, lines: list[str], today: dt.date) -> None:
    """Give what is under Unreleased the new version's heading, with these lines at its end."""
    text = path.read_text(encoding="utf-8")
    m = UNRELEASED.search(text)
    if m is None:
        raise ValueError("could not find ## [Unreleased] in CHANGELOG.md")
    ready, added = m.group(1).strip(), "\n".join(f"- {x}" for x in lines)
    body = f"{ready}\n\n### Also\n\n{added}" if ready and added else ready or added
    text = (f"{text[:m.start()]}## [Unreleased]\n\n## [{version}] - {today.isoformat()}\n\n{body}\n\n"
            f"{text[m.end():].lstrip()}")
    site = "https://github.com/djshiye/Elite"
    text = _sub_once(text, r"^\[Unreleased\]: .*$", f"[Unreleased]: {site}/compare/v{version}...main\n"
                     f"[{version}]: {site}/releases/tag/v{version}", "[Unreleased]: link in CHANGELOG.md", re.M)
    path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- version tables in the docs

def _manifests(root: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((root / "modules").glob("*/module.json"))]


def pinned_text(m: dict, own: bool) -> str:
    """How a module's pin reads in the docs: its version, and the commit when it follows a branch."""
    up = m.get("upstream") or {}
    if "variants" in up:
        return ", ".join(f"{v.get('version') or v.get('tag') or v['ref'][:7]} (GNOME {k})"
                         for k, v in sorted(up["variants"].items(), key=lambda kv: int(kv[0])))
    if own:
        ver = str(m.get("version") or up.get("tag") or up.get("ref", "")[:7])
        return ver if up.get("tag") else f"{ver} ({up.get('branch', 'main')}, {up.get('ref', '')[:7]})"
    if up.get("tag"):
        return str(up["tag"])
    return f"commit {up.get('ref', '')[:7]}"


def _set_column(path: Path, col: int, value_for_line) -> None:
    if not path.is_file():
        return
    out = []
    for line in path.read_text().splitlines(keepends=True):
        value = value_for_line(line) if line.startswith("|") else None
        if value is not None:
            cells = line.rstrip("\n").split("|")
            if len(cells) > col + 1:
                cells[col] = f" {value} "
                line = "|".join(cells) + "\n"
        out.append(line)
    path.write_text("".join(out))


def refresh_docs(root: Path = ROOT) -> None:
    mans = [m for m in _manifests(root) if m.get("upstream")]

    def finder(own: bool):
        def find(line: str):
            for m in mans:
                if (m.get("origin") == "own") == own and re.search(re.escape(m["upstream"]["repo"]) + r"[)\s|]", line):
                    return pinned_text(m, own)
            return None
        return find

    _set_column(root / "docs/modules/own-extensions.md", 3, finder(True))
    _set_column(root / "THIRD_PARTY_NOTICES.md", 5, finder(False))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--line", action="append", default=[], help="a changelog line (repeat for more)")
    ap.add_argument("--docs-only", action="store_true", help="only refresh the version tables in the docs")
    args = ap.parse_args()
    if args.docs_only:
        refresh_docs()
        return 0
    print(bump(args.line))
    return 0


if __name__ == "__main__":
    sys.exit(main())
