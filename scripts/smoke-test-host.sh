#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
HOST_BIN="${HOME}/.local/bin/ascii-wallpaper-host"
if [[ ! -x "$HOST_BIN" ]]; then
    HOST_BIN="$PROJECT_DIR/build/ascii-wallpaper-host"
fi
VIDEO_PATH="$PROJECT_DIR/assets/Samurai_ascii.mp4"

log()  { printf '[smoke-test] %s\n' "$*"; }
fail() { printf '[smoke-test] FAIL: %s\n' "$*" >&2; exit 1; }

[[ -x "$HOST_BIN" ]] || fail "ascii-wallpaper-host binary not found. Build or install first."
[[ -f "$VIDEO_PATH" ]] || fail "Video asset not found at $VIDEO_PATH."

log "Using host binary: $HOST_BIN"

log "1/4 Checking --help..."
"$HOST_BIN" --help >/dev/null

log "2/4 Checking unsupported backend rejection..."
if "$HOST_BIN" --backend non-existent-backend >/dev/null 2>&1; then
    fail "Expected non-zero exit for unsupported backend."
fi

log "3/4 Checking missing/invalid video rejection..."
if "$HOST_BIN" --video "$PROJECT_DIR/README.md" >/dev/null 2>&1; then
    fail "Expected non-zero exit for non-video file."
fi

log "4/4 Running standalone window smoke test (1.5s)..."
ERR_LOG="$(mktemp)"
trap 'rm -f "$ERR_LOG"' EXIT
"$HOST_BIN" --backend window --video "$VIDEO_PATH" --width 960 --height 540 --quit-after 1500 2>"$ERR_LOG"
if grep -qiE "QML warning|ERROR:|qt\.qml\.|ShaderEffect" "$ERR_LOG"; then
    cat "$ERR_LOG" >&2
    fail "Detected QML/shader error during standalone host run."
fi

log "All standalone host smoke tests passed."
