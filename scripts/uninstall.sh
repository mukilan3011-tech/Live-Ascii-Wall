#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
PLUGIN_ID="org.ascii.luffy"
QML_INSTALL_DIR="${HOME}/.local/lib/qt6/qml/org/ascii/luffy"
DATA_DIR="${HOME}/.local/share/ascii-wallpaper"
CACHE_DIR="${HOME}/.cache/ascii-wallpaper"
STATE_DIR="${HOME}/.local/state/ascii-wallpaper"
STATE_FILE="${STATE_DIR}/previous-wallpaper.json"

log() { printf '[uninstall] %s\n' "$*"; }

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    printf '[uninstall] ERROR: Do not run uninstall.sh as root or with sudo.\n' >&2
    exit 1
fi

if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "/run/user/$(id -u)/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
fi

# 1. Restore previous wallpaper before removing plugin if org.ascii.luffy is currently active
if command -v qdbus6 >/dev/null 2>&1 && pgrep -x plasmashell >/dev/null 2>&1; then
    CURRENT_STATUS="$(python3 "$SCRIPT_DIR/plasma-wallpaper.py" status 2>/dev/null || true)"
    if [[ "$CURRENT_STATUS" == *"$PLUGIN_ID"* ]]; then
        if [[ -f "$STATE_FILE" ]]; then
            log "Restoring previous wallpaper before removing plugin..."
            python3 "$SCRIPT_DIR/plasma-wallpaper.py" restore --state-file "$STATE_FILE"
        else
            log "Switching active desktop back to org.kde.image before removing plugin..."
            qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript \
                'for (var d of desktops()) { if (d.wallpaperPlugin === "org.ascii.luffy") d.wallpaperPlugin = "org.kde.image"; }' >/dev/null
        fi
    fi
fi

# 2. Remove Plasma wallpaper package (user-local only)
if kpackagetool6 --type Plasma/Wallpaper --show "$PLUGIN_ID" >/dev/null 2>&1; then
    log "Removing Plasma wallpaper plugin '$PLUGIN_ID'..."
    kpackagetool6 --type Plasma/Wallpaper --remove "$PLUGIN_ID"
fi

# 3. Remove only the user-local QML module
if [[ -d "$QML_INSTALL_DIR" ]]; then
    log "Removing $QML_INSTALL_DIR..."
    rm -rf "$QML_INSTALL_DIR"
    rmdir --ignore-fail-on-non-empty "${HOME}/.local/lib/qt6/qml/org/ascii" "${HOME}/.local/lib/qt6/qml/org" 2>/dev/null || true
fi


log "Uninstall complete. Unrelated KDE configs and existing wallpapers were not modified."
