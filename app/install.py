"""Install the control app's files. Called by tools/install.py: install(destdir, prefix).

Puts the package in <prefix>/share/elite/app, the launcher in <prefix>/bin/elite-app, and the
desktop entry, metainfo and icon where GNOME looks for them. Copies only the files the app
needs (no tests, tools, caches or screenshots).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_SKIP_DIRS = {"__pycache__"}
_SUFFIXES = {".py", ".css", ".json", ".svg", ".qml", ".js", ".txt"}
_NAMES = {"qmldir"}                       # QML module files without a suffix


def _copy(src: Path, dest: Path, mode: int = 0o644) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    dest.chmod(mode)


def install(destdir: Path, prefix: str = "/usr") -> list[Path]:
    root = Path(destdir) / prefix.lstrip("/")
    done: list[Path] = []
    pkg = HERE / "elite_app"
    for f in sorted(pkg.rglob("*")):
        rel = f.relative_to(HERE)
        if f.is_file() and (f.suffix in _SUFFIXES or f.name in _NAMES) and not _SKIP_DIRS & set(rel.parts):
            out = root / "share/elite/app" / rel
            _copy(f, out)
            done.append(out)
    # Elite's licence beside the app's data, for About (the packages also keep it where each distro does).
    licence = HERE.parent / "LICENSE"
    if licence.is_file():
        out = root / "share/elite/app/elite_app/data/LICENSE"
        _copy(licence, out)
        done.append(out)
    launcher = (HERE / "elite-app").read_text(encoding="utf-8")
    launcher = launcher.replace('"/usr/share/elite/app"', repr(f"{prefix.rstrip('/')}/share/elite/app").replace("'", '"'))
    out = root / "bin/elite-app"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(launcher, encoding="utf-8")
    out.chmod(0o755)
    done.append(out)
    # D-Bus starts the app on demand (a click on a notification, GNOME launching it): the service
    # file names the launcher at this prefix.
    service = (HERE / "data/io.github.djshiye.Elite.service").read_text(encoding="utf-8")
    service = service.replace("Exec=/usr/bin/elite-app", f"Exec={prefix.rstrip('/')}/bin/elite-app")
    out = root / "share/dbus-1/services/io.github.djshiye.Elite.service"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(service, encoding="utf-8")
    out.chmod(0o644)
    done.append(out)
    for src, dest in (
        ("data/io.github.djshiye.Elite.desktop", "share/applications/io.github.djshiye.Elite.desktop"),
        ("data/io.github.djshiye.Elite.metainfo.xml", "share/metainfo/io.github.djshiye.Elite.metainfo.xml"),
        # The app icon (the one the app's own pages show) and its symbolic form, which GNOME
        # recolours where it draws icons as glyphs.
        ("elite_app/qml/assets/io.github.djshiye.Elite.svg",
         "share/icons/hicolor/scalable/apps/io.github.djshiye.Elite.svg"),
        ("elite_app/qml/assets/io.github.djshiye.Elite-symbolic.svg",
         "share/icons/hicolor/symbolic/apps/io.github.djshiye.Elite-symbolic.svg"),
    ):
        _copy(HERE / src, root / dest)
        done.append(root / dest)
    return done


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: install.py DESTDIR [PREFIX]")
    for p in install(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) == 3 else "/usr"):
        print(p)
