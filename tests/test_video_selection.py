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
    def test_cli_start_uses_saved_and_restart_defaults_to_luffy(self) -> None:
        fake_backend = mock.MagicMock(spec=Plasma6Backend)
        with mock.patch("wallpaper_ctl.select_backend", return_value=(fake_backend, mock.MagicMock(), mock.MagicMock())):
            self.assertEqual(wallpaper_ctl.main(["start"]), 0)
            _, start_kw = fake_backend.start.call_args
            self.assertIsNone(start_kw["video_path"])

            self.assertEqual(wallpaper_ctl.main(["restart"]), 0)
            _, restart_kw = fake_backend.restart.call_args
            self.assertEqual(restart_kw["video_path"], str(wallpaper_ctl.DEFAULT_VIDEO_PATH))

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
                mock.patch.object(mod, "query_live_desktops", return_value=[{"id": 1, "screen": 0, "wallpaperPlugin": "org.ascii.luffy", "general": {"VideoPath": "/mnt/media/custom.mp4"}}]),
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
                self.assertNotIn("luffy-h264.mp4", captured[-1])

                # 2. restart without --video-path tears down plugin, selects default Luffy video, updates config.json, and notifies host
                args_restart = mod.build_parser().parse_args(["activate", "--restart"])
                self.assertEqual(mod.cmd_activate(args_restart), 0)
                self.assertIn('d.wallpaperPlugin = "org.kde.color"', captured[-2])
                self.assertIn(str(mod.DEFAULT_VIDEO_PATH.resolve()), captured[-1])
                self.assertEqual(
                    json.loads(shared_cfg.read_text(encoding="utf-8"))["VideoPath"],
                    str(mod.DEFAULT_VIDEO_PATH.resolve()),
                )
                self.assertEqual(notify_mock.call_args.args[0]["VideoPath"], str(mod.DEFAULT_VIDEO_PATH.resolve()))

                # 3. restart with explicit --video-path selects supplied video instead of Luffy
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

                # 4. invalid/missing saved path fails clearly without falling back to Luffy
                missing = root / "missing-video.mp4"
                shared_cfg.write_text(json.dumps({"VideoPath": str(missing)}), encoding="utf-8")
                with self.assertRaises(RuntimeError) as ctx:
                    mod.cmd_activate(mod.build_parser().parse_args(["activate"]))
                self.assertIn("does not exist", str(ctx.exception))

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
                    "wallpaperPlugin": "org.ascii.luffy",
                    "general": {"VideoPath": "/home/mukilan/Pictures/livewall/mikasa-ackerman-aot.1920x1080.mp4"},
                }
            ]
            buf = io.StringIO()
            with mock.patch.object(mod, "query_live_desktops", return_value=live_after_start), redirect_stdout(buf):
                rc = mod.cmd_status(mod.build_parser().parse_args(["status"]))
            self.assertEqual(rc, 0)
            self.assertIn("mikasa-ackerman-aot.1920x1080.mp4", buf.getvalue())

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
            for color_name, out_path in (("red", mikasa), ("blue", luffy)):
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={color_name}:s=320x180:d=2.0",
                        "-c:v",
                        "libx264",
                        str(out_path),
                    ],
                    check=True,
                    capture_output=True,
                )

            cfg_dir = root / "xdg_cfg" / "ascii-wallpaper"
            cfg_dir.mkdir(parents=True)
            cfg_file = cfg_dir / "config.json"
            cfg_file.write_text(json.dumps({"VideoPath": str(mikasa)}), encoding="utf-8")

            driver = root / "driver.py"
            driver.write_text(
                f"""import json, os, subprocess, sys, time
env = os.environ.copy()
host = subprocess.Popen(
    [{str(BUILD_HOST_BIN)!r}, "--backend", "window"],
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)
try:
    # Wait for org.ascii.luffy.Control to register and Mikasa to start
    ready = False
    for _ in range(40):
        r = subprocess.run(["qdbus6", "org.ascii.luffy.Control", "/Control", "org.ascii.luffy.Control.videoPath"], env=env, capture_output=True, text=True)
        if r.returncode == 0 and "mikasa.mp4" in r.stdout:
            ready = True
            break
        time.sleep(0.1)
    if not ready:
        raise RuntimeError("Host never became ready with mikasa.mp4")

    payload = json.dumps({{"VideoPath": {str(luffy)!r}, "ApplyReason": "startup", "ApplySeq": 2, "Paused": False}})
    r2 = subprocess.run(["qdbus6", "org.ascii.luffy.Control", "/Control", "org.ascii.luffy.Control.applyWallpaperConfig", payload], env=env, capture_output=True, text=True)
    if r2.returncode != 0:
        raise RuntimeError(f"qdbus6 applyWallpaperConfig failed: {{r2.stderr}}")

    switched = False
    for _ in range(40):
        r3 = subprocess.run(["qdbus6", "org.ascii.luffy.Control", "/Control", "org.ascii.luffy.Control.videoPath"], env=env, capture_output=True, text=True)
        if r3.returncode == 0 and "luffy.mp4" in r3.stdout:
            switched = True
            break
        time.sleep(0.1)
    if not switched:
        raise RuntimeError("Running host did not switch to luffy.mp4")
finally:
    host.terminate()
    try:
        out, err = host.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        host.kill()
        out, err = host.communicate()
sys.stderr.write(err)
""",
                encoding="utf-8",
            )

            env = {
                **os.environ,
                "XDG_CONFIG_HOME": str(root / "xdg_cfg"),
                "QT_QPA_PLATFORM": "offscreen",
            }
            proc = subprocess.run(
                ["dbus-run-session", "--", sys.executable, str(driver)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(f"url=file://{mikasa}", proc.stderr)
            self.assertIn(f"url=file://{luffy}", proc.stderr)


if __name__ == "__main__":
    unittest.main()
