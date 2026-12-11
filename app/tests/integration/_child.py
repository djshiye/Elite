"""Runs a child script, the real app in demo mode on a bus of its own, and returns what it saw: the one JSON
line it prints after "RESULT ". The run fails on a Qt warning and on anything else the app writes to stderr.

Tests that look at different parts of one run share it: a child is run once per scenario and settings."""
import json
import subprocess
import sys
from pathlib import Path

from .test_app_boot import _env, _noise

_runs: dict = {}


def run_child(child: Path, schemas: Path, tmp_path: Path, scenario: str, **extra) -> dict:
    key = (child.name, scenario, tuple(sorted(extra.items())))
    if key not in _runs:
        log = tmp_path / "app.log"
        out = subprocess.run(["dbus-run-session", "--", "sh", "-c", 'exec "$0" -I "$1" "$2" 2>"$3"',
                              sys.executable, str(child), scenario, str(log)],
                             env=_env(schemas, tmp_path, **extra), capture_output=True, text=True, timeout=180)
        line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
        assert line, f"no result (rc {out.returncode})\n{log.read_text() if log.exists() else ''}\n{out.stderr[-3000:]}"
        r = json.loads(line[7:])
        assert r["started"] and "error" not in r, r
        assert r["messages"] == [], "\n".join(r["messages"])
        assert _noise(log.read_text()) == []
        _runs[key] = r
    return _runs[key]
