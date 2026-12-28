"""Unit tests for Plasma6Backend delegation to scripts/plasma-wallpaper.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from backends import BackupMissingError, BackendCommandError, Plasma6Backend, RestorationError  # noqa: E402
from desktop_env import DesktopEnvInfo  # noqa: E402


class TestPlasma6Delegation(unittest.TestCase):
    def _make_plasma_env(self, desktop: str = "plasma6", major: int | None = 6) -> DesktopEnvInfo:
        return DesktopEnvInfo(
            desktop=desktop,
            plasma_major=major,
            session_type="wayland",
            compositor="kwin_wayland",
            raw_xdg_current_desktop="KDE",
            raw_xdg_session_desktop="plasma",
            confidence="high",
            notes=(),
        )

    def test_is_supported(self) -> None:
        backend = Plasma6Backend()
        ok, _ = backend.is_supported(self._make_plasma_env("plasma6", 6))
        self.assertTrue(ok)
        ok5, reason = backend.is_supported(self._make_plasma_env("plasma5", 5))
        self.assertFalse(ok5)
        self.assertIn("Plasma 6", reason)

    def test_backup_and_start_delegate_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            fake_script = Path(d) / "plasma-wallpaper.py"
            fake_script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            state_file = Path(d) / "previous-wallpaper.json"
            backend = Plasma6Backend(script_path=fake_script, default_state_file=state_file)

            calls: list[list[str]] = []

            def fake_run(cmd, **_kwargs):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with mock.patch("backends.plasma6.subprocess.run", side_effect=fake_run):
                backend.start(video_path="/tmp/video.mp4", restart=True, extra_args=["--char-size", "8"])

            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][1:], [str(fake_script), "backup", "--state-file", str(state_file)])
            self.assertEqual(
                calls[1][1:],
                [str(fake_script), "activate", "--restart", "--video-path", "/tmp/video.mp4", "--char-size", "8"],
            )

    def test_stop_and_restore_require_backup_and_delegate(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            fake_script = Path(d) / "plasma-wallpaper.py"
            fake_script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            state_file = Path(d) / "previous-wallpaper.json"
            backend = Plasma6Backend(script_path=fake_script, default_state_file=state_file)

            with self.assertRaises(BackupMissingError):
                backend.stop()

            state_file.write_text('{"version": 1, "desktops": []}\n', encoding="utf-8")
            with mock.patch(
                "backends.plasma6.subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, "", ""),
            ) as run_mock:
                backend.stop()
            run_mock.assert_called_once()
            self.assertEqual(
                run_mock.call_args.args[0][1:],
                [str(fake_script), "restore", "--state-file", str(state_file)],
            )

    def test_restore_failure_raises_restoration_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            fake_script = Path(d) / "plasma-wallpaper.py"
            fake_script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            state_file = Path(d) / "previous-wallpaper.json"
            state_file.write_text('{"version": 1, "desktops": []}\n', encoding="utf-8")
            backend = Plasma6Backend(script_path=fake_script, default_state_file=state_file)

            with mock.patch(
                "backends.plasma6.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", "DBus error"),
            ):
                with self.assertRaises(RestorationError):
                    backend.restore_previous()

    def test_delegate_failure_raises_backend_command_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            fake_script = Path(d) / "plasma-wallpaper.py"
            fake_script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            backend = Plasma6Backend(script_path=fake_script)

            with mock.patch(
                "backends.plasma6.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", "boom"),
            ):
                with self.assertRaises(BackendCommandError):
                    backend.backup_previous()

    def test_status_and_validate_restoration_preserve_v1_schema(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            state_file = Path(d) / "previous-wallpaper.json"
            backup = {
                "version": 1,
                "desktops": [
                    {
                        "id": 213,
                        "screen": 0,
                        "wallpaperPlugin": "org.kde.image",
                        "groups": {"General": {"Image": "/home/user/wall.jpg"}},
                    }
                ],
            }
            state_file.write_text(json.dumps(backup), encoding="utf-8")
            backend = Plasma6Backend(default_state_file=state_file)

            live_ascii = [
                {"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.wallpaper", "general": {"Paused": "false"}}
            ]
            with mock.patch.object(backend, "_query_live_desktops", return_value=live_ascii):
                st = backend.status()
                self.assertTrue(st["active"])
                self.assertTrue(st["running"])
                self.assertFalse(st["paused"])
                self.assertFalse(backend.validate_restoration())

            live_restored = [
                {
                    "id": 213,
                    "screen": 0,
                    "wallpaperPlugin": "org.kde.image",
                    "general": {"Image": "/home/user/wall.jpg"},
                }
            ]
            with mock.patch.object(backend, "_query_live_desktops", return_value=live_restored):
                st = backend.status()
                self.assertFalse(st["active"])
                self.assertFalse(st["running"])
                self.assertTrue(backend.validate_restoration())


if __name__ == "__main__":
    unittest.main()
