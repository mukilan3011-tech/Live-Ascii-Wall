"""Unit and mocked lifecycle tests for HyprlandBackend (Phase 4)."""

from __future__ import annotations

import io
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import desktop_env  # noqa: E402
import wallpaper_ctl  # noqa: E402
from backends import BackendCommandError, BackendUnsupportedError, HyprlandBackend  # noqa: E402
from backends.hyprland import HYPR_INCLUDE_MARKER, HYPR_SOURCE_BEGIN, HYPR_SOURCE_END  # noqa: E402


def _make_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _create_stub_host(
    bin_dir: Path,
    *,
    support_layer_shell: bool = True,
    crash_on_start: bool = False,
    record_file: Path | None = None,
) -> Path:
    host_bin = bin_dir / "ascii-wallpaper-host"
    help_backends = "window, layer-shell" if support_layer_shell else "window"
    rec_line = (
        f'sys.stderr.write(""); pathlib.Path({str(record_file)!r}).write_text(json.dumps({{"argv": sys.argv, "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM"), "WAYLAND_DISPLAY": os.environ.get("WAYLAND_DISPLAY")}}), encoding="utf-8")'
        if record_file is not None
        else "pass"
    )
    crash_block = (
        'sys.stderr.write("Simulated layer-shell initialization failure\\n"); sys.exit(2)'
        if crash_on_start
        else "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0));\nwhile True:\n    time.sleep(0.1)"
    )
    _make_executable(
        host_bin,
        f"""#!/usr/bin/env python3
import json, os, pathlib, signal, sys, time
if "--help" in sys.argv:
    print("Desktop surface backend (supported: {help_backends})")
    sys.exit(0)
{rec_line}
{crash_block}
""",
    )
    return host_bin


def _create_stub_hyprctl(bin_dir: Path, monitors_payload: str) -> Path:
    hyprctl = bin_dir / "hyprctl"
    _make_executable(
        hyprctl,
        f"""#!/usr/bin/env bash
if [[ "$*" == *"-j monitors"* ]]; then
    cat <<'JSON'
{monitors_payload}
JSON
    exit 0
fi
exit 1
""",
    )
    return hyprctl


class TestHyprlandDetectionAndSelection(unittest.TestCase):
    def test_detect_and_select_hyprland(self) -> None:
        info = desktop_env.detect_desktop_env(
            env={
                "HYPRLAND_INSTANCE_SIGNATURE": "test_sig_123",
                "XDG_CURRENT_DESKTOP": "Hyprland",
                "WAYLAND_DISPLAY": "wayland-1",
            },
            running_processes={"Hyprland"},
        )
        self.assertEqual(info.desktop, "hyprland")
        self.assertEqual(info.compositor, "Hyprland")
        self.assertEqual(info.session_type, "wayland")
        self.assertEqual(info.confidence, "high")

        backend = HyprlandBackend()
        ok, _ = backend.is_supported(info)
        self.assertTrue(ok)

    def test_rejects_x11_or_non_hyprland(self) -> None:
        backend = HyprlandBackend()
        x11_info = desktop_env.DesktopEnvInfo(
            desktop="hyprland",
            plasma_major=None,
            session_type="x11",
            compositor="Hyprland",
            raw_xdg_current_desktop="Hyprland",
            raw_xdg_session_desktop="hyprland",
            confidence="high",
            notes=(),
        )
        ok_x11, msg_x11 = backend.is_supported(x11_info)
        self.assertFalse(ok_x11)
        self.assertIn("Wayland", msg_x11)

        kde_info = desktop_env.DesktopEnvInfo(
            desktop="plasma6",
            plasma_major=6,
            session_type="wayland",
            compositor="kwin_wayland",
            raw_xdg_current_desktop="KDE",
            raw_xdg_session_desktop="plasma",
            confidence="high",
            notes=(),
        )
        ok_kde, _ = backend.is_supported(kde_info)
        self.assertFalse(ok_kde)


class TestHyprlandLifecycleAndMonitors(unittest.TestCase):
    def _make_backend(self, tmp: str, *, host_bin: Path | None = None, env_extra: dict[str, str] | None = None):
        root = Path(tmp)
        home = root / "home"
        home.mkdir(parents=True, exist_ok=True)
        bin_dir = root / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)

        video = root / "sample.mp4"
        video.write_bytes(b"fake mp4 bytes")

        cfg_file = home / ".config/ascii-wallpaper/config.json"
        cfg_file.parent.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text('{"CharSize": 10, "VideoPath": ""}\n', encoding="utf-8")

        plasma_backup = home / ".local/state/ascii-wallpaper/previous-wallpaper.json"
        plasma_backup.parent.mkdir(parents=True, exist_ok=True)
        plasma_backup.write_text('{"version": 1, "desktops": [{"id": 213}]}\n', encoding="utf-8")

        env = {
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
            "HOME": str(home),
            "WAYLAND_DISPLAY": "wayland-1",
            "HYPRLAND_INSTANCE_SIGNATURE": "sig-42",
            "QT_QPA_PLATFORM": "xcb",
        }
        if env_extra:
            env.update(env_extra)

        backend = HyprlandBackend(
            host_bin=host_bin,
            home_dir=home,
            env=env,
            startup_grace_sec=0.25,
        )
        return root, home, bin_dir, video, cfg_file, plasma_backup, backend

    def test_start_stop_duplicate_prevention_and_plasma_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            rec_file = root / "spawn.json"
            host_bin = _create_stub_host(bin_dir, support_layer_shell=True, record_file=rec_file)
            _create_stub_hyprctl(
                bin_dir,
                json.dumps(
                    [
                        {"name": "eDP-1", "width": 1920, "height": 1080, "scale": 1.0, "disabled": False},
                        {"name": "HDMI-A-1", "width": 2560, "height": 1440, "scale": 1.25, "disabled": False},
                        {"name": "DP-9", "width": 1280, "height": 720, "scale": 1.0, "disabled": True},
                    ]
                ),
            )
            _, home, _, video, cfg_file, plasma_backup, backend = self._make_backend(tmp, host_bin=host_bin)

            try:
                backend.start(video_path=str(video), extra_args=["--char-size", "11"])
                self.assertTrue(rec_file.is_file())
                spawned = json.loads(rec_file.read_text(encoding="utf-8"))
                self.assertIn("--backend", spawned["argv"])
                self.assertIn("layer-shell", spawned["argv"])
                self.assertIn("--char-size", spawned["argv"])
                self.assertEqual(spawned["QT_QPA_PLATFORM"], "wayland")
                self.assertEqual(spawned["WAYLAND_DISPLAY"], "wayland-1")

                st = backend.status()
                self.assertTrue(st["active"])
                self.assertTrue(st["running"])
                self.assertFalse(st["paused"])
                self.assertEqual(st["details"]["state"], "running")
                self.assertEqual(len(st["details"]["pids"]), 1)
                first_pid = st["details"]["pids"][0]
                # Enabled monitors reported dynamically without disabled monitor DP-9
                self.assertEqual([m["name"] for m in st["screens"]], ["eDP-1", "HDMI-A-1"])

                # Duplicate launch prevention: second start keeps the same single PID
                backend.start(video_path=str(video))
                st2 = backend.status()
                self.assertEqual(st2["details"]["pids"], [first_pid])

                # Restart replaces PID and preserves user config + Plasma backup
                backend.restart(video_path=str(video))
                st3 = backend.status()
                self.assertEqual(len(st3["details"]["pids"]), 1)
                self.assertNotEqual(st3["details"]["pids"][0], first_pid)
                self.assertEqual(cfg_file.read_text(encoding="utf-8"), '{"CharSize": 10, "VideoPath": ""}\n')
            finally:
                backend.stop()

            self.assertTrue(backend.validate_restoration())
            st_stopped = backend.status()
            self.assertFalse(st_stopped["active"])
            self.assertFalse(st_stopped["running"])
            self.assertEqual(st_stopped["details"]["state"], "stopped")
            # Idempotent stop when already stopped
            backend.stop()
            # KDE Plasma backup untouched
            self.assertEqual(plasma_backup.read_text(encoding="utf-8"), '{"version": 1, "desktops": [{"id": 213}]}\n')

    def test_status_paused_unsupported_and_failed_states(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            host_bin = _create_stub_host(bin_dir, support_layer_shell=True)
            _, _, _, video, _, _, backend = self._make_backend(tmp, host_bin=host_bin)

            try:
                backend.start(video_path=str(video))
                with mock.patch.object(backend, "_query_dbus_paused", return_value=True):
                    paused_st = backend.status()
                self.assertTrue(paused_st["active"])
                self.assertFalse(paused_st["running"])
                self.assertTrue(paused_st["paused"])
                self.assertEqual(paused_st["details"]["state"], "paused")
            finally:
                backend.stop()

            # Unsupported when host lacks layer-shell support
            no_ls_host = _create_stub_host(bin_dir, support_layer_shell=False)
            backend._explicit_host_bin = no_ls_host
            unsup_st = backend.status()
            self.assertEqual(unsup_st["details"]["state"], "unsupported")
            with self.assertRaises(BackendUnsupportedError):
                backend.start(video_path=str(video))

            # Unsupported when WAYLAND_DISPLAY is missing
            backend._explicit_host_bin = host_bin
            backend._env = {"PATH": str(bin_dir), "HOME": str(backend.home_dir)}
            with self.assertRaises(BackendUnsupportedError):
                backend.start(video_path=str(video))
            self.assertEqual(backend.status()["details"]["state"], "unsupported")

            # Failed state recorded if host crashes during startup
            crash_host = _create_stub_host(bin_dir, support_layer_shell=True, crash_on_start=True)
            backend._explicit_host_bin = crash_host
            backend._env = {
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "HOME": str(backend.home_dir),
                "WAYLAND_DISPLAY": "wayland-1",
                "HYPRLAND_INSTANCE_SIGNATURE": "sig-42",
            }
            with self.assertRaises(BackendCommandError) as ctx:
                backend.start(video_path=str(video))
            self.assertIn("exited unexpectedly", str(ctx.exception))
            failed_st = backend.status()
            self.assertFalse(failed_st["active"])
            self.assertEqual(failed_st["details"]["state"], "failed")
            self.assertIn("Simulated layer-shell initialization failure", failed_st["details"]["error"])

    def test_saved_pid_requires_matching_readable_starttime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, _, _, _, _, _, backend = self._make_backend(tmp)

            with (
                mock.patch("backends.hyprland._is_pid_alive", return_value=True),
                mock.patch(
                    "backends.hyprland._read_proc_cmdline",
                    return_value=["ascii-wallpaper-host", "--backend", "layer-shell"],
                ),
                mock.patch("backends.hyprland._read_proc_starttime", return_value=None),
            ):
                self.assertFalse(backend._is_verified_owned_pid(12345, 100))

            with (
                mock.patch("backends.hyprland._is_pid_alive", return_value=True),
                mock.patch(
                    "backends.hyprland._read_proc_cmdline",
                    return_value=["ascii-wallpaper-host", "--backend", "layer-shell"],
                ),
                mock.patch("backends.hyprland._read_proc_starttime", return_value=99),
            ):
                self.assertFalse(backend._is_verified_owned_pid(12345, 100))

            with (
                mock.patch("backends.hyprland._is_pid_alive", return_value=True),
                mock.patch(
                    "backends.hyprland._read_proc_cmdline",
                    return_value=["ascii-wallpaper-host", "--backend", "layer-shell"],
                ),
                mock.patch("backends.hyprland._read_proc_starttime", return_value=100),
            ):
                self.assertTrue(backend._is_verified_owned_pid(12345, 100))

    def test_stop_never_kills_unrelated_reused_pid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, _, _, _, _, _, backend = self._make_backend(tmp)
            # Launch an unrelated sleep process and forge its PID in hyprland-host.json
            unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
            try:
                backend.state_dir.mkdir(parents=True, exist_ok=True)
                backend.pid_state_file.write_text(
                    json.dumps({"version": 1, "project": "ASCII-Wallpaper", "state": "running", "pid": unrelated.pid}),
                    encoding="utf-8",
                )
                backend.stop()
                self.assertIsNone(unrelated.poll())
                self.assertFalse(backend.pid_state_file.exists())
            finally:
                unrelated.terminate()
                unrelated.wait(timeout=3)

    def test_stop_fails_closed_without_pidfd_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, _, _, _, _, _, backend = self._make_backend(tmp)
            backend.state_dir.mkdir(parents=True, exist_ok=True)
            backend.pid_state_file.write_text(
                '{"pid": 12345, "starttime": 100}',
                encoding="utf-8",
            )

            with (
                mock.patch.object(backend, "_find_running_owned_pids", return_value=[12345]),
                mock.patch("backends.hyprland.os.pidfd_open", None),
                mock.patch("backends.hyprland.signal.pidfd_send_signal", None),
            ):
                with self.assertRaisesRegex(BackendCommandError, "pidfd support"):
                    backend.stop()

            self.assertTrue(backend.pid_state_file.exists())

    def test_stop_retains_state_when_signal_delivery_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, _, _, _, _, _, backend = self._make_backend(tmp)
            backend.state_dir.mkdir(parents=True, exist_ok=True)
            backend.pid_state_file.write_text(
                '{"pid": 12345, "starttime": 100}',
                encoding="utf-8",
            )
            read_fd, write_fd = os.pipe()

            try:
                with (
                    mock.patch.object(backend, "_find_running_owned_pids", return_value=[12345]),
                    mock.patch.object(backend, "_open_verified_pidfds", return_value={12345: read_fd}),
                    mock.patch(
                        "backends.hyprland.signal.pidfd_send_signal",
                        side_effect=PermissionError("simulated permission error"),
                    ),
                ):
                    with self.assertRaisesRegex(BackendCommandError, "Could not send SIGTERM"):
                        backend.stop()

                self.assertTrue(backend.pid_state_file.exists())
            finally:
                os.close(write_fd)

    def test_unsupported_extra_args_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            host_bin = _create_stub_host(bin_dir, support_layer_shell=True)
            _, _, _, video, _, _, backend = self._make_backend(tmp, host_bin=host_bin)
            with self.assertRaises(BackendCommandError):
                backend.start(video_path=str(video), extra_args=["--unknown-flag", "123"])


class TestHyprlandAutostartAndSafety(unittest.TestCase):
    def test_autostart_enable_disable_preserves_user_config_and_avoids_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            hypr_dir = home / ".config/hypr"
            hypr_dir.mkdir(parents=True, exist_ok=True)
            hypr_conf = hypr_dir / "hyprland.conf"
            original_user_cfg = (
                "# User Hyprland configuration\n"
                "monitor=,preferred,auto,1\n"
                "exec-once = waybar\n"
                "bind = SUPER, Return, exec, kitty\n"
            )
            hypr_conf.write_text(original_user_cfg, encoding="utf-8")

            backend = HyprlandBackend(home_dir=home)

            st0 = backend.autostart_status()
            self.assertEqual(st0["mechanism"], "hyprland-exec-once")
            self.assertTrue(st0["independent_autostart"])
            self.assertFalse(st0["enabled"])

            # Enable twice cleanly — must not duplicate source block or touch systemd/XDG
            ok1, _ = backend.autostart_enable()
            ok2, _ = backend.autostart_enable()
            self.assertTrue(ok1)
            self.assertTrue(ok2)

            st1 = backend.autostart_status()
            self.assertTrue(st1["enabled"])
            self.assertEqual(st1["hypr_source_count"], 1)
            self.assertFalse(st1["systemd_unit_present"])
            self.assertFalse(st1["xdg_autostart_present"])
            self.assertFalse((home / ".config/systemd/user").exists())
            self.assertFalse((home / ".config/autostart").exists())

            conf_text = hypr_conf.read_text(encoding="utf-8")
            self.assertIn("exec-once = waybar", conf_text)
            self.assertIn("bind = SUPER, Return, exec, kitty", conf_text)
            self.assertEqual(conf_text.count(HYPR_SOURCE_BEGIN), 1)
            self.assertEqual(conf_text.count(HYPR_SOURCE_END), 1)

            inc_text = backend.hypr_include_file.read_text(encoding="utf-8")
            self.assertIn(HYPR_INCLUDE_MARKER, inc_text)
            self.assertIn("--backend hyprland start", inc_text)

            # Disable removes only project entries, preserving original user hyprland.conf
            ok_dis, _ = backend.autostart_disable()
            self.assertTrue(ok_dis)
            self.assertFalse(backend.hypr_include_file.exists())
            self.assertEqual(hypr_conf.read_text(encoding="utf-8"), original_user_cfg)
            self.assertFalse(backend.autostart_status()["enabled"])

            # Idempotent disable
            ok_dis2, _ = backend.autostart_disable()
            self.assertTrue(ok_dis2)

    def test_custom_include_commands_survive_enable_disable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            hypr_dir = home / ".config/hypr"
            hypr_dir.mkdir(parents=True, exist_ok=True)
            include = hypr_dir / "ascii-wallpaper.conf"
            custom_content = (
                "# My custom Hyprland commands\\n"
                "exec-once = waybar\\n"
                'exec-once = /usr/bin/notify-send "ascii-wallpaper custom"\\n'
            )
            include.write_text(custom_content, encoding="utf-8")

            backend = HyprlandBackend(home_dir=home)
            backend.autostart_enable()
            enabled_text = include.read_text(encoding="utf-8")
            self.assertIn("exec-once = waybar", enabled_text)
            self.assertIn('notify-send "ascii-wallpaper custom"', enabled_text)
            self.assertIn("--backend hyprland start", enabled_text)

            backend.autostart_disable()
            self.assertEqual(include.read_text(encoding="utf-8"), custom_content)

    def test_malformed_source_markers_fail_without_modifying_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            hypr_dir = home / ".config/hypr"
            hypr_dir.mkdir(parents=True, exist_ok=True)
            hypr_conf = hypr_dir / "hyprland.conf"
            original = (
                "monitor=,preferred,auto,1\n"
                f"{HYPR_SOURCE_BEGIN}\n"
                "source = ~/.config/hypr/ascii-wallpaper.conf\n"
            )
            hypr_conf.write_text(original, encoding="utf-8")
            include = hypr_dir / "ascii-wallpaper.conf"
            backend = HyprlandBackend(home_dir=home)

            with self.assertRaises(BackendCommandError):
                backend.autostart_enable()

            self.assertEqual(hypr_conf.read_text(encoding="utf-8"), original)
            self.assertFalse(include.exists())

    def test_unmatched_end_marker_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            hypr_dir = home / ".config/hypr"
            hypr_dir.mkdir(parents=True, exist_ok=True)
            hypr_conf = hypr_dir / "hyprland.conf"
            original = f"monitor=,preferred,auto,1\n{HYPR_SOURCE_END}\n"
            hypr_conf.write_text(original, encoding="utf-8")
            backend = HyprlandBackend(home_dir=home)

            with self.assertRaises(BackendCommandError):
                backend.autostart_enable()

            self.assertEqual(hypr_conf.read_text(encoding="utf-8"), original)
            self.assertFalse(backend.hypr_include_file.exists())

    def test_symlink_managed_dirs_and_files_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            outside = root / "outside"
            outside.mkdir()
            (home / ".config").mkdir(parents=True)
            (home / ".config/hypr").symlink_to(outside)

            backend = HyprlandBackend(home_dir=home)
            with self.assertRaises(BackendCommandError):
                backend.autostart_enable()
            self.assertFalse((outside / "ascii-wallpaper.conf").exists())

            # Also reject symlinked state dir on start
            (home / ".local/state").mkdir(parents=True)
            (home / ".local/state/ascii-wallpaper").symlink_to(outside)
            with self.assertRaises(BackendCommandError):
                backend.start()

    def test_cli_autostart_and_status_formatting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hypr_conf = home / ".config/hypr/hyprland.conf"
            hypr_conf.parent.mkdir(parents=True, exist_ok=True)
            hypr_conf.write_text("exec-once = waybar\n", encoding="utf-8")
            backend = HyprlandBackend(home_dir=home, env={"HOME": str(home)})

            distro = desktop_env.DistroInfo("arch", "arch", (), "Arch Linux", "", "arch", True)
            env_info = desktop_env.DesktopEnvInfo(
                "hyprland", None, "wayland", "Hyprland", "Hyprland", "hyprland", "high", ()
            )
            with mock.patch("wallpaper_ctl.select_backend", return_value=(backend, distro, env_info)):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = wallpaper_ctl.main(["--backend", "hyprland", "autostart", "status"])
                self.assertEqual(rc, 0)
                self.assertIn("hyprland-exec-once", buf.getvalue())
                self.assertIn("Hypr config", buf.getvalue())

                buf_st = io.StringIO()
                with redirect_stdout(buf_st):
                    rc_st = wallpaper_ctl.main(["--backend", "hyprland", "status"])
                self.assertEqual(rc_st, 0)
                self.assertIn("Backend        : hyprland", buf_st.getvalue())


if __name__ == "__main__":
    unittest.main()
