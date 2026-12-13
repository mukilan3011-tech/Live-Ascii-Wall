"""Unit tests for wallpaper_ctl.py backend selection and mocked dispatch."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import wallpaper_ctl  # noqa: E402
from backends import (  # noqa: E402
    BackendUnsupportedError,
    Plasma6Backend,
)


class TestBackendSelectionAndDispatch(unittest.TestCase):
    def test_selects_plasma6_for_kde_plasma6(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            os_rel = Path(d) / "os-release"
            os_rel.write_text('ID=arch\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")

            backend, distro, env_info = wallpaper_ctl.select_backend(
                env={"XDG_CURRENT_DESKTOP": "KDE", "KDE_SESSION_VERSION": "6", "XDG_SESSION_TYPE": "wayland"},
                os_release_path=os_rel,
                running_processes={"plasmashell"},
            )
            self.assertIsInstance(backend, Plasma6Backend)
            self.assertEqual(distro.id, "arch")
            self.assertEqual(env_info.desktop, "plasma6")

    def test_unsupported_desktops_rejected_including_hyprland(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            os_rel = Path(d) / "os-release"
            os_rel.write_text('ID=arch\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")

            with self.assertRaises(BackendUnsupportedError) as ctx:
                wallpaper_ctl.select_backend(
                    env={
                        "XDG_CURRENT_DESKTOP": "Hyprland",
                        "HYPRLAND_INSTANCE_SIGNATURE": "sig1",
                        "WAYLAND_DISPLAY": "wayland-1",
                    },
                    os_release_path=os_rel,
                    running_processes={"Hyprland"},
                )
            self.assertIn("hyprland", str(ctx.exception).lower())
            self.assertIn("plasma6", str(ctx.exception).lower())

    def test_blocked_and_unsupported_sessions_raise_informative_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            os_rel = Path(d) / "os-release"
            os_rel.write_text('ID=arch\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")

            with self.assertRaises(BackendUnsupportedError) as ctx:
                wallpaper_ctl.select_backend(
                    override="gnome",
                    env={"XDG_SESSION_TYPE": "wayland"},
                    os_release_path=os_rel,
                )
            msg = str(ctx.exception)
            self.assertIn("gnome", msg.lower())
            self.assertIn("plasma6", msg.lower())

            with self.assertRaises(BackendUnsupportedError):
                wallpaper_ctl.select_backend(
                    override="cinnamon",
                    env={"XDG_SESSION_TYPE": "wayland"},
                    os_release_path=os_rel,
                )

    def test_cli_detect_json(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = wallpaper_ctl.main(["--backend", "hyprland", "detect", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["desktop"]["desktop"], "hyprland")
        self.assertFalse(parsed["compatibility"]["implemented"])
        self.assertFalse(parsed["compatibility"]["verified"])
        self.assertEqual(parsed["compatibility"]["status_label"], "unsupported")

    def test_cli_dispatches_to_selected_backend(self) -> None:
        fake_backend = mock.MagicMock(spec=Plasma6Backend)
        fake_backend.status.return_value = {"backend": "plasma6", "active": True, "running": True, "paused": False}
        fake_backend.validate_restoration.return_value = True

        with mock.patch("wallpaper_ctl.select_backend", return_value=(fake_backend, mock.MagicMock(), mock.MagicMock())):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(wallpaper_ctl.main(["status", "--json"]), 0)
            self.assertTrue(json.loads(buf.getvalue())["active"])

            self.assertEqual(wallpaper_ctl.main(["start", "--video-path", "/tmp/a.mp4", "--char-size", "8"]), 0)
            fake_backend.start.assert_called_once()
            _, kwargs = fake_backend.start.call_args
            self.assertEqual(kwargs["video_path"], "/tmp/a.mp4")
            self.assertEqual(list(kwargs["extra_args"]), ["--char-size", "8"])

            self.assertEqual(wallpaper_ctl.main(["stop"]), 0)
            fake_backend.stop.assert_called_once()

            self.assertEqual(wallpaper_ctl.main(["restart"]), 0)
            fake_backend.restart.assert_called_once()

            with redirect_stdout(io.StringIO()):
                self.assertEqual(wallpaper_ctl.main(["validate-restore"]), 0)
            fake_backend.validate_restoration.assert_called_once()

    def test_cli_returns_exit_code_2_for_unimplemented_backend(self) -> None:
        for unsupported in ("gnome", "hyprland"):
            with self.subTest(backend=unsupported):
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = wallpaper_ctl.main(["--backend", unsupported, "status"])
                self.assertEqual(rc, 2)
                self.assertIn(unsupported, err.getvalue().lower())

    def test_ascii_wallpaper_settings_dispatch_unchanged(self) -> None:
        import os
        import subprocess

        cli_path = SCRIPTS_DIR / "ascii-wallpaper"
        with tempfile.TemporaryDirectory() as d:
            fake_scripts = Path(d) / "scripts"
            fake_scripts.mkdir()
            # Copy ascii-wallpaper into temp dir and provide stub run.sh to record exact args & env
            cli_copy = fake_scripts / "ascii-wallpaper"
            cli_copy.write_text(cli_path.read_text(encoding="utf-8"), encoding="utf-8")
            cli_copy.chmod(0o755)

            marker = Path(d) / "captured.txt"
            stub_run = fake_scripts / "run.sh"
            stub_run.write_text(
                f"#!/usr/bin/env bash\nprintf '%s|%s\\n' \"${{QT_QUICK_CONTROLS_STYLE:-}}\" \"$*\" > '{marker}'\n",
                encoding="utf-8",
            )
            stub_run.chmod(0o755)

            proc = subprocess.run(
                [str(cli_copy), "settings", "--unexpected-extra-arg"],
                capture_output=True,
                text=True,
                check=False,
                env={**os.environ, "QT_QUICK_CONTROLS_STYLE": "Fusion"},
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(marker.read_text(encoding="utf-8").strip(), "Basic|--settings")

    def test_cli_detect_plasma6_on_arch(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            os_rel = Path(d) / "os-release"
            os_rel.write_text('ID=arch\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")
            backend, distro, env_info = wallpaper_ctl.select_backend(
                env={
                    "XDG_CURRENT_DESKTOP": "KDE",
                    "KDE_SESSION_VERSION": "6",
                    "XDG_SESSION_TYPE": "x11",
                },
                os_release_path=os_rel,
                running_processes={"plasmashell"},
            )
            self.assertIsInstance(backend, Plasma6Backend)
            self.assertEqual(distro.id, "arch")
            self.assertEqual(env_info.desktop, "plasma6")


if __name__ == "__main__":
    unittest.main()
