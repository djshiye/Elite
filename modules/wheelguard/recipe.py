"""Wheelguard: a Python (PySide6) app, a user service, udev rules for the mice it supports,
one polkit-guarded root helper ("Allow this mouse") and a small panel extension.

install() lays out the same files as Wheelguard's own RPM, minus its DNF repository and key
(Elite brings the updates). Paths are the same on Fedora, Ubuntu and Arch."""

from pathlib import Path
import shutil

UUID = "wheelguard@djshiye.github.io"
APP_ID = "io.github.djshiye.Wheelguard"


def build(src: Path, out: Path, shell: int) -> Path:
    dest = out / UUID
    shutil.copytree(src / "build-aux" / "gnome-extension", dest, symlinks=False)
    return dest


def _put(src: Path, dest: Path, mode: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    dest.chmod(mode)


def _launcher(dest: Path, share: str, module: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        "#!/usr/bin/python3 -sP\nimport sys\n"
        f"sys.path.insert(0, {share!r})\n"
        f"from {module} import main\nsys.exit(main())\n")
    dest.chmod(0o755)


def install(src: Path, destdir: Path, shell: int, prefix: str = "/usr") -> None:
    root = destdir / prefix.lstrip("/")
    lib = destdir / "usr/lib"           # udev and systemd look in /usr/lib on all three distros
    share = f"{prefix}/share/wheelguard"
    aux = src / "build-aux"

    pkg = root / "share/wheelguard"
    shutil.copytree(src / "wheelguard", pkg / "wheelguard", symlinks=False,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for p in pkg.rglob("*"):
        p.chmod(0o755 if p.is_dir() else 0o644)
    # The app loads its logo from next to its gui files; point that at the themed icon.
    (pkg / "wheelguard/gui" / f"{APP_ID}.svg").symlink_to(f"../../../icons/hicolor/scalable/apps/{APP_ID}.svg")

    _launcher(root / "bin/wheelguard-settings", share, "wheelguard.gui.app")
    _launcher(root / "libexec/wheelguard-daemon", share, "wheelguard.daemon")
    _put(aux / "wheelguard-allow-mouse", root / "libexec/wheelguard-allow-mouse", 0o755)
    _put(aux / f"{APP_ID}.policy", root / f"share/polkit-1/actions/{APP_ID}.policy", 0o644)

    _put(aux / "wheelguard.service", lib / "systemd/user/wheelguard.service", 0o644)
    _put(aux / "80-wheelguard.preset", lib / "systemd/user-preset/80-wheelguard.preset", 0o644)
    _put(aux / "70-wheelguard.rules", lib / "udev/rules.d/70-wheelguard.rules", 0o644)
    _put(aux / "wheelguard-gmmk-check", lib / "udev/wheelguard-gmmk-check", 0o755)
    _put(aux / "wheelguard-glorious-check", lib / "udev/wheelguard-glorious-check", 0o755)

    _put(aux / f"{APP_ID}.desktop", root / f"share/applications/{APP_ID}.desktop", 0o644)
    _put(aux / f"{APP_ID}-autostart.desktop", destdir / f"etc/xdg/autostart/{APP_ID}.desktop", 0o644)
    _put(aux / f"{APP_ID}.svg", root / f"share/icons/hicolor/scalable/apps/{APP_ID}.svg", 0o644)
    _put(aux / f"{APP_ID}.metainfo.xml", root / f"share/metainfo/{APP_ID}.metainfo.xml", 0o644)
    _put(src / "LICENSE", root / "share/licenses/wheelguard/LICENSE", 0o644)
    _install_hooks("wheelguard", Path(__file__).resolve().parent, destdir)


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
    return str(json.loads((src / "build-aux/gnome-extension/metadata.json").read_text())["version-name"])
