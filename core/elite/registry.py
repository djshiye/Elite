"""Module manifests and the registry built from them.

A module is described by modules/<id>/module.json (docs/ARCHITECTURE.md, section 4). At build time
tools/registry.py validates every manifest, resolves per-GNOME variants and writes registry.json, which is
installed to /usr/share/elite/registry.json. At run time the library reads only that file. From a git
checkout it builds the same registry from modules/ on the fly.

validate_manifest() is the authoritative check; schema/module.schema.json mirrors it for editors.
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import SUPPORTED_SHELLS, __version__

MANIFEST_VERSION = 1
REGISTRY_VERSION = 1
INSTALLED_REGISTRY = Path("/usr/share/elite/registry.json")

CATEGORIES = ("appearance", "panel", "windows", "input", "tools")
ORIGINS = ("own", "third-party")
SETTINGS_UIS = ("extension-prefs", "app", "none")

_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
_UUID_RE = re.compile(r"^[A-Za-z0-9._+-]+@[A-Za-z0-9._-]+$")
_SCHEMA_ID_RE = re.compile(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
# A git commit id: SHA-1 (40 hex) or SHA-256 (64 hex) object format.
_SHA1_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_MAJOR_RE = re.compile(r"^[0-9]{2,3}$")
_DESKTOP_ID_RE = re.compile(r"^[A-Za-z0-9._-]+\.desktop$")
_UNIT_RE = re.compile(r"^[A-Za-z0-9:_.@-]+\.service$")
_LICENSE_RE = re.compile(r"^[A-Za-z0-9.+() -]+$")
_USR_PATH_RE = re.compile(r"^/usr/[A-Za-z0-9._/+-]+$")
_ICON_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,127}$")
INSTALLED_BY = ("package", "app")

_TOP_KEYS = {
    "$schema", "manifest_version", "id", "name", "summary", "category", "origin", "license", "authors",
    "homepage", "icon", "version", "upstream", "shell_versions", "extension", "app", "service",
    "settings_ui", "defaults", "enabled_by_default", "replaces", "succeeds", "setup_command",
}
_REQUIRED_KEYS = (
    "manifest_version", "id", "name", "summary", "category", "origin", "license", "homepage", "upstream",
    "shell_versions", "settings_ui", "enabled_by_default",
)
# Fields tools/vendor.py reads and writes: tag_pattern finds new releases ({major} stands for a GNOME major in
# variant modules), exclude lists upstream files not vendored, license_file/license_sha256 flag license changes.
_UPSTREAM_KEYS = {"repo", "tag", "branch", "ref", "tree_sha256", "paths", "variants", "tag_pattern", "exclude",
                  "license_file", "license_sha256"}
_VARIANT_KEYS = {"tag", "branch", "ref", "tree_sha256", "version", "paths", "exclude", "license_file", "license_sha256"}
# Keys the build adds to each module in registry.json.
_REGISTRY_ONLY_KEYS = {"module_dir"}


class RegistryError(Exception):
    """A manifest or registry is invalid. .problems lists every problem found."""

    def __init__(self, message: str, problems: list[str] | None = None):
        self.problems = list(problems or [])
        detail = "".join(f"\n  - {p}" for p in self.problems)
        super().__init__(message + detail)


# ---------------------------------------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------------------------------------

def _is_str(v, *, min_len=1, max_len=None) -> bool:
    return isinstance(v, str) and len(v) >= min_len and (max_len is None or len(v) <= max_len) and "\x00" not in v


def _is_https(v) -> bool:
    return _is_str(v) and v.startswith("https://") and not any(c.isspace() for c in v) and len(v) > len("https://")


def _is_rel_path(v) -> bool:
    if not _is_str(v) or v.startswith("/") or "\\" in v:
        return False
    parts = v.split("/")
    return all(p not in ("", ".", "..") for p in parts)


def _is_icon_file(v) -> bool:
    return _is_rel_path(v) and v.endswith((".svg", ".png"))


def _is_icon_name(v) -> bool:
    return isinstance(v, str) and bool(_ICON_NAME_RE.match(v)) and not v.endswith((".svg", ".png"))


def _is_glob(v) -> bool:
    """A relative glob such as "screenshots/*" or "**/*.png": no absolute paths, no "..", no NUL."""
    if not _is_str(v) or v.startswith("/") or "\\" in v:
        return False
    return all(part not in ("", ".", "..") for part in v.split("/"))


def _is_tag_pattern(v) -> bool:
    if not _is_str(v, max_len=200):
        return False
    try:
        re.compile(v.replace("{major}", "50"))
    except re.error:
        return False
    return True


def _check_vendor_fields(obj: dict, where: str, p: list[str]) -> None:
    if "exclude" in obj and not _str_list(obj["exclude"], _is_glob):
        p.append(f"{where}.exclude must be a list of distinct relative paths or globs")
    if "license_file" in obj and not _is_rel_path(obj["license_file"]):
        p.append(f"{where}.license_file must be a relative path")
    lic = obj.get("license_sha256")
    if "license_sha256" in obj and not (isinstance(lic, str) and _SHA256_RE.match(lic)):
        p.append(f"{where}.license_sha256 must be 64 lowercase hex characters")
    if "branch" in obj and not _is_str(obj["branch"]):
        p.append(f"{where}.branch must be a non-empty string")


def _str_list(v, check) -> bool:
    return isinstance(v, list) and all(check(x) for x in v) and len(set(v)) == len(v)


def validate_manifest(data, *, dir_name: str | None = None, supported_shells=SUPPORTED_SHELLS,
                      allow_registry_keys: bool = False) -> list[str]:
    """Return every problem with a manifest (empty list = valid).

    dir_name: the folder the manifest lives in; it must equal "id".
    allow_registry_keys: accept the keys the build adds in registry.json (module_dir) and resolved variants.
    """
    p: list[str] = []
    if not isinstance(data, dict):
        return ["the manifest must be a JSON object"]

    allowed = _TOP_KEYS | (_REGISTRY_ONLY_KEYS if allow_registry_keys else set())
    for key in sorted(set(data) - allowed):
        p.append(f"unknown field {key!r}")
    for key in _REQUIRED_KEYS:
        if key not in data:
            p.append(f"missing required field {key!r}")

    if "manifest_version" in data and (data["manifest_version"] != MANIFEST_VERSION
                                       or isinstance(data["manifest_version"], bool)):
        p.append(f"manifest_version must be {MANIFEST_VERSION}")

    mid = data.get("id")
    if "id" in data and not (isinstance(mid, str) and _ID_RE.match(mid)):
        p.append("id must be 2-40 characters: lowercase letters, digits and '-', starting with a letter")
    elif dir_name is not None and mid != dir_name:
        p.append(f"id {mid!r} must match its folder name {dir_name!r}")

    if "name" in data and not _is_str(data["name"], max_len=60):
        p.append("name must be a non-empty string of at most 60 characters")
    if "summary" in data and not _is_str(data["summary"], max_len=200):
        p.append("summary must be a non-empty string of at most 200 characters")
    if "category" in data and data["category"] not in CATEGORIES:
        p.append(f"category must be one of {', '.join(CATEGORIES)}")
    if "origin" in data and data["origin"] not in ORIGINS:
        p.append(f"origin must be one of {', '.join(ORIGINS)}")
    if "license" in data and not (_is_str(data["license"]) and _LICENSE_RE.match(data["license"])):
        p.append("license must be an SPDX expression")
    if "authors" in data and not (isinstance(data["authors"], list) and data["authors"]
                                  and all(_is_str(a) for a in data["authors"])):
        p.append("authors must be a non-empty list of names")
    if "homepage" in data and not _is_https(data["homepage"]):
        p.append("homepage must be an https:// URL")
    if "icon" in data and not (_is_icon_file(data["icon"]) or _is_icon_name(data["icon"])):
        p.append("icon must be an icon name (e.g. io.github.djshiye.Wheelguard) or a relative .svg/.png file "
                 "in the module folder")
    if "version" in data and not _is_str(data["version"], max_len=40):
        p.append("version must be a non-empty string of at most 40 characters")

    # --- upstream -----------------------------------------------------------------------------------------
    up = data.get("upstream")
    if "upstream" in data:
        if not isinstance(up, dict):
            p.append("upstream must be an object")
        else:
            for key in sorted(set(up) - _UPSTREAM_KEYS):
                p.append(f"unknown field upstream.{key}")
            if not _is_https(up.get("repo")):
                p.append("upstream.repo must be an https:// URL")
            if "tag" in up and not _is_str(up["tag"]):
                p.append("upstream.tag must be a non-empty string")
            _check_vendor_fields(up, "upstream", p)
            if "tag_pattern" in up and not _is_tag_pattern(up["tag_pattern"]):
                p.append("upstream.tag_pattern must be a valid regular expression ({major} allowed)")
            if "paths" in up and not _str_list(up["paths"], _is_rel_path):
                p.append("upstream.paths must be a list of distinct relative paths")
            variants = up.get("variants")
            if "variants" in up:
                if not isinstance(variants, dict) or not variants:
                    p.append("upstream.variants must be a non-empty object keyed by GNOME major")
                else:
                    for major, var in variants.items():
                        where = f"upstream.variants[{major!r}]"
                        if not _MAJOR_RE.match(major):
                            p.append(f"{where}: key must be a GNOME major such as \"51\"")
                        if not isinstance(var, dict):
                            p.append(f"{where} must be an object")
                            continue
                        for key in sorted(set(var) - _VARIANT_KEYS):
                            p.append(f"unknown field {where}.{key}")
                        if not (isinstance(var.get("ref"), str) and _SHA1_RE.match(var["ref"])):
                            p.append(f"{where}.ref must be a full commit id (40 or 64 hex characters)")
                        if not (isinstance(var.get("tree_sha256"), str) and _SHA256_RE.match(var["tree_sha256"])):
                            p.append(f"{where}.tree_sha256 must be 64 lowercase hex characters")
                        if not _is_str(var.get("version"), max_len=40):
                            p.append(f"{where}.version is required")
                        if "tag" in var and not _is_str(var["tag"]):
                            p.append(f"{where}.tag must be a non-empty string")
                        _check_vendor_fields(var, where, p)
                        if "paths" in var and not _str_list(var["paths"], _is_rel_path):
                            p.append(f"{where}.paths must be a list of distinct relative paths")
                    sv_ = data.get("shell_versions")
                    wanted = sv_ if isinstance(sv_, list) else supported_shells
                    for major in supported_shells:
                        if major in wanted and major not in variants:
                            p.append(f"upstream.variants has no entry for GNOME {major}, which Elite supports")
                    for key in ("ref", "tree_sha256"):
                        if key in up:
                            p.append(f"upstream.{key} must not be set together with upstream.variants")
            else:
                if not (isinstance(up.get("ref"), str) and _SHA1_RE.match(up["ref"])):
                    p.append("upstream.ref must be a full commit id (40 or 64 hex characters)")
                if not (isinstance(up.get("tree_sha256"), str) and _SHA256_RE.match(up["tree_sha256"])):
                    p.append("upstream.tree_sha256 must be 64 lowercase hex characters")
                if "version" not in data:
                    p.append("missing required field 'version' (needed unless upstream.variants is used)")

    # --- GNOME versions -----------------------------------------------------------------------------------
    sv = data.get("shell_versions")
    if "shell_versions" in data:
        if not (_str_list(sv, lambda x: isinstance(x, str) and bool(_MAJOR_RE.match(x))) and sv):
            p.append("shell_versions must be a non-empty list of distinct GNOME majors such as \"51\"")
        else:
            # A module may support only some of Elite's GNOME majors (SoundMix needs GNOME 51): builds for
            # the others leave it out. It must still run on at least one of them.
            if supported_shells and not any(major in sv for major in supported_shells):
                p.append(f"shell_versions must include a GNOME Elite supports ({', '.join(supported_shells)})")

    # --- parts --------------------------------------------------------------------------------------------
    ext = data.get("extension")
    if "extension" in data:
        if not isinstance(ext, dict):
            p.append("extension must be an object")
            ext = None
        else:
            for key in sorted(set(ext) - {"uuid", "schemas", "prefs", "installed_by"}):
                p.append(f"unknown field extension.{key}")
            if "installed_by" in ext and ext["installed_by"] not in INSTALLED_BY:
                p.append("extension.installed_by must be \"package\" or \"app\"")
            if not (isinstance(ext.get("uuid"), str) and _UUID_RE.match(ext["uuid"])):
                p.append("extension.uuid must look like name@domain")
            if not _str_list(ext.get("schemas"), lambda x: isinstance(x, str) and bool(_SCHEMA_ID_RE.match(x))):
                p.append("extension.schemas must be a list of distinct GSettings schema ids (may be empty)")
            if not isinstance(ext.get("prefs"), bool):
                p.append("extension.prefs must be true or false")
    app = data.get("app")
    if "app" in data:
        if not isinstance(app, dict):
            p.append("app must be an object")
            app = None
        else:
            for key in sorted(set(app) - {"desktop_id"}):
                p.append(f"unknown field app.{key}")
            if not (isinstance(app.get("desktop_id"), str) and _DESKTOP_ID_RE.match(app["desktop_id"])):
                p.append("app.desktop_id must be a desktop file id ending in .desktop")
    svc = data.get("service")
    if "service" in data:
        if not isinstance(svc, dict):
            p.append("service must be an object")
        else:
            for key in sorted(set(svc) - {"unit", "scope"}):
                p.append(f"unknown field service.{key}")
            if not (isinstance(svc.get("unit"), str) and _UNIT_RE.match(svc["unit"])):
                p.append("service.unit must be a systemd unit name ending in .service")
            if svc.get("scope") != "user":
                p.append("service.scope must be \"user\": Elite never manages system services")
    if isinstance(ext, dict) and ext.get("installed_by") == "app" and not ("app" in data and "setup_command" in data):
        p.append("extension.installed_by \"app\" needs an app and a setup_command that installs the extension")
    if not any(k in data for k in ("extension", "app", "service")):
        p.append("a module needs at least one of extension, app or service")

    ui = data.get("settings_ui")
    if "settings_ui" in data:
        if ui not in SETTINGS_UIS:
            p.append(f"settings_ui must be one of {', '.join(SETTINGS_UIS)}")
        elif ui == "extension-prefs" and not (isinstance(ext, dict) and ext.get("prefs") is True):
            p.append("settings_ui \"extension-prefs\" needs an extension with \"prefs\": true")
        elif ui == "app" and not isinstance(app, dict):
            p.append("settings_ui \"app\" needs an app")

    # --- defaults, behaviour --------------------------------------------------------------------------------
    d = data.get("defaults")
    if "defaults" in data:
        if not isinstance(d, dict):
            p.append("defaults must be an object")
        else:
            for key in sorted(set(d) - {"dconf", "files"}):
                p.append(f"unknown field defaults.{key}")
            if "dconf" in d and not _is_rel_path(d["dconf"]):
                p.append("defaults.dconf must be a relative path inside the module folder")
            if "dconf" in d and not (isinstance(ext, dict) and ext.get("schemas")):
                p.append("defaults.dconf needs an extension with at least one schema")
            if "files" in d:
                files = d["files"]
                if not isinstance(files, list):
                    p.append("defaults.files must be a list")
                else:
                    dests = []
                    for i, f in enumerate(files):
                        if not isinstance(f, dict) or set(f) != {"src", "dest"}:
                            p.append(f"defaults.files[{i}] must have exactly \"src\" and \"dest\"")
                            continue
                        if not _is_rel_path(f["src"]):
                            p.append(f"defaults.files[{i}].src must be a relative path inside the module folder")
                        if not _is_rel_path(f["dest"]):
                            p.append(f"defaults.files[{i}].dest must be a relative path inside the user's "
                                     "config folder")
                        dests.append(f["dest"])
                    if len(set(dests)) != len(dests):
                        p.append("defaults.files has two entries with the same dest")

    if "enabled_by_default" in data and not isinstance(data["enabled_by_default"], bool):
        p.append("enabled_by_default must be true or false")

    if "replaces" in data:
        rep = data["replaces"]
        if not _str_list(rep, lambda x: isinstance(x, str) and bool(_UUID_RE.match(x))):
            p.append("replaces must be a list of distinct extension UUIDs")
        elif isinstance(ext, dict) and ext.get("uuid") in rep:
            p.append("a module cannot replace its own extension")

    if "succeeds" in data:
        p += _check_succeeds(data["succeeds"], data.get("id"), ext)

    if "setup_command" in data:
        cmd = data["setup_command"]
        if not (isinstance(cmd, list) and cmd and all(_is_str(a, min_len=0) for a in cmd)):
            p.append("setup_command must be a non-empty list of strings (argv, no shell)")
        elif not (_USR_PATH_RE.match(cmd[0]) and ".." not in cmd[0].split("/")):
            p.append("setup_command[0] must be an absolute path under /usr")

    if allow_registry_keys and "module_dir" in data and not (_is_str(data["module_dir"])
                                                              and data["module_dir"].startswith("/")):
        p.append("module_dir must be an absolute path")
    return p


def _check_succeeds(succeeds, mid, ext) -> list[str]:
    if not isinstance(ext, dict) or not ext.get("schemas"):
        return ["succeeds needs an extension with at least one schema"]
    if not isinstance(succeeds, list) or not succeeds:
        return ["succeeds must be a non-empty list"]
    p = []
    for i, old in enumerate(succeeds):
        where = f"succeeds[{i}]"
        if not isinstance(old, dict) or set(old) - {"tray_item"} != {"id", "name", "uuid", "part"}:
            p.append(f"{where} must have exactly \"id\", \"name\", \"uuid\" and \"part\"")
            continue
        for key in ("id", "part"):
            if not (isinstance(old[key], str) and _ID_RE.match(old[key])):
                p.append(f"{where}.{key} must be 2-40 characters: lowercase letters, digits and '-'")
        if not _is_str(old["name"], max_len=60):
            p.append(f"{where}.name must be a non-empty string of at most 60 characters")
        if not (isinstance(old["uuid"], str) and _UUID_RE.match(old["uuid"])):
            p.append(f"{where}.uuid must look like name@domain")
        if "tray_item" in old and not (isinstance(old["tray_item"], str) and _ID_RE.match(old["tray_item"])):
            p.append(f"{where}.tray_item must be 2-40 characters: lowercase letters, digits and '-'")
        if old["id"] == mid or old["uuid"] == ext.get("uuid"):
            p.append(f"{where}: a module cannot succeed itself")
    good = [old for old in succeeds if isinstance(old, dict)]
    for key in ("id", "uuid", "part"):
        seen = [str(old.get(key)) for old in good]
        if len(set(seen)) != len(seen):
            p.append(f"succeeds names the same {key} twice")
    return p


def check_module_files(data: dict, module_dir: Path) -> list[str]:
    """Problems with files a manifest refers to (run where the module folder exists)."""
    p = []
    refs = []
    if "icon" in data and _is_icon_file(data["icon"]):
        refs.append(("icon", data["icon"]))
    d = data.get("defaults") or {}
    if "dconf" in d:
        refs.append(("defaults.dconf", d["dconf"]))
    for i, f in enumerate(d.get("files") or []):
        if isinstance(f, dict) and "src" in f:
            refs.append((f"defaults.files[{i}].src", f["src"]))
    root = module_dir.resolve()
    for what, rel in refs:
        if not _is_rel_path(rel):
            continue
        target = module_dir / rel
        try:
            inside = target.resolve().is_relative_to(root)
        except OSError:
            inside = False
        if not inside:
            p.append(f"{what} {rel!r} points outside the module folder")
        elif not target.is_file():
            p.append(f"{what} {rel!r} does not exist in {module_dir}")
    return p


def resolve_variant(data: dict, shell_major: str) -> dict:
    """The manifest as it applies to one GNOME major: variants folded into upstream and version."""
    out = copy.deepcopy(data)
    out.pop("$schema", None)
    up = out.get("upstream") or {}
    variants = up.pop("variants", None)
    if variants is not None:
        if shell_major not in variants:
            raise RegistryError(f"module {data.get('id')!r} has no variant for GNOME {shell_major}")
        var = variants[shell_major]
        for key in ("tag", "branch", "ref", "tree_sha256", "paths", "exclude", "license_file", "license_sha256"):
            if key in var:
                up[key] = var[key]
        out["version"] = var["version"]
        up["variant"] = shell_major
    out["upstream"] = up
    return out


# ---------------------------------------------------------------------------------------------------------
# Typed view
# ---------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Extension:
    uuid: str
    schemas: tuple[str, ...]
    prefs: bool
    installed_by: str = "package"   # "app": the module's app installs it per user (setup_command)


@dataclass(frozen=True)
class App:
    desktop_id: str


@dataclass(frozen=True)
class Service:
    unit: str
    scope: str = "user"


@dataclass(frozen=True)
class Predecessor:
    """A module of an earlier Elite whose work this one does now (succession.py)."""
    id: str
    name: str
    uuid: str
    part: str      # the part of the new module that does it, as its "parts-off" setting names it
    tray_item: str = ""      # its button in Tray Icons' lists (ext:<this>), which was ext:<uuid>


@dataclass(frozen=True)
class DefaultFile:
    src: Path      # absolute, inside the module folder
    dest: str      # relative to $XDG_CONFIG_HOME


@dataclass(frozen=True)
class Module:
    id: str
    name: str
    summary: str
    category: str
    origin: str
    license: str
    homepage: str
    version: str
    upstream: dict
    shell_versions: tuple[str, ...]
    settings_ui: str
    enabled_by_default: bool
    module_dir: Path
    authors: tuple[str, ...] = ()
    icon: Path | None = None        # an icon file in the module folder
    icon_name: str | None = None    # or a themed icon name
    extension: Extension | None = None
    app: App | None = None
    service: Service | None = None
    defaults_dconf: Path | None = None
    default_files: tuple[DefaultFile, ...] = ()
    replaces: tuple[str, ...] = ()
    succeeds: tuple[Predecessor, ...] = ()
    setup_command: tuple[str, ...] = ()
    raw: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def parts(self) -> tuple[str, ...]:
        """Which parts the module has, e.g. ("extension", "app")."""
        return tuple(k for k in ("extension", "app", "service") if getattr(self, k) is not None)

    @property
    def schemas(self) -> tuple[str, ...]:
        return self.extension.schemas if self.extension else ()

    @property
    def from_ego(self) -> bool:
        """A third-party extension: since Elite 0.2.0, `elite setup` installs it per user from
        extensions.gnome.org, so its copy in the home folder is the real one, never a stray."""
        return self.extension is not None and self.origin == "third-party"

    @property
    def per_user(self) -> bool:
        """Its extension lives in the home folder: put there by the module's own app, or from
        extensions.gnome.org."""
        return self.extension is not None and (self.extension.installed_by == "app" or self.from_ego)

    @property
    def dir(self) -> Path:
        """The module's folder (installed: /usr/share/elite/modules/<id>). Used by elite.defaults."""
        return self.module_dir

    @property
    def defaults(self) -> dict:
        """module.json "defaults" as written: {"dconf": ..., "files": [{"src", "dest"}]}. Used by elite.defaults."""
        return copy.deepcopy(self.raw.get("defaults") or {})

    def to_dict(self) -> dict:
        d = copy.deepcopy(self.raw)
        d["module_dir"] = str(self.module_dir)
        return d

    @classmethod
    def from_dict(cls, data: dict, module_dir: Path) -> Module:
        ext = data.get("extension")
        app = data.get("app")
        svc = data.get("service")
        d = data.get("defaults") or {}
        return cls(
            id=data["id"],
            name=data["name"],
            summary=data["summary"],
            category=data["category"],
            origin=data["origin"],
            license=data["license"],
            homepage=data["homepage"],
            version=data["version"],
            upstream=copy.deepcopy(data["upstream"]),
            shell_versions=tuple(data["shell_versions"]),
            settings_ui=data["settings_ui"],
            enabled_by_default=data["enabled_by_default"],
            module_dir=module_dir,
            authors=tuple(data.get("authors") or ()),
            icon=(module_dir / data["icon"]) if data.get("icon") and _is_icon_file(data["icon"]) else None,
            icon_name=data["icon"] if data.get("icon") and _is_icon_name(data["icon"]) else None,
            extension=Extension(ext["uuid"], tuple(ext["schemas"]), ext["prefs"],
                                ext.get("installed_by", "package")) if ext else None,
            app=App(app["desktop_id"]) if app else None,
            service=Service(svc["unit"], svc["scope"]) if svc else None,
            defaults_dconf=(module_dir / d["dconf"]) if d.get("dconf") else None,
            default_files=tuple(DefaultFile(module_dir / f["src"], f["dest"]) for f in d.get("files") or ()),
            replaces=tuple(data.get("replaces") or ()),
            succeeds=tuple(Predecessor(**o) for o in data.get("succeeds") or ()),
            setup_command=tuple(data.get("setup_command") or ()),
            raw=copy.deepcopy(data),
        )


@dataclass(frozen=True)
class Registry:
    elite_version: str
    shell_major: str
    modules: tuple[Module, ...]
    source: str = ""          # where it was loaded from, for messages

    def get(self, module_id: str) -> Module:
        for m in self.modules:
            if m.id == module_id:
                return m
        raise KeyError(module_id)

    def ids(self) -> list[str]:
        return [m.id for m in self.modules]

    def by_uuid(self, uuid: str) -> Module | None:
        for m in self.modules:
            if m.extension and m.extension.uuid == uuid:
                return m
        return None

    def predecessor(self, module_id: str) -> tuple[Module, Predecessor] | None:
        """For the id of a module an earlier Elite had: the module that does its work now, and what it was."""
        return next(((m, old) for m in self.modules for old in m.succeeds if old.id == module_id), None)

    def to_dict(self) -> dict:
        return {
            "registry_version": REGISTRY_VERSION,
            "elite_version": self.elite_version,
            "shell_major": self.shell_major,
            "modules": [m.to_dict() for m in self.modules],
        }


def _cross_checks(modules: list[dict]) -> list[str]:
    p = []
    ids, uuids = {}, {}
    for m in modules:
        mid = m.get("id")
        if mid in ids:
            p.append(f"two modules have the id {mid!r}")
        ids[mid] = m
        ext = m.get("extension")
        if isinstance(ext, dict) and ext.get("uuid"):
            if ext["uuid"] in uuids:
                p.append(f"modules {uuids[ext['uuid']]!r} and {mid!r} use the same extension {ext['uuid']!r}")
            uuids[ext["uuid"]] = mid
    for m in modules:
        for uuid in m.get("replaces") or ():
            if uuid in uuids:
                p.append(f"module {m.get('id')!r} replaces {uuid!r}, which is Elite's own module {uuids[uuid]!r}")
    succeeded: dict[str, str] = {}
    for m in modules:
        for old in m.get("succeeds") or ():
            if old["id"] in ids or old["uuid"] in uuids:
                p.append(f"module {m.get('id')!r} succeeds {old['id']!r}, which is still a module")
            if old["id"] in succeeded:
                p.append(f"modules {succeeded[old['id']]!r} and {m.get('id')!r} both succeed {old['id']!r}")
            succeeded[old["id"]] = m.get("id")
    return p


# ---------------------------------------------------------------------------------------------------------
# Building and loading
# ---------------------------------------------------------------------------------------------------------

def read_manifests(modules_root: Path) -> list[tuple[Path, dict]]:
    """Every modules/<id>/module.json under modules_root, sorted by folder name."""
    out = []
    if not modules_root.is_dir():
        raise RegistryError(f"no modules folder at {modules_root}")
    for child in sorted(modules_root.iterdir()):
        mf = child / "module.json"
        if child.is_dir() and mf.is_file():
            try:
                with mf.open(encoding="utf-8") as fh:
                    out.append((child, json.load(fh)))
            except (OSError, ValueError) as e:
                raise RegistryError(f"cannot read {mf}", [str(e)]) from e
    return out


def build_registry(modules_root: Path, shell_major: str, *, module_dir_prefix: Path | None = None,
                   elite_version: str = __version__, supported_shells=SUPPORTED_SHELLS) -> dict:
    """Validate every manifest and return registry.json content for one GNOME major.

    module_dir_prefix: where module folders are installed (e.g. /usr/share/elite/modules); defaults to the
    source folders themselves (development).
    """
    problems = []
    resolved = []
    for module_dir, data in read_manifests(modules_root):
        where = f"{module_dir.name}/module.json"
        errs = validate_manifest(data, dir_name=module_dir.name, supported_shells=supported_shells)
        errs += check_module_files(data, module_dir)
        if errs:
            problems += [f"{where}: {e}" for e in errs]
            continue
        if shell_major not in data["shell_versions"]:
            continue                       # not for this GNOME: the build leaves it out
        try:
            m = resolve_variant(data, shell_major)
        except RegistryError as e:
            problems.append(f"{where}: {e}")
            continue
        base = (module_dir_prefix / module_dir.name) if module_dir_prefix else module_dir.resolve()
        m["module_dir"] = str(base)
        resolved.append(m)
    problems += _cross_checks(resolved)
    if problems:
        raise RegistryError("the module manifests have problems", problems)
    return {
        "registry_version": REGISTRY_VERSION,
        "elite_version": elite_version,
        "shell_major": shell_major,
        "modules": resolved,
    }


def from_dict(data: dict, *, source: str = "") -> Registry:
    """A Registry from registry.json content, re-validated (the file is trusted, but never blindly)."""
    if not isinstance(data, dict) or data.get("registry_version") != REGISTRY_VERSION:
        raise RegistryError(f"{source or 'registry'}: unsupported registry_version (expected {REGISTRY_VERSION})")
    problems = []
    if not _is_str(data.get("elite_version")):
        problems.append("elite_version is missing")
    shell_major = data.get("shell_major")
    if not (isinstance(shell_major, str) and _MAJOR_RE.match(shell_major)):
        problems.append("shell_major is missing")
    mods = data.get("modules")
    if not isinstance(mods, list):
        problems.append("modules must be a list")
        mods = []
    out = []
    for i, m in enumerate(mods):
        # The registry carries resolved variants, so validate a copy with "variant" folded back out.
        check = copy.deepcopy(m) if isinstance(m, dict) else m
        if isinstance(check, dict) and isinstance(check.get("upstream"), dict):
            check["upstream"].pop("variant", None)
        errs = validate_manifest(check, allow_registry_keys=True, supported_shells=())
        if isinstance(m, dict) and "module_dir" not in m:
            errs.append("module_dir is missing")
        if isinstance(m, dict) and not errs:
            # A built registry has every variant resolved: a version of its own, no variants left.
            if not _is_str(m.get("version")):
                errs.append("version is missing (variants were not resolved)")
            if isinstance(m.get("upstream"), dict) and "variants" in m["upstream"]:
                errs.append("upstream.variants is still there (variants were not resolved)")
        if errs:
            problems += [f"modules[{i}] ({m.get('id') if isinstance(m, dict) else '?'}): {e}" for e in errs]
            continue
        out.append(Module.from_dict(m, Path(m["module_dir"])))
    problems += _cross_checks([m.raw for m in out])
    if problems:
        raise RegistryError(f"{source or 'registry'} is invalid", problems)
    return Registry(elite_version=data["elite_version"], shell_major=shell_major, modules=tuple(out),
                    source=source)


def source_tree() -> Path | None:
    """The git checkout this library runs from, if any (core/elite/ -> repository root)."""
    root = Path(__file__).resolve().parent.parent.parent
    return root if (root / "modules").is_dir() and (root / "core" / "elite").is_dir() else None


def load(path: str | os.PathLike | None = None, *, shell_major: str | None = None) -> Registry:
    """Load the registry.

    Order: `path`, $ELITE_REGISTRY, /usr/share/elite/registry.json, and, from a git checkout (or with
    ELITE_DEV=1), the modules/ folder built on the fly for `shell_major` (default: $ELITE_SHELL_MAJOR, else
    the newest supported major).
    """
    explicit = path or os.environ.get("ELITE_REGISTRY")
    dev = os.environ.get("ELITE_DEV") == "1"
    if explicit or (INSTALLED_REGISTRY.is_file() and not dev):
        target = Path(explicit) if explicit else INSTALLED_REGISTRY
        try:
            with target.open(encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            raise RegistryError(f"cannot read {target}", [str(e)]) from e
        return from_dict(data, source=str(target))
    tree = source_tree()
    if tree is None:
        raise RegistryError("Elite is not installed: no registry at /usr/share/elite/registry.json")
    major = shell_major or os.environ.get("ELITE_SHELL_MAJOR") or SUPPORTED_SHELLS[-1]
    data = build_registry(tree / "modules", major)
    return from_dict(data, source=str(tree / "modules"))
