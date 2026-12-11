#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
BUILD_DIR="$PROJECT_DIR/build"
PLUGIN_ID="org.ascii.luffy"
QML_INSTALL_DIR="${HOME}/.local/lib/qt6/qml/org/ascii/luffy"
DATA_DIR="${HOME}/.local/share/ascii-wallpaper"
STATE_FILE="${HOME}/.local/state/ascii-wallpaper/previous-wallpaper.json"

log()  { printf '[install] %s\n' "$*"; }
fail() { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    fail "Do not run install.sh as root or with sudo. Plugin installation is user-local only."
fi

# 1. Verify Arch Linux
if [[ ! -r /etc/os-release ]]; then
    fail "Cannot read /etc/os-release."
fi
# shellcheck disable=SC1091
source /etc/os-release
if [[ "${ID:-}" != "arch" && "${ID_LIKE:-}" != *"arch"* ]]; then
    fail "This installer targets Arch Linux (detected ID='${ID:-unknown}')."
fi
log "Verified Arch Linux (${PRETTY_NAME:-Arch Linux})."

# 2. Verify KDE Plasma 6
if [[ "${KDE_SESSION_VERSION:-}" != "6" ]] && ! pgrep -x plasmashell >/dev/null 2>&1; then
    fail "KDE Plasma 6 session not detected."
fi
for bin in kpackagetool6 qdbus6 cmake ninja g++ ffmpeg python3; do
    command -v "$bin" >/dev/null 2>&1 || fail "Required command '$bin' not found. Install it via pacman first."
done

QSB_BIN=""
QSB_CANDIDATES=(
    /usr/lib/qt6/bin/qsb
    /usr/lib/qt6/libexec/qsb
    /usr/lib64/qt6/bin/qsb
    /usr/lib/x86_64-linux-gnu/qt6/bin/qsb
    /usr/lib/x86_64-linux-gnu/qt6/libexec/qsb
    /usr/bin/qsb
)
if command -v qtpaths6 >/dev/null 2>&1; then
    QT_BINS="$(qtpaths6 --query QT_HOST_BINS 2>/dev/null || true)"
    QT_LIBEXECS="$(qtpaths6 --query QT_HOST_LIBEXECS 2>/dev/null || true)"
    [[ -n "$QT_BINS" ]] && QSB_CANDIDATES=("${QT_BINS}/qsb" "${QSB_CANDIDATES[@]}")
    [[ -n "$QT_LIBEXECS" ]] && QSB_CANDIDATES=("${QT_LIBEXECS}/qsb" "${QSB_CANDIDATES[@]}")
fi
for candidate in "${QSB_CANDIDATES[@]}"; do
    if [[ -x "$candidate" ]]; then
        QSB_BIN="$candidate"
        break
    fi
done
[[ -n "$QSB_BIN" ]] || fail "Qt6 ShaderTools 'qsb' not found (install qt6-shadertools)."

if [[ ! -d /usr/lib/qt6/qml/QtMultimedia ]]; then
    fail "Qt6 Multimedia QML module not found (install qt6-multimedia and qt6-multimedia-ffmpeg)."
fi
log "Verified KDE Plasma 6 and required build/runtime dependencies."
log "[1/7] System and dependency checks complete."

# 3. Verify assets
VIDEO_PATH="$PROJECT_DIR/assets/luffy-h264.mp4"
[[ -f "$VIDEO_PATH" ]] || fail "Missing video asset: $VIDEO_PATH"

if [[ ! -f "$PROJECT_DIR/assets/reference.png" && -f "$PROJECT_DIR/assets/ascii-frame.png" ]]; then
    cp -n "$PROJECT_DIR/assets/ascii-frame.png" "$PROJECT_DIR/assets/reference.png"
fi

# 4. Ensure DBus session bus address is available
if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "/run/user/$(id -u)/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
fi

# 5. Track whether plasmashell already mapped an older version of our C++ QML plugin
NEED_PLASMA_RELOAD=0
PLASMA_PID="$(pgrep -x plasmashell | head -n1 || true)"
if [[ -n "$PLASMA_PID" ]]; then
    if grep -q "libasciiluffyplugin" "/proc/${PLASMA_PID}/maps" 2>/dev/null; then
        NEED_PLASMA_RELOAD=1
    fi

    if ! tr '\0' '\n' < "/proc/${PLASMA_PID}/environ" 2>/dev/null |
        grep -Fq "QML_IMPORT_PATH=${HOME}/.local/lib/qt6/qml"; then
        NEED_PLASMA_RELOAD=1
    fi

    if ! tr '\0' '\n' < "/proc/${PLASMA_PID}/environ" 2>/dev/null |
        grep -Fq "QML2_IMPORT_PATH=${HOME}/.local/lib/qt6/qml"; then
        NEED_PLASMA_RELOAD=1
    fi
fi

# 6. Build C++ QML plugin, shader bundle (.qsb), and verification tool
log "[2/7] Building C++ QML plugin and GPU shader..."
cmake -S "$PROJECT_DIR/src" -B "$BUILD_DIR" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DQML_USER_INSTALL_DIR="${HOME}/.local/lib/qt6/qml"
cmake --build "$BUILD_DIR"

# 7. Install user-local QML plugin (no sudo)
log "[3/7] Installing QML module..."
cmake --install "$BUILD_DIR"

# 8. Configure QML import paths for future KDE Plasma sessions
log "Configuring KDE Plasma QML import paths..."

PLASMA_ENV_DIR="${HOME}/.config/plasma-workspace/env"
PLASMA_ENV_FILE="${PLASMA_ENV_DIR}/ascii-wallpaper.sh"

mkdir -p "$PLASMA_ENV_DIR"
touch "$PLASMA_ENV_FILE"

add_env_line() {
    local line="$1"
    grep -Fqx "$line" "$PLASMA_ENV_FILE" || printf '%s\n' "$line" >> "$PLASMA_ENV_FILE"
}

add_env_line '# Managed by ASCII-Wallpaper installer'
add_env_line 'export QML_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"'
add_env_line 'export QML2_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"'

chmod +x "$PLASMA_ENV_FILE"

grep -Fq 'QML_IMPORT_PATH=' "$PLASMA_ENV_FILE" || fail "QML import path configuration missing."
grep -Fq 'QML2_IMPORT_PATH=' "$PLASMA_ENV_FILE" || fail "QML2 import path configuration missing."

log "KDE Plasma QML environment configured."

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user set-environment \
        "QML_IMPORT_PATH=${HOME}/.local/lib/qt6/qml" \
        "QML2_IMPORT_PATH=${HOME}/.local/lib/qt6/qml" ||
        fail "Could not update the systemd user environment."
fi

# 9. Link default video cleanly into user data dir (no duplicate 37MB copy)
mkdir -p "$DATA_DIR"
if [[ ! -e "$DATA_DIR/luffy-h264.mp4" || -L "$DATA_DIR/luffy-h264.mp4" ]]; then
    ln -sfn "$VIDEO_PATH" "$DATA_DIR/luffy-h264.mp4"
fi

# 10. Install or upgrade Plasma/Wallpaper KPackage for current user only
log "[4/7] Installing Plasma 6 wallpaper plugin '$PLUGIN_ID'..."
if kpackagetool6 --type Plasma/Wallpaper --show "$PLUGIN_ID" >/dev/null 2>&1; then
    kpackagetool6 --type Plasma/Wallpaper --upgrade "$PROJECT_DIR/wallpaper"
else
    kpackagetool6 --type Plasma/Wallpaper --install "$PROJECT_DIR/wallpaper"
fi

# 10. Verify installation files and offline render test
log "[5/7] Verifying installed files and GPU shader..."
[[ -f "${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}/metadata.json" ]] || fail "Wallpaper metadata.json missing after install."
[[ -f "${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}/contents/shaders/ascii.frag.qsb" ]] || fail "Compiled shader ascii.frag.qsb missing after install."
[[ -f "${QML_INSTALL_DIR}/qmldir" ]] || fail "QML module qmldir missing after install."
[[ -f "${QML_INSTALL_DIR}/libasciiluffypluginplugin.so" ]] || fail "QML plugin shared library missing after install."
[[ -x "${HOME}/.local/bin/ascii-wallpaper-host" ]] || fail "Standalone host binary missing after install."

kpackagetool6 --type Plasma/Wallpaper --list | grep -q "$PLUGIN_ID" || fail "kpackagetool6 did not list $PLUGIN_ID."

"$BUILD_DIR/ascii-render-check" >/dev/null
log "Verified glyph atlas generator and compiled shader."

# 11. Backup existing wallpaper configuration before modifying active wallpaper
log "[6/7] Backing up the existing desktop wallpaper..."
python3 "$SCRIPT_DIR/plasma-wallpaper.py" backup --state-file "$STATE_FILE"

# Reload Plasma when its current process lacks the required QML environment
if [[ "$NEED_PLASMA_RELOAD" -eq 1 ]]; then
    command -v systemctl >/dev/null 2>&1 ||
        fail "Plasma needs reloading, but systemctl is unavailable."

    log "Reloading Plasma to apply the QML environment..."
    systemctl --user restart plasma-plasmashell.service ||
        fail "Could not restart Plasma."

    PLASMA_READY=0
    for _ in $(seq 1 40); do
        PLASMA_PID="$(pgrep -x plasmashell | head -n1 || true)"

        if [[ -n "$PLASMA_PID" ]] &&
           tr '\\0' '\\n' < "/proc/${PLASMA_PID}/environ" 2>/dev/null |
           grep -Fq "QML_IMPORT_PATH=${HOME}/.local/lib/qt6/qml" &&
           tr '\\0' '\\n' < "/proc/${PLASMA_PID}/environ" 2>/dev/null |
           grep -Fq "QML2_IMPORT_PATH=${HOME}/.local/lib/qt6/qml"; then
            PLASMA_READY=1
            break
        fi

        sleep 0.5
    done

    [[ "$PLASMA_READY" -eq 1 ]] ||
        fail "Plasma restarted but did not inherit the required QML import paths. Wallpaper was not activated."
fi

# 12. Activate ASCII wallpaper on all current desktop screens and verify
log "[7/7] Activating Luffy ASCII wallpaper on all screens..."
python3 "$SCRIPT_DIR/plasma-wallpaper.py" activate --video-path "$VIDEO_PATH"

printf '\n'
printf '\033[1;32m  ✓ ASCII LIVE WALLPAPER INSTALLED SUCCESSFULLY!\033[0m\n'
printf '\033[1;36m  Your Luffy wallpaper is now active on KDE Plasma.\033[0m\n'
printf '\n'
printf '  Get started: ascii-wallpaper help\n\n'
