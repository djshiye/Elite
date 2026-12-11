#!/bin/sh
# Wheelguard's user service under Ubuntu's AppArmor rule (kernel.apparmor_restrict_unprivileged_userns=1),
# on a real systemd user manager: GitHub's Ubuntu runner, as its normal user, outside any container.
#
#   sh tests/smoke/wheelguard-sandbox/run.sh
#
# With that rule the user manager can't set up the unit's namespaces and the service fails
# with status=218/CAPABILITIES. Elite's Ubuntu package adds modules/wheelguard/ubuntu-sandbox.conf
# as a drop-in; with it the real (Rust) service must start and stay up, and the rest of its
# sandbox must still be on. Then each option the drop-in turns off, put back alone, must break
# it again: so the drop-in turns off no more than it must.
set -eu
cd "$(dirname "$0")/../../.."
src=vendor/wheelguard
echo "kernel.apparmor_restrict_unprivileged_userns = $(sysctl -n kernel.apparmor_restrict_unprivileged_userns 2>/dev/null || echo unset)"
echo "systemd $(systemctl --version | head -1)"

# The real service, built the way the package builds it.
work="$(mktemp -d)"
trap 'systemctl --user stop wheelguard.service >/dev/null 2>&1 || :; rm -rf "$work"' EXIT
(cd "$src/rust" && CARGO_HOME="$work/home" CARGO_TARGET_DIR="$work/target" \
    cargo build --release --frozen --offline --bin wheelguard-daemon)
bin="$work/target/release/wheelguard-daemon"
install -Dm755 "$bin" "$HOME/.local/libexec/wheelguard-daemon"

# A user manager for this user, as at a desktop login.
sudo loginctl enable-linger "$(id -un)"
XDG_RUNTIME_DIR="/run/user/$(id -u)"
export XDG_RUNTIME_DIR
i=0
until [ -S "$XDG_RUNTIME_DIR/bus" ] && systemctl --user is-system-running >/dev/null 2>&1; do
    i=$((i + 1)); [ "$i" -lt 60 ] || { echo "no user manager"; exit 1; }; sleep 0.5
done
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"

units="$HOME/.config/systemd/user"
mkdir -p "$units/wheelguard.service.d"
sed "s|^ExecStart=.*|ExecStart=$HOME/.local/libexec/wheelguard-daemon|" "$src/build-aux/wheelguard.service" \
    > "$units/wheelguard.service"
drop="$units/wheelguard.service.d/50-elite-ubuntu-sandbox.conf"

state=""
try() {
    systemctl --user daemon-reload
    systemctl --user stop wheelguard.service >/dev/null 2>&1 || :
    systemctl --user reset-failed wheelguard.service >/dev/null 2>&1 || :
    systemctl --user start wheelguard.service >/dev/null 2>&1 || :
    sleep 3   # past one RestartSec: a service that keeps failing is not active now
    state="$(systemctl --user is-active wheelguard.service 2>/dev/null || :)"
    printf '%-58s %s (status %s)\n' "$1" "$state" \
        "$(systemctl --user show -p ExecMainStatus --value wheelguard.service)"
}

try "wheelguard.service as Wheelguard ships it:"
cp modules/wheelguard/ubuntu-sandbox.conf "$drop"
try "with Elite's Ubuntu drop-in:"
if [ "$state" != active ]; then
    journalctl --user -u wheelguard.service --no-pager | tail -n 20
    echo "FAIL: the service does not start with Elite's Ubuntu drop-in"; exit 1
fi
# The sandbox that stays on (as systemd applies it) and the service's own words.
systemctl --user show wheelguard.service -p NoNewPrivileges -p RestrictAddressFamilies -p RestrictNamespaces \
    -p MemoryDenyWriteExecute -p LockPersonality -p RestrictRealtime -p SystemCallArchitectures
pid="$(systemctl --user show -p MainPID --value wheelguard.service)"
grep -E '^(NoNewPrivs|Seccomp):' "/proc/$pid/status"
[ "$(sed -n 's/^NoNewPrivs:[[:space:]]*//p' "/proc/$pid/status")" = 1 ] || { echo "FAIL: NoNewPrivileges is off"; exit 1; }
[ "$(sed -n 's/^Seccomp:[[:space:]]*//p' "/proc/$pid/status")" = 2 ] || { echo "FAIL: no system-call filter"; exit 1; }
# The mount sandbox (read-only system and home, private /tmp) is on: its own mount namespace,
# with /usr read-only and no network but loopback.
[ "$(readlink "/proc/$pid/ns/mnt")" != "$(readlink /proc/self/ns/mnt)" ] || { echo "FAIL: no private mounts"; exit 1; }
[ "$(readlink "/proc/$pid/ns/net")" != "$(readlink /proc/self/ns/net)" ] || { echo "FAIL: not off the network"; exit 1; }
awk '$5 == "/usr" { print "/usr is mounted", ($6 ~ /(^|,)ro(,|$)/ ? "read-only" : "read-write") }' "/proc/$pid/mountinfo" \
    | tee "$work/usr" | grep -q read-only || { echo "FAIL: /usr is writable"; exit 1; }
journalctl --user -u wheelguard.service --no-pager | tail -n 5

# Which of the options the drop-in turns off would break the service on their own.
echo "Each option the drop-in turns off, put back alone:"
needless=""
for opt in $(sed -n 's/^\([A-Za-z]*\)=.*/\1/p' modules/wheelguard/ubuntu-sandbox.conf); do
    grep -v "^$opt=" modules/wheelguard/ubuntu-sandbox.conf > "$drop"
    try "  $opt"
    [ "$state" != active ] || needless="$needless $opt"
done
cp modules/wheelguard/ubuntu-sandbox.conf "$drop"
[ -z "$needless" ] || { echo "FAIL: the drop-in turns off more than it must:$needless"; exit 1; }
echo "PASS"
