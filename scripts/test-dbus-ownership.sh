#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
HOST_BIN="${HOME}/.local/bin/ascii-wallpaper-host"
[[ -x "$HOST_BIN" ]] || HOST_BIN="$PROJECT_DIR/build/ascii-wallpaper-host"
DBUS_TEST_BIN="$PROJECT_DIR/build/ascii-dbus-test"
VIDEO_PATH="$PROJECT_DIR/assets/Samurai_ascii.mp4"

log()  { printf '[dbus-test] %s\n' "$*"; }
fail() { printf '[dbus-test] FAIL: %s\n' "$*" >&2; exit 1; }

if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "/run/user/$(id -u)/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
fi

[[ -x "$HOST_BIN" ]] || fail "ascii-wallpaper-host not found."
[[ -x "$DBUS_TEST_BIN" ]] || fail "ascii-dbus-test not found."

SERVICE="org.ascii.wallpaper.Control"
HOST_PID=""
cleanup() {
    if [[ -n "$HOST_PID" ]] && kill -0 "$HOST_PID" 2>/dev/null; then
        kill -TERM "$HOST_PID" 2>/dev/null || true
        wait "$HOST_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

service_owner_pid() {
    local out
    out="$(qdbus6 org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus.GetConnectionUnixProcessID "$SERVICE" 2>/dev/null || true)"
    if [[ "$out" =~ ^[0-9]+$ ]]; then
        printf '%s\n' "$out"
    fi
}

log "=== Scenario 1: Plasma host alone ==="
"$SCRIPT_DIR/ascii-wallpaper" start >/dev/null
sleep 1
PLASMA_PID="$(pgrep -x plasmashell | head -n1 || true)"
OWNER_PID="$(service_owner_pid)"
[[ -n "$PLASMA_PID" && "$OWNER_PID" == "$PLASMA_PID" ]] || \
    fail "Expected plasmashell ($PLASMA_PID) to own $SERVICE, got '$OWNER_PID'."
qdbus6 "$SERVICE" /Control org.ascii.wallpaper.Control.pause
sleep 0.2
[[ "$(qdbus6 "$SERVICE" /Control org.freedesktop.DBus.Properties.Get "$SERVICE" paused)" == "true" ]] || \
    fail "Plasma host did not transition to paused."
qdbus6 "$SERVICE" /Control org.ascii.wallpaper.Control.play
sleep 0.2
[[ "$(qdbus6 "$SERVICE" /Control org.freedesktop.DBus.Properties.Get "$SERVICE" playing)" == "true" ]] || \
    fail "Plasma host did not resume playing."
log "PASS: Plasma owns $SERVICE (PID $OWNER_PID) and handles D-Bus playback controls."

log "=== Scenario 2: Standalone client while Plasma owns the service ==="
CLIENT_LOG="$(mktemp)"
"$HOST_BIN" --backend window --video "$VIDEO_PATH" --width 640 --height 360 --quit-after 1500 2>"$CLIENT_LOG"
grep -q "running standalone window as D-Bus client" "$CLIENT_LOG" || {
    cat "$CLIENT_LOG" >&2
    rm -f "$CLIENT_LOG"
    fail "Standalone window did not enter client mode alongside Plasma."
}
rm -f "$CLIENT_LOG"
[[ "$(service_owner_pid)" == "$PLASMA_PID" ]] || fail "Plasma lost D-Bus ownership to standalone window."
log "PASS: Standalone window ran in client mode without competing with Plasma."

log "=== Scenario 3: Standalone host alone (Plasma stopped) ==="
"$SCRIPT_DIR/ascii-wallpaper" stop >/dev/null
sleep 0.8
if [[ -n "$(service_owner_pid)" ]]; then
    fail "Expected $SERVICE to be released when Plasma restored previous wallpaper (still owned by $(service_owner_pid))."
fi

# Run C++ unit test (solo host refcount, single QTimer, clean release)
"$DBUS_TEST_BIN"

"$HOST_BIN" --backend window --video "$VIDEO_PATH" --width 800 --height 450 >/dev/null 2>&1 &
HOST_PID=$!
for _ in $(seq 1 30); do
    OWNER_PID="$(service_owner_pid)"
    [[ "$OWNER_PID" == "$HOST_PID" ]] && break
    sleep 0.1
done
[[ "$(service_owner_pid)" == "$HOST_PID" ]] || fail "Standalone host ($HOST_PID) did not claim $SERVICE."

qdbus6 "$SERVICE" /Control org.ascii.wallpaper.Control.pause
sleep 0.2
[[ "$(qdbus6 "$SERVICE" /Control org.freedesktop.DBus.Properties.Get "$SERVICE" paused)" == "true" ]] || \
    fail "Standalone host did not pause over D-Bus."
qdbus6 "$SERVICE" /Control org.ascii.wallpaper.Control.play
sleep 0.2
[[ "$(qdbus6 "$SERVICE" /Control org.freedesktop.DBus.Properties.Get "$SERVICE" playing)" == "true" ]] || \
    fail "Standalone host did not resume over D-Bus."
log "PASS: Standalone host owns $SERVICE (PID $HOST_PID) and provides live playback controls."

log "=== Scenario 4: Two competing host processes ==="
COMPETE_LOG="$(mktemp)"
set +e
"$HOST_BIN" --backend window --video "$VIDEO_PATH" --width 640 --height 360 --quit-after 1000 2>"$COMPETE_LOG"
COMPETE_RC=$?
set -e
[[ "$COMPETE_RC" -ne 0 ]] || {
    rm -f "$COMPETE_LOG"
    fail "Expected competing host to exit non-zero."
}
grep -q "already owned by another host process" "$COMPETE_LOG" || {
    cat "$COMPETE_LOG" >&2
    rm -f "$COMPETE_LOG"
    fail "Expected clear D-Bus conflict error message from competing host."
}
rm -f "$COMPETE_LOG"

# Verify C++ AsciiBridge::registerHost(true) fails cleanly when competing
"$DBUS_TEST_BIN" --expect-conflict

# Verify clean shutdown releases D-Bus service
kill -TERM "$HOST_PID"
wait "$HOST_PID" || true
HOST_PID=""
sleep 0.2
if [[ -n "$(service_owner_pid)" ]]; then
    fail "$SERVICE remained registered after standalone host exited."
fi
log "PASS: Competing host failed cleanly and shutdown released $SERVICE."

log "=== Restoring Plasma wallpaper ==="
"$SCRIPT_DIR/ascii-wallpaper" start >/dev/null
sleep 1
[[ "$(service_owner_pid)" == "$PLASMA_PID" ]] || fail "Plasma did not reclaim $SERVICE after restart."
log "All 4 D-Bus ownership scenarios passed."
