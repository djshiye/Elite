#!/bin/sh
# CI only, after the package was installed without recommended or weak dependencies.
#
#   sh packaging/ci-app-probe.sh files    the Qt pieces the Elite app needs are on disk: Qt's
#                                         Wayland client and xdg-shell plugins, the SVG plugins
#                                         for its icons, and the Adwaita Sans font
#   sh packaging/ci-app-probe.sh run      the installed app starts as a native Wayland client on
#                                         a headless weston, with its window geometry set to the
#                                         card, prints no warning, and quits (needs weston and
#                                         dbus-run-session, which the workflow installs after
#                                         the "files" check so they can't stand in for a dependency)
#   sh packaging/ci-app-probe.sh pages    the app's start-up and window tests on this system's own
#                                         Qt: every page opened with no Qt or QML warning, one
#                                         window per desktop, the window on weston (needs pytest)
set -eu

files() {
    plugins="$(/usr/bin/python3 -I -c 'from PySide6.QtCore import QLibraryInfo as L; print(L.path(L.LibraryPath.PluginsPath))')"
    missing=0
    for f in platforms/libqwayland.so wayland-shell-integration/libxdg-shell.so imageformats/libqsvg.so iconengines/libqsvgicon.so; do
        if [ -e "$plugins/$f" ]; then
            echo "ok: $plugins/$f"
        else
            echo "MISSING: $plugins/$f"
            missing=1
        fi
    done
    # The font as Qt sees it, the way the app looks for it.
    if QT_QPA_PLATFORM=offscreen /usr/bin/python3 -I -c 'import sys
from PySide6.QtGui import QFontDatabase, QGuiApplication
app = QGuiApplication(["probe"])
sys.exit(0 if "Adwaita Sans" in QFontDatabase.families() else 1)'; then
        echo "ok: Adwaita Sans"
    else
        echo "MISSING: the Adwaita Sans font"
        missing=1
    fi
    qml="$(/usr/bin/python3 -I -c 'from PySide6.QtCore import QLibraryInfo as L; print(L.path(L.LibraryPath.QmlImportsPath))')"
    for m in QtQuick QtQuick/Templates QtQuick/Shapes QtQuick/Effects QtQuick/Window; do
        if [ -f "$qml/$m/qmldir" ]; then
            echo "ok: QML module $m"
        else
            echo "MISSING: QML module $m ($qml/$m/qmldir)"
            missing=1
        fi
    done
    return "$missing"
}

run() {
    runtime="$(mktemp -d)"
    chmod 700 "$runtime"
    XDG_RUNTIME_DIR="$runtime" weston --backend=headless --socket=elite-probe >"$runtime/weston.log" 2>&1 &
    weston_pid=$!
    i=0
    while [ ! -S "$runtime/elite-probe" ]; do
        i=$((i + 1))
        if [ "$i" -gt 100 ]; then
            echo "weston did not start:"
            cat "$runtime/weston.log"
            exit 1
        fi
        sleep 0.1
    done
    # Settings stay in memory: the probe changes nothing. Qt Quick draws in software, as a headless
    # weston has no GPU buffers to offer. Only the app's own output is judged: services the bus
    # starts for it (accessibility, portals) print to the bus's output, shown here as is.
    rc=0
    env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY=elite-probe QT_QPA_PLATFORM=wayland QT_QUICK_BACKEND=software \
        GSETTINGS_BACKEND=memory HOME="$runtime" ELITE_TEST_HOOKS=1 \
        dbus-run-session -- sh -c 'exec /usr/bin/elite-app --quit-after=5000 --state="$1/state.jsonl" >"$1/app.out" 2>"$1/app.log"' \
        probe "$runtime" || rc=$?
    kill "$weston_pid" 2>/dev/null || true
    /usr/bin/python3 -I - "$rc" "$runtime/state.jsonl" "$runtime/app.log" <<'EOF'
import json
import sys

rc, state, log = int(sys.argv[1]), sys.argv[2], sys.argv[3]
noise = [ln for ln in open(log, encoding="utf-8", errors="replace").read().splitlines()
         if ln.strip() and not ln.startswith("dbus-daemon[")]
try:
    last = [json.loads(ln) for ln in open(state, encoding="utf-8")][-1]
except (OSError, IndexError, ValueError):
    last = {}
print("exit code:", rc)
print("Qt", last.get("qt"), "on", last.get("platform"), "| geometry call:", last.get("geometryCall"),
      "| card:", last.get("card"), "| page:", (last.get("app") or {}).get("shownPage"))
problems = []
if rc != 0:
    problems.append(f"the app exited with {rc}")
if last.get("platform") != "wayland":
    problems.append("the app did not run as a native Wayland client")
if last.get("geometryCall") is not True:
    problems.append("the window geometry was not set to the card")
if (last.get("app") or {}).get("shownPage") != "overview":
    problems.append("the overview did not show")
if noise:
    problems.append("the app printed warnings:\n  " + "\n  ".join(noise[:40]))
for p in problems:
    print("PROBLEM:", p)
sys.exit(1 if problems else 0)
EOF
}

pages() {
    cd "$(dirname "$0")/../app"
    /usr/bin/python3 -I -m pytest -q -p no:cacheprovider tests/integration
}

case "${1:-}" in
    files) files ;;
    run) run ;;
    pages) pages ;;
    *) echo "usage: $0 files|run|pages" >&2; exit 2 ;;
esac
