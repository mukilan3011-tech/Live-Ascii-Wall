#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
PLUGIN_ID="org.ascii.wallpaper"
STATE_FILE="${HOME}/.local/state/ascii-wallpaper/previous-wallpaper.json"
VIDEO_PATH="$PROJECT_DIR/assets/Samurai_ascii.mp4"
SETTINGS_QML="${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}/contents/ui/SettingsWindow.qml"

fail() { printf '[run] ERROR: %s\n' "$*" >&2; exit 1; }

if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "/run/user/$(id -u)/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
fi

if ! kpackagetool6 --type Plasma/Wallpaper --show "$PLUGIN_ID" >/dev/null 2>&1; then
    fail "Wallpaper plugin '$PLUGIN_ID' is not installed. Run ./scripts/install.sh first."
fi

[[ -f "${HOME}/.local/lib/qt6/qml/org/ascii/wallpaper/libasciiwallpaperpluginplugin.so" ]] || \
    fail "QML plugin not installed. Run ./scripts/install.sh first."

if [[ "${1:-}" == "--settings" || "${1:-}" == "--gui" ]]; then
    [[ -f "$SETTINGS_QML" ]] || SETTINGS_QML="$PROJECT_DIR/wallpaper/contents/ui/SettingsWindow.qml"
    QML_BIN=""
    for candidate in /usr/lib/qt6/bin/qml /usr/bin/qml6 /usr/bin/qml; do
        if [[ -x "$candidate" ]]; then
            QML_BIN="$candidate"
            break
        fi
    done
    [[ -n "$QML_BIN" ]] || fail "Qt6 'qml' runner not found."
    export QML2_IMPORT_PATH="${HOME}/.local/lib/qt6/qml:${QML2_IMPORT_PATH:-}"
    export QML_IMPORT_PATH="${HOME}/.local/lib/qt6/qml:${QML_IMPORT_PATH:-}"
    exec "$QML_BIN" "$SETTINGS_QML"
fi

# Backup current wallpaper (preserves original backup if org.ascii.luffy is already active)
python3 "$SCRIPT_DIR/plasma-wallpaper.py" backup --state-file "$STATE_FILE"

# Pass --restart and any user tuning flags through to plasma-wallpaper.py activate
HAS_VIDEO_ARG=0
for arg in "$@"; do
    if [[ "$arg" == "--video-path" || "$arg" == --video-path=* ]]; then
        HAS_VIDEO_ARG=1
    fi
done

HAS_SAVED_VIDEO=0
CONFIG_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/ascii-wallpaper/config.json"
if [[ -f "$CONFIG_FILE" ]]; then
    if python3 -c 'import json, sys; d = json.load(open(sys.argv[1], encoding="utf-8")); sys.exit(0 if isinstance(d, dict) and str(d.get("VideoPath") or "").strip() else 1)' "$CONFIG_FILE" 2>/dev/null; then
        HAS_SAVED_VIDEO=1
    fi
fi

if [[ "$HAS_VIDEO_ARG" -eq 0 && "$HAS_SAVED_VIDEO" -eq 0 ]]; then
    python3 "$SCRIPT_DIR/plasma-wallpaper.py" activate --restart --video-path "$VIDEO_PATH" "$@"
else
    python3 "$SCRIPT_DIR/plasma-wallpaper.py" activate --restart "$@"
fi
