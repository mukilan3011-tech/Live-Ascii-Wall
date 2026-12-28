#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
BUILD_DIR="$PROJECT_DIR/build"
PLUGIN_ID="org.ascii.wallpaper"
LEGACY_PLUGIN_ID="org.ascii.luffy"
PLASMA_PKG_DIR="${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}"
QML_INSTALL_DIR="${HOME}/.local/lib/qt6/qml/org/ascii/wallpaper"
LEGACY_QML_INSTALL_DIR="${HOME}/.local/lib/qt6/qml/org/ascii/luffy"
DATA_DIR="${HOME}/.local/share/ascii-wallpaper"
STATE_DIR="${HOME}/.local/state/ascii-wallpaper"
STATE_FILE="${STATE_DIR}/previous-wallpaper.json"
PLASMA_ENV_DIR="${HOME}/.config/plasma-workspace/env"
PLASMA_ENV_FILE="${PLASMA_ENV_DIR}/ascii-wallpaper.sh"

log()  { printf '[install] %s\n' "$*"; }
warn() { printf '[install] WARNING: %s\n' "$*" >&2; }
fail() { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

INSTALL_COMPLETE=0
MUTATIONS_STARTED=0
ROLLBACK_DONE=0
ROLLBACK_TMP=""
CREATED_HOST_BIN=0
PREEXIST_HOST_BIN=0
CREATED_CLI_LINK=0
INSTALL_DESKTOP=""
INSTALL_DESKTOP_LABEL="KDE Plasma 6"
CREATED_QML_INSTALL_DIR=0
PREEXIST_QML_INSTALL_DIR=0
CREATED_PLASMA_ENV_FILE=0
PREEXIST_PLASMA_ENV_FILE=0
SYSTEMD_ENV_UPDATED=0
PLASMA_RELOAD_ATTEMPTED=0
PREEXIST_SYSTEMD_QML_IMPORT=0
PREEXIST_SYSTEMD_QML2_IMPORT=0
PREV_QML_IMPORT=""
PREV_QML2_IMPORT=""
CREATED_VIDEO_LINK=0
PREEXIST_KPKG=0
CREATED_KPKG=0
KPKG_UPGRADED=0
PREEXIST_PLASMA_PKG_DIR=0
PREEXIST_MANIFEST=0
CREATED_MANIFEST=0
PREEXIST_STATE_FILE=0
CREATED_STATE_FILE=0
ACTIVATION_ATTEMPTED=0
DECLARE_CREATED_DIRS=()

track_missing_dirs() {
    local d
    for d in "$@"; do
        if [[ ! -e "$d" && ! -L "$d" ]]; then
            DECLARE_CREATED_DIRS+=("$d")
        fi
    done
}

rollback_install() {
    if [[ "$INSTALL_COMPLETE" -eq 1 || "$ROLLBACK_DONE" -eq 1 ]]; then
        return 0
    fi
    ROLLBACK_DONE=1

    if [[ "$MUTATIONS_STARTED" -eq 0 ]]; then
        return 0
    fi

    set +e
    local rollback_errors=0
    local host_bin="${HOME}/.local/bin/ascii-wallpaper-host"
    local cli_link="${HOME}/.local/bin/ascii-wallpaper"
    local manifest_file="${STATE_DIR}/install-manifest.json"
    local video_link="${DATA_DIR}/Samurai_ascii.mp4"

    warn "Installation failed; rolling back changes made during this run..."

    if [[ "$ACTIVATION_ATTEMPTED" -eq 1 && -f "$STATE_FILE" ]]; then
        python3 "$SCRIPT_DIR/plasma-wallpaper.py" restore --state-file "$STATE_FILE" >/dev/null 2>&1 || {
            warn "Rollback: could not restore previous Plasma wallpaper automatically."
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$PREEXIST_STATE_FILE" -eq 1 && -n "$ROLLBACK_TMP" && -f "$ROLLBACK_TMP/state_file.bak" ]]; then
        cp -a "$ROLLBACK_TMP/state_file.bak" "$STATE_FILE" || {
            warn "Rollback: failed to restore $STATE_FILE"
            rollback_errors=$((rollback_errors + 1))
        }
    elif [[ "$CREATED_STATE_FILE" -eq 1 ]]; then
        rm -f -- "$STATE_FILE" || {
            warn "Rollback: failed to remove $STATE_FILE"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$SYSTEMD_ENV_UPDATED" -eq 1 ]] && command -v systemctl >/dev/null 2>&1; then
        if [[ "$PREEXIST_SYSTEMD_QML_IMPORT" -eq 1 ]]; then
            systemctl --user set-environment "QML_IMPORT_PATH=${PREV_QML_IMPORT}" >/dev/null 2>&1 || {
                warn "Rollback: failed to restore QML_IMPORT_PATH in systemd user environment."
                rollback_errors=$((rollback_errors + 1))
            }
        else
            systemctl --user unset-environment QML_IMPORT_PATH >/dev/null 2>&1 || {
                warn "Rollback: failed to unset QML_IMPORT_PATH in systemd user environment."
                rollback_errors=$((rollback_errors + 1))
            }
        fi
        if [[ "$PREEXIST_SYSTEMD_QML2_IMPORT" -eq 1 ]]; then
            systemctl --user set-environment "QML2_IMPORT_PATH=${PREV_QML2_IMPORT}" >/dev/null 2>&1 || {
                warn "Rollback: failed to restore QML2_IMPORT_PATH in systemd user environment."
                rollback_errors=$((rollback_errors + 1))
            }
        else
            systemctl --user unset-environment QML2_IMPORT_PATH >/dev/null 2>&1 || {
                warn "Rollback: failed to unset QML2_IMPORT_PATH in systemd user environment."
                rollback_errors=$((rollback_errors + 1))
            }
        fi
    fi

    if [[ "$PREEXIST_PLASMA_ENV_FILE" -eq 1 && -n "$ROLLBACK_TMP" && -f "$ROLLBACK_TMP/plasma_env.bak" ]]; then
        cp -a "$ROLLBACK_TMP/plasma_env.bak" "$PLASMA_ENV_FILE" || {
            warn "Rollback: failed to restore $PLASMA_ENV_FILE"
            rollback_errors=$((rollback_errors + 1))
        }
    elif [[ "$CREATED_PLASMA_ENV_FILE" -eq 1 ]]; then
        rm -f -- "$PLASMA_ENV_FILE" || {
            warn "Rollback: failed to remove $PLASMA_ENV_FILE"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$CREATED_VIDEO_LINK" -eq 1 && -L "$video_link" ]]; then
        rm -f -- "$video_link" || {
            warn "Rollback: failed to remove $video_link"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$PREEXIST_MANIFEST" -eq 1 && -n "$ROLLBACK_TMP" && -f "$ROLLBACK_TMP/manifest.bak" ]]; then
        cp -a "$ROLLBACK_TMP/manifest.bak" "$manifest_file" || {
            warn "Rollback: failed to restore $manifest_file"
            rollback_errors=$((rollback_errors + 1))
        }
    elif [[ "$CREATED_MANIFEST" -eq 1 ]]; then
        rm -f -- "$manifest_file" || {
            warn "Rollback: failed to remove $manifest_file"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$CREATED_KPKG" -eq 1 ]]; then
        if command -v kpackagetool6 >/dev/null 2>&1; then
            kpackagetool6 --type Plasma/Wallpaper --remove "$PLUGIN_ID" >/dev/null 2>&1 || true
        fi
        if [[ "$PREEXIST_PLASMA_PKG_DIR" -eq 1 && -n "$ROLLBACK_TMP" && -d "$ROLLBACK_TMP/plasma_pkg.bak" ]]; then
            rm -rf -- "$PLASMA_PKG_DIR"
            cp -a "$ROLLBACK_TMP/plasma_pkg.bak" "$PLASMA_PKG_DIR" || {
                warn "Rollback: failed to restore $PLASMA_PKG_DIR"
                rollback_errors=$((rollback_errors + 1))
            }
        fi
    elif [[ "$KPKG_UPGRADED" -eq 1 && "$PREEXIST_PLASMA_PKG_DIR" -eq 1 && -n "$ROLLBACK_TMP" && -d "$ROLLBACK_TMP/plasma_pkg.bak" ]]; then
        rm -rf -- "$PLASMA_PKG_DIR"
        cp -a "$ROLLBACK_TMP/plasma_pkg.bak" "$PLASMA_PKG_DIR" || {
            warn "Rollback: failed to restore $PLASMA_PKG_DIR"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$PREEXIST_HOST_BIN" -eq 1 && -n "$ROLLBACK_TMP" && -f "$ROLLBACK_TMP/host_bin.bak" ]]; then
        cp -a "$ROLLBACK_TMP/host_bin.bak" "$host_bin" || {
            warn "Rollback: failed to restore $host_bin"
            rollback_errors=$((rollback_errors + 1))
        }
    elif [[ "$CREATED_HOST_BIN" -eq 1 ]]; then
        rm -f -- "$host_bin" || {
            warn "Rollback: failed to remove $host_bin"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$CREATED_CLI_LINK" -eq 1 && -L "$cli_link" ]]; then
        rm -f -- "$cli_link" || {
            warn "Rollback: failed to remove $cli_link"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    if [[ "$PREEXIST_QML_INSTALL_DIR" -eq 1 && -n "$ROLLBACK_TMP" && -d "$ROLLBACK_TMP/qml_dir.bak" ]]; then
        rm -rf -- "$QML_INSTALL_DIR"
        cp -a "$ROLLBACK_TMP/qml_dir.bak" "$QML_INSTALL_DIR" || {
            warn "Rollback: failed to restore $QML_INSTALL_DIR"
            rollback_errors=$((rollback_errors + 1))
        }
    elif [[ "$CREATED_QML_INSTALL_DIR" -eq 1 ]]; then
        rm -rf -- "$QML_INSTALL_DIR" || {
            warn "Rollback: failed to remove $QML_INSTALL_DIR"
            rollback_errors=$((rollback_errors + 1))
        }
    fi

    local idx
    for (( idx=${#DECLARE_CREATED_DIRS[@]}-1; idx>=0; idx-- )); do
        local created_dir="${DECLARE_CREATED_DIRS[$idx]}"
        if [[ -d "$created_dir" && ! -L "$created_dir" ]]; then
            rmdir -- "$created_dir" 2>/dev/null || true
        fi
    done

    # Reload Plasma after restoring files/environment if this install attempted a reload.
    if [[ "$PLASMA_RELOAD_ATTEMPTED" -eq 1 ]]; then
        if command -v systemctl >/dev/null 2>&1; then
            systemctl --user restart plasma-plasmashell.service || {
                warn "Rollback: Plasma could not be restarted after restoring the previous files and environment."
                rollback_errors=$((rollback_errors + 1))
            }
        else
            warn "Rollback: systemctl is unavailable; Plasma could not reload the restored environment."
            rollback_errors=$((rollback_errors + 1))
        fi
    fi

    if [[ "$rollback_errors" -gt 0 ]]; then
        warn "Rollback completed with ${rollback_errors} warning(s); please verify user directories."
    else
        warn "Rollback complete."
    fi
}

cleanup_on_exit() {
    local rc=$?
    if [[ "$rc" -ne 0 && "$INSTALL_COMPLETE" -eq 0 ]]; then
        rollback_install
    fi
    if [[ -n "$ROLLBACK_TMP" && -d "$ROLLBACK_TMP" ]]; then
        rm -rf -- "$ROLLBACK_TMP" 2>/dev/null || true
    fi
    exit "$rc"
}

trap cleanup_on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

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
    local pid="${1:-}"
    local var_name="${2:-}"
    local target="${3:-}"
    local raw_val=""

    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
    [[ "$var_name" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || return 1

    raw_val="$(
        { tr '\0' '\n' < "/proc/${pid}/environ"; } 2>/dev/null |
            sed -n "s/^${var_name}=//p" |
            head -n1
    )" || return 1

    env_has_colon_entry "$raw_val" "$target"
}

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    fail "Do not run install.sh as root or with sudo. Plugin installation is user-local only."
fi

# 1. Verify Arch Linux (Arch Linux only for this release)
OS_RELEASE_FILE="${ASCII_WALLPAPER_OS_RELEASE:-/etc/os-release}"
if [[ ! -r "$OS_RELEASE_FILE" ]]; then
    fail "Cannot read $OS_RELEASE_FILE."
fi
# shellcheck disable=SC1090,SC1091
source "$OS_RELEASE_FILE"

DISTRO_ID="${ID:-unknown}"
DISTRO_ID="${DISTRO_ID,,}"
DISTRO_FAMILY="unsupported"
PKG_MGR=""

if [[ "$DISTRO_ID" == "arch" ]]; then
    DISTRO_FAMILY="arch"
    PKG_MGR="pacman"
else
    fail "This release supports Arch Linux only (detected ID='${ID:-unknown}', ID_LIKE='${ID_LIKE:-none}'). Install Qt 6 (Core, Gui, Quick, Qml, DBus, ShaderTools, QtMultimedia+FFmpeg), FFmpeg/libav dev headers, cmake, ninja, g++, python3, and KDE Plasma 6 tools manually if experimenting on another distribution."
fi
log "Verified ${PRETTY_NAME:-Arch Linux} (family=${DISTRO_FAMILY}, pkg_mgr=${PKG_MGR})."

# 2. Detect and verify supported desktop session (KDE Plasma 6)
DESKTOP_INFO_JSON="$(python3 "$SCRIPT_DIR/desktop_env.py" --json 2>/dev/null || true)"
[[ -n "$DESKTOP_INFO_JSON" ]] || fail "Could not detect desktop environment."
IFS=$'\t' read -r DETECTED_DESKTOP DETECTED_SESSION RAW_XDG_CURRENT RAW_XDG_SESSION <<< "$(python3 - "$DESKTOP_INFO_JSON" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
d = data.get("desktop", {})
print("\t".join([
    d.get("desktop", "unknown"),
    d.get("session_type", "unknown"),
    d.get("raw_xdg_current_desktop", ""),
    d.get("raw_xdg_session_desktop", ""),
]))
PY
)"

RAW_DESKTOP_UPPER="${RAW_XDG_CURRENT^^}:${RAW_XDG_SESSION^^}"
if [[ "${RAW_XDG_CURRENT,,}" == "unknown" || "${RAW_XDG_SESSION,,}" == "unknown" ]]; then
    fail "Unsupported or unknown desktop environment (XDG_CURRENT_DESKTOP='${RAW_XDG_CURRENT:-unset}', XDG_SESSION_DESKTOP='${RAW_XDG_SESSION:-unset}'). This release supports Arch Linux with KDE Plasma 6 only."
fi

if [[ -z "$RAW_XDG_CURRENT" && -z "$RAW_XDG_SESSION" ]]; then
    fail "Unsupported or unknown desktop environment (XDG_CURRENT_DESKTOP and XDG_SESSION_DESKTOP are unset). This release supports Arch Linux with KDE Plasma 6 only."
fi

case "$DETECTED_DESKTOP" in
    plasma6)
        if [[ ":${RAW_DESKTOP_UPPER}:" != *":KDE:"* && ":${RAW_DESKTOP_UPPER}:" != *":PLASMA:"* ]]; then
            fail "Unsupported desktop environment '${DETECTED_DESKTOP}' (XDG_CURRENT_DESKTOP='${RAW_XDG_CURRENT:-unset}', XDG_SESSION_DESKTOP='${RAW_XDG_SESSION:-unset}'). Running plasmashell alone does not override desktop detection."
        fi
        if ! pgrep -x plasmashell >/dev/null 2>&1; then
            fail "KDE Plasma is not running in this session."
        fi
        if [[ "${KDE_SESSION_VERSION:-}" != "6" ]]; then
            PLASMA_VERSION_OUTPUT="$(plasmashell --version 2>/dev/null || true)"
            if [[ ! "$PLASMA_VERSION_OUTPUT" =~ (^|[[:space:]])6\.[0-9]+ ]]; then
                fail "KDE Plasma 6 not verified (plasmashell reports: ${PLASMA_VERSION_OUTPUT:-unknown})."
            fi
        fi
        INSTALL_DESKTOP="plasma6"
        INSTALL_DESKTOP_LABEL="KDE Plasma 6"
        ;;
    *)
        fail "Unsupported desktop environment '${DETECTED_DESKTOP}' (session='${DETECTED_SESSION}'). This release supports Arch Linux with KDE Plasma 6 only."
        ;;
esac

find_qsb_bin() {
    local -a candidates=(
        /usr/lib/qt6/bin/qsb
        /usr/lib/qt6/libexec/qsb
        /usr/lib64/qt6/bin/qsb
        /usr/lib64/qt6/libexec/qsb
        /usr/lib/x86_64-linux-gnu/qt6/bin/qsb
        /usr/lib/x86_64-linux-gnu/qt6/libexec/qsb
        /usr/lib/aarch64-linux-gnu/qt6/bin/qsb
        /usr/bin/qsb
        /usr/bin/qsb-qt6
    )
    if command -v qtpaths6 >/dev/null 2>&1; then
        local qt_bins qt_libexecs
        qt_bins="$(qtpaths6 --query QT_HOST_BINS 2>/dev/null || true)"
        qt_libexecs="$(qtpaths6 --query QT_HOST_LIBEXECS 2>/dev/null || true)"
        [[ -n "$qt_bins" ]] && candidates=("${qt_bins}/qsb" "${qt_bins}/qsb-qt6" "${candidates[@]}")
        [[ -n "$qt_libexecs" ]] && candidates=("${qt_libexecs}/qsb" "${qt_libexecs}/qsb-qt6" "${candidates[@]}")
    fi
    local candidate
    for candidate in "${candidates[@]}"; do
        if [[ -x "$candidate" ]]; then
            printf '%s' "$candidate"
            return 0
        fi
    done
    return 1
}

has_qtmultimedia_qml() {
    local -a qml_candidates=(
        /usr/lib/qt6/qml
        /usr/lib64/qt6/qml
        /usr/lib/x86_64-linux-gnu/qt6/qml
        /usr/lib/aarch64-linux-gnu/qt6/qml
    )
    if command -v qtpaths6 >/dev/null 2>&1; then
        local qt_sys_qml
        qt_sys_qml="$(qtpaths6 --query QT_INSTALL_QML 2>/dev/null || true)"
        [[ -n "$qt_sys_qml" ]] && qml_candidates=("$qt_sys_qml" "${qml_candidates[@]}")
    fi
    local qml_sys_dir
    for qml_sys_dir in "${qml_candidates[@]}"; do
        if [[ -d "${qml_sys_dir}/QtMultimedia" ]]; then
            return 0
        fi
    done
    return 1
}

has_qt6_cmake_pkg() {
    local pkg_name="$1"
    local -a cmake_candidates=(
        /usr/lib/cmake
        /usr/lib64/cmake
        /usr/lib/x86_64-linux-gnu/cmake
        /usr/lib/aarch64-linux-gnu/cmake
    )
    if command -v qtpaths6 >/dev/null 2>&1; then
        local qt_libs
        qt_libs="$(qtpaths6 --query QT_INSTALL_LIBS 2>/dev/null || true)"
        [[ -n "$qt_libs" ]] && cmake_candidates=("${qt_libs}/cmake" "${cmake_candidates[@]}")
    fi
    local cmake_dir
    for cmake_dir in "${cmake_candidates[@]}"; do
        if [[ -f "${cmake_dir}/${pkg_name}/${pkg_name}Config.cmake" ]]; then
            return 0
        fi
    done
    return 1
}

map_dep_packages() {
    local dep="$1"
    case "${DISTRO_FAMILY}:${dep}" in
        arch:cmake)             printf 'cmake' ;;
        arch:ninja)             printf 'ninja' ;;
        arch:g++)               printf 'gcc' ;;
        arch:pkg-config)        printf 'pkgconf' ;;
        arch:ffmpeg|arch:libav) printf 'ffmpeg' ;;
        arch:python3)           printf 'python' ;;
        arch:kpackagetool6)     printf 'kpackage' ;;
        arch:qdbus6)            printf 'qt6-tools' ;;
        arch:qt6-base)          printf 'qt6-base' ;;
        arch:qt6-declarative)   printf 'qt6-declarative' ;;
        arch:qt6-shadertools|arch:qsb) printf 'qt6-shadertools' ;;
        arch:qtmultimedia)      printf 'qt6-multimedia qt6-multimedia-ffmpeg' ;;
        *)                      return 1 ;;
    esac
}

collect_missing_deps() {
    MISSING_DEPS=()
    local desktop_mode="${INSTALL_DESKTOP:-plasma6}"
    local -a req_bins=(cmake ninja g++ ffmpeg python3 pkg-config)
    if [[ "$desktop_mode" == "plasma6" ]]; then
        req_bins=(kpackagetool6 qdbus6 "${req_bins[@]}")
    fi
    local bin
    for bin in "${req_bins[@]}"; do
        if ! command -v "$bin" >/dev/null 2>&1; then
            MISSING_DEPS+=("$bin")
        fi
    done
    if ! has_qt6_cmake_pkg Qt6Core || ! has_qt6_cmake_pkg Qt6Gui || ! has_qt6_cmake_pkg Qt6DBus; then
        MISSING_DEPS+=("qt6-base")
    fi
    if ! has_qt6_cmake_pkg Qt6Quick || ! has_qt6_cmake_pkg Qt6Qml; then
        MISSING_DEPS+=("qt6-declarative")
    fi
    if ! has_qt6_cmake_pkg Qt6ShaderTools; then
        MISSING_DEPS+=("qt6-shadertools")
    fi
    if ! QSB_BIN="$(find_qsb_bin)"; then
        MISSING_DEPS+=("qsb")
    fi
    if ! has_qtmultimedia_qml; then
        MISSING_DEPS+=("qtmultimedia")
    fi
    if command -v pkg-config >/dev/null 2>&1; then
        if ! pkg-config --exists libavformat libavcodec libavutil >/dev/null 2>&1; then
            MISSING_DEPS+=("libav")
        fi
    fi
}

QSB_BIN=""
MISSING_DEPS=()
collect_missing_deps

if [[ "${#MISSING_DEPS[@]}" -gt 0 ]]; then
    MISSING_PKGS=()
    UNMAPPED_DEPS=()
    for dep in "${MISSING_DEPS[@]}"; do
        if mapped="$(map_dep_packages "$dep")"; then
            for pkg in $mapped; do
                local_seen=0
                for existing_pkg in "${MISSING_PKGS[@]}"; do
                    if [[ "$existing_pkg" == "$pkg" ]]; then
                        local_seen=1
                        break
                    fi
                done
                [[ "$local_seen" -eq 0 ]] && MISSING_PKGS+=("$pkg")
            done
        else
            UNMAPPED_DEPS+=("$dep")
        fi
    done

    warn "Missing dependencies: ${MISSING_DEPS[*]}"
    if [[ "${#UNMAPPED_DEPS[@]}" -gt 0 ]]; then
        fail "Could not map dependencies (${UNMAPPED_DEPS[*]}) for '${DISTRO_FAMILY}'. Please install them manually and re-run."
    fi

    if ! command -v "$PKG_MGR" >/dev/null 2>&1; then
        fail "Package manager '$PKG_MGR' is unavailable. Please install manually: ${MISSING_PKGS[*]}"
    fi

    INSTALL_CMD=(sudo pacman -S --needed "${MISSING_PKGS[@]}")

    if [[ ! -t 0 ]]; then
        fail "Missing dependencies (${MISSING_DEPS[*]}). Non-interactive session refuses automatic package installation. Run: ${INSTALL_CMD[*]}"
    fi

    printf '[install] Suggested command: %s\n' "${INSTALL_CMD[*]}" >&2
    read -r -p "[install] Install these packages now? [y/N]: " REPLY_INSTALL
    case "${REPLY_INSTALL,,}" in
        y|yes)
            "${INSTALL_CMD[@]}" || fail "Package installation failed."
            collect_missing_deps
            [[ "${#MISSING_DEPS[@]}" -eq 0 ]] || fail "Dependencies still missing after package installation: ${MISSING_DEPS[*]}"
            ;;
        *)
            fail "Package installation declined. Install the required dependencies and re-run install.sh."
            ;;
    esac
fi

log "Verified ${INSTALL_DESKTOP_LABEL} and required build/runtime dependencies."
log "[1/7] System and dependency checks complete."

# 3. Check optional local default video asset (not bundled in public source repo)
VIDEO_PATH="$PROJECT_DIR/assets/Samurai_ascii.mp4"
HAS_LOCAL_VIDEO=0
if [[ -f "$VIDEO_PATH" ]]; then
    HAS_LOCAL_VIDEO=1
    log "Samurai default video verified."
else
    log "No bundled default video in assets/; users can select any local MP4 via 'ascii-wallpaper settings'."
fi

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
    "$DATA_DIR" \
    "$STATE_DIR"
do
    assert_safe_under_home "$managed_dir"
done
for managed_file in \
    "${HOME}/.local/bin/ascii-wallpaper-host" \
    "${STATE_DIR}/install-manifest.json" \
    "$STATE_FILE"
do
    [[ ! -L "$managed_file" ]] || fail "Refusing to operate on symlinked managed file: $managed_file"
done

NEED_PLASMA_RELOAD=0
if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    for managed_dir in "$PLASMA_PKG_DIR" "$PLASMA_ENV_DIR"; do
        assert_safe_under_home "$managed_dir"
    done
    [[ ! -L "$PLASMA_ENV_FILE" ]] || fail "Refusing to operate on symlinked managed file: $PLASMA_ENV_FILE"

    # Track whether plasmashell already mapped an older version of our C++ QML plugin
    PLASMA_PID="$(pgrep -x plasmashell | head -n1 || true)"
    if [[ -n "$PLASMA_PID" ]]; then
        if grep -qE "libascii(wallpaper|luffy)plugin" "/proc/${PLASMA_PID}/maps" 2>/dev/null; then
            NEED_PLASMA_RELOAD=1
        fi

        if ! proc_env_has_qml_path "$PLASMA_PID" "QML_IMPORT_PATH" "${HOME}/.local/lib/qt6/qml"; then
            NEED_PLASMA_RELOAD=1
        fi

        if ! proc_env_has_qml_path "$PLASMA_PID" "QML2_IMPORT_PATH" "${HOME}/.local/lib/qt6/qml"; then
            NEED_PLASMA_RELOAD=1
        fi
    fi
fi

# 6. Build C++ QML plugin, shader bundle (.qsb), and verification tool
log "[2/7] Building C++ QML plugin and GPU shader..."
cmake -S "$PROJECT_DIR/src" -B "$BUILD_DIR" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DQML_USER_INSTALL_DIR="${HOME}/.local/lib/qt6/qml"
cmake --build "$BUILD_DIR"

# 7. Snapshot pre-install state and install user-local QML plugin (no sudo)
ROLLBACK_TMP="$(mktemp -d)"
MUTATIONS_STARTED=1

track_missing_dirs \
    "${HOME}/.local" \
    "${HOME}/.local/bin" \
    "${HOME}/.local/lib" \
    "${HOME}/.local/lib/qt6" \
    "${HOME}/.local/lib/qt6/qml" \
    "${HOME}/.local/lib/qt6/qml/org" \
    "${HOME}/.local/lib/qt6/qml/org/ascii" \
    "$QML_INSTALL_DIR" \
    "${HOME}/.config" \
    "${HOME}/.local/share" \
    "$DATA_DIR" \
    "${HOME}/.local/state" \
    "$STATE_DIR"

if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    track_missing_dirs \
        "${HOME}/.config/plasma-workspace" \
        "$PLASMA_ENV_DIR"
fi

if [[ -f "${HOME}/.local/bin/ascii-wallpaper-host" ]]; then
    PREEXIST_HOST_BIN=1
    cp -a "${HOME}/.local/bin/ascii-wallpaper-host" "$ROLLBACK_TMP/host_bin.bak"
else
    CREATED_HOST_BIN=1
fi

if [[ -d "$QML_INSTALL_DIR" ]]; then
    PREEXIST_QML_INSTALL_DIR=1
    cp -a "$QML_INSTALL_DIR" "$ROLLBACK_TMP/qml_dir.bak"
else
    CREATED_QML_INSTALL_DIR=1
fi

if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    if [[ -f "$PLASMA_ENV_FILE" ]]; then
        PREEXIST_PLASMA_ENV_FILE=1
        cp -a "$PLASMA_ENV_FILE" "$ROLLBACK_TMP/plasma_env.bak"
    else
        CREATED_PLASMA_ENV_FILE=1
    fi
fi

if [[ -f "${STATE_DIR}/install-manifest.json" ]]; then
    PREEXIST_MANIFEST=1
    cp -a "${STATE_DIR}/install-manifest.json" "$ROLLBACK_TMP/manifest.bak"
fi

if [[ -f "$STATE_FILE" ]]; then
    PREEXIST_STATE_FILE=1
    cp -a "$STATE_FILE" "$ROLLBACK_TMP/state_file.bak"
fi

if [[ "$INSTALL_DESKTOP" == "plasma6" && -d "$PLASMA_PKG_DIR" ]]; then
    PREEXIST_PLASMA_PKG_DIR=1
    cp -a "$PLASMA_PKG_DIR" "$ROLLBACK_TMP/plasma_pkg.bak"
fi

log "[3/7] Installing QML module and host binary..."
cmake --install "$BUILD_DIR"

CLI_LINK="${HOME}/.local/bin/ascii-wallpaper"
CLI_TARGET_REAL="$(readlink -f -- "$SCRIPT_DIR/ascii-wallpaper" 2>/dev/null || true)"
if [[ ! -e "$CLI_LINK" && ! -L "$CLI_LINK" ]]; then
    ln -s "$SCRIPT_DIR/ascii-wallpaper" "$CLI_LINK"
    CREATED_CLI_LINK=1
elif [[ -L "$CLI_LINK" ]]; then
    EXISTING_CLI_REAL="$(readlink -f -- "$CLI_LINK" 2>/dev/null || true)"
    if [[ -n "$CLI_TARGET_REAL" && -n "$EXISTING_CLI_REAL" && "$EXISTING_CLI_REAL" == "$CLI_TARGET_REAL" ]]; then
        log "Reusing verified CLI symlink: $CLI_LINK"
    else
        warn "Preserving existing symlink at $CLI_LINK (target does not match $SCRIPT_DIR/ascii-wallpaper)."
    fi
else
    warn "Preserving existing file at $CLI_LINK."
fi

SYSTEMD_ENV_UPDATED=0
HAD_QML_IMPORT=0
HAD_QML2_IMPORT=0
QML_USER_DIR="${HOME}/.local/lib/qt6/qml"

if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    # 8. Configure QML import paths for future KDE Plasma sessions (atomic update)
    log "Configuring KDE Plasma QML import paths..."

mkdir -p "$PLASMA_ENV_DIR"
[[ ! -L "$PLASMA_ENV_FILE" ]] || fail "Refusing to operate on symlinked Plasma env file: $PLASMA_ENV_FILE"
python3 - "$PLASMA_ENV_FILE" <<'PY'
import os, pathlib, stat, sys, tempfile

env_path = pathlib.Path(sys.argv[1])
managed_lines = [
    "# Managed by ASCII-Wallpaper installer",
    'export QML_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"',
    'export QML2_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"',
]

existing_text = ""
mode = 0o755
if env_path.exists():
    if env_path.is_symlink() or not env_path.is_file():
        print(f"Refusing non-regular Plasma env file: {env_path}", file=sys.stderr)
        sys.exit(1)
    existing_text = env_path.read_text(encoding="utf-8")
    mode = stat.S_IMODE(env_path.stat().st_mode) | 0o111

lines = existing_text.splitlines()
to_append = [line for line in managed_lines if line not in lines]
if env_path.exists() and not to_append:
    if stat.S_IMODE(env_path.stat().st_mode) != mode:
        os.chmod(env_path, mode)
    sys.exit(0)

out_lines = list(lines) + to_append
new_text = "\n".join(out_lines) + "\n"
fd, tmp_name = tempfile.mkstemp(prefix=f".{env_path.name}.", suffix=".tmp", dir=str(env_path.parent))
tmp_path = pathlib.Path(tmp_name)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(new_text)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(tmp_path, mode)
    os.replace(tmp_path, env_path)
except BaseException:
    try:
        tmp_path.unlink()
    except FileNotFoundError:
        pass
    raise
PY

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
    if printf '%s\n' "$SYSTEMD_ENV" | grep -q '^QML_IMPORT_PATH='; then
        PREEXIST_SYSTEMD_QML_IMPORT=1
        PREV_QML_IMPORT="$(printf '%s\n' "$SYSTEMD_ENV" | sed -n 's/^QML_IMPORT_PATH=//p' | head -n1)"
    fi
    if printf '%s\n' "$SYSTEMD_ENV" | grep -q '^QML2_IMPORT_PATH='; then
        PREEXIST_SYSTEMD_QML2_IMPORT=1
        PREV_QML2_IMPORT="$(printf '%s\n' "$SYSTEMD_ENV" | sed -n 's/^QML2_IMPORT_PATH=//p' | head -n1)"
    fi
    EXISTING_QML_IMPORT="$PREV_QML_IMPORT"
    EXISTING_QML2_IMPORT="$PREV_QML2_IMPORT"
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
fi

# 9. Link local default video into user data dir if present (never overwrite user files or unrelated symlinks)
mkdir -p "$DATA_DIR"
LEGACY_VIDEO_LINK="$DATA_DIR/luffy-h264.mp4"
if [[ -L "$LEGACY_VIDEO_LINK" ]]; then
    LEGACY_REAL="$(readlink -f -- "$LEGACY_VIDEO_LINK" 2>/dev/null || true)"
    if [[ "$LEGACY_REAL" == "$PROJECT_DIR/assets/luffy-h264.mp4" ]]; then
        rm -f -- "$LEGACY_VIDEO_LINK" || true
    fi
fi
VIDEO_LINK="$DATA_DIR/Samurai_ascii.mp4"
if [[ "$HAS_LOCAL_VIDEO" -eq 1 ]]; then
    VIDEO_REAL="$(readlink -f -- "$VIDEO_PATH" 2>/dev/null || true)"
    if [[ ! -e "$VIDEO_LINK" && ! -L "$VIDEO_LINK" ]]; then
        ln -s "$VIDEO_PATH" "$VIDEO_LINK"
        CREATED_VIDEO_LINK=1
    elif [[ -L "$VIDEO_LINK" ]]; then
        EXISTING_VIDEO_REAL="$(readlink -f -- "$VIDEO_LINK" 2>/dev/null || true)"
        if [[ -n "$VIDEO_REAL" && -n "$EXISTING_VIDEO_REAL" && "$EXISTING_VIDEO_REAL" == "$VIDEO_REAL" ]]; then
            log "Reusing verified default video symlink: $VIDEO_LINK"
        else
            warn "Preserving existing user symlink at $VIDEO_LINK (target does not match bundled video $VIDEO_PATH)."
        fi
    else
        warn "Preserving existing user file at $VIDEO_LINK."
    fi
fi

# 10. Install or upgrade Plasma/Wallpaper KPackage for current user only (KDE Plasma 6)
if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    log "[4/7] Installing ASCII Wallpaper Plasma 6 plugin..."
    if kpackagetool6 --type Plasma/Wallpaper --show "$PLUGIN_ID" >/dev/null 2>&1; then
        PREEXIST_KPKG=1
        KPKG_UPGRADED=1
        kpackagetool6 --type Plasma/Wallpaper --upgrade "$PROJECT_DIR/wallpaper"
    else
        if [[ -d "$PLASMA_PKG_DIR" && ! -L "$PLASMA_PKG_DIR" ]]; then
            # Recover cleanly from a previously interrupted installation that left a partial plugin dir
            if [[ ! -e "$PLASMA_PKG_DIR/metadata.json" ]] || grep -Fq "\"Id\": \"${PLUGIN_ID}\"" "$PLASMA_PKG_DIR/metadata.json" 2>/dev/null || grep -Fq "\"Id\":\"${PLUGIN_ID}\"" "$PLASMA_PKG_DIR/metadata.json" 2>/dev/null; then
                warn "Recovering from incomplete prior package directory at $PLASMA_PKG_DIR..."
                rm -rf -- "$PLASMA_PKG_DIR"
            else
                fail "Existing directory at $PLASMA_PKG_DIR is not recognized as $PLUGIN_ID; refusing to overwrite."
            fi
        fi
        CREATED_KPKG=1
        kpackagetool6 --type Plasma/Wallpaper --install "$PROJECT_DIR/wallpaper"
    fi
else
    log "[4/7] Skipping Plasma 6 wallpaper plugin installation (desktop=${INSTALL_DESKTOP})."
fi

# 10. Verify installation files and offline render test
log "[5/7] Verifying installed files and GPU shader..."
if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    [[ -f "${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}/metadata.json" ]] || fail "Wallpaper metadata.json missing after install."
    [[ -f "${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}/contents/shaders/ascii.frag.qsb" ]] || fail "Compiled shader ascii.frag.qsb missing after install."
fi
[[ -f "${QML_INSTALL_DIR}/qmldir" ]] || fail "QML module qmldir missing after install."
[[ -f "${QML_INSTALL_DIR}/libasciiwallpaperpluginplugin.so" ]] || fail "QML plugin shared library missing after install."
[[ -x "${HOME}/.local/bin/ascii-wallpaper-host" ]] || fail "Standalone host binary missing after install."

# Record ownership manifest (checksum + systemd env provenance) for safe uninstall verification
mkdir -p "$STATE_DIR"
python3 - "${STATE_DIR}/install-manifest.json" "${HOME}/.local/bin/ascii-wallpaper-host" "$QML_USER_DIR" "$SYSTEMD_ENV_UPDATED" "$HAD_QML_IMPORT" "$HAD_QML2_IMPORT" <<'PY'
import datetime, hashlib, json, os, pathlib, sys, tempfile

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
manifest_path.parent.mkdir(parents=True, exist_ok=True)
fd, tmp_name = tempfile.mkstemp(
    prefix=f".{manifest_path.name}.",
    suffix=".tmp",
    dir=str(manifest_path.parent),
)
tmp_path = pathlib.Path(tmp_name)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp_path, manifest_path)
except BaseException:
    try:
        tmp_path.unlink()
    except FileNotFoundError:
        pass
    raise
PY
[[ "$PREEXIST_MANIFEST" -eq 0 ]] && CREATED_MANIFEST=1 || true

if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    kpackagetool6 --type Plasma/Wallpaper --list | grep -q "$PLUGIN_ID" || fail "kpackagetool6 did not list $PLUGIN_ID."
fi

"$BUILD_DIR/ascii-render-check" >/dev/null
log "Verified glyph atlas generator and compiled shader."

if [[ "$INSTALL_DESKTOP" == "plasma6" ]]; then
    # 11. Backup existing wallpaper configuration before modifying active wallpaper
    log "[6/7] Backing up the existing desktop wallpaper..."
    python3 "$SCRIPT_DIR/plasma-wallpaper.py" backup --state-file "$STATE_FILE"
    if [[ "$PREEXIST_STATE_FILE" -eq 0 && -f "$STATE_FILE" ]]; then
        CREATED_STATE_FILE=1
    fi

    # Reload Plasma when its current process lacks the required QML environment
    if [[ "$NEED_PLASMA_RELOAD" -eq 1 ]]; then
        command -v systemctl >/dev/null 2>&1 ||
            fail "Plasma needs reloading, but systemctl is unavailable."

        log "Reloading Plasma to apply the QML environment..."
        PLASMA_RELOAD_ATTEMPTED=1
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
    log "[7/7] Activating ASCII Wallpaper on all screens..."
    ACTIVATION_ATTEMPTED=1
    if [[ "$HAS_LOCAL_VIDEO" -eq 1 ]]; then
        python3 "$SCRIPT_DIR/plasma-wallpaper.py" activate --video-path "$VIDEO_PATH"
    else
        python3 "$SCRIPT_DIR/plasma-wallpaper.py" activate
    fi

    # Safely remove obsolete legacy org.ascii.luffy package/QML files only AFTER new plugin is verified active
    if kpackagetool6 --type Plasma/Wallpaper --show "$LEGACY_PLUGIN_ID" >/dev/null 2>&1; then
        log "Removing legacy Plasma package '$LEGACY_PLUGIN_ID' after migration..."
        kpackagetool6 --type Plasma/Wallpaper --remove "$LEGACY_PLUGIN_ID" >/dev/null 2>&1 ||
            warn "Could not remove legacy Plasma package '$LEGACY_PLUGIN_ID'; you may remove it manually."
    fi
    if [[ -d "$LEGACY_QML_INSTALL_DIR" && ! -L "$LEGACY_QML_INSTALL_DIR" ]] &&
       [[ -f "$LEGACY_QML_INSTALL_DIR/qmldir" ]] &&
       grep -Fqx "module $LEGACY_PLUGIN_ID" "$LEGACY_QML_INSTALL_DIR/qmldir" 2>/dev/null; then
        for legacy_file in \
            "$LEGACY_QML_INSTALL_DIR/qmldir" \
            "$LEGACY_QML_INSTALL_DIR/libasciiluffyplugin.so" \
            "$LEGACY_QML_INSTALL_DIR/libasciiluffypluginplugin.so" \
            "$LEGACY_QML_INSTALL_DIR/asciiluffyplugin.qmltypes"
        do
            [[ -f "$legacy_file" && ! -L "$legacy_file" ]] && rm -f -- "$legacy_file" || true
        done
        rmdir --ignore-fail-on-non-empty "$LEGACY_QML_INSTALL_DIR" 2>/dev/null || true
    fi

    # Default login autostart to disabled on fresh install (ASCII runs now; previous wallpaper returns on next login)
    if [[ ! -f "${STATE_DIR}/autostart.json" && ! -L "${STATE_DIR}/autostart.json" ]]; then
        python3 "$SCRIPT_DIR/wallpaper_ctl.py" --backend plasma6 autostart disable >/dev/null ||
            fail "Could not initialize default autostart=disabled policy."
    fi

    INSTALL_COMPLETE=1

    printf '\n'
    printf '\033[1;32m  ✓ ASCII LIVE WALLPAPER INSTALLED SUCCESSFULLY!\033[0m\n'
    printf '\033[1;36m  Your ASCII Wallpaper is now active on KDE Plasma.\033[0m\n'
    if [[ "$HAS_LOCAL_VIDEO" -eq 0 ]]; then
        printf '\n'
        printf '  First run: select your own MP4 wallpaper via:\n'
        printf '    ascii-wallpaper settings   (Wallpaper -> Browse -> Apply Changes)\n'
        printf '  or:\n'
        printf '    ascii-wallpaper start --video-path /path/to/video.mp4\n'
    fi
    printf '\n'
    printf '  Get started: ascii-wallpaper help\n\n'
fi
