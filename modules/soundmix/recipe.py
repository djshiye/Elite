"""SoundMix: a GNOME Shell extension (the top-bar popup), an audio engine written in Rust
(soundmixd, started on demand by D-Bus through its systemd user unit) and a Qt 6 mixer window
(Rust and QML, through cxx-qt).

prepare() runs at sync time: it vendors every crate in SoundMix's Cargo.lock into
cargo-vendor/ (cargo checks each against the checksum in the lock file), so packaging builds
both programs with no network. install() lays out the same files as SoundMix's own package,
minus its repository, its key and its first-login switch-on (Elite's `elite setup` turns the
extension on, once)."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TOOLS = ["cargo", "rustc", "c++", "qmake6", "objdump"]

UUID = "soundmix@djshiye.github.io"
APP_ID = "io.github.djshiye.SoundMix"
CRATES = "cargo-vendor"


def _cargo_env(work: Path) -> dict:
    """Cargo with its home and target folder in WORK: no config, credentials or cache of the
    builder's own can change what is fetched or built."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CARGO_", "RUSTFLAGS", "RUSTC", "SOUNDMIX_"))}
    env.update(CARGO_HOME=str(work / "home"), CARGO_TARGET_DIR=str(work / "target"))
    # The distros' packaging flags can ask for link-time optimisation (Fedora's rpm, Arch's makepkg).
    # The mixer's C++ (cxx-qt) would then be LTO objects that Rust's linker can't read: drop just that.
    for var in ("CFLAGS", "CXXFLAGS", "LDFLAGS"):
        if var in env:
            env[var] = " ".join(f for f in env[var].split() if not f.startswith(("-flto", "-ffat-lto")))
    (work / "home").mkdir(parents=True, exist_ok=True)
    return env


def prepare(checkout: Path, shell: int | None) -> Path:
    with tempfile.TemporaryDirectory(prefix="elite-soundmix-vendor-") as work:
        env = _cargo_env(Path(work))
        # The pinned toolchain in rust-toolchain.toml is for SoundMix's own CI; vendoring
        # needs no particular compiler, and the file is not vendored (see module.json).
        (checkout / "rust-toolchain.toml").unlink(missing_ok=True)
        subprocess.run(["cargo", "vendor", "--locked", "--versioned-dirs", CRATES],
                       cwd=checkout, env=env, check=True, stdout=subprocess.DEVNULL)
    return checkout


def build(src: Path, out: Path, shell: int) -> Path:
    dest = out / UUID
    shutil.copytree(src / "extension" / UUID, dest, symlinks=False,
                    ignore=shutil.ignore_patterns("gschemas.compiled"))
    return dest


def _build_programs(src: Path, work: Path) -> Path:
    """Builds soundmixd and soundmix-mixer from the vendored crates only (--frozen --offline)."""
    if not (src / CRATES).is_dir():
        raise RuntimeError(f"vendor/soundmix has no {CRATES}/: sync SoundMix again")
    env = _cargo_env(work)
    (work / "home/config.toml").write_text(
        '[source.crates-io]\nreplace-with = "elite-vendored"\n\n'
        f'[source.elite-vendored]\ndirectory = "{(src / CRATES).resolve()}"\n')
    env["CARGO_NET_OFFLINE"] = "true"
    # Built from a copy: the mixer's build script writes beside its sources (.qmlls.ini), and the
    # vendored tree must stay byte for byte what tree_sha256 pins.
    tree = work / "src"
    tree.mkdir()
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(src / name, tree / name)
    for name in ("crates", "mixer"):
        shutil.copytree(src / name, tree / name, symlinks=False)
    subprocess.run(["cargo", "build", "--release", "--frozen", "--offline", "--workspace"],
                   cwd=tree, env=env, check=True)
    target = work / "target/release"
    # The mixer must use Qt's public interface only: one that reaches into Qt's private one
    # works with exactly one Qt point release, and the package would break at the next Qt update.
    syms = subprocess.run(["objdump", "-T", str(target / "soundmix-mixer")],
                          check=True, capture_output=True, text=True).stdout
    if "PRIVATE_API" in syms:
        raise RuntimeError("soundmix-mixer uses private Qt symbols")
    version = subprocess.run([str(target / "soundmixd"), "--version"], check=True,
                             capture_output=True, text=True).stdout.strip()
    if not version.startswith("soundmixd "):
        raise RuntimeError(f"soundmixd --version said {version!r}")
    return target


def _put(src: Path, dest: Path, mode: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    dest.chmod(mode)


def install(src: Path, destdir: Path, shell: int, prefix: str = "/usr") -> None:
    root = destdir / prefix.lstrip("/")
    lib = destdir / "usr/lib"           # systemd looks in /usr/lib on all three distros
    data = src / "data"
    with tempfile.TemporaryDirectory(prefix="elite-soundmix-cargo-") as work:
        target = _build_programs(src, Path(work))
        _put(target / "soundmixd", root / "bin/soundmixd", 0o755)
        _put(target / "soundmix-mixer", root / "bin/soundmix-mixer", 0o755)

    # The engine starts on demand: D-Bus starts it through the systemd user unit the first
    # time the top-bar popup or the mixer asks for it. Nothing is enabled at boot.
    _put(data / f"dbus/{APP_ID}.service", root / f"share/dbus-1/services/{APP_ID}.service", 0o644)
    _put(data / "systemd/soundmixd.service", lib / "systemd/user/soundmixd.service", 0o644)
    _put(data / f"dbus/{APP_ID}.Mixer1.xml", root / f"share/dbus-1/interfaces/{APP_ID}.Mixer1.xml", 0o644)

    # The mixer window in the app grid.
    _put(src / f"mixer/data/{APP_ID}.desktop", root / f"share/applications/{APP_ID}.desktop", 0o644)
    _put(src / f"mixer/data/{APP_ID}.svg", root / f"share/icons/hicolor/scalable/apps/{APP_ID}.svg", 0o644)
    _put(src / "LICENSE", root / "share/licenses/soundmix/LICENSE", 0o644)


def version(src: Path) -> str:
    """The version people know it by: the workspace version in Cargo.toml."""
    import tomllib
    return str(tomllib.loads((src / "Cargo.toml").read_text())["workspace"]["package"]["version"])
