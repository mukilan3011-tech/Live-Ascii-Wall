#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
STATE_FILE="${HOME}/.local/state/ascii-wallpaper/previous-wallpaper.json"

fail() { printf '[restore] ERROR: %s\n' "$*" >&2; exit 1; }

if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "/run/user/$(id -u)/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
fi

[[ -f "$STATE_FILE" ]] || fail "Backup file not found at $STATE_FILE."

python3 "$SCRIPT_DIR/plasma-wallpaper.py" restore --state-file "$STATE_FILE"
printf '[restore] Previous wallpaper restored and verified.\n'
