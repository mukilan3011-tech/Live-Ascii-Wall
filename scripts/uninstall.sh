#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
PLUGIN_ID="org.ascii.luffy"
PLASMA_PKG_DIR="${HOME}/.local/share/plasma/wallpapers/${PLUGIN_ID}"
QML_INSTALL_DIR="${HOME}/.local/lib/qt6/qml/org/ascii/luffy"
HOST_BIN="${HOME}/.local/bin/ascii-wallpaper-host"
CLI_LINK="${HOME}/.local/bin/ascii-wallpaper"
PLASMA_ENV_DIR="${HOME}/.config/plasma-workspace/env"
PLASMA_ENV_FILE="${PLASMA_ENV_DIR}/ascii-wallpaper.sh"
APPLETS_RC="${HOME}/.config/plasma-org.kde.plasma.desktop-appletsrc"
CONFIG_DIR="${HOME}/.config/ascii-wallpaper"
CONFIG_FILE="${CONFIG_DIR}/config.json"
DATA_DIR="${HOME}/.local/share/ascii-wallpaper"
CACHE_DIR="${HOME}/.cache/ascii-wallpaper"
STATE_DIR="${HOME}/.local/state/ascii-wallpaper"
STATE_FILE="${STATE_DIR}/previous-wallpaper.json"
MANIFEST_FILE="${STATE_DIR}/install-manifest.json"
ENV_MARKER="# Managed by ASCII-Wallpaper installer"

FULL_CLEANUP=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --full-cleanup)
            FULL_CLEANUP=1
            shift
            ;;
        -h|--help)
            cat <<'EOF'
Usage: uninstall.sh [--full-cleanup]

Uninstalls ASCII Live Wallpaper user-local plugin and binaries after safely
restoring the previous KDE Plasma wallpaper and verifying live state.

By default, user configuration (~/.config/ascii-wallpaper/config.json),
video assets/data (~/.local/share/ascii-wallpaper), and previous wallpaper
backup state (~/.local/state/ascii-wallpaper/previous-wallpaper.json) are preserved.

Options:
  --full-cleanup  Also remove generated atlas cache, the project-owned
                  luffy-h264.mp4 symlink, previous-wallpaper.json backup state,
                  and unmodified default config.json (user-modified config.json
                  and unrelated files are always preserved).
EOF
            exit 0
            ;;
        *)
            printf '[uninstall] ERROR: Unknown option: %s\n' "$1" >&2
            exit 1
            ;;
    esac
done

log() { printf '[uninstall] %s\n' "$*"; }
warn() { printf '[uninstall] WARNING: %s\n' "$*" >&2; }
fail() { printf '[uninstall] ERROR: %s\n' "$*" >&2; exit 1; }

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    fail "Do not run uninstall.sh as root or with sudo."
fi

# Refuse symlinked managed directories to prevent cleanup outside their intended paths.
for managed_dir in \
    "$PLASMA_PKG_DIR" \
    "$QML_INSTALL_DIR" \
    "$DATA_DIR" \
    "$CACHE_DIR" \
    "$STATE_DIR" \
    "$CONFIG_DIR"; do
    if [[ -L "$managed_dir" ]]; then
        fail "Managed directory is a symlink ($managed_dir); refusing cleanup."
    fi
done

if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "/run/user/$(id -u)/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
fi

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
            fail "Refusing to follow symlinked managed directory: $cur"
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

# Validate all managed directories and managed non-symlink config/state files before any check or cleanup.
for managed_dir in \
    "${HOME}/.local/bin" \
    "$QML_INSTALL_DIR" \
    "$PLASMA_PKG_DIR" \
    "$DATA_DIR" \
    "$CACHE_DIR" \
    "$STATE_DIR" \
    "$CONFIG_DIR" \
    "$PLASMA_ENV_DIR" \
    "${HOME}/.config/autostart" \
    "${HOME}/.config/hypr"
do
    assert_safe_under_home "$managed_dir"
done

for managed_file in \
    "$PLASMA_ENV_FILE" \
    "$MANIFEST_FILE" \
    "$STATE_FILE" \
    "$CONFIG_FILE"
do
    [[ ! -L "$managed_file" ]] || fail "Refusing to follow symlinked managed file: $managed_file"
done

query_active_ascii_wallpapers() {
    python3 - "$SCRIPT_DIR/plasma-wallpaper.py" "$PLUGIN_ID" <<'PY'
import importlib.util, sys

script_path, plugin_id = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("_ascii_plasma_wp", script_path)
if spec is None or spec.loader is None:
    print("Unable to load plasma-wallpaper.py helper.", file=sys.stderr)
    sys.exit(2)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

try:
    desktops = mod.query_live_desktops()
except Exception as exc:
    print(f"Live Plasma query failed: {exc}", file=sys.stderr)
    sys.exit(2)

if not isinstance(desktops, list) or len(desktops) == 0:
    print("Live Plasma query returned no desktops; active wallpaper state cannot be verified.", file=sys.stderr)
    sys.exit(2)

for entry in desktops:
    if not isinstance(entry, dict) or "wallpaperPlugin" not in entry:
        print("Live Plasma query returned malformed desktop entry.", file=sys.stderr)
        sys.exit(2)

active = any(entry.get("wallpaperPlugin") == plugin_id for entry in desktops)
print("1" if active else "0")
PY
}

# 1. Fail-closed detection of installation state
KPKG_AVAILABLE=0
KPKG_INSTALLED=0
PLUGIN_INSTALLED=0

if command -v kpackagetool6 >/dev/null 2>&1; then
    KPKG_AVAILABLE=1
    if kpackagetool6 --type Plasma/Wallpaper --show "$PLUGIN_ID" >/dev/null 2>&1; then
        KPKG_INSTALLED=1
        PLUGIN_INSTALLED=1
    else
        # Verify kpackagetool6 itself can list Plasma/Wallpaper packages before assuming absence.
        if ! kpackagetool6 --type Plasma/Wallpaper --list >/dev/null 2>&1; then
            fail "Could not reliably determine Plasma wallpaper package state via kpackagetool6; aborting uninstall."
        fi
    fi
fi

if [[ -d "$PLASMA_PKG_DIR" && "$KPKG_INSTALLED" -eq 0 ]]; then
    fail "Plasma package directory exists, but kpackagetool6 did not confirm the package is installed. Preserving files and aborting uninstall; inspect the package manually."
fi

if [[ -d "$PLASMA_PKG_DIR" || -d "$QML_INSTALL_DIR" ]]; then
    PLUGIN_INSTALLED=1
fi

if [[ "$KPKG_AVAILABLE" -eq 0 && "$PLUGIN_INSTALLED" -eq 1 ]]; then
    fail "kpackagetool6 is unavailable while plugin files exist; cannot safely verify or remove Plasma package."
fi

APPLETS_PERSISTED=0
if [[ -f "$APPLETS_RC" ]] && grep -Fqx "wallpaperplugin=${PLUGIN_ID}" "$APPLETS_RC" 2>/dev/null; then
    APPLETS_PERSISTED=1
fi

PLASMA_RUNNING=0
if pgrep -x plasmashell >/dev/null 2>&1; then
    PLASMA_RUNNING=1
fi

# 2. Fail-closed active wallpaper inspection before any destructive cleanup
ACTIVE_STATE="0"
if [[ "$PLUGIN_INSTALLED" -eq 1 || "$APPLETS_PERSISTED" -eq 1 || "$PLASMA_RUNNING" -eq 1 ]]; then
    command -v qdbus6 >/dev/null 2>&1 ||
        fail "qdbus6 is unavailable while Plasma plugin or desktop state requires verification; aborting uninstall."
    if ! ACTIVE_STATE="$(query_active_ascii_wallpapers)"; then
        fail "Could not verify active Plasma desktop state via qdbus6; aborting uninstall."
    fi
elif command -v qdbus6 >/dev/null 2>&1; then
    # Plugin is already absent on disk and plasmashell is not detected; query qdbus6 if reachable,
    # allowing idempotent cleanup only when the live desktop confirms no active ASCII wallpaper.
    if ACTIVE_PROBE="$(query_active_ascii_wallpapers 2>/dev/null)"; then
        ACTIVE_STATE="$ACTIVE_PROBE"
    fi
fi

# 3. Restore previous wallpaper and independently verify restoration before touching any files
if [[ "$ACTIVE_STATE" == "1" ]]; then
    command -v qdbus6 >/dev/null 2>&1 ||
        fail "qdbus6 is required to restore and verify the previous wallpaper; aborting uninstall."

    if [[ -f "$STATE_FILE" ]]; then
        log "Restoring previous wallpaper before removing plugin..."
        if ! python3 "$SCRIPT_DIR/plasma-wallpaper.py" restore --state-file "$STATE_FILE"; then
            fail "Failed to restore previous wallpaper; aborting uninstall."
        fi
    else
        log "No saved wallpaper backup found; switching active desktop back to org.kde.image..."
        if ! qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript \
            'for (var d of desktops()) { if (d.wallpaperPlugin === "org.ascii.luffy") d.wallpaperPlugin = "org.kde.image"; }' >/dev/null; then
            fail "Failed to switch active desktop away from $PLUGIN_ID; aborting uninstall."
        fi
    fi

    log "Verifying live Plasma desktops no longer use '$PLUGIN_ID'..."
    if ! VERIFY_STATE="$(query_active_ascii_wallpapers)"; then
        fail "Post-restoration live Plasma verification query failed; aborting uninstall."
    fi
    if [[ "$VERIFY_STATE" != "0" ]]; then
        fail "Verification failed: '$PLUGIN_ID' is still active on a Plasma desktop; aborting uninstall."
    fi
fi

# 4. Remove Plasma wallpaper package (user-local only)
if [[ "$KPKG_INSTALLED" -eq 1 ]]; then
    log "Removing Plasma wallpaper plugin '$PLUGIN_ID'..."
    kpackagetool6 --type Plasma/Wallpaper --remove "$PLUGIN_ID"
fi

# 5. Remove only verified project-owned QML module files
if [[ -d "$QML_INSTALL_DIR" ]]; then
    if [[ -f "$QML_INSTALL_DIR/qmldir" ]] &&
       grep -Fqx "module $PLUGIN_ID" "$QML_INSTALL_DIR/qmldir"; then

        log "Removing verified ASCII-Wallpaper QML module files..."

        for qml_file in \
            "$QML_INSTALL_DIR/qmldir" \
            "$QML_INSTALL_DIR/libasciiluffyplugin.so" \
            "$QML_INSTALL_DIR/libasciiluffypluginplugin.so" \
            "$QML_INSTALL_DIR/asciiluffyplugin.qmltypes"
        do
            if [[ -f "$qml_file" && ! -L "$qml_file" ]]; then
                rm -f -- "$qml_file"
            elif [[ -L "$qml_file" ]]; then
                warn "Preserving unexpected symlink in QML directory: $qml_file"
            fi
        done

        if rmdir "$QML_INSTALL_DIR" 2>/dev/null; then
            log "Removed empty QML module directory."
            rmdir --ignore-fail-on-non-empty \
                "${HOME}/.local/lib/qt6/qml/org/ascii" \
                "${HOME}/.local/lib/qt6/qml/org" 2>/dev/null || true
        else
            warn "Preserving non-empty QML directory $QML_INSTALL_DIR because it contains files not owned by this project."
        fi
    else
        warn "Preserving $QML_INSTALL_DIR: missing expected ownership marker (module $PLUGIN_ID in qmldir)."
    fi
fi

# 6. Revert installer-added systemd user QML environment entries safely without destroying user paths
remove_colon_path() {
    local target="$1"
    local existing="${2:-}"
    local result=""
    local entry
    local -a entries=()
    if [[ -n "$existing" ]]; then
        IFS=':' read -r -a entries <<< "$existing"
    fi
    for entry in "${entries[@]}"; do
        [[ -n "$entry" ]] || continue
        if [[ "$entry" == "$target" ]]; then
            continue
        fi
        if [[ -z "$result" ]]; then
            result="$entry"
        else
            result="${result}:${entry}"
        fi
    done
    printf '%s' "$result"
}

revert_systemd_qml_env() {
    [[ -f "$MANIFEST_FILE" && ! -L "$MANIFEST_FILE" ]] || return 0
    command -v systemctl >/dev/null 2>&1 || return 0

    local meta=""
    local err_msg=""
    meta="$(python3 - "$MANIFEST_FILE" "${HOME}/.local/lib/qt6/qml" <<'PY' 2>&1
import json, pathlib, sys

manifest_path = pathlib.Path(sys.argv[1])
expected_qml_dir = pathlib.Path(sys.argv[2])
if not manifest_path.is_file() or manifest_path.is_symlink():
    sys.exit(0)

try:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
except Exception:
    print("ERR|Install manifest is malformed JSON; preserving systemd user environment.")
    sys.exit(0)

if not isinstance(data, dict):
    print("ERR|Install manifest must be a JSON object; preserving systemd user environment.")
    sys.exit(0)

if type(data.get("version")) is not int or data.get("version") != 1:
    print("ERR|Unsupported or missing install manifest version; preserving systemd user environment.")
    sys.exit(0)

if data.get("project") != "ASCII-Wallpaper":
    print("ERR|Install manifest belongs to another project; preserving systemd user environment.")
    sys.exit(0)

if "systemd_env" not in data:
    sys.exit(0)

se = data.get("systemd_env")
if not isinstance(se, dict):
    print("ERR|Invalid systemd_env block in install manifest; preserving systemd user environment.")
    sys.exit(0)

updated = se.get("updated")
had1_val = se.get("qml_import_had_dir")
had2_val = se.get("qml2_import_had_dir")
if type(updated) is not bool or type(had1_val) is not bool or type(had2_val) is not bool:
    print("ERR|Non-boolean systemd_env flags in install manifest; preserving systemd user environment.")
    sys.exit(0)

if not updated:
    sys.exit(0)

qml_dir = se.get("qml_dir", "")
if (
    not isinstance(qml_dir, str)
    or not qml_dir
    or "\n" in qml_dir
    or "\x00" in qml_dir
    or ".." in pathlib.PurePosixPath(qml_dir).parts
):
    print("ERR|Invalid qml_dir in install manifest; preserving systemd user environment.")
    sys.exit(0)

try:
    if pathlib.Path(qml_dir).resolve() != expected_qml_dir.resolve():
        print(f"ERR|Unexpected qml_dir '{qml_dir}' in install manifest; preserving systemd user environment.")
        sys.exit(0)
except OSError:
    print("ERR|Could not resolve qml_dir in install manifest; preserving systemd user environment.")
    sys.exit(0)

had1 = "1" if had1_val else "0"
had2 = "1" if had2_val else "0"
print(f"OK|{had1}|{had2}|{qml_dir}")
PY
)" || true
    [[ -n "$meta" ]] || return 0
    if [[ "$meta" == ERR\|* ]]; then
        err_msg="${meta#ERR|}"
        warn "$err_msg"
        return 0
    fi
    [[ "$meta" == OK\|* ]] || return 0
    meta="${meta#OK|}"

    local had1="${meta%%|*}"
    local rest="${meta#*|}"
    local had2="${rest%%|*}"
    local qml_dir="${rest#*|}"
    local expected_qml_dir="${HOME}/.local/lib/qt6/qml"
    if [[ "$qml_dir" != "$expected_qml_dir" ]]; then
        warn "Preserving systemd user environment: unexpected qml_dir '$qml_dir' in manifest."
        return 0
    fi

    local sys_env=""
    sys_env="$(systemctl --user show-environment 2>/dev/null || true)"
    [[ -n "$sys_env" ]] || return 0

    local var had_flag current updated
    for pair in "QML_IMPORT_PATH:${had1}" "QML2_IMPORT_PATH:${had2}"; do
        var="${pair%%:*}"
        had_flag="${pair#*:}"
        [[ "$had_flag" == "0" ]] || continue
        if printf '%s\n' "$sys_env" | grep -Eq "^${var}="; then
            current="$(printf '%s\n' "$sys_env" | sed -n "s/^${var}=//p" | head -n1)"
            updated="$(remove_colon_path "$qml_dir" "$current")"
            if [[ -n "$updated" ]]; then
                systemctl --user set-environment "${var}=${updated}" ||
                    warn "Could not update systemd user variable ${var}."
            else
                systemctl --user unset-environment "$var" ||
                    warn "Could not unset systemd user variable ${var}."
            fi
        fi
    done
}

revert_systemd_qml_env

# 7. Verify HOST_BIN ownership via install manifest checksum before removing
verify_host_bin_manifest() {
    python3 - "$MANIFEST_FILE" "$HOST_BIN" "${HOME}/.local/bin/ascii-wallpaper-host" <<'PY' 2>/dev/null
import hashlib, json, pathlib, re, sys

manifest_path = pathlib.Path(sys.argv[1])
host_bin = pathlib.Path(sys.argv[2])
expected_managed_bin = pathlib.Path(sys.argv[3])
if (
    not manifest_path.is_file()
    or manifest_path.is_symlink()
    or not host_bin.is_file()
    or host_bin.is_symlink()
):
    sys.exit(1)

try:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
except Exception:
    sys.exit(1)

if not isinstance(data, dict):
    sys.exit(1)
if type(data.get("version")) is not int or data.get("version") != 1:
    sys.exit(1)
if data.get("project") != "ASCII-Wallpaper":
    sys.exit(1)

if "systemd_env" in data:
    se = data.get("systemd_env")
    if not isinstance(se, dict):
        sys.exit(1)
    if (
        type(se.get("updated")) is not bool
        or type(se.get("qml_import_had_dir")) is not bool
        or type(se.get("qml2_import_had_dir")) is not bool
    ):
        sys.exit(1)

entry = data.get("host_bin")
if not isinstance(entry, dict):
    sys.exit(1)

expected_sha = entry.get("sha256")
expected_path = entry.get("path")
if (
    not isinstance(expected_sha, str)
    or not re.fullmatch(r"[0-9a-f]{64}", expected_sha)
    or not isinstance(expected_path, str)
    or not expected_path
    or "\n" in expected_path
    or "\x00" in expected_path
    or ".." in pathlib.PurePosixPath(expected_path).parts
):
    sys.exit(1)

try:
    resolved_expected = pathlib.Path(expected_path).resolve()
    resolved_actual = host_bin.resolve()
    resolved_managed = expected_managed_bin.resolve()
except OSError:
    sys.exit(1)

if resolved_expected != resolved_actual or resolved_actual != resolved_managed:
    sys.exit(1)

actual_sha = hashlib.sha256(host_bin.read_bytes()).hexdigest()
sys.exit(0 if actual_sha == expected_sha else 1)
PY
}

manifest_is_valid_owned() {
    python3 - "$MANIFEST_FILE" <<'PY' 2>/dev/null
import json, pathlib, sys
manifest_path = pathlib.Path(sys.argv[1])
if not manifest_path.is_file() or manifest_path.is_symlink():
    sys.exit(1)
try:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
except Exception:
    sys.exit(1)
if (
    isinstance(data, dict)
    and type(data.get("version")) is int
    and data.get("version") == 1
    and data.get("project") == "ASCII-Wallpaper"
):
    sys.exit(0)
sys.exit(1)
PY
}

if [[ -e "$HOST_BIN" || -L "$HOST_BIN" ]]; then
    if verify_host_bin_manifest; then
        log "Removing verified $HOST_BIN..."
        rm -f "$HOST_BIN"
        rm -f "$MANIFEST_FILE"
        for leftover_tmp in "$STATE_DIR"/.install-manifest.json.*.tmp; do
            [[ -f "$leftover_tmp" && ! -L "$leftover_tmp" ]] && rm -f -- "$leftover_tmp"
        done
        rmdir --ignore-fail-on-non-empty "$STATE_DIR" 2>/dev/null || true
    else
        warn "Preserving $HOST_BIN: ownership could not be verified against $MANIFEST_FILE."
    fi
elif [[ -f "$MANIFEST_FILE" && ! -L "$MANIFEST_FILE" ]]; then
    if manifest_is_valid_owned; then
        rm -f "$MANIFEST_FILE"
        for leftover_tmp in "$STATE_DIR"/.install-manifest.json.*.tmp; do
            [[ -f "$leftover_tmp" && ! -L "$leftover_tmp" ]] && rm -f -- "$leftover_tmp"
        done
        rmdir --ignore-fail-on-non-empty "$STATE_DIR" 2>/dev/null || true
    else
        warn "Preserving $MANIFEST_FILE: manifest schema or ownership could not be verified."
    fi
fi

if [[ -L "$CLI_LINK" ]]; then
    TARGET_PATH="$(readlink -f "$CLI_LINK" 2>/dev/null || true)"
    EXPECTED_PATH="$(readlink -f "$SCRIPT_DIR/ascii-wallpaper" 2>/dev/null || true)"
    if [[ -n "$EXPECTED_PATH" && "$TARGET_PATH" == "$EXPECTED_PATH" ]]; then
        log "Removing project CLI symlink $CLI_LINK..."
        rm -f "$CLI_LINK"
    else
        warn "Preserving $CLI_LINK: points to $TARGET_PATH (not $EXPECTED_PATH)."
    fi
fi

# 7. Remove only ASCII-Wallpaper-managed lines from Plasma environment script
if [[ -f "$PLASMA_ENV_FILE" ]]; then
    if grep -Fqx "$ENV_MARKER" "$PLASMA_ENV_FILE"; then
        log "Removing ASCII-Wallpaper environment entries while preserving user content..."

        if ! python3 - "$PLASMA_ENV_FILE" "$ENV_MARKER" <<'PY'
import os
import pathlib
import stat
import sys
import tempfile

path = pathlib.Path(sys.argv[1])
marker = sys.argv[2]

managed = {
    marker,
    'export QML_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"',
    'export QML2_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"',
}

try:
    original = path.read_text(encoding="utf-8").splitlines(keepends=True)
    remaining = [
        line for line in original
        if line.rstrip("\r\n") not in managed
    ]

    if len(remaining) == len(original):
        sys.exit(0)

    if not any(line.strip() for line in remaining):
        path.unlink()
        sys.exit(0)

    mode = stat.S_IMODE(path.stat().st_mode)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.writelines(remaining)
        os.chmod(temp_name, mode)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
except Exception as exc:
    print(f"Could not safely update environment script: {exc}", file=sys.stderr)
    sys.exit(1)
PY
        then
            warn "Could not safely update $PLASMA_ENV_FILE; preserving it."
        fi
        if [[ ! -e "$PLASMA_ENV_FILE" ]]; then
            rmdir --ignore-fail-on-non-empty "$PLASMA_ENV_DIR" "${HOME}/.config/plasma-workspace" 2>/dev/null || true
        fi
    else
        warn "Preserving $PLASMA_ENV_FILE: ownership marker not found."
    fi
fi

# 7b. Remove only verified project-owned standalone XDG autostart and Hyprland autostart entries
AUTOSTART_DIR="${HOME}/.config/autostart"
for de_entry in \
    "ascii-wallpaper-cosmic.desktop" \
    "ascii-wallpaper-xfce.desktop" \
    "ascii-wallpaper-cinnamon.desktop" \
    "ascii-wallpaper-gnome.desktop"
do
    desktop_path="${AUTOSTART_DIR}/${de_entry}"
    if [[ -L "$desktop_path" ]]; then
        warn "Preserving symlinked autostart file: $desktop_path"
    elif [[ -f "$desktop_path" ]]; then
        if grep -Fqx "X-ASCII-Wallpaper-Managed=true" "$desktop_path"; then
            log "Removing managed XDG autostart entry $desktop_path..."
            rm -f "$desktop_path"
        else
            warn "Preserving $desktop_path: missing project ownership marker."
        fi
    fi
done
rmdir --ignore-fail-on-non-empty "$AUTOSTART_DIR" 2>/dev/null || true

HYPR_CONF_FILE="${HOME}/.config/hypr/hyprland.conf"
HYPR_INCLUDE_FILE="${HOME}/.config/hypr/ascii-wallpaper.conf"
HYPR_CONFIG_SAFE=1
if [[ -f "$HYPR_CONF_FILE" && ! -L "$HYPR_CONF_FILE" ]] && {
    grep -Fq "# BEGIN ASCII-WALLPAPER AUTOSTART (managed)" "$HYPR_CONF_FILE" ||
    grep -Fq "# END ASCII-WALLPAPER AUTOSTART" "$HYPR_CONF_FILE"
}; then
    log "Validating and removing ASCII-Wallpaper autostart block from $HYPR_CONF_FILE..."
    if ! python3 - "$HYPR_CONF_FILE" <<'PY'
import os
import pathlib
import stat
import sys
import tempfile

path = pathlib.Path(sys.argv[1])
begin = "# BEGIN ASCII-WALLPAPER AUTOSTART (managed)"
end = "# END ASCII-WALLPAPER AUTOSTART"
separator = "# ASCII-WALLPAPER MANAGED SEPARATOR"

try:
    original = path.read_text(encoding="utf-8")
    lines = original.splitlines(keepends=True)
except UnicodeError as exc:
    print(f"Hyprland config is not valid UTF-8; preserving it unchanged: {exc}", file=sys.stderr)
    sys.exit(2)
except OSError as exc:
    print(f"Could not read Hyprland config: {exc}", file=sys.stderr)
    sys.exit(2)

begin_count = sum(line.strip() == begin for line in lines)
end_count = sum(line.strip() == end for line in lines)
if begin_count != end_count or begin_count > 1:
    print("Malformed or duplicated ASCII-Wallpaper Hyprland markers; preserving config.", file=sys.stderr)
    sys.exit(2)

out = []
in_block = False
for line in lines:
    marker = line.strip()
    if marker == begin:
        if in_block:
            print("Nested ASCII-Wallpaper Hyprland marker; preserving config.", file=sys.stderr)
            sys.exit(2)
        if out and not out[-1].strip():
            out.pop()
        in_block = True
        continue
    if marker == end:
        if not in_block:
            print("Unmatched ASCII-Wallpaper Hyprland end marker; preserving config.", file=sys.stderr)
            sys.exit(2)
        in_block = False
        continue
    if in_block:
        continue
    if marker == separator:
        if out and out[-1].endswith("\r\n"):
            out[-1] = out[-1][:-2]
        elif out and out[-1].endswith("\n"):
            out[-1] = out[-1][:-1]
        continue
    out.append(line)

if in_block:
    print("Unclosed ASCII-Wallpaper Hyprland marker block; preserving config.", file=sys.stderr)
    sys.exit(2)

updated = "".join(out)
if updated == original:
    sys.exit(0)

mode = stat.S_IMODE(path.stat().st_mode)
fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(updated)
    os.chmod(tmp_name, mode)
    os.replace(tmp_name, path)
except Exception:
    try:
        os.unlink(tmp_name)
    except OSError:
        pass
    raise
PY
    then
        HYPR_CONFIG_SAFE=0
        warn "Could not safely update $HYPR_CONF_FILE; preserving the Hyprland config and include file."
    fi
fi

if [[ "$HYPR_CONFIG_SAFE" -eq 1 && -f "$HYPR_INCLUDE_FILE" && ! -L "$HYPR_INCLUDE_FILE" ]]; then
    if grep -Fqx "# Managed by ASCII-Wallpaper (Hyprland autostart)" "$HYPR_INCLUDE_FILE"; then
        log "Removing only ASCII-Wallpaper-managed entries from $HYPR_INCLUDE_FILE..."
        if ! python3 - "$HYPR_INCLUDE_FILE" "${HOME}/.local/bin/ascii-wallpaper" "$SCRIPT_DIR/ascii-wallpaper" <<'PY'
import os
import pathlib
import shlex
import stat
import sys
import tempfile

path = pathlib.Path(sys.argv[1])
expected_cli_paths = {str(pathlib.Path(value)) for value in sys.argv[2:]}
marker = "# Managed by ASCII-Wallpaper (Hyprland autostart)"
managed_comment = "# Managed via 'ascii-wallpaper autostart enable|disable'."

try:
    original = path.read_text(encoding="utf-8")
except UnicodeError as exc:
    print(f"Hyprland include is not valid UTF-8; preserving it unchanged: {exc}", file=sys.stderr)
    sys.exit(2)
except OSError as exc:
    print(f"Could not read Hyprland include: {exc}", file=sys.stderr)
    sys.exit(2)

lines = original.splitlines(keepends=True)
marker_count = sum(line.rstrip("\r\n") == marker for line in lines)
if marker_count != 1:
    print("Duplicate or malformed ASCII-Wallpaper include marker; preserving include file.", file=sys.stderr)
    sys.exit(2)

out = []
for line in lines:
    stripped = line.strip()
    if line.rstrip("\r\n") == marker or stripped == managed_comment:
        continue

    if stripped.startswith("exec-once") and "=" in stripped:
        key, value = stripped.split("=", 1)
        if key.strip() == "exec-once":
            try:
                argv = shlex.split(value.strip())
            except ValueError:
                argv = []
            if len(argv) == 4 and argv[0] in expected_cli_paths and argv[1:] == ["--backend", "hyprland", "start"]:
                continue

    out.append(line)

updated = "".join(out)
if updated == original:
    sys.exit(0)

if not updated.strip():
    path.unlink()
    sys.exit(0)

mode = stat.S_IMODE(path.stat().st_mode)
fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(updated)
    os.chmod(tmp_name, mode)
    os.replace(tmp_name, path)
except Exception:
    try:
        os.unlink(tmp_name)
    except OSError:
        pass
    raise
PY
        then
            warn "Could not safely update $HYPR_INCLUDE_FILE; preserving it."
        fi
    else
        warn "Preserving $HYPR_INCLUDE_FILE: missing project ownership marker."
    fi
fi

# 8. Optional full cleanup vs default preservation of user data/config/backup
if [[ "$FULL_CLEANUP" -eq 1 ]]; then
    if [[ -d "$CACHE_DIR" ]]; then
        log "Removing generated ASCII atlas cache files in $CACHE_DIR..."
        for cache_file in "$CACHE_DIR"/atlas_*.png; do
            if [[ -f "$cache_file" && ! -L "$cache_file" ]]; then
                rm -f "$cache_file"
            fi
        done
        rmdir --ignore-fail-on-non-empty "$CACHE_DIR" 2>/dev/null || true
    fi

    if [[ -L "$DATA_DIR/luffy-h264.mp4" ]]; then
        LINK_TARGET="$(readlink -f "$DATA_DIR/luffy-h264.mp4" 2>/dev/null || true)"
        EXPECTED_ASSET="$(readlink -f "$PROJECT_DIR/assets/luffy-h264.mp4" 2>/dev/null || true)"
        if [[ -n "$EXPECTED_ASSET" && "$LINK_TARGET" == "$EXPECTED_ASSET" ]]; then
            log "Removing managed video symlink $DATA_DIR/luffy-h264.mp4..."
            rm -f "$DATA_DIR/luffy-h264.mp4"
        else
            warn "Preserving $DATA_DIR/luffy-h264.mp4: symlink target differs from project asset."
        fi
    fi
    rmdir --ignore-fail-on-non-empty "$DATA_DIR" 2>/dev/null || true

    if [[ -f "$STATE_FILE" && ! -L "$STATE_FILE" ]]; then
        log "Removing saved previous-wallpaper backup $STATE_FILE..."
        rm -f "$STATE_FILE"
        rmdir --ignore-fail-on-non-empty "$STATE_DIR" 2>/dev/null || true
    fi

    if [[ -f "$CONFIG_FILE" && ! -L "$CONFIG_FILE" ]]; then
        # Only remove config.json if it matches pristine installer/default schema without user customization
        if python3 - "$CONFIG_FILE" <<'PY' 2>/dev/null
import json, sys
path = sys.argv[1]
try:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
except Exception:
    sys.exit(1)
if not isinstance(data, dict):
    sys.exit(1)
defaults = {
    "VideoPath": "",
    "CharSize": 9,
    "Density": 1.0,
    "Contrast": 1.15,
    "Brightness": 0.0,
    "Gamma": 1.0,
    "EdgeBoost": 0.45,
    "Scanlines": False,
    "ScanlineIntensity": 0.25,
    "RampPreset": "anime",
    "CustomChars": " .:-=+*#%@",
    "FontFamily": "Hack",
    "RenderQuality": 2,
    "FitMode": 0,
    "PlaybackRate": 1.0,
    "Paused": False,
    "Loop": True,
    "Volume": 0.7,
    "Muted": True,
}

if data.keys() != defaults.keys():
    sys.exit(1)

for key, expected in defaults.items():
    actual = data[key]
    if type(actual) is not type(expected) or actual != expected:
        sys.exit(1)

sys.exit(0)
PY
        then
            log "Removing unmodified default configuration $CONFIG_FILE..."
            rm -f "$CONFIG_FILE"
            rmdir --ignore-fail-on-non-empty "$CONFIG_DIR" 2>/dev/null || true
        else
            log "Preserving user-modified configuration $CONFIG_FILE."
        fi
    fi
else
    log "Preserving user config ($CONFIG_FILE), data ($DATA_DIR), and backup state ($STATE_FILE)."
    log "Pass --full-cleanup to remove generated cache, managed asset symlink, and backup state."
fi

log "Uninstall complete. Unrelated KDE configs, startup entries, and existing wallpapers were not modified."
