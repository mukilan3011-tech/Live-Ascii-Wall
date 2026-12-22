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
    def test_cli_start_and_restart_do_not_force_default_luffy_override(self) -> None:
        fake_backend = mock.MagicMock(spec=Plasma6Backend)
        with mock.patch("wallpaper_ctl.select_backend", return_value=(fake_backend, mock.MagicMock(), mock.MagicMock())):
            self.assertEqual(wallpaper_ctl.main(["start"]), 0)
            _, start_kw = fake_backend.start.call_args
            self.assertIsNone(start_kw["video_path"])

            self.assertEqual(wallpaper_ctl.main(["restart"]), 0)
            _, restart_kw = fake_backend.restart.call_args
            self.assertIsNone(restart_kw["video_path"])

            custom = "/tmp/Downloads/My Custom Video (1080p).mp4"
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
            shared_cfg.write_text(json.dumps({"VideoPath": "/mnt/media/custom.mp4"}), encoding="utf-8")
            with (
                mock.patch.object(mod, "DEFAULT_CONFIG_FILE", shared_cfg),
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
            self.assertNotIn('"VideoPath"', captured_scripts[0])
            self.assertEqual(json.loads(shared_cfg.read_text(encoding="utf-8"))["VideoPath"], "/mnt/media/custom.mp4")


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


if __name__ == "__main__":
    unittest.main()
