"""Automated tests for universal video selection, precedence, persistence, and live switching."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
BUILD_HOST_BIN = REPO_ROOT / "build" / "ascii-wallpaper-host"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import wallpaper_ctl  # noqa: E402
from backends import Plasma6Backend  # noqa: E402


class TestVideoPrecedenceAndBackends(unittest.TestCase):
    def test_cli_start_and_restart_preserve_saved_video_unless_overridden(self) -> None:
        fake_backend = mock.MagicMock(spec=Plasma6Backend)
        with mock.patch("wallpaper_ctl.select_backend", return_value=(fake_backend, mock.MagicMock(), mock.MagicMock())):
            self.assertEqual(wallpaper_ctl.main(["start"]), 0)
            _, start_kw = fake_backend.start.call_args
            self.assertIsNone(start_kw["video_path"])

            self.assertEqual(wallpaper_ctl.main(["restart"]), 0)
            _, restart_kw = fake_backend.restart.call_args
            self.assertIsNone(restart_kw["video_path"])

            custom = "/tmp/Downloads/My Custom Video (1080p).mp4"
            self.assertEqual(wallpaper_ctl.main(["restart", "--video-path", custom]), 0)
            _, restart_explicit_kw = fake_backend.restart.call_args
            self.assertEqual(restart_explicit_kw["video_path"], custom)

            self.assertEqual(wallpaper_ctl.main(["start", "--video-path", custom]), 0)
            _, explicit_kw = fake_backend.start.call_args
            self.assertEqual(explicit_kw["video_path"], custom)

    def test_plasma6_activate_without_video_path_preserves_saved_video_path(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        captured_scripts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            shared_cfg = Path(tmp) / "config.json"
            shared_cfg.write_text(
                json.dumps({"VideoPath": "/mnt/media/custom.mp4", "CharSize": 11, "Contrast": 1.3}),
                encoding="utf-8",
            )
            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", shared_cfg),
                mock.patch.object(mod, "validate_video_file", return_value="/mnt/media/custom.mp4"),
                mock.patch.object(mod, "query_live_desktops", return_value=[{"id": 1, "screen": 0, "wallpaperPlugin": "org.ascii.wallpaper", "general": {"VideoPath": "/mnt/media/custom.mp4"}}]),
                mock.patch.object(mod, "run_plasma_script", side_effect=lambda s: captured_scripts.append(s) or ""),
            ):
                ns = mock.MagicMock(
                    video_path=None,
                    char_size=None,
                    density=None,
                    contrast=None,
                    brightness=None,
                    gamma=None,
                    edge_boost=None,
                    scanlines=None,
                    scanline_intensity=None,
                    ramp_preset=None,
                    custom_chars=None,
                    font_family=None,
                    render_quality=None,
                    fit_mode=None,
                    playback_rate=None,
                    paused=None,
                    loop=None,
                    volume=None,
                    muted=None,
                    restart=False,
                )
                rc = mod.cmd_activate(ns)
            self.assertEqual(rc, 0)
            self.assertTrue(captured_scripts)
            self.assertIn('"VideoPath"', captured_scripts[0])
            self.assertIn('"/mnt/media/custom.mp4"', captured_scripts[0])
            self.assertIn('"CharSize", 11', captured_scripts[0])
            self.assertEqual(json.loads(shared_cfg.read_text(encoding="utf-8"))["VideoPath"], "/mnt/media/custom.mp4")

    def test_start_and_restart_use_saved_video_and_explicit_override_and_error_on_invalid(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared_cfg = root / "config.json"
            mikasa = root / "mikasa-ackerman-aot.1920x1080.mp4"
            other = root / "other.mp4"
            mikasa.write_bytes(b"fake-mp4")
            other.write_bytes(b"fake-mp4")
            shared_cfg.write_text(
                json.dumps({"VideoPath": str(mikasa), "CharSize": 10, "Brightness": 0.1}),
                encoding="utf-8",
            )

            captured: list[str] = []
            live_state = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.kde.image", "general": {}}]

            def fake_run_script(script: str) -> str:
                captured.append(script)
                live_state[0]["wallpaperPlugin"] = mod.PLUGIN_ID
                return ""

            def fake_validate(path_str: str) -> str:
                p = Path(path_str)
                if not p.is_file():
                    raise RuntimeError(f"Video file does not exist: {path_str}")
                return str(p.resolve())

            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", shared_cfg),
                mock.patch.object(mod, "APPLETS_RC", root / "appletsrc"),
                mock.patch.object(mod, "validate_video_file", side_effect=fake_validate),
                mock.patch.object(mod, "query_live_desktops", side_effect=lambda: list(live_state)),
                mock.patch.object(mod, "run_plasma_script", side_effect=fake_run_script),
                mock.patch.object(mod, "notify_live_host_config", return_value=True) as notify_mock,
            ):
                # 1. start without --video-path uses saved Mikasa path and settings
                args_start = mod.build_parser().parse_args(["activate"])
                self.assertEqual(mod.cmd_activate(args_start), 0)
                self.assertIn(str(mikasa.resolve()), captured[-1])
                self.assertIn('"CharSize", 10', captured[-1])
                self.assertNotIn("Samurai_ascii.mp4", captured[-1])

                # 2. restart without --video-path tears down plugin, preserves saved Mikasa video + settings, and notifies host
                args_restart = mod.build_parser().parse_args(["activate", "--restart"])
                self.assertEqual(mod.cmd_activate(args_restart), 0)
                self.assertIn('d.wallpaperPlugin = "org.kde.color"', captured[-2])
                self.assertIn(str(mikasa.resolve()), captured[-1])
                self.assertIn('"CharSize", 10', captured[-1])
                self.assertNotIn("Samurai_ascii.mp4", captured[-1])
                self.assertEqual(
                    json.loads(shared_cfg.read_text(encoding="utf-8"))["VideoPath"],
                    str(mikasa.resolve()),
                )
                self.assertEqual(notify_mock.call_args.args[0]["VideoPath"], str(mikasa.resolve()))

                # 3. restart with explicit --video-path selects supplied video instead of saved video
                args_restart_override = mod.build_parser().parse_args(["activate", "--restart", "--video-path", str(other)])
                self.assertEqual(mod.cmd_activate(args_restart_override), 0)
                self.assertIn('d.wallpaperPlugin = "org.kde.color"', captured[-2])
                self.assertIn(str(other.resolve()), captured[-1])
                self.assertEqual(json.loads(shared_cfg.read_text(encoding="utf-8"))["VideoPath"], str(other.resolve()))

                # 4. start with explicit --video-path overrides saved path
                args_override = mod.build_parser().parse_args(["activate", "--video-path", str(mikasa)])
                self.assertEqual(mod.cmd_activate(args_override), 0)
                self.assertIn(str(mikasa.resolve()), captured[-1])
                self.assertEqual(json.loads(shared_cfg.read_text(encoding="utf-8"))["VideoPath"], str(mikasa.resolve()))

                # 4. invalid/missing saved path fails clearly without falling back to Samurai
                missing = root / "missing-video.mp4"
                shared_cfg.write_text(json.dumps({"VideoPath": str(missing)}), encoding="utf-8")
                with self.assertRaises(RuntimeError) as ctx:
                    mod.cmd_activate(mod.build_parser().parse_args(["activate"]))
                self.assertIn("does not exist", str(ctx.exception))

    def test_legacy_luffy_config_migrates_to_samurai_while_preserving_custom_video(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_file = root / "config.json"
            samurai = root / "Samurai_ascii.mp4"
            samurai.write_bytes(b"fake-samurai")
            missing_samurai = root / "absent" / "Samurai_ascii.mp4"

            # 1. Asset-present: Legacy Luffy path migrates to Samurai while preserving user tuning settings
            cfg_file.write_text(
                json.dumps({
                    "VideoPath": "/home/user/.local/share/ascii-wallpaper/luffy-h264.mp4",
                    "CharSize": 12,
                    "Brightness": 0.15,
                    "TransitionDurationMs": 1800,
                }),
                encoding="utf-8",
            )
            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", cfg_file),
                mock.patch.object(mod, "DEFAULT_VIDEO_PATH", samurai),
                mock.patch.object(mod, "DEFAULT_DATA_VIDEO_PATH", missing_samurai),
            ):
                migrated = mod.load_shared_config()
            self.assertEqual(migrated["VideoPath"], str(samurai))
            self.assertEqual(migrated["CharSize"], 12)
            self.assertEqual(migrated["TransitionDurationMs"], 1800)

            # 2. Asset-absent (clean public checkout): Legacy Luffy path clears to "" (never points to missing file)
            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", cfg_file),
                mock.patch.object(mod, "DEFAULT_VIDEO_PATH", missing_samurai),
                mock.patch.object(mod, "DEFAULT_DATA_VIDEO_PATH", missing_samurai),
            ):
                migrated_absent = mod.load_shared_config()
            self.assertEqual(migrated_absent["VideoPath"], "")
            self.assertEqual(migrated_absent["CharSize"], 12)
            self.assertEqual(migrated_absent["TransitionDurationMs"], 1800)

            # 3. Custom user video is NEVER overwritten by migration (with or without Samurai present)
            custom_path = "/home/user/Videos/my-custom-wallpaper.mp4"
            cfg_file.write_text(json.dumps({"VideoPath": custom_path, "CharSize": 8}), encoding="utf-8")
            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", cfg_file),
                mock.patch.object(mod, "DEFAULT_VIDEO_PATH", missing_samurai),
                mock.patch.object(mod, "DEFAULT_DATA_VIDEO_PATH", missing_samurai),
            ):
                preserved = mod.load_shared_config()
            self.assertEqual(preserved["VideoPath"], custom_path)
            self.assertEqual(preserved["CharSize"], 8)

    def test_status_reports_active_saved_video_and_stop_preserves_backup(self) -> None:
        import importlib.util
        import io
        from contextlib import redirect_stdout

        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_file = root / "previous-wallpaper.json"
            applets_rc = root / "plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.write_text("[Containments][213]\nwallpaperplugin=org.kde.image\n", encoding="utf-8")

            backup_payload = {
                "version": 1,
                "desktops": [
                    {
                        "id": 213,
                        "screen": 0,
                        "wallpaperPlugin": "org.kde.image",
                        "groups": {"General": {"Image": "file:///miles-morales.jpg"}},
                    }
                ],
            }
            state_file.write_text(json.dumps(backup_payload), encoding="utf-8")

            live_after_start = [
                {
                    "id": 213,
                    "screen": 0,
                    "wallpaperPlugin": "org.ascii.wallpaper",
                    "general": {"VideoPath": "/home/mukilan/Pictures/livewall/mikasa-ackerman-aot.1920x1080.mp4"},
                }
            ]
            buf = io.StringIO()
            with mock.patch.object(mod, "query_live_desktops", return_value=live_after_start), redirect_stdout(buf):
                rc = mod.cmd_status(mod.build_parser().parse_args(["status"]))
            self.assertEqual(rc, 0)
            self.assertIn("mikasa-ackerman-aot.1920x1080.mp4", buf.getvalue())
            self.assertIn("ASCII Wallpaper", buf.getvalue())
            self.assertNotIn("org.ascii.wallpaper", buf.getvalue())
            self.assertNotIn("org.ascii.luffy", buf.getvalue())

            # stop / restore restores previous wallpaper and keeps backup semantics intact
            live_after_restore = [
                {
                    "id": 213,
                    "screen": 0,
                    "wallpaperPlugin": "org.kde.image",
                    "general": {"Image": "file:///miles-morales.jpg"},
                }
            ]
            with (
                mock.patch.object(mod, "APPLETS_RC", applets_rc),
                mock.patch.object(mod, "query_live_desktops", side_effect=[live_after_start, live_after_restore]),
                mock.patch.object(mod, "run_plasma_script", return_value=""),
            ):
                rc_restore = mod.cmd_restore(mod.build_parser().parse_args(["restore", "--state-file", str(state_file)]))
            self.assertEqual(rc_restore, 0)
            self.assertTrue(state_file.is_file())


class TestHostVideoResolutionAndErrors(unittest.TestCase):
    @unittest.skipUnless(BUILD_HOST_BIN.is_file(), "Built ascii-wallpaper-host required")
    def test_missing_or_unsupported_configured_video_reports_error_without_luffy_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_dir = root / "xdg_cfg" / "ascii-wallpaper"
            cfg_dir.mkdir(parents=True)
            missing_video = root / "Downloads" / "deleted custom movie.mp4"
            (cfg_dir / "config.json").write_text(
                json.dumps({"VideoPath": str(missing_video)}),
                encoding="utf-8",
            )
            env = {
                **os.environ,
                "XDG_CONFIG_HOME": str(root / "xdg_cfg"),
                "QT_QPA_PLATFORM": "offscreen",
            }
            dbus_wrap = ["dbus-run-session", "--"] if shutil.which("dbus-run-session") else []
            proc = subprocess.run(
                [*dbus_wrap, str(BUILD_HOST_BIN), "--backend", "window"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(str(missing_video), proc.stderr)
            self.assertIn("Select another video in Settings", proc.stderr)

            # Unsupported non-video file in mounted path
            bad_file = root / "mnt" / "storage" / "not a video.txt"
            bad_file.parent.mkdir(parents=True)
            bad_file.write_text("not an mp4", encoding="utf-8")
            (cfg_dir / "config.json").write_text(
                json.dumps({"VideoPath": str(bad_file)}),
                encoding="utf-8",
            )
            proc_bad = subprocess.run(
                [*dbus_wrap, str(BUILD_HOST_BIN), "--backend", "window"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc_bad.returncode, 0)
            self.assertIn(str(bad_file), proc_bad.stderr)

    @unittest.skipUnless(
        BUILD_HOST_BIN.is_file() and bool(shutil.which("ffmpeg")),
        "Built host and ffmpeg required for offscreen video tests",
    )
    def test_custom_mp4_in_downloads_with_spaces_starts_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads = root / "Downloads" / "My Wallpapers"
            downloads.mkdir(parents=True)
            custom_mp4 = downloads / "test clip #1.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=blue:s=320x180:d=0.4",
                    "-c:v",
                    "libx264",
                    str(custom_mp4),
                ],
                check=True,
                capture_output=True,
            )

            cfg_dir = root / "xdg_cfg" / "ascii-wallpaper"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "config.json").write_text(
                json.dumps({"VideoPath": str(custom_mp4)}),
                encoding="utf-8",
            )
            env = {
                **os.environ,
                "XDG_CONFIG_HOME": str(root / "xdg_cfg"),
                "QT_QPA_PLATFORM": "offscreen",
            }
            dbus_wrap = ["dbus-run-session", "--"] if shutil.which("dbus-run-session") else []
            proc = subprocess.run(
                [*dbus_wrap, str(BUILD_HOST_BIN), "--backend", "window", "--quit-after", "350"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            # Config must remain untouched with custom absolute path
            saved = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["VideoPath"], str(custom_mp4))

    @unittest.skipUnless(
        BUILD_HOST_BIN.is_file() and bool(shutil.which("ffmpeg")) and bool(shutil.which("dbus-run-session")) and bool(shutil.which("qdbus6")),
        "Built host, ffmpeg, dbus-run-session, and qdbus6 required for live MediaPlayer restart test",
    )
    def test_mediaplayer_switches_to_selected_restart_video(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mikasa = root / "mikasa.mp4"
            luffy = root / "luffy.mp4"
            for color_name, duration_s, out_path in (("red", "2.0", mikasa), ("blue", "3.0", luffy)):
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={color_name}:s=320x180:d={duration_s}",
                        "-c:v",
                        "libx264",
                        str(out_path),
                    ],
                    check=True,
                    capture_output=True,
                )

            home_dir = root / "home"
            cfg_dir = home_dir / ".config" / "ascii-wallpaper"
            data_dir = home_dir / ".local" / "share" / "ascii-wallpaper"
            state_dir = home_dir / ".local" / "state" / "ascii-wallpaper"
            cache_dir = home_dir / ".cache" / "ascii-wallpaper"
            runtime_dir = root / "runtime"
            for d in (cfg_dir, data_dir, state_dir, cache_dir, runtime_dir):
                d.mkdir(parents=True, exist_ok=True)
            runtime_dir.chmod(0o700)

            cfg_file = cfg_dir / "config.json"
            cfg_file.write_text(json.dumps({"VideoPath": str(mikasa)}), encoding="utf-8")

            driver = root / "driver.py"
            driver.write_text(
                f"""import json, os, subprocess, sys, threading, time
env = os.environ.copy()
host = subprocess.Popen(
    [{str(BUILD_HOST_BIN)!r}, "--backend", "window"],
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)
stdout_lines = []
stderr_lines = []
io_lock = threading.Lock()

def _drain(stream, bucket):
    assert stream is not None
    for line in stream:
        with io_lock:
            bucket.append(line)

t_out = threading.Thread(target=_drain, args=(host.stdout, stdout_lines), daemon=True)
t_err = threading.Thread(target=_drain, args=(host.stderr, stderr_lines), daemon=True)
t_out.start()
t_err.start()

def _qdbus_prop(prop):
    return subprocess.run(
        ["qdbus6", "org.ascii.wallpaper.Control", "/Control", f"org.ascii.wallpaper.Control.{{prop}}"],
        env=env,
        capture_output=True,
        text=True,
    )

def _snapshot_diagnostics(last_dbus):
    rc = host.poll()
    state = "running" if rc is None else f"exited({{rc}})"
    with io_lock:
        out_txt = "".join(stdout_lines)
        err_txt = "".join(stderr_lines)
    return (
        f"host_state={{state}}\\n"
        f"dbus={{json.dumps(last_dbus)}}\\n"
        f"--- host stdout ---\\n{{out_txt}}"
        f"--- host stderr ---\\n{{err_txt}}"
    )

def _wait_for_pipeline(expected_name, min_dur_ms, max_dur_ms):
    last_dbus = {{}}
    for _ in range(100):
        if host.poll() is not None:
            break
        vp = _qdbus_prop("videoPath")
        pl = _qdbus_prop("playing")
        dur = _qdbus_prop("durationMs")
        err = _qdbus_prop("errorText")
        last_dbus = {{
            "videoPath": (vp.returncode, vp.stdout.strip(), vp.stderr.strip()),
            "playing": (pl.returncode, pl.stdout.strip(), pl.stderr.strip()),
            "durationMs": (dur.returncode, dur.stdout.strip(), dur.stderr.strip()),
            "errorText": (err.returncode, err.stdout.strip(), err.stderr.strip()),
        }}
        if vp.returncode == 0 and pl.returncode == 0 and dur.returncode == 0:
            dur_val = int(dur.stdout.strip()) if dur.stdout.strip().isdigit() else -1
            if (
                expected_name in vp.stdout
                and pl.stdout.strip().lower() == "true"
                and min_dur_ms <= dur_val <= max_dur_ms
            ):
                return last_dbus
        time.sleep(0.1)
    raise RuntimeError(
        f"Timed out waiting for MediaPlayer pipeline {{expected_name}}:\\n"
        + _snapshot_diagnostics(last_dbus)
    )

try:
    # Wait for org.ascii.wallpaper.Control and active MediaPlayer playback of mikasa.mp4 (~2000ms)
    _wait_for_pipeline("mikasa.mp4", 1500, 2500)

    payload = json.dumps({{"VideoPath": {str(luffy)!r}, "ApplyReason": "startup", "ApplySeq": 2, "Paused": False}})
    r2 = subprocess.run(
        ["qdbus6", "org.ascii.wallpaper.Control", "/Control", "org.ascii.wallpaper.Control.applyWallpaperConfig", payload],
        env=env,
        capture_output=True,
        text=True,
    )
    if r2.returncode != 0:
        raise RuntimeError(f"qdbus6 applyWallpaperConfig failed: {{r2.stderr}}")

    # Verify running MediaPlayer pipeline switches to luffy.mp4 (~3000ms)
    _wait_for_pipeline("luffy.mp4", 2500, 3500)
finally:
    host.terminate()
    try:
        host.wait(timeout=5)
    except subprocess.TimeoutExpired:
        host.kill()
        host.wait()
    t_out.join(timeout=2)
    t_err.join(timeout=2)
with io_lock:
    sys.stdout.write("".join(stdout_lines))
    sys.stderr.write("".join(stderr_lines))
""",
                encoding="utf-8",
            )

            env = {
                **os.environ,
                "HOME": str(home_dir),
                "XDG_CONFIG_HOME": str(home_dir / ".config"),
                "XDG_DATA_HOME": str(home_dir / ".local" / "share"),
                "XDG_STATE_HOME": str(home_dir / ".local" / "state"),
                "XDG_CACHE_HOME": str(home_dir / ".cache"),
                "XDG_RUNTIME_DIR": str(runtime_dir),
                "QT_QPA_PLATFORM": "offscreen",
                "LIBGL_ALWAYS_SOFTWARE": "1",
            }
            proc = subprocess.run(
                ["dbus-run-session", "--", sys.executable, str(driver)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)


    @unittest.skipUnless(
        BUILD_HOST_BIN.is_file() and (REPO_ROOT / "assets" / "Samurai_ascii.mp4").is_file(),
        "Built host and Samurai_ascii.mp4 required for default Samurai playback test",
    )
    def test_first_launch_loads_and_plays_samurai_default_video(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_dir = root / "xdg_cfg" / "ascii-wallpaper"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "config.json").write_text(json.dumps({"VideoPath": ""}), encoding="utf-8")
            env = {
                **os.environ,
                "XDG_CONFIG_HOME": str(root / "xdg_cfg"),
                "QT_QPA_PLATFORM": "offscreen",
            }
            dbus_wrap = ["dbus-run-session", "--"] if shutil.which("dbus-run-session") else []
            proc = subprocess.run(
                [*dbus_wrap, str(BUILD_HOST_BIN), "--backend", "window", "--quit-after", "400"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Samurai_ascii.mp4", proc.stderr)

    def test_samurai_assets_and_readme_links_and_ui_labels(self) -> None:
        import re
        import struct

        samurai_mp4 = REPO_ROOT / "assets" / "Samurai_ascii.mp4"
        ascii_png = REPO_ROOT / "assets" / "ascii-frame.png"
        ref_png = REPO_ROOT / "assets" / "reference.png"
        self.assertTrue(ascii_png.is_file(), "assets/ascii-frame.png must exist")
        self.assertTrue(ref_png.is_file(), "assets/reference.png must exist")
        if samurai_mp4.is_file():
            self.assertGreater(samurai_mp4.stat().st_size, 0)

        for png_path in (ascii_png, ref_png):
            data = png_path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", f"{png_path.name} must be a valid PNG")
            w, h = struct.unpack(">II", data[16:24])
            self.assertGreaterEqual(w, 1280)
            self.assertGreaterEqual(h, 720)

        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("luffy-h264.mp4", readme)
        for rel in re.findall(r"(?:src|href)=\"(assets/[^\"]+)\"|!\[[^\]]*\]\((assets/[^)]+)\)", readme):
            target = rel[0] or rel[1]
            self.assertTrue((REPO_ROOT / target).is_file(), f"README asset missing: {target}")

        settings_qml = (REPO_ROOT / "wallpaper" / "contents" / "ui" / "SettingsWindow.qml").read_text(encoding="utf-8")
        self.assertNotIn("luffy", settings_qml.lower())
        install_sh = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        self.assertNotIn("Luffy", install_sh)

    def test_fresh_activation_without_bundled_samurai_succeeds_cleanly(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing_samurai = root / "nonexistent" / "Samurai_ascii.mp4"
            shared_cfg = root / "config.json"
            live_state = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.kde.image", "general": {}}]

            def fake_run_script(script: str) -> str:
                if 'd.wallpaperPlugin = "org.ascii.wallpaper"' in script:
                    live_state[0]["wallpaperPlugin"] = "org.ascii.wallpaper"
                return ""

            with (
                mock.patch.object(mod, "DEFAULT_VIDEO_PATH", missing_samurai),
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", shared_cfg),
                mock.patch.object(mod, "APPLETS_RC", root / "appletsrc"),
                mock.patch.object(mod, "query_live_desktops", side_effect=lambda: list(live_state)),
                mock.patch.object(mod, "run_plasma_script", side_effect=fake_run_script),
                mock.patch.object(mod, "notify_live_host_config", return_value=True),
            ):
                rc = mod.cmd_activate(mod.build_parser().parse_args(["activate"]))
            self.assertEqual(rc, 0)
            self.assertEqual(live_state[0]["wallpaperPlugin"], "org.ascii.wallpaper")

    def test_upgrade_from_legacy_org_ascii_luffy_preserves_backup_and_migrates(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_file = root / "previous-wallpaper.json"
            state_file.write_text('{"version": 1, "desktops": [{"id": 213, "wallpaperPlugin": "org.kde.image"}]}', encoding="utf-8")
            applets_rc = root / "plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.write_text("[Containments][213]\nwallpaperplugin=org.ascii.luffy\n", encoding="utf-8")

            # cmd_backup must preserve existing backup when legacy org.ascii.luffy is active
            with mock.patch.object(mod, "query_live_desktops", return_value=[{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.luffy", "general": {}}]):
                rc_backup = mod.cmd_backup(mod.build_parser().parse_args(["backup", "--state-file", str(state_file)]))
            self.assertEqual(rc_backup, 0)
            self.assertIn("org.kde.image", state_file.read_text(encoding="utf-8"))

            # cmd_activate migrates live org.ascii.luffy -> org.ascii.wallpaper and updates appletsrc
            live_state = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.luffy", "general": {}}]
            captured: list[str] = []

            def fake_run_script(script: str) -> str:
                captured.append(script)
                if 'd.wallpaperPlugin = "org.ascii.wallpaper"' in script:
                    live_state[0]["wallpaperPlugin"] = "org.ascii.wallpaper"
                return ""

            shared_cfg = root / "config.json"
            custom_video = root / "user-video.mp4"
            custom_video.write_bytes(b"fake-mp4")
            shared_cfg.write_text(json.dumps({"VideoPath": str(custom_video)}), encoding="utf-8")
            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", shared_cfg),
                mock.patch.object(mod, "APPLETS_RC", applets_rc),
                mock.patch.object(mod, "validate_video_file", return_value=str(custom_video.resolve())),
                mock.patch.object(mod, "query_live_desktops", side_effect=lambda: list(live_state)),
                mock.patch.object(mod, "run_plasma_script", side_effect=fake_run_script),
                mock.patch.object(mod, "notify_live_host_config", return_value=True),
            ):
                rc_act = mod.cmd_activate(mod.build_parser().parse_args(["activate"]))
            self.assertEqual(rc_act, 0)
            self.assertIn("org.ascii.wallpaper", applets_rc.read_text(encoding="utf-8"))
            self.assertNotIn("org.ascii.luffy", applets_rc.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
