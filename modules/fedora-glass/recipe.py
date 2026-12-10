"""Fedora Glass: a Python app (the customizer, PySide6) that themes GNOME Shell, GTK and the
lock and login screens. Its Shell extension is not installed system-wide: the app puts it in
each user's extensions folder when it applies the look (`fedora-glass apply`, which
`elite setup` runs once per user), so build() makes nothing.

install() runs Fedora Glass's own packaging/install-tree.sh, the script its .deb and Arch
packages use, so the files and paths match its own packages exactly."""

from pathlib import Path
import subprocess


def build(src: Path, out: Path, shell: int) -> None:
    return None


def install(src: Path, destdir: Path, shell: int, prefix: str = "/usr") -> None:
    if prefix != "/usr":
        raise RuntimeError("Fedora Glass installs under /usr only (its polkit policy names /usr/libexec)")
    destdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["sh", str(src / "packaging/install-tree.sh"), str(src), str(destdir)],
                   check=True, cwd=src, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})


def version(src: Path) -> str:
    """The version people know it by (version-name in its metadata.json), for module.json."""
    import json
    return str(json.loads((src / "fedoraglass/data/extension/liquid-glass@djshiye.github.io/metadata.json").read_text())["version-name"])
