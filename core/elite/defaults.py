"""Elite's out-of-box settings: reading defaults.ini and the per-user steps of `elite setup`.

Each module may carry `defaults.ini`: `dconf dump <its schema path>` output with a first line
`# path: /org/gnome/shell/extensions/<name>/`. `[/]` is the schema root; other sections are
children of it.

* Keys of schemas with a fixed path become *defaults* at build time, in
  /usr/share/glib-2.0/schemas/90_elite.gschema.override (packaging/make-override.py). Nothing
  is written for the user, and "Reset" in a settings page goes back to Elite's value.
* Sections no installed fixed-path schema covers (relocatable ones, such as Spawn's folders, and
  since Elite 0.2.0 the third-party extensions, whose schemas live in their own folder after
  extensions.gnome.org installs them) cannot be overridden, so `apply_relocatable` loads them
  into the user's dconf, key by key, only where the user has no value of their own.
* `defaults.files` are app settings files (Fedora Glass, Wheelguard). `install_files` copies
  each into $XDG_CONFIG_HOME only where the user has none.

Nothing here overwrites a setting the user already has. This file imports no GObject at the
top, so packaging/make-override.py can load it on a build machine without a desktop.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

# The system's own dconf, never whichever one comes first on $PATH.
DCONF = "/usr/bin/dconf"

PREFIX = "/org/gnome/shell/extensions/"
_SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_./")


def _safe_path(path: str) -> bool:
    return (path.startswith(PREFIX) and path.endswith("/") and "//" not in path
            and ".." not in path.split("/") and set(path) <= _SAFE)


def read_defaults_ini(text: str) -> dict[str, dict[str, str]]:
    """A defaults.ini as {absolute dconf path: {key: GVariant text}}. Raises ValueError."""
    base = next((ln[len("# path: "):].strip() for ln in text.splitlines()
                 if ln.startswith("# path: ")), None)
    if not base or not _safe_path(base):
        raise ValueError("defaults.ini needs a line '# path: /org/gnome/shell/extensions/<name>/'")
    out: dict[str, dict[str, str]] = {}
    cur = None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            rel = line[1:-1].strip("/")
            cur = base + (rel + "/" if rel else "")
            if not _safe_path(cur):
                raise ValueError(f"bad section {line!r}")
            out.setdefault(cur, {})
        elif cur is not None and "=" in line:
            key, value = line.split("=", 1)
            if not key or set(key) - _SAFE or "/" in key:
                raise ValueError(f"bad key {key!r}")
            out[cur][key] = value
        else:
            raise ValueError(f"bad line {line[:60]!r}")
    return out


def dconf_text(keys: dict[str, str]) -> str:
    """One section as a `dconf load <path>` body."""
    return "[/]\n" + "".join(f"{k}={v}\n" for k, v in sorted(keys.items()))


# ---- the module object -------------------------------------------------------------------
# elite.registry's Module: `.dir` (its installed folder, /usr/share/elite/modules/<id>) and
# `.defaults` (module.json "defaults": {"dconf": "defaults.ini", "files": [{src, dest}]}).
# Read through these two helpers so a dict works too (the tests use one).

def _get(module, name, default=None):
    return module.get(name, default) if isinstance(module, dict) else getattr(module, name, default)


def _defaults(module) -> dict:
    return _get(module, "defaults") or {}


def _contained(base: Path, rel: str) -> Path:
    """base/rel, refusing absolute paths and anything that climbs out of base."""
    p = Path(rel)
    if not rel or p.is_absolute() or ".." in p.parts:
        raise ValueError(f"unsafe path {rel!r}")
    return base / p


# ---- dconf, behind a seam for the tests --------------------------------------------------
class Dconf:
    @staticmethod
    def fixed_paths() -> set[str]:
        """Paths of every installed schema that has a fixed path."""
        from gi.repository import Gio
        src = Gio.SettingsSchemaSource.get_default()
        paths = set()
        if src:
            non_reloc, _ = src.list_schemas(True)
            for sid in non_reloc:
                s = src.lookup(sid, True)
                if s and s.get_path():
                    paths.add(s.get_path())
        return paths

    @staticmethod
    def is_empty(path: str) -> bool:
        r = subprocess.run([DCONF, "dump", path], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           check=True, timeout=30)
        return not r.stdout.strip()

    @staticmethod
    def present_keys(path: str) -> set[str]:
        """Keys set right at this path (not below it)."""
        r = subprocess.run([DCONF, "list", path], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           check=True, timeout=30)
        return {k for k in r.stdout.split() if k and not k.endswith("/")}

    @staticmethod
    def load(path: str, body: str) -> None:
        subprocess.run([DCONF, "load", path], input=body, capture_output=True, text=True, check=True,
                       timeout=30)


def apply_relocatable(module, dconf=Dconf) -> list[str]:
    """Load the module's sections that no fixed-path schema covers, where still empty.
    Returns the paths it loaded."""
    name = _defaults(module).get("dconf")
    if not name:
        return []
    ini = _contained(Path(_get(module, "dir")), name)
    if not ini.is_file():
        return []
    sections = read_defaults_ini(ini.read_text(encoding="utf-8"))
    fixed = dconf.fixed_paths()
    loaded = []
    for path, keys in sections.items():
        if path in fixed or not keys:
            continue                      # the override already makes these the defaults
        # Key by key, so a setting the person changed is kept and every other one still gets
        # Dino's value: since Elite 0.2.0 the third-party extensions' schemas live in their own
        # folder, out of reach of the override, so an earlier Elite's defaults come back this way.
        have = dconf.present_keys(path) if hasattr(dconf, "present_keys") else (
            set() if dconf.is_empty(path) else set(keys))
        missing = {k: v for k, v in keys.items() if k not in have}
        if missing:
            dconf.load(path, dconf_text(missing))
            loaded.append(path)
    return loaded


def config_home() -> Path:
    """$XDG_CONFIG_HOME, or ~/.config. A relative value is ignored, as the XDG spec says (and as the
    rest of Elite does): otherwise files would land in whatever folder setup happened to run in."""
    v = os.environ.get("XDG_CONFIG_HOME")
    return Path(v) if v and os.path.isabs(v) else Path.home() / ".config"


def install_files(module) -> list[str]:
    """Copy each of the module's defaults files into $XDG_CONFIG_HOME where the user has none.
    Returns the destinations it wrote, relative to $XDG_CONFIG_HOME."""
    mdir = Path(_get(module, "dir"))
    home = config_home()
    wrote = []
    for f in _defaults(module).get("files") or []:
        src = _contained(mdir, f["src"])
        dest = _contained(home, f["dest"])
        if not src.is_file() or dest.exists() or dest.is_symlink():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = dest.with_name(dest.name + ".elite-tmp")
        shutil.copyfile(src, tmp)         # the shipped copy is root-owned and read-only
        os.chmod(tmp, 0o600)
        os.replace(tmp, dest)             # never a half-written file, never over a new one
        wrote.append(f["dest"])
    return wrote
