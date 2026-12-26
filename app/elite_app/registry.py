"""The module registry: which modules Elite manages, from the harness's manifests.

The harness (``modules/<id>/module.json``, manifest v1) describes each module: its
extension UUID and schemas, its app or user service, its upstream and version. At
install time those are merged into ``/usr/share/elite/registry.json``.

The app reads, and the first source that has modules is the one in use:

1. ``$ELITE_REGISTRY`` (a registry.json) and ``$ELITE_MODULES_DIR`` (``:``-separated
   folders of ``<id>/module.json``), for development and tests
2. ``/usr/share/elite/registry.json`` (each ``$XDG_DATA_DIRS`` entry + ``elite/registry.json``)
3. ``modules/`` at the top of a source checkout

How a module *looks* here (accent colour, icon, which keys are grouped together, the
settings of modules that are apps) is the app's own business and lives in
``elite_app/data/presentation.json``: the manifest format stays the harness's.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_UUID_RE = re.compile(r"^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+$")
_SCHEMA_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_UNIT_RE = re.compile(r"^[A-Za-z0-9@._-]+\.(service|socket|timer)$")
_DESKTOP_RE = re.compile(r"^[A-Za-z0-9_.-]+(\.desktop)?$")
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_ICON_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

DATA_DIR = Path(__file__).resolve().parent / "data"
SORT_ORDER = (
    "fedora-glass", "everbar", "spawn", "clipperino", "wheelguard", "trayicons", "soundmix",
)


class ManifestError(ValueError):
    """A manifest that can't be used. The message names the file and the problem."""


@dataclass(frozen=True)
class Toggle:
    type: str            # "extension" or "systemd-user"
    target: str          # extension UUID or user unit name


@dataclass(frozen=True)
class JsonKey:
    """A setting kept in a module app's JSON config file."""
    key: str
    type: str            # bool int double string choice color
    title: str
    subtitle: str = ""
    default: object = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    choices: tuple[tuple[str, str], ...] = ()
    group: str = ""


@dataclass(frozen=True)
class JsonRule:
    """A rule the module's own program checks when it reads its settings file. Elite checks it before
    writing, so it never saves a file the program would refuse (Wheelguard then starts on its built-in
    defaults and later overwrites the person's file with them).

    kind "below": key < other. "at_most": key <= other. "zero_or_from": key == 0 or key >= value."""
    key: str
    kind: str
    message: str
    other: str = ""
    value: float = 0


def _json_rule(d: dict, where: str, keys: set[str]) -> JsonRule:
    if not isinstance(d, dict):
        raise ManifestError(f"{where}: each rule must be an object")
    key, message = _str(d, "key", where), _str(d, "message", where)
    kinds = [k for k in ("below", "at_most", "zero_or_from") if k in d]
    if len(kinds) != 1:
        raise ManifestError(f"{where}: rule for \"{key}\" needs one of below, at_most, zero_or_from")
    kind, arg = kinds[0], d[kinds[0]]
    if key not in keys:
        raise ManifestError(f"{where}: rule names unknown key \"{key}\"")
    if kind == "zero_or_from":
        if isinstance(arg, bool) or not isinstance(arg, (int, float)):
            raise ManifestError(f"{where}: zero_or_from of \"{key}\" must be a number")
        return JsonRule(key, kind, message, value=arg)
    if not isinstance(arg, str) or arg not in keys:
        raise ManifestError(f"{where}: rule for \"{key}\" names unknown key {arg!r}")
    return JsonRule(key, kind, message, other=arg)


@dataclass(frozen=True)
class SettingsSpec:
    backend: str                          # gsettings, json or none
    schema: str = ""
    parts: tuple[str, ...] = ()           # gsettings: the schemas of the extension's parts, "<schema>.<part>"
    path: str = ""
    lock: bool = False
    apply: tuple[str, ...] = ()
    turns_on: tuple[str, ...] = ()        # json: apply turns the module on, unless the file has False there
    keys: tuple[JsonKey, ...] = ()
    hidden: frozenset[str] = frozenset()
    groups: tuple[tuple[str, tuple[str, ...]], ...] = ()
    rules: tuple[JsonRule, ...] = ()      # json: rules between keys the module's own program enforces


@dataclass(frozen=True)
class Module:
    id: str
    name: str
    summary: str
    kind: str                             # "extension" or "app"
    icon: str
    accent: str
    toggles: tuple[Toggle, ...]
    settings: SettingsSpec
    uuid: str = ""
    has_extension_prefs: bool = False
    desktop_id: str = ""
    version: str = ""
    category: str = ""
    origin: str = ""
    homepage: str = ""
    license: str = ""
    upstream_repo: str = ""
    order: int = 100
    source: str = field(default="", compare=False)
    # Settings files Elite installs as the module's defaults: (absolute src, dest relative to ~/.config)
    default_files: tuple[tuple[str, str], ...] = ()
    authors: tuple[str, ...] = ()
    settings_ui: str = ""                 # "extension-prefs" or "app": where the module's full settings live
    # Upstream versions per GNOME major, for modules pinned per GNOME version: ((major, version), ...)
    version_variants: tuple[tuple[str, str], ...] = ()
    # Elite's settings for the module's schema (defaults.ini, absolute). They are the schema's own defaults
    # only where Elite's override reaches it; the extensions.gnome.org modules' schemas are out of its reach.
    defaults_ini: str = ""

    @property
    def has_prefs(self) -> bool:
        return self.has_extension_prefs or bool(self.desktop_id)

    @property
    def author_line(self) -> str:
        return {"own": "By Dino", "third-party": "Community module"}.get(self.origin, "")


# ------------------------------------------------------------ presentation
def load_presentation() -> dict:
    try:
        data = json.loads((DATA_DIR / "presentation.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _str(d: dict, key: str, where: str, default: str | None = None) -> str:
    v = d.get(key, default)
    if not isinstance(v, str):
        raise ManifestError(f"{where}: \"{key}\" must be text")
    return v


def _json_key(d: dict, where: str) -> JsonKey:
    if not isinstance(d, dict):
        raise ManifestError(f"{where}: each key must be an object")
    key, typ = _str(d, "key", where), _str(d, "type", where)
    if typ not in ("bool", "int", "double", "string", "choice", "color"):
        raise ManifestError(f"{where}: key \"{key}\" has unknown type \"{typ}\"")
    choices: tuple = ()
    if typ == "choice":
        raw = d.get("choices")
        if not isinstance(raw, list) or not raw:
            raise ManifestError(f"{where}: choice key \"{key}\" needs \"choices\"")
        parsed = []
        for c in raw:
            if isinstance(c, str):
                parsed.append((c, c.replace("_", " ").capitalize()))
            elif isinstance(c, list) and len(c) == 2 and all(isinstance(x, str) for x in c):
                parsed.append((c[0], c[1]))
            else:
                raise ManifestError(f"{where}: bad choice in \"{key}\"")
        choices = tuple(parsed)

    def num(name):
        v = d.get(name)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
            raise ManifestError(f"{where}: \"{name}\" of \"{key}\" must be a number")
        return v

    return JsonKey(key=key, type=typ, title=_str(d, "title", where, key), subtitle=_str(d, "subtitle", where, ""),
                   default=d.get("default"), min=num("min"), max=num("max"), step=num("step"),
                   choices=choices, group=_str(d, "group", where, ""))


def _layout(pres: dict, where: str):
    hidden = pres.get("hidden", [])
    if not isinstance(hidden, list) or not all(isinstance(h, str) for h in hidden):
        raise ManifestError(f"{where}: \"hidden\" must be a list of key names")
    groups = []
    for g in pres.get("groups", []) or []:
        if not (isinstance(g, dict) and isinstance(g.get("title"), str) and isinstance(g.get("keys"), list)
                and all(isinstance(k, str) for k in g["keys"])):
            raise ManifestError(f"{where}: each group needs a \"title\" and a list of \"keys\"")
        groups.append((g["title"], tuple(g["keys"])))
    return frozenset(hidden), tuple(groups)


def _json_settings(d: dict, where: str, hidden, groups) -> SettingsSpec:
    path = _str(d, "path", where)
    if not path.startswith("~/") or ".." in Path(path).parts:
        raise ManifestError(f"{where}: \"path\" must be inside the home folder (start with ~/)")
    apply = d.get("apply") or []
    if not isinstance(apply, list) or not all(isinstance(a, str) and a for a in apply):
        raise ManifestError(f"{where}: \"apply\" must be a list of words (no shell)")
    turns_on = d.get("apply_turns_on") or []
    if not isinstance(turns_on, list) or not all(isinstance(a, str) and a for a in turns_on):
        raise ManifestError(f"{where}: \"apply_turns_on\" must be the names that lead to a switch in the settings file")
    keys = tuple(_json_key(k, where) for k in d.get("keys", []))
    rules = d.get("rules") or []
    if not isinstance(rules, list):
        raise ManifestError(f"{where}: \"rules\" must be a list")
    names = {k.key for k in keys}
    return SettingsSpec("json", path=path, lock=bool(d.get("lock", False)), apply=tuple(apply), turns_on=tuple(turns_on),
                        keys=keys, hidden=hidden, groups=groups,
                        rules=tuple(_json_rule(r, where, names) for r in rules))


# ------------------------------------------------------------ manifest v1
def _default_files(data: dict, module_dir) -> tuple[tuple[str, str], ...]:
    """defaults.files resolved against the module's folder; anything that leaves it is ignored."""
    files = (data.get("defaults") or {}).get("files") if isinstance(data.get("defaults"), dict) else None
    if not module_dir or not isinstance(files, list):
        return ()
    base = Path(module_dir).resolve()
    out = []
    for f in files:
        if not (isinstance(f, dict) and isinstance(f.get("src"), str) and isinstance(f.get("dest"), str)):
            continue
        src = (base / f["src"]).resolve()
        dest = f["dest"]
        if src.is_relative_to(base) and not dest.startswith("/") and ".." not in Path(dest).parts:
            out.append((str(src), dest))
    return tuple(out)


def _defaults_ini(data: dict, module_dir) -> str:
    """defaults.dconf resolved against the module's folder, or "" (missing, or it leaves the folder)."""
    d = data.get("defaults") if isinstance(data.get("defaults"), dict) else {}
    rel = d.get("dconf")
    if not module_dir or not isinstance(rel, str) or not rel or rel.startswith("/"):
        return ""
    base = Path(module_dir).resolve()
    src = (base / rel).resolve()
    return str(src) if src.is_relative_to(base) and src.is_file() else ""


def parse_manifest(data: dict, where: str = "manifest", presentation: dict | None = None,
                   module_dir: str | Path | None = None) -> Module:
    if not isinstance(data, dict):
        raise ManifestError(f"{where}: not a JSON object")
    mv = data.get("manifest_version", 1)
    if mv != 1:
        raise ManifestError(f"{where}: manifest version {mv} is newer than this app understands")
    mid = _str(data, "id", where)
    if not _ID_RE.match(mid):
        raise ManifestError(f"{where}: bad id \"{mid}\"")
    pres_all = presentation if presentation is not None else load_presentation()
    pres = pres_all.get(mid, {}) if isinstance(pres_all.get(mid, {}), dict) else {}

    toggles, uuid, schema, prefs = [], "", "", False
    ext = data.get("extension")
    if ext is not None:
        if not isinstance(ext, dict):
            raise ManifestError(f"{where}: \"extension\" must be an object")
        uuid = _str(ext, "uuid", where)
        if not _UUID_RE.match(uuid):
            raise ManifestError(f"{where}: bad extension uuid")
        schemas = ext.get("schemas", [])
        if not isinstance(schemas, list) or not all(isinstance(s, str) for s in schemas):
            raise ManifestError(f"{where}: bad schema list")
        # Schema ids, or the paths of their .gschema.xml files in the source tree.
        schemas = [Path(s).name.removesuffix(".gschema.xml") if s.endswith(".gschema.xml") else s for s in schemas]
        if not all(_SCHEMA_RE.match(s) for s in schemas):
            raise ManifestError(f"{where}: bad schema list")
        schema = schemas[0] if schemas else ""
        prefs = bool(ext.get("prefs", False))
        toggles.append(Toggle("extension", uuid))

    svc = data.get("service")
    if svc is not None:
        if not isinstance(svc, dict):
            raise ManifestError(f"{where}: \"service\" must be an object")
        unit = _str(svc, "unit", where)
        if not _UNIT_RE.match(unit):
            raise ManifestError(f"{where}: bad service unit")
        if svc.get("scope", "user") == "user":
            toggles.append(Toggle("systemd-user", unit))

    desktop_id = ""
    app = data.get("app")
    if app is not None:
        if not isinstance(app, dict):
            raise ManifestError(f"{where}: \"app\" must be an object")
        desktop_id = _str(app, "desktop_id", where, "")
        if desktop_id and not _DESKTOP_RE.match(desktop_id):
            raise ManifestError(f"{where}: bad desktop id")
        if desktop_id and not desktop_id.endswith(".desktop"):
            desktop_id += ".desktop"

    hidden, groups = _layout(pres, where)
    if isinstance(pres.get("json_settings"), dict):
        settings = _json_settings(pres["json_settings"], f"{where} (presentation)", hidden, groups)
    elif schema:
        settings = SettingsSpec("gsettings", schema=schema, hidden=hidden, groups=groups,
                                parts=tuple(s for s in schemas[1:] if s.startswith(schema + ".")))
    else:
        settings = SettingsSpec("none")

    accent = pres.get("accent", "#3584e4")
    if not isinstance(accent, str) or not _COLOR_RE.match(accent):
        accent = "#3584e4"
    icon = pres.get("icon") or f"elite-{mid}-symbolic"
    if not isinstance(icon, str) or not _ICON_RE.match(icon):
        icon = "application-x-addon-symbolic"
    up = data.get("upstream") if isinstance(data.get("upstream"), dict) else {}

    def opt(name):
        v = data.get(name, "")
        return v if isinstance(v, str) else ""

    authors = data.get("authors") if isinstance(data.get("authors"), list) else []
    variants = up.get("variants") if isinstance(up.get("variants"), dict) else {}
    version_variants = []
    for major, var in sorted(variants.items(), key=lambda kv: (len(str(kv[0])), str(kv[0]))):
        v = (var.get("version") or var.get("tag")) if isinstance(var, dict) else None
        if isinstance(major, str) and isinstance(v, (str, int, float)) and not isinstance(v, bool):
            version_variants.append((major, str(v)))

    return Module(
        id=mid, name=_str(data, "name", where), summary=_str(data, "summary", where, ""),
        kind="extension" if uuid else "app", icon=icon, accent=accent, toggles=tuple(toggles),
        settings=settings, uuid=uuid, has_extension_prefs=prefs, desktop_id=desktop_id,
        version=str(data.get("version") or ""), category=opt("category"), origin=opt("origin"),
        homepage=opt("homepage"), license=opt("license"),
        upstream_repo=up.get("repo", "") if isinstance(up.get("repo"), str) else "",
        order=SORT_ORDER.index(mid) if mid in SORT_ORDER else 100,
        default_files=_default_files(data, module_dir or data.get("module_dir")),
        authors=tuple(a for a in authors if isinstance(a, str))[:12],
        settings_ui=opt("settings_ui"),
        version_variants=tuple(version_variants),
        defaults_ini=_defaults_ini(data, module_dir or data.get("module_dir")),
    )


# ------------------------------------------------------------ discovery
def _registry_entries(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("modules", []) if isinstance(data, dict) else data
    if isinstance(items, dict):
        items = list(items.values())
    if not isinstance(items, list):
        raise ManifestError(f"{path}: no module list")
    return items


def sources() -> list[Path]:
    out: list[Path] = []
    if os.environ.get("ELITE_REGISTRY"):
        out.append(Path(os.environ["ELITE_REGISTRY"]))
    for d in (os.environ.get("ELITE_MODULES_DIR") or "").split(":"):
        if d:
            out.append(Path(d))
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            out.append(Path(d) / "elite/registry.json")
    out.append(Path(__file__).resolve().parents[2] / "modules")
    return out


def load_modules(paths: list[Path] | None = None) -> tuple[list[Module], list[str]]:
    """All modules found, in sidebar order, and the problems met on the way."""
    found: dict[str, Module] = {}
    problems: list[str] = []
    presentation = load_presentation()

    def take(data, where, module_dir=None):
        try:
            m = parse_manifest(data, where, presentation, module_dir)
        except ManifestError as err:
            problems.append(str(err))
            return
        found.setdefault(m.id, replace(m, source=where))

    for p in paths if paths is not None else sources():
        try:
            if p.is_file():
                if p.stat().st_size > 4 * 1024 * 1024:
                    raise ManifestError(f"{p}: too big for a registry")
                for i, entry in enumerate(_registry_entries(p)):
                    take(entry, f"{p}[{i}]")
            elif p.is_dir():
                for sub in sorted(p.iterdir()):
                    f = sub / "module.json"
                    try:
                        if f.is_file() and f.stat().st_size < 256 * 1024:
                            take(json.loads(f.read_text(encoding="utf-8")), str(f), sub)
                    except (OSError, ValueError) as err:
                        problems.append(f"{f}: {err}")
        except (OSError, ValueError) as err:
            problems.append(str(err))
        if found and paths is None:
            break  # the first source that has modules is the one in use
    mods = sorted(found.values(), key=lambda m: (m.order, m.name.lower()))
    return mods, problems
