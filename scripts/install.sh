#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
BUILD_DIR="$PROJECT_DIR/build"
PLUGIN_ID="org.ascii.luffy"
PLASMA_PKG_DIR="${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}"
QML_INSTALL_DIR="${HOME}/.local/lib/qt6/qml/org/ascii/luffy"
DATA_DIR="${HOME}/.local/share/ascii-wallpaper"
STATE_DIR="${HOME}/.local/state/ascii-wallpaper"
STATE_FILE="${STATE_DIR}/previous-wallpaper.json"
PLASMA_ENV_DIR="${HOME}/.config/plasma-workspace/env"
PLASMA_ENV_FILE="${PLASMA_ENV_DIR}/ascii-wallpaper.sh"

log()  { printf '[install] %s\n' "$*"; }
fail() { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

assert_safe_under_home() {
    local target="$1"
    local home_prefix="${HOME%/}"
    local home_real
    home_real="$(readlink -f -- "$home_prefix" 2>/dev/null || true)"
    [[ -n "$home_real" ]] || fail "Cannot resolve HOME directory: $HOME"

    local rel=""
    case "$target" in
        "$home_prefix") ;;
        "$home_prefix"/*) rel="${target#"$home_prefix"/}" ;;
        *) fail "Refusing path outside HOME: $target" ;;
    esac

    local cur="$home_prefix"
    local -a parts=()
    if [[ -n "$rel" ]]; then
        IFS='/' read -r -a parts <<< "$rel"
    fi
    local part
    for part in "${parts[@]}"; do
        [[ -n "$part" ]] || continue
        cur="${cur}/${part}"
        if [[ -L "$cur" ]]; then
            fail "Refusing to follow symlinked managed path: $cur"
        fi
    done

    if [[ -e "$target" ]]; then
        local resolved
        resolved="$(readlink -f -- "$target" 2>/dev/null || true)"
        case "$resolved" in
            "$home_real"|"$home_real"/*) ;;
            *) fail "Managed path resolves outside HOME ($target -> $resolved)" ;;
        esac
    fi
}

env_has_colon_entry() {
    local value="${1:-}"
    local target="$2"
    local -a entries=()
    if [[ -n "$value" ]]; then
        IFS=':' read -r -a entries <<< "$value"
    fi
    local entry
    for entry in "${entries[@]}"; do
        if [[ "$entry" == "$target" ]]; then
            return 0
        fi
    done
    return 1
}

proc_env_has_qml_path() {
    local pid="$1"
    local var_name="$2"
    local target="$3"
    local raw_val=""
    raw_val="$(tr '\0' '\n' < "/proc/${pid}/environ" 2>/dev/null | sed -n "s/^${var_name}=//p" | head -n1 || true)"
    env_has_colon_entry "$raw_val" "$target"
}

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

# 5. Validate managed directories are not symlinks escaping HOME, and check Plasma process env
for managed_dir in \
    "${HOME}/.local/bin" \
    "$QML_INSTALL_DIR" \
    "$PLASMA_PKG_DIR" \
    "$DATA_DIR" \
    "$STATE_DIR" \
    "$PLASMA_ENV_DIR"
do
    assert_safe_under_home "$managed_dir"
done
for managed_file in \
    "$PLASMA_ENV_FILE" \
    "${HOME}/.local/bin/ascii-wallpaper-host" \
    "${STATE_DIR}/install-manifest.json" \
    "$STATE_FILE"
do
    [[ ! -L "$managed_file" ]] || fail "Refusing to operate on symlinked managed file: $managed_file"
done

# Track whether plasmashell already mapped an older version of our C++ QML plugin
NEED_PLASMA_RELOAD=0
PLASMA_PID="$(pgrep -x plasmashell | head -n1 || true)"
if [[ -n "$PLASMA_PID" ]]; then
    if grep -q "libasciiluffyplugin" "/proc/${PLASMA_PID}/maps" 2>/dev/null; then
        NEED_PLASMA_RELOAD=1
    fi

    if ! proc_env_has_qml_path "$PLASMA_PID" "QML_IMPORT_PATH" "${HOME}/.local/lib/qt6/qml"; then
        NEED_PLASMA_RELOAD=1
    fi

    if ! proc_env_has_qml_path "$PLASMA_PID" "QML2_IMPORT_PATH" "${HOME}/.local/lib/qt6/qml"; then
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

merge_colon_path() {
    local target="$1"
    local existing="${2:-}"
    local result="$target"
    local entry
    local -a entries=()
    if [[ -n "$existing" ]]; then
        IFS=':' read -r -a entries <<< "$existing"
    fi
    for entry in "${entries[@]}"; do
        [[ -n "$entry" ]] || continue
        case ":$result:" in
            *":$entry:"*) ;;
            *) result="${result}:${entry}" ;;
        esac
    done
    printf '%s' "$result"
}

SYSTEMD_ENV_UPDATED=0
HAD_QML_IMPORT=0
HAD_QML2_IMPORT=0
QML_USER_DIR="${HOME}/.local/lib/qt6/qml"
if command -v systemctl >/dev/null 2>&1; then
    SYSTEMD_ENV="$(systemctl --user show-environment 2>/dev/null || true)"
    EXISTING_QML_IMPORT="$(printf '%s\n' "$SYSTEMD_ENV" | sed -n 's/^QML_IMPORT_PATH=//p' | head -n1)"
    EXISTING_QML2_IMPORT="$(printf '%s\n' "$SYSTEMD_ENV" | sed -n 's/^QML2_IMPORT_PATH=//p' | head -n1)"
    if env_has_colon_entry "$EXISTING_QML_IMPORT" "$QML_USER_DIR"; then
        HAD_QML_IMPORT=1
    fi
    if env_has_colon_entry "$EXISTING_QML2_IMPORT" "$QML_USER_DIR"; then
        HAD_QML2_IMPORT=1
    fi
    MERGED_QML_IMPORT="$(merge_colon_path "$QML_USER_DIR" "$EXISTING_QML_IMPORT")"
    MERGED_QML2_IMPORT="$(merge_colon_path "$QML_USER_DIR" "$EXISTING_QML2_IMPORT")"

    systemctl --user set-environment \
        "QML_IMPORT_PATH=${MERGED_QML_IMPORT}" \
        "QML2_IMPORT_PATH=${MERGED_QML2_IMPORT}" ||
        fail "Could not update the systemd user environment."
    SYSTEMD_ENV_UPDATED=1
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

# Record ownership manifest (checksum + systemd env provenance) for safe uninstall verification
mkdir -p "$STATE_DIR"
python3 - "${STATE_DIR}/install-manifest.json" "${HOME}/.local/bin/ascii-wallpaper-host" "$QML_USER_DIR" "$SYSTEMD_ENV_UPDATED" "$HAD_QML_IMPORT" "$HAD_QML2_IMPORT" <<'PY'
import datetime, hashlib, json, os, pathlib, sys

manifest_path = pathlib.Path(sys.argv[1])
host_bin = pathlib.Path(sys.argv[2])
qml_dir = sys.argv[3]
systemd_updated = sys.argv[4] == "1"
had_qml = sys.argv[5] == "1"
had_qml2 = sys.argv[6] == "1"
digest = hashlib.sha256(host_bin.read_bytes()).hexdigest()
payload = {
    "version": 1,
    "project": "ASCII-Wallpaper",
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "host_bin": {
        "path": str(host_bin.resolve()),
        "sha256": digest,
    },
    "systemd_env": {
        "updated": systemd_updated,
        "qml_dir": qml_dir,
        "qml_import_had_dir": had_qml,
        "qml2_import_had_dir": had_qml2,
    },
}
tmp_path = manifest_path.with_suffix(".tmp")
tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
os.replace(tmp_path, manifest_path)
PY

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
           proc_env_has_qml_path "$PLASMA_PID" "QML_IMPORT_PATH" "${HOME}/.local/lib/qt6/qml" &&
           proc_env_has_qml_path "$PLASMA_PID" "QML2_IMPORT_PATH" "${HOME}/.local/lib/qt6/qml"; then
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
