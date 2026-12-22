#!/usr/bin/env python3
"""Per-video visual analysis and independent profile persistence for ASCII Wallpaper.

Stores profiles separately from global config.json at:
    ~/.local/state/ascii-wallpaper/video-profiles.json

Video identity is determined by full SHA-256 content hash so renaming or moving
a video preserves its profile while changing file content produces a new profile.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_PROFILES_FILE = Path.home() / ".local" / "state" / "ascii-wallpaper" / "video-profiles.json"

PROFILE_KEYS = (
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

DEFAULT_VISUAL_PROFILE: dict[str, Any] = {
    "CharSize": 9,
    "Density": 1.0,
    "Contrast": 1.15,
    "Brightness": 0.0,
    "Gamma": 1.0,
    "EdgeBoost": 0.45,
    "Scanlines": False,
    "ScanlineIntensity": 0.25,
    "RenderQuality": 2,
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    if path.is_symlink():
        raise RuntimeError(f"Refusing to write through symlinked profile store: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass
        raise


def sanitize_profile_settings(raw: dict[str, Any], base: dict[str, Any] | None = None) -> dict[str, Any]:
    out = dict(DEFAULT_VISUAL_PROFILE if base is None else base)

    def _num(key: str, lo: float, hi: float, is_int: bool = False) -> None:
        if key not in raw:
            return
        try:
            v = float(raw[key])
        except (TypeError, ValueError):
            return
        if not math.isfinite(v):
            return
        clamped = _clamp(v, lo, hi)
        out[key] = int(round(clamped)) if is_int else round(clamped, 3)

    _num("CharSize", 5, 28, is_int=True)
    _num("Density", 0.3, 2.2)
    _num("Contrast", 0.4, 3.0)
    _num("Brightness", -0.6, 0.6)
    _num("Gamma", 0.35, 2.5)
    _num("EdgeBoost", 0.0, 1.0)
    _num("ScanlineIntensity", 0.0, 0.85)
    _num("RenderQuality", 0, 3, is_int=True)

    if "Scanlines" in raw:
        v = raw["Scanlines"]
        if isinstance(v, str):
            out["Scanlines"] = v.strip().lower() in ("true", "1", "yes")
        else:
            out["Scanlines"] = bool(v)

    return out


def compute_video_hash(video_path: Path) -> str:
    """Compute SHA-256 content hash of a video file using constant-memory streaming."""
    digest = hashlib.sha256()
    with video_path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def load_store(store_path: Path = DEFAULT_PROFILES_FILE) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "version": 1,
        "project": "ASCII-Wallpaper",
        "profiles": {},
    }
    if store_path.is_symlink() or not store_path.is_file():
        return empty
    try:
        data = json.loads(store_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("profiles"), dict):
        return empty
    return data


def save_store(store_path: Path, data: dict[str, Any]) -> None:
    payload = {
        "version": 1,
        "project": "ASCII-Wallpaper",
        "profiles": data.get("profiles", {}),
    }
    _atomic_write_json(store_path, payload)


def _probe_video_meta(video_path: Path) -> tuple[float, int, int]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=duration:stream=width,height",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "ffprobe failed").strip())
    info = json.loads(proc.stdout or "{}")
    duration = float(info.get("format", {}).get("duration") or 0.0)
    streams = info.get("streams") or []
    width = int(streams[0].get("width") or 0) if streams else 0
    height = int(streams[0].get("height") or 0) if streams else 0
    if width <= 0 or height <= 0:
        raise RuntimeError("Video contains no valid video stream dimensions.")
    return duration, width, height


def _sample_frame_rgb(video_path: Path, timestamp_sec: float, w: int = 64, h: int = 36) -> bytes:
    cmd = ["ffmpeg", "-v", "error"]
    if timestamp_sec > 0.0:
        cmd.extend(["-ss", f"{timestamp_sec:.3f}"])
    cmd.extend(
        [
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            f"scale={w}:{h}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
    )
    proc = subprocess.run(cmd, capture_output=True, check=False, timeout=10)
    if proc.returncode != 0 or len(proc.stdout) < w * h * 3:
        return b""
    return proc.stdout[: w * h * 3]


def analyze_rgb_samples(samples: list[bytes], width: int, height: int) -> dict[str, Any]:
    lumas: list[float] = []
    sats: list[float] = []
    dark = 0
    bright = 0

    for buf in samples:
        mv = memoryview(buf)
        for i in range(0, len(mv) - 2, 3):
            r = mv[i] / 255.0
            g = mv[i + 1] / 255.0
            b = mv[i + 2] / 255.0
            y = 0.2126 * r + 0.7152 * g + 0.0722 * b
            lumas.append(y)
            if y < 0.15:
                dark += 1
            elif y > 0.85:
                bright += 1
            mx = max(r, g, b)
            mn = min(r, g, b)
            sats.append(0.0 if mx <= 1e-6 else (mx - mn) / mx)

    n = len(lumas)
    if n == 0:
        raise RuntimeError("No pixel samples could be extracted from video.")

    avg_luma = sum(lumas) / n
    var = sum((y - avg_luma) ** 2 for y in lumas) / n
    contrast_std = math.sqrt(var)
    sorted_l = sorted(lumas)
    p05 = sorted_l[int(0.05 * (n - 1))]
    p95 = sorted_l[int(0.95 * (n - 1))]
    avg_sat = sum(sats) / n

    return {
        "avg_luma": round(avg_luma, 4),
        "contrast_std": round(contrast_std, 4),
        "p05_luma": round(p05, 4),
        "p95_luma": round(p95, 4),
        "dark_fraction": round(dark / n, 4),
        "bright_fraction": round(bright / n, 4),
        "avg_saturation": round(avg_sat, 4),
        "width": width,
        "height": height,
        "sample_count": len(samples),
    }


def compute_auto_profile(stats: dict[str, Any]) -> dict[str, Any]:
    """Deterministically map extracted video statistics to safe renderer parameters."""
    avg_luma = float(stats.get("avg_luma", 0.45))
    contrast_std = float(stats.get("contrast_std", 0.22))
    dark_frac = float(stats.get("dark_fraction", 0.25))
    bright_frac = float(stats.get("bright_fraction", 0.12))
    avg_sat = float(stats.get("avg_saturation", 0.40))
    width = int(stats.get("width", 1920))

    # Brightness: gently lift dark clips and tone down over-bright clips
    brightness = _clamp((0.46 - avg_luma) * 0.45, -0.22, 0.26)

    # Gamma: open shadow detail on dark-heavy clips; deepen washed-out clips
    gamma = _clamp(1.0 - (dark_frac - 0.30) * 0.55 + (bright_frac - 0.18) * 0.35, 0.72, 1.38)

    # Contrast: boost flat/low-contrast scenes, tame harsh dynamic range
    contrast = _clamp(1.15 + (0.22 - contrast_std) * 1.45, 0.85, 1.65)

    # Density: slightly higher fill for dark videos so ASCII outlines stay readable on black
    density = _clamp(1.0 + (0.45 - avg_luma) * 0.55, 0.78, 1.35)

    # Edge boost: stronger contour emphasis on desaturated or flat scenes
    edge_boost = _clamp(0.42 + (0.40 - avg_sat) * 0.35 + (0.20 - contrast_std) * 0.45, 0.25, 0.75)

    # Character size: slightly finer on very high-res clips, slightly larger on low-res clips
    if width >= 2560:
        char_size = 9
    elif width >= 1280:
        char_size = 9 if contrast_std >= 0.18 else 8
    else:
        char_size = 10

    return sanitize_profile_settings(
        {
            "CharSize": char_size,
            "Density": density,
            "Contrast": contrast,
            "Brightness": brightness,
            "Gamma": gamma,
            "EdgeBoost": edge_boost,
            "Scanlines": False,
            "ScanlineIntensity": 0.25,
            "RenderQuality": 2,
        }
    )


def analyze_video(video_path: Path) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Analyze a video file by sampling up to 5 downscaled frames. Returns (stats, auto_profile, error)."""
    try:
        duration, width, height = _probe_video_meta(video_path)
        if duration > 0.5:
            fractions = (0.10, 0.30, 0.50, 0.70, 0.90)
            timestamps = [duration * f for f in fractions]
        else:
            timestamps = [0.0]

        samples: list[bytes] = []
        for ts in timestamps:
            buf = _sample_frame_rgb(video_path, ts)
            if buf:
                samples.append(buf)

        if not samples:
            raise RuntimeError("Could not decode any sample frames from video.")

        stats = analyze_rgb_samples(samples, width, height)
        auto_profile = compute_auto_profile(stats)
        return stats, auto_profile, ""
    except Exception as exc:
        return {}, dict(DEFAULT_VISUAL_PROFILE), str(exc)


def _format_response(video_hash: str, video_path: str, entry: dict[str, Any], *, error: str = "") -> dict[str, Any]:
    auto_profile = sanitize_profile_settings(entry.get("auto_profile") or {})
    raw_manual = entry.get("manual_profile")
    manual_profile = sanitize_profile_settings(raw_manual, auto_profile) if isinstance(raw_manual, dict) else None
    mode = "custom" if manual_profile is not None else "auto"
    active_profile = manual_profile if manual_profile is not None else auto_profile
    return {
        "valid": True,
        "hash": video_hash,
        "path": video_path,
        "mode": mode,
        "stats": entry.get("stats") or {},
        "autoProfile": auto_profile,
        "manualProfile": manual_profile,
        "activeProfile": active_profile,
        "error": error,
    }


def get_or_create_profile(
    video_path_str: str,
    *,
    store_path: Path = DEFAULT_PROFILES_FILE,
    force_reanalyze: bool = False,
) -> dict[str, Any]:
    vp = Path(video_path_str).expanduser().resolve()
    if not vp.is_file():
        return {
            "valid": False,
            "hash": "",
            "path": str(vp),
            "mode": "auto",
            "stats": {},
            "autoProfile": dict(DEFAULT_VISUAL_PROFILE),
            "manualProfile": None,
            "activeProfile": dict(DEFAULT_VISUAL_PROFILE),
            "error": f"Video file does not exist: {vp}",
        }

    video_hash = compute_video_hash(vp)
    store = load_store(store_path)
    profiles = store.setdefault("profiles", {})
    existing = profiles.get(video_hash)

    if isinstance(existing, dict) and isinstance(existing.get("auto_profile"), dict) and not force_reanalyze:
        # Update last_path only if it moved/renamed, preserving manual_profile & cached stats
        if existing.get("last_path") != str(vp):
            existing["last_path"] = str(vp)
            try:
                save_store(store_path, store)
            except OSError:
                pass
        return _format_response(video_hash, str(vp), existing)

    stats, auto_profile, analysis_err = analyze_video(vp)
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    manual_keep = existing.get("manual_profile") if isinstance(existing, dict) else None
    entry = {
        "video_hash": video_hash,
        "last_path": str(vp),
        "stats": stats,
        "auto_profile": auto_profile,
        "manual_profile": manual_keep if isinstance(manual_keep, dict) else None,
        "mode": "custom" if isinstance(manual_keep, dict) else "auto",
        "updated_at": now_iso,
    }
    if not analysis_err:
        profiles[video_hash] = entry
        try:
            save_store(store_path, store)
        except OSError as exc:
            analysis_err = f"Profile could not be persisted: {exc}"
    return _format_response(video_hash, str(vp), entry, error=analysis_err)


def save_manual_profile(
    video_path_str: str,
    settings: dict[str, Any],
    *,
    store_path: Path = DEFAULT_PROFILES_FILE,
) -> dict[str, Any]:
    prof = get_or_create_profile(video_path_str, store_path=store_path)
    if not prof["valid"]:
        return prof

    video_hash = prof["hash"]
    store = load_store(store_path)
    profiles = store.setdefault("profiles", {})
    entry = profiles.get(video_hash) or {
        "video_hash": video_hash,
        "last_path": prof["path"],
        "stats": prof["stats"],
        "auto_profile": prof["autoProfile"],
    }
    entry["last_path"] = prof["path"]
    entry["manual_profile"] = sanitize_profile_settings(settings, prof["autoProfile"])
    entry["mode"] = "custom"
    entry["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    profiles[video_hash] = entry
    save_store(store_path, store)
    return _format_response(video_hash, prof["path"], entry)


def reset_to_auto(
    video_path_str: str,
    *,
    store_path: Path = DEFAULT_PROFILES_FILE,
) -> dict[str, Any]:
    prof = get_or_create_profile(video_path_str, store_path=store_path)
    if not prof["valid"]:
        return prof

    video_hash = prof["hash"]
    store = load_store(store_path)
    profiles = store.setdefault("profiles", {})
    entry = profiles.get(video_hash) or {
        "video_hash": video_hash,
        "last_path": prof["path"],
        "stats": prof["stats"],
        "auto_profile": prof["autoProfile"],
    }
    entry["last_path"] = prof["path"]
    entry["manual_profile"] = None
    entry["mode"] = "auto"
    entry["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    profiles[video_hash] = entry
    save_store(store_path, store)
    return _format_response(video_hash, prof["path"], entry)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Manage per-video automatic and manual profiles for ASCII Wallpaper.")
    p.add_argument("--store", default=str(DEFAULT_PROFILES_FILE), help="Path to video-profiles.json store.")
    sub = p.add_subparsers(dest="command", required=True)

    p_load = sub.add_parser("load", help="Get or generate profile for a video.")
    p_load.add_argument("video_path")
    p_load.add_argument("--force-reanalyze", action="store_true")

    p_save = sub.add_parser("save-manual", help="Save manual settings for a video.")
    p_save.add_argument("video_path")
    p_save.add_argument("--settings-json", required=True)

    p_reset = sub.add_parser("reset", help="Clear manual override and restore auto profile for a video.")
    p_reset.add_argument("video_path")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store_path = Path(args.store)

    try:
        if args.command == "load":
            res = get_or_create_profile(args.video_path, store_path=store_path, force_reanalyze=args.force_reanalyze)
        elif args.command == "save-manual":
            raw = json.loads(args.settings_json)
            if not isinstance(raw, dict):
                raise RuntimeError("--settings-json must be a JSON object.")
            res = save_manual_profile(args.video_path, raw, store_path=store_path)
        elif args.command == "reset":
            res = reset_to_auto(args.video_path, store_path=store_path)
        else:
            raise RuntimeError(f"Unknown command: {args.command}")
        print(json.dumps(res))
        return 0 if res.get("valid") else 1
    except Exception as exc:
        print(json.dumps({"valid": False, "error": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
