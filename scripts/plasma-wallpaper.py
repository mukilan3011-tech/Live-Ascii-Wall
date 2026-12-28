#!/usr/bin/env python3
"""KDE Plasma 6 wallpaper backup, activation, and restoration helper."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

PLUGIN_ID = "org.ascii.wallpaper"
LEGACY_PLUGIN_ID = "org.ascii.luffy"
OUR_PLUGIN_IDS = (PLUGIN_ID, LEGACY_PLUGIN_ID)
APPLETS_RC = Path.home() / ".config" / "plasma-org.kde.plasma.desktop-appletsrc"
DEFAULT_STATE_FILE = Path.home() / ".local" / "state" / "ascii-wallpaper" / "previous-wallpaper.json"
DEFAULT_CONFIG_FILE = Path.home() / ".config" / "ascii-wallpaper" / "config.json"
DEFAULT_AUTOSTART_PREF_FILE = Path.home() / ".local" / "state" / "ascii-wallpaper" / "autostart.json"
DEFAULT_VIDEO_PATH = Path(__file__).resolve().parent.parent / "assets" / "Samurai_ascii.mp4"
DEFAULT_DATA_VIDEO_PATH = Path.home() / ".local" / "share" / "ascii-wallpaper" / "Samurai_ascii.mp4"


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write text without following a predictable temporary path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_file = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_file, path)
    except BaseException:
        try:
            tmp_file.unlink()
        except FileNotFoundError:
            pass
        raise


def load_shared_config() -> dict[str, Any]:
    """Load ~/.config/ascii-wallpaper/config.json if present, migrating legacy Luffy default safely."""
    if not DEFAULT_CONFIG_FILE.is_file():
        return {}
    try:
        loaded = json.loads(DEFAULT_CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Failed to read shared configuration {DEFAULT_CONFIG_FILE}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise RuntimeError(f"Invalid shared configuration format in {DEFAULT_CONFIG_FILE}: expected JSON object.")
    vp = str(loaded.get("VideoPath") or "").strip()
    if vp.lower() == "luffy-h264.mp4" or vp.lower().endswith(("/luffy-h264.mp4", "\\luffy-h264.mp4")):
        if DEFAULT_DATA_VIDEO_PATH.is_file():
            loaded["VideoPath"] = str(DEFAULT_DATA_VIDEO_PATH)
        elif DEFAULT_VIDEO_PATH.is_file():
            loaded["VideoPath"] = str(DEFAULT_VIDEO_PATH)
        else:
            loaded["VideoPath"] = ""
    return loaded


def sync_shared_config(updates: dict[str, Any]) -> None:
    """Keep ~/.config/ascii-wallpaper/config.json synchronized without dropping existing keys."""
    if not updates:
        return
    current: dict[str, Any] = {}
    if DEFAULT_CONFIG_FILE.is_file():
        try:
            loaded = json.loads(DEFAULT_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                current = loaded
        except (OSError, json.JSONDecodeError):
            current = {}
    current.update(updates)
    atomic_write_text(
        DEFAULT_CONFIG_FILE,
        json.dumps(current, indent=2) + "\n",
    )


def ensure_dbus_env() -> dict[str, str]:
    env = os.environ.copy()
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        uid = os.getuid()
        bus = Path(f"/run/user/{uid}/bus")
        if bus.exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def run_plasma_script(script: str) -> str:
    env = ensure_dbus_env()
    proc = subprocess.run(
        [
            "qdbus6",
            "org.kde.plasmashell",
            "/PlasmaShell",
            "org.kde.PlasmaShell.evaluateScript",
            script,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise RuntimeError(f"Plasma DBus evaluateScript failed: {err}")
    return proc.stdout.strip()


def query_live_desktops() -> list[dict[str, Any]]:
    js = r"""
var result = [];
var ds = desktops();
for (var i = 0; i < ds.length; i++) {
    var d = ds[i];
    var plugin = d.wallpaperPlugin || "";
    var general = {};
    if (plugin.length > 0) {
        d.currentConfigGroup = ["Wallpaper", plugin, "General"];
        var keys = d.configKeys || [];
        for (var j = 0; j < keys.length; j++) {
            var k = keys[j];
            general[k] = d.readConfig(k);
        }
    }
    result.push({
        id: d.id,
        screen: d.screen,
        wallpaperPlugin: plugin,
        general: general
    });
}
print(JSON.stringify(result));
"""
    raw = run_plasma_script(js)
    if not raw:
        return []
    return json.loads(raw)


def find_persisted_wallpaper_containments(rc_path: Path, plugin_id: str = PLUGIN_ID) -> list[str]:
    """Return containment IDs in plasma-org.kde.plasma.desktop-appletsrc using plugin_id."""
    if not rc_path.exists():
        return []
    ids: list[str] = []
    current_cid: str | None = None
    header_re = re.compile(r"^\[Containments\]\[([^\]]+)\]$")
    lines = rc_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("[") and line.endswith("]"):
            m = header_re.match(line)
            current_cid = m.group(1) if m else None
        elif current_cid is not None and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() == "wallpaperplugin" and v.strip() == plugin_id:
                ids.append(current_cid)
    return ids


def set_persisted_containment_plugins(rc_path: Path, updates: dict[str, str]) -> int:
    """Atomically update wallpaperplugin= only for specified [Containments][<id>] sections."""
    if not updates or not rc_path.exists():
        return 0
    if rc_path.is_symlink():
        raise RuntimeError(f"Refusing to modify symlinked Plasma config file: {rc_path}")
    raw_text = rc_path.read_text(encoding="utf-8")
    lines = raw_text.splitlines(keepends=True)
    header_re = re.compile(r"^\[Containments\]\[([^\]]+)\]$")
    current_cid: str | None = None
    changed = 0
    out: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            m = header_re.match(stripped)
            current_cid = m.group(1) if m else None
            out.append(line)
            continue

        if current_cid is not None and current_cid in updates and "=" in stripped:
            k, v = stripped.split("=", 1)
            if k.strip() == "wallpaperplugin":
                target_plugin = updates[current_cid]
                if v.strip() != target_plugin:
                    newline = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                    out.append(f"wallpaperplugin={target_plugin}{newline}")
                    changed += 1
                    continue
        out.append(line)

    if changed > 0:
        atomic_write_text(rc_path, "".join(out))
    return changed


def remove_persisted_plugin_references(
    rc_path: Path,
    backup_desktops: list[dict[str, Any]] | None = None,
    plugin_id: str = PLUGIN_ID,
) -> list[str]:
    """Replace any persisted wallpaperplugin=plugin_id entries using backup plugins (default org.kde.image)."""
    stale_ids = find_persisted_wallpaper_containments(rc_path, plugin_id)
    if not stale_ids:
        return []
    backup_map: dict[str, str] = {}
    for entry in backup_desktops or []:
        cid = str(entry.get("id", ""))
        prev = str(entry.get("wallpaperPlugin") or "").strip()
        if cid and prev and prev != plugin_id:
            backup_map[cid] = prev
    updates = {cid: backup_map.get(cid, "org.kde.image") for cid in stale_ids}
    set_persisted_containment_plugins(rc_path, updates)
    return find_persisted_wallpaper_containments(rc_path, plugin_id)


def wait_for_persisted_state(
    rc_path: Path,
    *,
    expect_present: bool,
    plugin_id: str = PLUGIN_ID,
    timeout_sec: float = 1.5,
) -> list[str]:
    """Poll appletsrc briefly for Plasma's async KConfig flush."""
    deadline = time.monotonic() + timeout_sec
    ids = find_persisted_wallpaper_containments(rc_path, plugin_id)
    while time.monotonic() < deadline:
        if expect_present and ids:
            return ids
        if not expect_present and not ids:
            return ids
        time.sleep(0.15)
        ids = find_persisted_wallpaper_containments(rc_path, plugin_id)
    return ids


def parse_applets_wallpaper_sections(rc_path: Path) -> dict[str, dict[str, dict[str, dict[str, str]]]]:
    """Parse [Containments][<id>][Wallpaper][<plugin>][<group>] sections verbatim."""
    data: dict[str, dict[str, dict[str, dict[str, str]]]] = {}
    if not rc_path.exists():
        return data

    pattern = re.compile(r"^\[Containments\]\[([^\]]+)\]\[Wallpaper\]\[([^\]]+)\]\[([^\]]+)\]$")
    current_target: dict[str, str] | None = None

    with rc_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            if line.startswith("[") and line.endswith("]"):
                m = pattern.match(line)
                if m:
                    cid, plugin, group = m.groups()
                    current_target = (
                        data.setdefault(cid, {})
                        .setdefault(plugin, {})
                        .setdefault(group, {})
                    )
                else:
                    current_target = None
            elif current_target is not None and "=" in line:
                k, v = line.split("=", 1)
                current_target[k] = v
    return data


def cmd_status(args: argparse.Namespace) -> int:
    desktops = query_live_desktops()
    verbose = bool(getattr(args, "verbose", False))

    use_color = sys.stdout.isatty() and "NO_COLOR" not in os.environ

    def color(code: str, value: str) -> str:
        if use_color:
            return f"\033[{code}m{value}\033[0m"
        return value

    def value(general: dict[str, Any], key: str, default: str = "—") -> str:
        return str(general.get(key, default))

    def section(title: str) -> None:
        print(f"\n{color('1;36', title)}")
        print(color("90", "─" * 48))

    print()
    print(color("1;35", "  ╔════════════════════════════════════════════╗"))
    print(color("1;35", "  ║          ASCII LIVE WALLPAPER              ║"))
    print(color("1;35", "  ╚════════════════════════════════════════════╝"))

    if not desktops:
        print()
        print(f"  {color('1;31', '● NO DESKTOPS FOUND')}")
        print(color("90", "  Could not read active Plasma desktop information."))
        return 1

    active_count = sum(
        d.get("wallpaperPlugin") in OUR_PLUGIN_IDS for d in desktops
    )

    section("SYSTEM")
    print(f"  Plasma desktops : {len(desktops)}")
    print(f"  Active screens  : {active_count}")

    for index, desktop in enumerate(desktops, start=1):
        plugin = desktop.get("wallpaperPlugin", "")
        general = desktop.get("general", {}) or {}
        is_running = plugin in OUR_PLUGIN_IDS

        paused = value(general, "Paused", "false").lower() == "true"

        if is_running:
            status = (
                color("1;33", "PAUSED")
                if paused
                else color("1;32", "RUNNING")
            )
        else:
            status = color("1;31", "STOPPED")

        print()
        print(color("1;37", f"  DESKTOP {index}"))
        print(f"  Status          : {status}")
        print(f"  Desktop ID      : {desktop.get('id', '—')}")
        print(f"  Screen          : {int(desktop.get('screen', 0)) + 1}")
        print(f"  Wallpaper       : {'ASCII Wallpaper' if is_running else (plugin or 'Unknown')}")
        if verbose:
            print(f"  Plugin ID       : {plugin or 'Unknown'}")

        if not is_running:
            continue

        section("PLAYBACK")
        video = value(general, "VideoPath")
        print(f"  Video           : {Path(video).name if video != '—' else '—'}")
        print(f"  Playback rate   : {value(general, 'PlaybackRate')}x")
        print(f"  Loop            : {value(general, 'Loop')}")
        print(f"  Muted           : {value(general, 'Muted')}")
        print(f"  Volume          : {value(general, 'Volume')}")
        print(f"  Paused          : {value(general, 'Paused')}")

        section("RENDERING")
        print(f"  Font            : {value(general, 'FontFamily')}")
        print(f"  Character size  : {value(general, 'CharSize')}")
        print(f"  Quality         : {value(general, 'RenderQuality')}")
        print(f"  Brightness      : {value(general, 'Brightness')}")
        print(f"  Contrast        : {value(general, 'Contrast')}")
        print(f"  Gamma           : {value(general, 'Gamma')}")
        print(f"  Density         : {value(general, 'Density')}")
        print(f"  Ramp preset     : {value(general, 'RampPreset')}")
        print(f"  Scanlines       : {value(general, 'Scanlines')}")

    print()
    print(color("90", "  " + "─" * 48))
    print(color("90", "  ASCII Wallpaper • KDE Plasma 6"))
    print()

    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    state_file = Path(args.state_file)
    desktops = query_live_desktops()
    if not desktops:
        raise RuntimeError("No Plasma desktops found via DBus.")

    all_ours = all(d.get("wallpaperPlugin") in OUR_PLUGIN_IDS for d in desktops)
    if all_ours and state_file.exists():
        print(f"Preserving existing previous-wallpaper backup at {state_file}")
        return 0

    if all_ours and not state_file.exists():
        print(
            "Warning: Active wallpaper is already ASCII Wallpaper and no prior backup exists.",
            file=sys.stderr,
        )
        return 0

    rc_sections = parse_applets_wallpaper_sections(APPLETS_RC)
    entries = []
    for d in desktops:
        cid = str(d["id"])
        plugin = d["wallpaperPlugin"]
        groups: dict[str, dict[str, Any]] = {}

        # Include all subgroups found in plasma-org.kde.plasma.desktop-appletsrc for this plugin
        if cid in rc_sections and plugin in rc_sections[cid]:
            for grp, kv in rc_sections[cid][plugin].items():
                groups[grp] = dict(kv)

        # Overlay live DBus General values so unsaved-to-disk changes are captured too
        if d.get("general"):
            gen = groups.setdefault("General", {})
            for k, v in d["general"].items():
                gen[k] = v

        entries.append(
            {
                "id": d["id"],
                "screen": d["screen"],
                "wallpaperPlugin": plugin,
                "groups": groups,
            }
        )

    payload = {
        "version": 1,
        "desktops": entries,
    }
    atomic_write_text(state_file, json.dumps(payload, indent=2) + "\n")
    print(f"Saved previous wallpaper configuration to {state_file}")
    return 0


def js_val(val: Any) -> str:
    return json.dumps(val)


def validate_video_file(path_str: str) -> str:
    resolved = str(Path(path_str).expanduser().resolve())
    p = Path(resolved)
    if not p.is_file():
        raise RuntimeError(f"Video file does not exist: {resolved}")
    if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".svg", ".txt", ".md"}:
        raise RuntimeError(f"Unsupported file type '{p.suffix}'. Expected a video file (e.g. MP4).")
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=format_name:stream=codec_type,width,height",
            "-of",
            "json",
            resolved,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Unsupported or unreadable video file: {resolved}")
    try:
        info = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Failed to probe video file {resolved}: {exc}") from exc
    fmt_name = str(info.get("format", {}).get("format_name", "")).lower()
    if "image2" in fmt_name or "_pipe" in fmt_name:
        raise RuntimeError(f"File is a still image ({fmt_name}), not a playable video: {resolved}")
    streams = info.get("streams", [])
    if not streams or int(streams[0].get("width", 0)) <= 0 or int(streams[0].get("height", 0)) <= 0:
        raise RuntimeError(f"File contains no valid video stream: {resolved}")
    return resolved


SHARED_PLASMA_CONFIG_KEYS = (
    "CharSize",
    "Density",
    "Contrast",
    "Brightness",
    "Gamma",
    "EdgeBoost",
    "Scanlines",
    "ScanlineIntensity",
    "RampPreset",
    "CustomChars",
    "FontFamily",
    "RenderQuality",
    "FitMode",
    "PlaybackRate",
    "Loop",
    "Volume",
    "Muted",
    "TransitionsEnabled",
    "TransitionDurationMs",
    "TransitionMode",
    "TransitionSelectedId",
    "TransitionIntensity",
    "TransitionEasing",
    "TransitionQuality",
    "TransitionDisabledIds",
)


def _has_explicit_visual_override(args: argparse.Namespace) -> bool:
    return any(
        val is not None
        for val in (
            args.char_size,
            args.density,
            args.contrast,
            args.brightness,
            args.gamma,
            args.edge_boost,
            args.scanlines,
            args.scanline_intensity,
            args.render_quality,
        )
    )


def _apply_video_profile(cfg: dict[str, Any], video_path: str) -> None:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import video_profiles

        prof = video_profiles.get_or_create_profile(video_path)
        if prof.get("valid") and isinstance(prof.get("activeProfile"), dict):
            for pk, pv in prof["activeProfile"].items():
                cfg[pk] = pv
    except Exception as exc:
        print(f"Warning: could not apply automatic profile for {video_path}: {exc}", file=sys.stderr)


def notify_live_host_config(cfg: dict[str, Any]) -> bool:
    """Push updated config to a running org.ascii.wallpaper.Control D-Bus host if registered."""
    if not cfg:
        return False
    env = ensure_dbus_env()
    payload = json.dumps(cfg)
    proc = subprocess.run(
        [
            "qdbus6",
            "org.ascii.wallpaper.Control",
            "/Control",
            "org.ascii.wallpaper.Control.applyWallpaperConfig",
            payload,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def cmd_activate(args: argparse.Namespace) -> int:
    desktops = query_live_desktops()
    if not desktops:
        raise RuntimeError("No Plasma desktops returned by plasmashell.")

    cfg: dict[str, Any] = {}
    if args.video_path is not None:
        cfg["VideoPath"] = "" if args.video_path == "" else validate_video_file(args.video_path)
        # Apply saved manual profile or deterministic auto profile for this video
        # unless explicit visual overrides were passed on the command line.
        if cfg["VideoPath"] and not _has_explicit_visual_override(args):
            _apply_video_profile(cfg, cfg["VideoPath"])
    else:
        shared_cfg = load_shared_config()
        saved_video = str(shared_cfg.get("VideoPath") or "").strip()
        if saved_video:
            cfg["VideoPath"] = validate_video_file(saved_video)
            for key in SHARED_PLASMA_CONFIG_KEYS:
                if key in shared_cfg:
                    cfg[key] = shared_cfg[key]
            has_saved_visual = any(
                k in shared_cfg
                for k in (
                    "CharSize",
                    "Density",
                    "Contrast",
                    "Brightness",
                    "Gamma",
                    "EdgeBoost",
                    "Scanlines",
                    "ScanlineIntensity",
                    "RenderQuality",
                )
            )
            if not has_saved_visual and not _has_explicit_visual_override(args):
                _apply_video_profile(cfg, cfg["VideoPath"])
    if args.char_size is not None:
        cfg["CharSize"] = int(args.char_size)
    if args.density is not None:
        cfg["Density"] = float(args.density)
    if args.contrast is not None:
        cfg["Contrast"] = float(args.contrast)
    if args.brightness is not None:
        cfg["Brightness"] = float(args.brightness)
    if args.gamma is not None:
        cfg["Gamma"] = float(args.gamma)
    if args.edge_boost is not None:
        cfg["EdgeBoost"] = float(args.edge_boost)
    if args.scanlines is not None:
        cfg["Scanlines"] = bool(args.scanlines)
    if args.scanline_intensity is not None:
        cfg["ScanlineIntensity"] = float(args.scanline_intensity)
    if args.ramp_preset is not None:
        cfg["RampPreset"] = str(args.ramp_preset)
    if args.custom_chars is not None:
        cfg["CustomChars"] = str(args.custom_chars)
    if args.font_family is not None:
        cfg["FontFamily"] = str(args.font_family)
    if args.render_quality is not None:
        cfg["RenderQuality"] = int(args.render_quality)
    if args.fit_mode is not None:
        cfg["FitMode"] = int(args.fit_mode)
    if args.loop is not None:
        cfg["Loop"] = bool(args.loop)
    if args.volume is not None:
        cfg["Volume"] = max(0.0, min(1.0, float(args.volume)))
    if args.muted is not None:
        cfg["Muted"] = bool(args.muted)
    cfg["Paused"] = False
    cfg["ApplyReason"] = "startup"
    cfg["ApplySeq"] = int(time.time()) % 1000000000

    if (args.restart and any(d.get("wallpaperPlugin") in OUR_PLUGIN_IDS for d in desktops)) or any(
        d.get("wallpaperPlugin") == LEGACY_PLUGIN_ID for d in desktops
    ):
        teardown_lines = [
            "var ds = desktops();",
            "for (var i = 0; i < ds.length; i++) {",
            "    var d = ds[i];",
            f'    if (d.wallpaperPlugin === {js_val(PLUGIN_ID)} || d.wallpaperPlugin === {js_val(LEGACY_PLUGIN_ID)}) {{ d.wallpaperPlugin = "org.kde.color"; }}',
            "}",
        ]
        run_plasma_script("\n".join(teardown_lines))
        time.sleep(0.25)

    lines = [
        "var ds = desktops();",
        "for (var i = 0; i < ds.length; i++) {",
        "    var d = ds[i];",
        f"    d.wallpaperPlugin = {js_val(PLUGIN_ID)};",
        f'    d.currentConfigGroup = ["Wallpaper", {js_val(PLUGIN_ID)}, "General"];',
    ]
    for k, v in cfg.items():
        lines.append(f"    d.writeConfig({js_val(k)}, {js_val(v)});")
    lines.append("}")
    run_plasma_script("\n".join(lines))
    sync_shared_config(cfg)
    notify_live_host_config(cfg)

    # Verify activation across all desktop screens
    after = query_live_desktops()
    if not after:
        raise RuntimeError("Verification failed: no Plasma desktops active after activation.")
    inactive = [d for d in after if d.get("wallpaperPlugin") != PLUGIN_ID]
    if inactive:
        raise RuntimeError(f"Activation verification failed for desktops: {inactive}")

    print(f"ASCII Wallpaper activated on {len(after)} desktop screen(s).")
    if APPLETS_RC.is_file():
        persisted_ids = wait_for_persisted_state(APPLETS_RC, expect_present=True, plugin_id=PLUGIN_ID)
        active_ids = [str(d["id"]) for d in after if d.get("id") is not None]
        missing_ids = [cid for cid in active_ids if cid not in persisted_ids]
        if missing_ids:
            set_persisted_containment_plugins(APPLETS_RC, {cid: PLUGIN_ID for cid in missing_ids})
        stale_legacy = find_persisted_wallpaper_containments(APPLETS_RC, LEGACY_PLUGIN_ID)
        if stale_legacy:
            set_persisted_containment_plugins(APPLETS_RC, {cid: PLUGIN_ID for cid in stale_legacy})
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    state_file = Path(args.state_file)
    if not state_file.is_file():
        raise RuntimeError(
            f"No saved wallpaper backup found at {state_file}. Cannot restore previous wallpaper."
        )

    backup = json.loads(state_file.read_text(encoding="utf-8"))
    saved_desktops = backup.get("desktops", [])
    if not saved_desktops:
        raise RuntimeError(f"Saved wallpaper backup at {state_file} is empty.")

    live_desktops = query_live_desktops()
    if not live_desktops:
        raise RuntimeError("No Plasma desktops returned by plasmashell.")

    by_id = {d["id"]: d for d in saved_desktops}
    by_screen = {d["screen"]: d for d in saved_desktops}

    lines = ["var ds = desktops();"]
    expected: dict[int, str] = {}

    for idx, ld in enumerate(live_desktops):
        cid = ld["id"]
        scr = ld["screen"]
        target = by_id.get(cid) or by_screen.get(scr) or saved_desktops[min(idx, len(saved_desktops) - 1)]
        prev_plugin = target["wallpaperPlugin"] or "org.kde.image"
        expected[cid] = prev_plugin

        lines.append(f"for (var i = 0; i < ds.length; i++) {{")
        lines.append(f"    if (ds[i].id === {cid}) {{")
        lines.append(f"        var d = ds[i];")
        lines.append(f"        d.wallpaperPlugin = {js_val(prev_plugin)};")
        for grp, kv in target.get("groups", {}).items():
            lines.append(f'        d.currentConfigGroup = ["Wallpaper", {js_val(prev_plugin)}, {js_val(grp)}];')
            for k, v in kv.items():
                lines.append(f"        d.writeConfig({js_val(k)}, {js_val(v)});")
        lines.append("    }")
        lines.append("}")

    run_plasma_script("\n".join(lines))

    # Verify restoration in live Plasma session
    after = query_live_desktops()
    mismatches = [
        d for d in after if d.get("wallpaperPlugin") != expected.get(d["id"])
    ]
    if mismatches:
        raise RuntimeError(f"Restoration verification failed: {mismatches}")

    # Ensure persistent Plasma containment config no longer selects ASCII Wallpaper (new or legacy ID)
    if APPLETS_RC.exists():
        for pid in OUR_PLUGIN_IDS:
            remaining = wait_for_persisted_state(APPLETS_RC, expect_present=False, plugin_id=pid)
            if remaining:
                remaining = remove_persisted_plugin_references(
                    APPLETS_RC,
                    backup_desktops=saved_desktops,
                    plugin_id=pid,
                )
                if remaining:
                    raise RuntimeError(
                        f"Persistent configuration cleanup failed: {pid} still present in "
                        f"containment(s) {remaining} of {APPLETS_RC}."
                    )

    for d in after:
        img = d.get("general", {}).get("Image", "")
        desc = f"{d['wallpaperPlugin']}" + (f" ({img})" if img else "")
        print(f"Restored desktop {d['id']} (screen {d['screen']}) -> {desc}")

    return 0


def wait_for_plasma_dbus(timeout_sec: float = 15.0) -> bool:
    """Wait briefly during KDE login for org.kde.plasmashell D-Bus to become ready."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() <= deadline:
        try:
            desktops = query_live_desktops()
            if desktops:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def cmd_apply_login_policy(args: argparse.Namespace) -> int:
    """Reconcile the active Plasma wallpaper at login to match the saved autostart preference."""
    pref_file = Path(args.pref_file)
    state_file = Path(args.state_file)

    enabled = False
    if pref_file.is_file() and not pref_file.is_symlink():
        try:
            data = json.loads(pref_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("enabled"), bool):
                enabled = data["enabled"]
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Warning: could not read autostart preference {pref_file}: {exc}", file=sys.stderr)
            enabled = False

    if not wait_for_plasma_dbus(timeout_sec=float(args.timeout)):
        raise RuntimeError("Timed out waiting for KDE Plasma D-Bus (org.kde.plasmashell) during login reconciliation.")

    if enabled:
        act_args = build_parser().parse_args(["activate"])
        return cmd_activate(act_args)

    # Autostart disabled: restore previous wallpaper if backup exists, otherwise switch away from ASCII Wallpaper
    if state_file.is_file():
        res_args = build_parser().parse_args(["restore", "--state-file", str(state_file)])
        return cmd_restore(res_args)

    run_plasma_script(
        f'for (var d of desktops()) {{ if (d.wallpaperPlugin === "{PLUGIN_ID}" || d.wallpaperPlugin === "{LEGACY_PLUGIN_ID}") '
        f'{{ d.wallpaperPlugin = "org.kde.image"; }} }}'
    )
    if APPLETS_RC.exists() and not APPLETS_RC.is_symlink():
        for pid in OUR_PLUGIN_IDS:
            remove_persisted_plugin_references(APPLETS_RC, backup_desktops=None, plugin_id=pid)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Manage KDE Plasma 6 wallpaper state for ASCII Wallpaper.")
    sub = p.add_subparsers(dest="command", required=True)

    s_status = sub.add_parser("status", help="Show active desktop wallpaper plugins.")
    s_status.add_argument("-v", "--verbose", action="store_true", help="Include internal plugin IDs.")
    s_status.set_defaults(func=cmd_status)

    s_backup = sub.add_parser("backup", help="Backup current desktop wallpaper configuration.")
    s_backup.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    s_backup.set_defaults(func=cmd_backup)

    s_act = sub.add_parser("activate", help="Activate org.ascii.luffy on all desktop screens.")
    s_act.add_argument("--video-path", default=None)
    s_act.add_argument("--char-size", type=int, default=None)
    s_act.add_argument("--density", type=float, default=None)
    s_act.add_argument("--contrast", type=float, default=None)
    s_act.add_argument("--brightness", type=float, default=None)
    s_act.add_argument("--gamma", type=float, default=None)
    s_act.add_argument("--edge-boost", type=float, default=None)
    s_act.add_argument("--scanlines", action=argparse.BooleanOptionalAction, default=None)
    s_act.add_argument("--scanline-intensity", type=float, default=None)
    s_act.add_argument(
        "--ramp-preset",
        choices=["anime", "compact", "dense", "minimal", "symbols", "custom"],
        default=None,
    )
    s_act.add_argument("--custom-chars", default=None)
    s_act.add_argument("--font-family", default=None)
    s_act.add_argument("--render-quality", type=int, choices=[0, 1, 2, 3], default=None)
    s_act.add_argument("--fit-mode", type=int, choices=[0, 1], default=None)
    s_act.add_argument("--loop", action=argparse.BooleanOptionalAction, default=None)
    s_act.add_argument("--volume", type=float, default=None)
    s_act.add_argument("--muted", action=argparse.BooleanOptionalAction, default=None)
    s_act.add_argument("--restart", action="store_true")
    s_act.set_defaults(func=cmd_activate)

    s_res = sub.add_parser("restore", help="Restore saved previous desktop wallpaper configuration.")
    s_res.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    s_res.set_defaults(func=cmd_restore)

    s_login = sub.add_parser("apply-login-policy", help="Apply saved autostart preference during KDE login.")
    s_login.add_argument("--pref-file", default=str(DEFAULT_AUTOSTART_PREF_FILE))
    s_login.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    s_login.add_argument("--timeout", type=float, default=15.0)
    s_login.set_defaults(func=cmd_apply_login_policy)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
