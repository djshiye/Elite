#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# End-to-end test of Elite's core (library and `elite` command) against a real, headless GNOME Shell.
#
# Run as root inside a disposable GNOME system (container, VM or chroot) that has:
#   gnome-shell gnome-shell-extension-prefs gnome-shell-extension-ubuntu-dock python3-gi
#   python3-dbusmock dbus dbus-user-session libglib2.0-bin dconf-service procps
# e.g.  docker run --rm -v "$PWD:/src:ro" ubuntu:26.04 bash -c \
#         'apt-get update && apt-get install -y --no-install-recommends <packages above> &&
#          /src/tests/smoke/core-e2e/run.sh'
#
# It installs four small test extensions system-wide (one good, one that throws, one for an old GNOME,
# one that clashes), a schema with an Elite defaults override, and a module registry describing them; then,
# as a normal user in a fresh session, drives them with `elite` and checks what GNOME Shell reports.
# Exit status 0 when every check passes.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
WORK=/tmp/elite-e2e
E=/usr/share/gnome-shell/extensions
MAJOR="$(gnome-shell --version | sed 's/[^0-9]*\([0-9]*\).*/\1/')"
echo "GNOME Shell $(gnome-shell --version | awk '{print $3}')"

rm -rf "$WORK" && mkdir -p "$WORK"
id elitetest >/dev/null 2>&1 || useradd -m -s /bin/bash elitetest

mk() {  # uuid shell-versions enable-body name
  mkdir -p "$E/$1"
  printf '{"uuid": "%s", "name": "%s", "description": "Elite test", "shell-version": [%s], "version-name": "1.0", "settings-schema": "org.gnome.shell.extensions.elite-real"}\n' \
    "$1" "$4" "$2" > "$E/$1/metadata.json"
  printf '%s\n' "import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';" \
    "export default class T extends Extension {" "  enable() { $3 }" "  disable() { this._s = null; }" "}" > "$E/$1/extension.js"
}
mk elite-real@example.org "\"$MAJOR\"" 'this._s = this.getSettings();' "Elite Real"
mk elite-broken@example.org "\"$MAJOR\"" 'throw new Error("broken on purpose");' "Elite Broken"
mk elite-old@example.org '"40"' 'this._s = 1;' "Elite Old"
mk elite-clash@example.org "\"$MAJOR\"" 'this._s = 1;' "Elite Clash"
cat > "$E/elite-real@example.org/prefs.js" <<'JS'
import Adw from 'gi://Adw';
import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';
export default class P extends ExtensionPreferences {
    fillPreferencesWindow(window) { window.add(new Adw.PreferencesPage({title: 'Elite test'})); }
}
JS
# Installed after login by the check, to test "starts at the next login": an empty folder now.
rm -rf "$E/elite-late@example.org" && install -d -o elitetest "$E/elite-late@example.org"
printf '{"uuid": "elite-late@example.org", "name": "Elite Late", "description": "x", "shell-version": ["%s"], "version-name": "1.0"}\n' \
  "$MAJOR" > "$WORK/late-metadata.json"
printf '%s\n' "import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';" \
  "export default class T extends Extension { enable() {} disable() {} }" > "$WORK/late-extension.js"

cat > /usr/share/glib-2.0/schemas/org.gnome.shell.extensions.elite-real.gschema.xml <<'XML'
<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="org.gnome.shell.extensions.elite-real" path="/org/gnome/shell/extensions/elite-real/">
    <key name="panel-size" type="i"><default>32</default></key>
  </schema>
</schemalist>
XML
printf '[org.gnome.shell.extensions.elite-real]\npanel-size=48\n' > /usr/share/glib-2.0/schemas/90_elite.gschema.override
glib-compile-schemas --strict /usr/share/glib-2.0/schemas

python3 -I "$REPO/tools/registry.py" --modules "$HERE/modules" --shell "$MAJOR" \
  --module-dir-prefix "$HERE/modules" --out "$WORK/registry.json"
chmod -R a+rX "$WORK" && chown elitetest "$WORK"

# A system bus, and a stand-in for systemd-logind (GNOME Shell needs one; containers have none).
mkdir -p /run/dbus && rm -f /run/dbus/system_bus_socket /run/dbus/pid
dbus-daemon --system --fork
python3 -m dbusmock --system --template logind > "$WORK/logind.log" 2>&1 &
MOCK=$!
sleep 2

install -d -m 700 -o elitetest "$WORK/run"
set +e
su - elitetest -c "ELITE_REPO='$REPO' ELITE_E2E='$WORK' XDG_RUNTIME_DIR='$WORK/run' dbus-run-session -- '$HERE/session.sh'" \
  2> "$WORK/session.err"
RC=$?
kill "$MOCK" 2>/dev/null
grep -A3 "JS ERROR" "$WORK/shell.log" | grep -v "broken on purpose" | head -20
exit $RC
