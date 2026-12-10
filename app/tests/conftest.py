import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["GSETTINGS_BACKEND"] = "memory"

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")


@pytest.fixture(scope="session")
def schema_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("schemas")
    for f in (HERE / "fixtures/schemas").glob("*.xml"):
        (d / f.name).write_bytes(f.read_bytes())
    subprocess.run(["glib-compile-schemas", "--strict", str(d)], check=True)
    return d
