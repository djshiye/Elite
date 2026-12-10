"""Fedora Glass: a Python app (the customizer, PySide6) that themes GNOME Shell, GTK and the
lock and login screens. Its Shell extension is not installed system-wide: the app puts it in
each user's extensions folder when it applies the look (`fedora-glass apply`, which
`elite setup` runs once per user), so build() makes nothing.

install() runs Fedora Glass's own packaging/install-tree.sh, the script its .deb and Arch
packages use, so the files and paths match its own packages exactly."""

from pathlib import Path
import subprocess

# Build machine tools install() needs (checked up front by tools/vendor.py).
TOOLS = ["sh", "python3", "install", "sed", "find"]


def build(src: Path, out: Path, shell: int) -> None:
    return None


def install(src: Path, destdir: Path, shell: int, prefix: str = "/usr") -> None:
    if prefix != "/usr":
        raise RuntimeError("Fedora Glass installs under /usr only (its polkit policy names /usr/libexec)")
    destdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["sh", str(src / "packaging/install-tree.sh"), str(src), str(destdir)],
                   check=True, cwd=src, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})
    _install_hooks("fedora-glass", Path(__file__).resolve().parent, destdir)


def _install_hooks(name: str, here: Path, destdir: Path) -> None:
    """Package-time steps, run by Elite's hook runner (/usr/lib/elite/elite-hooks PHASE)
    from the RPM, .deb and Arch scripts alike. One script serves install and upgrade; the
    upgrade copy says which it is in ELITE_HOOK_PHASE."""
    hooks = destdir / "usr/lib/elite/hooks"
    post = (here / "hooks/post-install").read_text()
    files = {
        "post-install.d": post,
        "post-upgrade.d": post.replace("\n", "\nELITE_HOOK_PHASE=post-upgrade\n", 1),
        "pre-remove.d": (here / "hooks/pre-remove").read_text(),
    }
    for phase, text in files.items():
        target = hooks / phase / f"50-{name}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        target.chmod(0o755)


def version(src: Path) -> str:
    """The version people know it by (version-name in its metadata.json), for module.json."""
    import json
    return str(json.loads((src / "fedoraglass/data/extension/liquid-glass@djshiye.github.io/metadata.json").read_text())["version-name"])
