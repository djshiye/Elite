#!/bin/sh
# For the checks: prints the name that Everglass's site has now, "everglass" or "fedora-glass"
# (https://djshiye.github.io/<name>/). Its repository on GitHub is being renamed from fedora-glass to
# everglass, and one of the two addresses answers, never both. install.sh finds it out the same way.
# Needs python3. No answer from either is an error.
set -eu
python3 -I - <<'PY'
import sys, time, urllib.request
for wait in (0, 5, 20):
    time.sleep(wait)
    for name in ("everglass", "fedora-glass"):
        try:
            with urllib.request.urlopen(f"https://djshiye.github.io/{name}/RPM-GPG-KEY-fedora-glass", timeout=30):
                print(name)
                sys.exit(0)
        except OSError as err:
            print(f"{name}: {err}", file=sys.stderr)
sys.exit("Everglass's site answers at neither address")
PY
