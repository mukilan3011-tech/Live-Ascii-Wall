"""Regression tests for shared PIDFD lifecycle safety and /proc fail-closed checks."""

from __future__ import annotations

import errno
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from backends import BackendCommandError  # noqa: E402
from backends import host_base  # noqa: E402


class _DummyHostBackend(host_base.ManagedHostBackend):
    name = "dummy"
    host_backend = "layer-shell"
    requires_wayland = True
    autostart_desktop_filename = "dummy-host.desktop"
    autostart_only_show_in = "DUMMY;"

    def is_supported(self, env_info):
        _ = env_info
        return True, "ok"


class TestSharedPidfdSafety(unittest.TestCase):
    def test_missing_pidfd_open_fails_closed_without_os_kill(self) -> None:
        with (
            mock.patch.object(host_base.os, "pidfd_open", None, create=True),
            mock.patch("os.kill") as kill_mock,
        ):
            with self.assertRaises(BackendCommandError) as ctx:
                host_base.open_verified_pidfds(
                    [12345],
                    expected_starttimes={12345: 100},
                    verify_fn=lambda _pid, _st: True,
                )
            self.assertIn("pidfd", str(ctx.exception).lower())
            kill_mock.assert_not_called()

    def test_missing_pidfd_send_signal_fails_closed_in_terminate(self) -> None:
        closed: list[int] = []
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "cosmic-host.json"
            state_file.write_text('{"state": "running", "pid": 999}', encoding="utf-8")
            with (
                mock.patch.object(host_base.signal, "pidfd_send_signal", None, create=True),
                mock.patch.object(host_base.os, "close", side_effect=closed.append),
                mock.patch("os.kill") as kill_mock,
            ):
                with self.assertRaises(BackendCommandError) as ctx:
                    host_base.terminate_verified_pidfds(
                        {999: 101},
                        managed_procs={},
                        state_file=state_file,
                    )
                self.assertIn("pidfd", str(ctx.exception).lower())
                kill_mock.assert_not_called()
                self.assertEqual(closed, [101])
                self.assertTrue(state_file.exists())

    def test_pidfd_closed_on_post_open_verification_failure(self) -> None:
        closed: list[int] = []
        fake_stat = mock.Mock(st_uid=os.getuid())
        with (
            mock.patch.object(host_base.os, "pidfd_open", return_value=77, create=True),
            mock.patch.object(host_base.signal, "pidfd_send_signal", create=True) as sig_mock,
            mock.patch.object(host_base.os, "close", side_effect=closed.append),
            mock.patch("backends.host_base.pidfd_exited", return_value=False),
            mock.patch.object(host_base.Path, "stat", return_value=fake_stat),
        ):
            # Post-open verify_fn returns False (e.g. PID reuse detected after pidfd_open)
            opened = host_base.open_verified_pidfds(
                [4242],
                expected_starttimes={4242: 100},
                verify_fn=lambda _pid, _st: False,
            )
        self.assertEqual(opened, {})
        self.assertEqual(closed, [77])
        sig_mock.assert_not_called()

    def test_pidfd_closed_and_sigkill_sent_after_sigterm_timeout(self) -> None:
        closed: list[int] = []
        sent: list[tuple[int, int]] = []

        def fake_send(fd: int, sig: int) -> None:
            sent.append((fd, sig))

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "cosmic-host.json"
            with (
                mock.patch.object(host_base.signal, "pidfd_send_signal", side_effect=fake_send, create=True),
                mock.patch.object(host_base.os, "close", side_effect=closed.append),
                mock.patch("backends.host_base.pidfd_exited", side_effect=[False, False, True]),
                mock.patch("backends.host_base.time.sleep", return_value=None),
                mock.patch("backends.host_base.time.monotonic", side_effect=[0.0, 0.01, 4.0, 4.1, 7.0]),
            ):
                host_base.terminate_verified_pidfds(
                    {5555: 88},
                    managed_procs={},
                    state_file=state_file,
                )

        self.assertEqual(sent, [(88, signal.SIGTERM), (88, signal.SIGKILL)])
        self.assertEqual(closed, [88])

    def test_pidfd_closed_when_send_signal_raises_oserror(self) -> None:
        closed: list[int] = []

        def raise_eperm(_fd: int, _sig: int) -> None:
            raise OSError(errno.EPERM, "Operation not permitted")

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "cosmic-host.json"
            with (
                mock.patch.object(host_base.signal, "pidfd_send_signal", side_effect=raise_eperm, create=True),
                mock.patch.object(host_base.os, "close", side_effect=closed.append),
                mock.patch("backends.host_base.pidfd_exited", return_value=False),
            ):
                with self.assertRaises(BackendCommandError):
                    host_base.terminate_verified_pidfds(
                        {5555: 91},
                        managed_procs={},
                        state_file=state_file,
                    )

        self.assertEqual(closed, [91])

    def test_managed_host_stop_fails_closed_when_pidfd_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
            try:
                fake_bin = root / "ascii-wallpaper-host"
                fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
                state_dir = root / "state"
                state_dir.mkdir(parents=True, exist_ok=True)
                (state_dir / "dummy-host.json").write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "project": "ASCII-Wallpaper",
                            "desktop": "dummy",
                            "state": "running",
                            "backend": "layer-shell",
                            "pid": proc.pid,
                        }
                    ),
                    encoding="utf-8",
                )
                backend = _DummyHostBackend(
                    home_dir=root,
                    env={"HOME": str(root), "WAYLAND_DISPLAY": "wayland-1"},
                    host_bin=fake_bin,
                    state_dir=state_dir,
                )
                with (
                    mock.patch("backends.host_base.is_pid_alive", return_value=True),
                    mock.patch(
                        "backends.host_base.read_proc_cmdline",
                        return_value=[str(fake_bin), "--backend", "layer-shell"],
                    ),
                    mock.patch("backends.host_base.read_proc_starttime", return_value=12345),
                    mock.patch("backends.host_base.read_proc_environ", return_value={"ASCII_WALLPAPER_BACKEND_OWNER": "dummy"}),
                    mock.patch.object(host_base.os, "pidfd_open", None, create=True),
                    mock.patch("os.kill") as kill_mock,
                ):
                    with self.assertRaises(BackendCommandError):
                        backend.stop()
                    kill_mock.assert_not_called()
                    self.assertIsNone(proc.poll())
            finally:
                proc.terminate()
                proc.wait(timeout=3)

    def test_unreadable_proc_environ_fails_closed_for_owned_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backend = _DummyHostBackend(
                env={"HOME": str(root), "XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-1"},
                state_dir=root / "state",
            )
            fake_cmdline = ["/usr/bin/ascii-wallpaper-host", "--backend", "layer-shell"]
            with (
                mock.patch("backends.host_base.read_proc_cmdline", return_value=fake_cmdline),
                mock.patch("backends.host_base.read_proc_environ", return_value=None),
            ):
                self.assertFalse(backend._matches_backend_proc_owner(12345))

            with (
                mock.patch("backends.host_base.read_proc_cmdline", return_value=fake_cmdline),
                mock.patch(
                    "backends.host_base.read_proc_environ",
                    return_value={"ASCII_WALLPAPER_BACKEND_OWNER": "xfce"},
                ),
            ):
                self.assertFalse(backend._matches_backend_proc_owner(12345))

    def test_sibling_claimed_pids_ignores_malformed_wrong_project_and_bool_pids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_dir = root / "state"
            state_dir.mkdir(parents=True, exist_ok=True)
            # Malformed JSON
            (state_dir / "xfce-host.json").write_text("{broken", encoding="utf-8")
            # Wrong project
            (state_dir / "cinnamon-host.json").write_text(
                json.dumps({"project": "OtherProject", "pid": 1111, "state": "running"}),
                encoding="utf-8",
            )
            # Boolean PID (isinstance(True, int) pitfall)
            (state_dir / "hyprland-host.json").write_text(
                json.dumps({"version": 1, "project": "ASCII-Wallpaper", "desktop": "hyprland", "pid": True, "state": "running"}),
                encoding="utf-8",
            )
            # Valid sibling PID
            (state_dir / "other-host.json").write_text(
                json.dumps({"version": 1, "project": "ASCII-Wallpaper", "desktop": "other", "pid": 2222, "state": "running"}),
                encoding="utf-8",
            )
            backend = _DummyHostBackend(
                home_dir=root,
                state_dir=state_dir,
                env={"HOME": str(root), "XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-1"},
            )
            # Model the valid sibling PID as live; the other records must still be ignored.
            with mock.patch("backends.host_base.is_pid_alive", return_value=True):
                claimed = backend._sibling_claimed_pids()
            self.assertEqual(claimed, {2222})

    def test_external_symlinked_parent_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            outside = root / "outside"
            outside.mkdir()
            linked = root / "linked"
            linked.symlink_to(outside, target_is_directory=True)

            backend = object.__new__(_DummyHostBackend)
            backend.home_dir = home

            with self.assertRaises(BackendCommandError):
                backend._assert_safe_under_home(linked / "state")

    def test_start_refuses_symlinked_log_file_with_nofollow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            host_bin = bin_dir / "ascii-wallpaper-host"
            host_bin.write_text("#!/bin/sh\nif [ \"$1\" = \"--help\" ]; then echo \"layer-shell\"; exit 0; fi\nsleep 1\n", encoding="utf-8")
            host_bin.chmod(0o755)
            video = root / "video.mp4"
            video.write_bytes(b"mp4")
            state_dir = root / "state"
            state_dir.mkdir(parents=True, exist_ok=True)
            outside = root / "outside.log"
            outside.write_text("KEEP", encoding="utf-8")
            (state_dir / "dummy-host.log").symlink_to(outside)

            backend = _DummyHostBackend(
                home_dir=root,
                env={
                    "HOME": str(root),
                    "XDG_CURRENT_DESKTOP": "DUMMY",
                    "XDG_SESSION_TYPE": "wayland",
                    "WAYLAND_DISPLAY": "wayland-1",
                },
                host_bin=host_bin,
                state_dir=state_dir,
            )
            with mock.patch.object(backend, "_query_monitors", return_value=([], "")):
                with self.assertRaises(BackendCommandError) as ctx:
                    backend.start(video_path=str(video))
            self.assertIn("Refusing", str(ctx.exception))
            self.assertEqual(outside.read_text(encoding="utf-8"), "KEEP")


if __name__ == "__main__":
    unittest.main()
