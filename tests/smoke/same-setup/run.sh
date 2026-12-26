#!/bin/sh
# The same setup on every computer while the app is closed, on a real systemd user manager: GitHub's Ubuntu runner, as
# its normal user, outside any container.
#
#   PYTHON=python3 sh tests/smoke/same-setup/run.sh
#
# Two home folders with one folder between them, in a temporary place. The first one's login, its changes and its
# logout go through Elite's real units (core/data/elite-same-setup.*), sandbox and all; play.py says what must happen.
# Your own settings are never touched, but the units stand in for installed ones, so it wants no desktop session.
set -eu
cd "$(dirname "$0")/../../.."
manager() { systemctl --user is-system-running 2>/dev/null | grep -qE 'running|degraded'; }
if ! manager; then
    # A user manager for this user, as at a desktop login.
    sudo loginctl enable-linger "$(id -un)"
    XDG_RUNTIME_DIR="/run/user/$(id -u)"
    export XDG_RUNTIME_DIR
    i=0
    until manager; do
        i=$((i + 1)); [ "$i" -lt 60 ] || { echo "no user manager"; exit 1; }; sleep 0.5
    done
fi
if systemctl --user is-active --quiet graphical-session.target; then
    echo "a desktop session is running: not here"; exit 1
fi
echo "$(systemctl --version | head -1), user $(id -u)"

units="$XDG_RUNTIME_DIR/systemd/user"
work="$(mktemp -d)"
clean() {
    systemctl --user stop elite-test-session.target elite-same-setup.path elite-same-setup.timer elite-same-setup.service >/dev/null 2>&1 || :
    rm -rf "$work" "$units"/elite-same-setup.* "$units/elite-test-session.target" "$units"/graphical-session.target.wants/elite-same-setup.*
    systemctl --user daemon-reload || :
}
trap clean EXIT

# The units as the packages install them: in every session from the start. %S, the state folder, is the first
# computer's, and so are the settings the step sees.
mkdir -p "$units/graphical-session.target.wants" "$units/elite-same-setup.service.d"
for unit in elite-same-setup.path elite-same-setup.timer elite-same-setup.service; do
    sed "s|%S|$work/studio/state|" "core/data/$unit" > "$units/$unit"
done
ln -s ../elite-same-setup.path ../elite-same-setup.timer "$units/graphical-session.target.wants/"
cat > "$units/elite-same-setup.service.d/test.conf" <<EOF
[Service]
ExecStart=
ExecStart=$work/elite-app --same-setup
Environment=HOME=$work/studio XDG_STATE_HOME=$work/studio/state XDG_CONFIG_HOME=$work/studio/config
Environment=XDG_DATA_HOME=$work/studio/data XDG_DATA_DIRS=$work/studio/usr/share:/usr/local/share:/usr/share
Environment=GSETTINGS_BACKEND=keyfile GSETTINGS_SCHEMA_DIR=$work/studio/schemas
EOF
cat > "$work/elite-app" <<EOF
#!/bin/sh
grep -E '^(NoNewPrivs|Seccomp):' /proc/self/status >> "$work/log"
exec "${PYTHON:-python3}" -c "import sys
sys.path[:0] = ['$PWD/app', '$PWD/core']
from elite_app.application import main
sys.exit(main(sys.argv))" "\$@" >> "$work/log" 2>&1
EOF
chmod 755 "$work/elite-app"
# A session of a desktop: it brings graphical-session.target, as GNOME's does, and takes it along at logout.
printf '[Unit]\nDescription=A desktop session\nBindsTo=graphical-session.target\nBefore=graphical-session.target\n' \
    > "$units/elite-test-session.target"
systemctl --user daemon-reload

"${PYTHON:-python3}" tests/smoke/same-setup/play.py "$work" || { echo "--- the step's log"; cat "$work/log"; exit 1; }
echo "PASS"
