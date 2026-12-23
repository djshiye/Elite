#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The notes of one release, from CHANGELOG.md: what changed, then how to get it.

    python3 -I tools/release_notes.py 0.5.0

The Release workflow gives them to GitHub. It ends with an error if CHANGELOG.md has no section for that
version, or an empty one, so no release goes out without saying what changed. Standard library only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/djshiye/Elite"
# The app's What's new leaves out lines that begin this way (BOILERPLATE in app/elite_app/bridge/whatsnew.py).
INSTALL = (
    f"How to install on Fedora, Ubuntu and Arch: {REPO}/blob/main/docs/INSTALL.md. Already have Elite? Your normal "
    "system update brings this version. The files below are the same packages: `elite.x86_64.rpm` for Fedora 45, "
    "`elite-gnome51.deb` for Ubuntu 26.10 and `elite.pkg.tar.xz` for Arch, all for 64-bit PCs."
)


def section(version: str, text: str) -> str:
    """What CHANGELOG.md says under "## [version]", with each paragraph and point on one line."""
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]\n]+\]: |\Z)", text, re.M | re.S)
    body = m.group(1).strip() if m else ""
    if not re.search(r"^- ", body, re.M):
        raise ValueError(f"CHANGELOG.md says nothing about {version}")
    # GitHub shows a line break in release notes as one, so lines wrapped in the file are joined.
    return re.sub(r"(?<=\S)\n[ \t]*(?=[^\s#-])", " ", body)


def notes(version: str, root: Path = ROOT) -> str:
    return f"{section(version, (root / 'CHANGELOG.md').read_text(encoding='utf-8'))}\n\n---\n\n{INSTALL}\n"


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: release_notes.py VERSION", file=sys.stderr)
        return 2
    try:
        print(notes(sys.argv[1]), end="")
    except ValueError as e:
        print(f"release_notes: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
