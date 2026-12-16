"""Elite core library: the one place that knows how to drive Elite's modules.

The control app imports it, and the `elite` command is a thin wrapper over it.
See docs/ARCHITECTURE.md.
"""

from pathlib import Path as _Path


def _read_version() -> str:
    # Installed: tools/install.py writes _version.py. From a git checkout: the VERSION file at the root.
    try:
        from ._version import VERSION
        return VERSION
    except ImportError:
        pass
    try:
        return (_Path(__file__).resolve().parent.parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


__version__ = _read_version()

# GNOME Shell majors this Elite release supports. Every module's "shell_versions" includes at least one of them;
# a build for a major a module leaves out does not carry that module.
SUPPORTED_SHELLS = ("50", "51")

# Package names that make up Elite in the distribution repositories (for update checks).
PACKAGE_NAMES = ("elite",)
