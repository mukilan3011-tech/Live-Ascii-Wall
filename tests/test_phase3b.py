from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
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
sys.path.insert(0, str(SCRIPTS_DIR))

import desktop_env  # noqa: E402
import wallpaper_ctl  # noqa: E402
from backends.base import BackendCommandError  # noqa: E402
from backends.plasma6 import ENV_OWNERSHIP_MARKER, Plasma6Backend  # noqa: E402


def _make_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _distro_info() -> desktop_env.DistroInfo:
    return desktop_env.DistroInfo(
        id="arch",
        raw_id="arch",
        id_like=(),
        pretty_name="Arch Linux",
        version_id="",
        family="arch",
        supported=True,
    )


def _plasma_env_info() -> desktop_env.DesktopEnvInfo:
    return desktop_env.DesktopEnvInfo(
        desktop="plasma6",
        plasma_major=6,
        session_type="wayland",
        compositor="kwin_wayland",
        raw_xdg_current_desktop="KDE",
        raw_xdg_session_desktop="plasma",
        confidence="high",
        notes=(),
    )


class Phase3BAutostartTests(unittest.TestCase):
    def _create_managed_env_script(self, home: Path) -> Path:
        env_file = home / ".config/plasma-workspace/env/ascii-wallpaper.sh"
        env_file.parent.mkdir(parents=True, exist_ok=True)
        env_file.write_text(
            "\n".join(
                [
                    ENV_OWNERSHIP_MARKER,
                    'export QML_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"',
                    'export QML2_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        return env_file

    def test_plasma_native_autostart_status_persisted_and_no_extra_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            applets_rc = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.parent.mkdir(parents=True, exist_ok=True)
            applets_rc.write_text(
                "[Containments][213]\n"
                "plugin=org.kde.plasma.folder\n"
                "wallpaperplugin=org.ascii.wallpaper\n\n"
                "[Containments][42]\n"
                "wallpaperplugin=org.kde.image\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)
            pref_file = home / ".local/state/ascii-wallpaper/autostart.json"
            state_file = home / ".local/state/ascii-wallpaper/previous-wallpaper.json"

            backend = Plasma6Backend(
                default_state_file=state_file,
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
                autostart_pref_file=pref_file,
            )
            fake_desktops = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.wallpaper", "general": {}}]

            # Enable while ASCII is already running: must NOT interrupt playback (start() not called)
            with (
                mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops),
                mock.patch.object(backend, "start") as mock_start,
            ):
                ok_enable, msg_enable = backend.autostart_enable()
                info = backend.autostart_status()
            self.assertTrue(ok_enable, msg_enable)
            mock_start.assert_not_called()
            self.assertEqual(info["backend"], "plasma6")
            self.assertEqual(info["mechanism"], "plasma6-login-policy")
            self.assertTrue(info["independent_autostart"])
            self.assertTrue(info["autostart_enabled"])
            self.assertTrue(info["persistence_verified"])
            self.assertTrue(info["live_active"])
            self.assertIn("ASCII Wallpaper", info["next_login_wallpaper"])
            self.assertFalse(info["systemd_unit_present"])
            self.assertTrue(info["xdg_autostart_present"])
            self.assertTrue(info["xdg_autostart_managed"])
            self.assertFalse((home / ".config/systemd/user").exists())

            # Disable while ASCII is running: MUST keep ASCII running (restore_previous NOT called!)
            with (
                mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops),
                mock.patch.object(backend, "restore_previous") as mock_restore,
            ):
                ok_disable, msg_disable = backend.autostart_disable()
                info_disabled = backend.autostart_status()
            self.assertTrue(ok_disable, msg_disable)
            mock_restore.assert_not_called()
            self.assertIn("remains running", msg_disable)
            self.assertTrue(info_disabled["live_active"])
            self.assertFalse(info_disabled["autostart_enabled"])
            self.assertTrue(info_disabled["persistence_verified"])
            self.assertEqual(info_disabled["next_login_wallpaper"], "Previous KDE wallpaper")
            # appletsrc is untouched while live session continues
            self.assertIn("org.ascii.wallpaper", applets_rc.read_text(encoding="utf-8"))

    def test_plasma_native_autostart_status_when_not_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            applets_rc = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.parent.mkdir(parents=True, exist_ok=True)
            applets_rc.write_text(
                "[Containments][1]\nwallpaperplugin=org.kde.image\n",
                encoding="utf-8",
            )
            env_file = home / ".config/plasma-workspace/env/ascii-wallpaper.sh"
            pref_file = home / ".local/state/ascii-wallpaper/autostart.json"

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
                autostart_pref_file=pref_file,
            )
            stopped_desktops = [{"id": 1, "screen": 0, "wallpaperPlugin": "org.kde.image", "general": {}}]
            with mock.patch.object(backend, "_query_live_desktops", return_value=stopped_desktops):
                info_before = backend.autostart_status()
                ok_disable, msg_disable = backend.autostart_disable()
                ok_disable2, msg_disable2 = backend.autostart_disable()
                info_after = backend.autostart_status()

            self.assertFalse(info_before["persisted"])
            self.assertFalse(info_before["live_active"])
            self.assertTrue(ok_disable, msg_disable)
            self.assertTrue(ok_disable2, msg_disable2)
            self.assertFalse(info_after["autostart_enabled"])
            self.assertTrue(info_after["persistence_verified"])
            self.assertEqual(info_after["next_login_wallpaper"], "Previous KDE wallpaper")

            # Enabling when stopped activates ASCII now and persists preference
            with (
                mock.patch.object(backend, "_query_live_desktops", return_value=stopped_desktops),
                mock.patch.object(backend, "start") as mock_start,
            ):
                ok_enable, msg_enable = backend.autostart_enable()
                ok_enable2, msg_enable2 = backend.autostart_enable()
            self.assertTrue(ok_enable, msg_enable)
            self.assertTrue(ok_enable2, msg_enable2)
            self.assertEqual(mock_start.call_count, 2)
            self.assertTrue(backend.autostart_status()["autostart_enabled"])

    def test_live_active_without_persistence_reports_separated_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            applets_rc = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.parent.mkdir(parents=True, exist_ok=True)
            applets_rc.write_text(
                "[Containments][213]\nwallpaperplugin=org.kde.image\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)
            pref_file = home / ".local/state/ascii-wallpaper/autostart.json"

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
                autostart_pref_file=pref_file,
            )
            fake_desktops = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.wallpaper", "general": {}}]
            with mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops):
                info = backend.autostart_status()

            self.assertTrue(info["live_active"])
            self.assertFalse(info["persisted"])
            self.assertFalse(info["autostart_enabled"])
            self.assertFalse(info["persistence_verified"])
            self.assertEqual(info["persisted_containments"], [])
            self.assertEqual(info["mechanism"], "plasma6-login-policy")
            self.assertTrue(info["independent_autostart"])

    def test_live_query_failure_does_not_claim_inactive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            applets_rc = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.parent.mkdir(parents=True, exist_ok=True)
            applets_rc.write_text(
                "[Containments][213]\nwallpaperplugin=org.ascii.wallpaper\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
                autostart_pref_file=home / ".local/state/ascii-wallpaper/autostart.json",
            )
            with mock.patch.object(
                backend, "_query_live_desktops", side_effect=BackendCommandError("D-Bus unavailable")
            ):
                info = backend.autostart_status()

            self.assertIsNone(info["live_active"])
            self.assertTrue(info["persisted"])
            self.assertTrue(info["enabled"])
            self.assertIn("could not be verified", info["live_query_note"])
            self.assertIn("D-Bus unavailable", info["live_query_note"])

    def test_wallpaper_ctl_autostart_subcommands_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            applets_rc = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.parent.mkdir(parents=True, exist_ok=True)
            applets_rc.write_text(
                "[Containments][213]\nwallpaperplugin=org.ascii.wallpaper\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)
            state_file = home / ".local/state/ascii-wallpaper/previous-wallpaper.json"
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(
                json.dumps({"version": 1, "desktops": [{"id": 213, "screen": 0, "wallpaperPlugin": "org.kde.image", "groups": {}}]}),
                encoding="utf-8",
            )
            backend = Plasma6Backend(
                default_state_file=state_file,
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
                autostart_pref_file=home / ".local/state/ascii-wallpaper/autostart.json",
            )

            with (
                mock.patch(
                    "wallpaper_ctl.select_backend",
                    return_value=(backend, _distro_info(), _plasma_env_info()),
                ),
                mock.patch.object(
                    backend,
                    "_query_live_desktops",
                    return_value=[{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.wallpaper", "general": {}}],
                ),
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = wallpaper_ctl.main(["autostart", "status", "--json"])
                self.assertEqual(rc, 0)
                parsed = json.loads(buf.getvalue())
                self.assertEqual(parsed["mechanism"], "plasma6-login-policy")
                self.assertTrue(parsed["persisted"])

                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    rc_enable = wallpaper_ctl.main(["autostart", "enable"])
                self.assertEqual(rc_enable, 0)
                self.assertIn("Autostart enabled and verified", buf2.getvalue())

                buf3 = io.StringIO()
                with redirect_stdout(buf3):
                    rc_disable = wallpaper_ctl.main(["autostart", "disable"])
                self.assertEqual(rc_disable, 0)
                self.assertIn("remains running", buf3.getvalue())

                buf4 = io.StringIO()
                with redirect_stdout(buf4):
                    rc_status = wallpaper_ctl.main(["autostart", "status"])
                self.assertEqual(rc_status, 0)
                status_text = buf4.getvalue()
                self.assertIn("Live wallpaper       : Running", status_text)
                self.assertIn("Autostart preference : Disabled", status_text)
                self.assertIn("Next login wallpaper : Previous KDE wallpaper", status_text)
                self.assertIn("Persistence verified : Yes", status_text)

    def test_apply_login_policy_restores_or_activates_based_on_preference(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("_pw_login_test", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            pref_file = home / "autostart.json"
            state_file = home / "previous-wallpaper.json"
            state_file.write_text(
                json.dumps({"version": 1, "desktops": [{"id": 1, "screen": 0, "wallpaperPlugin": "org.kde.image", "groups": {}}]}),
                encoding="utf-8",
            )

            # 1. enabled=False -> restores previous wallpaper even if Plasma flushed org.ascii.wallpaper on logout
            pref_file.write_text(json.dumps({"version": 1, "enabled": False}), encoding="utf-8")
            args = mod.build_parser().parse_args(
                ["apply-login-policy", "--pref-file", str(pref_file), "--state-file", str(state_file), "--timeout", "1"]
            )
            with (
                mock.patch.object(mod, "wait_for_plasma_dbus", return_value=True),
                mock.patch.object(mod, "cmd_restore", return_value=0) as mock_restore,
                mock.patch.object(mod, "cmd_activate", return_value=0) as mock_activate,
            ):
                self.assertEqual(mod.cmd_apply_login_policy(args), 0)
            mock_restore.assert_called_once()
            mock_activate.assert_not_called()

            # 2. enabled=True -> activates ASCII Wallpaper at login
            pref_file.write_text(json.dumps({"version": 1, "enabled": True}), encoding="utf-8")
            with (
                mock.patch.object(mod, "wait_for_plasma_dbus", return_value=True),
                mock.patch.object(mod, "cmd_restore", return_value=0) as mock_restore,
                mock.patch.object(mod, "cmd_activate", return_value=0) as mock_activate,
            ):
                self.assertEqual(mod.cmd_apply_login_policy(args), 0)
            mock_activate.assert_called_once()
            mock_restore.assert_not_called()

    def test_autostart_disable_fails_explicitly_on_symlinked_pref_or_unmanaged_desktop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            outside = root / "outside.json"
            outside.write_text('{"enabled": true}\n', encoding="utf-8")
            pref_file = home / ".local/state/ascii-wallpaper/autostart.json"
            pref_file.parent.mkdir(parents=True, exist_ok=True)
            pref_file.symlink_to(outside)

            backend = Plasma6Backend(
                autostart_pref_file=pref_file,
                xdg_autostart_dir=home / ".config/autostart",
                systemd_user_dir=home / ".config/systemd/user",
            )
            ok, msg = backend.autostart_disable()
            self.assertFalse(ok)
            self.assertIn("symlinked", msg.lower())
            self.assertEqual(outside.read_text(encoding="utf-8"), '{"enabled": true}\n')

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            xdg_dir = home / ".config/autostart"
            xdg_dir.mkdir(parents=True, exist_ok=True)
            unmanaged = xdg_dir / "ascii-wallpaper.desktop"
            unmanaged.write_text("[Desktop Entry]\nName=User Custom\n", encoding="utf-8")
            pref_file = home / ".local/state/ascii-wallpaper/autostart.json"

            backend = Plasma6Backend(
                autostart_pref_file=pref_file,
                xdg_autostart_dir=xdg_dir,
                systemd_user_dir=home / ".config/systemd/user",
            )
            ok, msg = backend.autostart_disable()
            self.assertFalse(ok)
            self.assertIn("unmanaged", msg.lower())
            self.assertEqual(unmanaged.read_text(encoding="utf-8"), "[Desktop Entry]\nName=User Custom\n")

    def test_stop_preserves_config_and_backup_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config_file = home / ".config/ascii-wallpaper/config.json"
            config_file.parent.mkdir(parents=True, exist_ok=True)
            original_cfg = '{"videoPath": "/tmp/custom.mp4", "cellSize": 10}\n'
            config_file.write_text(original_cfg, encoding="utf-8")

            state_file = home / ".local/state/ascii-wallpaper/previous-wallpaper.json"
            state_file.parent.mkdir(parents=True, exist_ok=True)
            original_state = '{"containments": {"213": {"wallpaperPlugin": "org.kde.image"}}}\n'
            state_file.write_text(original_state, encoding="utf-8")

            backend = Plasma6Backend(
                default_state_file=state_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
            )
            with mock.patch("backends.plasma6.subprocess.run") as run_mock:
                run_mock.return_value = subprocess.CompletedProcess(
                    args=["python3"], returncode=0, stdout="Restored\n", stderr=""
                )
                with mock.patch(
                    "wallpaper_ctl.select_backend",
                    return_value=(backend, _distro_info(), _plasma_env_info()),
                ):
                    with redirect_stdout(io.StringIO()):
                        rc = wallpaper_ctl.main(["stop"])

            self.assertEqual(rc, 0)
            self.assertTrue(config_file.exists())
            self.assertEqual(config_file.read_text(encoding="utf-8"), original_cfg)
            self.assertTrue(state_file.exists())
            self.assertEqual(state_file.read_text(encoding="utf-8"), original_state)


class Phase3BUninstallAndInstallTests(unittest.TestCase):
    def _setup_fake_home(
        self,
        home: Path,
        stub_bin: Path,
        *,
        restore_fails: bool = False,
        status_query_fails: bool = False,
        verification_stays_active: bool = False,
        missing_qdbus6: bool = False,
        plugin_installed: bool = True,
        active_plugin: str = "org.ascii.wallpaper",
        user_modified_env: bool = False,
        user_modified_config: bool = True,
        wrong_qml_marker: bool = False,
        foreign_cli_symlink: bool = False,
        host_bin_manifest_mode: str = "valid",
    ) -> dict[str, Path]:
        # Stub qdbus6 and kpackagetool6 with stateful active-plugin tracking
        stub_bin.mkdir(parents=True, exist_ok=True)
        active_plugin_file = stub_bin / "active_plugin"
        active_plugin_file.write_text(active_plugin, encoding="utf-8")
        kpkg_log = stub_bin / "kpackagetool6.log"

        if not missing_qdbus6:
            restore_action = (
                "exit 1"
                if restore_fails
                else ("exit 0" if verification_stays_active else f'printf "org.kde.image" > "{active_plugin_file}" && exit 0')
            )
            status_action = (
                'echo "Simulated D-Bus status error" >&2\n    exit 1'
                if status_query_fails
                else f'cur="$(cat "{active_plugin_file}")"\n    printf \'[{{"id":213,"screen":0,"wallpaperPlugin":"%s","general":{{}}}}]\\n\' "$cur"\n    exit 0'
            )
            _make_executable(
                stub_bin / "qdbus6",
                f"""#!/usr/bin/env bash
set -euo pipefail
script_arg="${{4:-}}"
if [[ "$script_arg" == *"JSON.stringify"* ]]; then
    {status_action}
fi
{restore_action}
""",
            )

        _make_executable(
            stub_bin / "kpackagetool6",
            f"""#!/usr/bin/env bash
set -euo pipefail
printf '%s\\n' "$*" >> "{kpkg_log}"
if [[ "${{3:-}}" == "--show" || "${{2:-}}" == "--show" ]]; then
    {"exit 0" if plugin_installed else "exit 4"}
fi
exit 0
""",
        )

        # Project-installed files in fake HOME
        qml_dir = home / ".local/lib/qt6/qml/org/ascii/wallpaper"
        if plugin_installed:
            qml_dir.mkdir(parents=True, exist_ok=True)
            (qml_dir / "qmldir").write_text(
                "module org.unrelated.other\n" if wrong_qml_marker else "module org.ascii.wallpaper\n",
                encoding="utf-8",
            )
            (qml_dir / "libasciiwallpaperplugin.so").write_text("elf", encoding="utf-8")

        host_bin = home / ".local/bin/ascii-wallpaper-host"
        host_bin.parent.mkdir(parents=True, exist_ok=True)
        host_bin.write_text("binary", encoding="utf-8")

        state_dir = home / ".local/state/ascii-wallpaper"
        state_dir.mkdir(parents=True, exist_ok=True)
        manifest_file = state_dir / "install-manifest.json"
        if host_bin_manifest_mode in ("valid", "mismatch"):
            digest = (
                hashlib.sha256(host_bin.read_bytes()).hexdigest()
                if host_bin_manifest_mode == "valid"
                else ("0" * 64)
            )
            manifest_file.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "host_bin": {
                            "path": str(host_bin.resolve()),
                            "sha256": digest,
                        },
                    }
                ),
                encoding="utf-8",
            )

        cli_link = home / ".local/bin/ascii-wallpaper"
        if foreign_cli_symlink:
            foreign_target = home / "other-tool"
            foreign_target.write_text("#!/bin/sh\n", encoding="utf-8")
            cli_link.symlink_to(foreign_target)
        else:
            cli_link.symlink_to(SCRIPTS_DIR / "ascii-wallpaper")

        env_file = home / ".config/plasma-workspace/env/ascii-wallpaper.sh"
        env_file.parent.mkdir(parents=True, exist_ok=True)
        env_lines = [
            ENV_OWNERSHIP_MARKER,
            'export QML_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"',
            'export QML2_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"',
        ]
        if user_modified_env:
            env_lines.append('export MY_CUSTOM_VAR="keep_me"')
        env_file.write_text("\n".join(env_lines) + "\n", encoding="utf-8")

        config_file = home / ".config/ascii-wallpaper/config.json"
        config_file.parent.mkdir(parents=True, exist_ok=True)
        if user_modified_config:
            config_file.write_text(
                json.dumps({"videoPath": "/home/user/custom.mp4", "cellSize": 12}),
                encoding="utf-8",
            )
        else:
            config_file.write_text(
                json.dumps(
                    {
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
                ),
                encoding="utf-8",
            )

        data_dir = home / ".local/share/ascii-wallpaper"
        data_dir.mkdir(parents=True, exist_ok=True)
        video_symlink = data_dir / "Samurai_ascii.mp4"
        video_symlink.symlink_to(REPO_ROOT / "assets/Samurai_ascii.mp4")
        user_video = data_dir / "my-other-video.mp4"
        user_video.write_text("user data", encoding="utf-8")

        cache_dir = home / ".cache/ascii-wallpaper"
        cache_dir.mkdir(parents=True, exist_ok=True)
        atlas_file = cache_dir / "atlas_abc123.png"
        atlas_file.write_text("png", encoding="utf-8")

        state_file = home / ".local/state/ascii-wallpaper/previous-wallpaper.json"
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(
            json.dumps(
                {
                    "version": 1,
                    "desktops": [
                        {
                            "id": 213,
                            "screen": 0,
                            "wallpaperPlugin": "org.kde.image",
                            "groups": {},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        # Unrelated startup entries & user files that must never be touched
        systemd_unit = home / ".config/systemd/user/unrelated.service"
        systemd_unit.parent.mkdir(parents=True, exist_ok=True)
        systemd_unit.write_text("[Unit]\nDescription=Unrelated\n", encoding="utf-8")

        xdg_entry = home / ".config/autostart/unrelated.desktop"
        xdg_entry.parent.mkdir(parents=True, exist_ok=True)
        xdg_entry.write_text("[Desktop Entry]\nName=Unrelated\n", encoding="utf-8")

        return {
            "qml_dir": qml_dir,
            "host_bin": host_bin,
            "manifest_file": manifest_file,
            "kpkg_log": kpkg_log,
            "cli_link": cli_link,
            "env_file": env_file,
            "config_file": config_file,
            "video_symlink": video_symlink,
            "user_video": user_video,
            "atlas_file": atlas_file,
            "state_file": state_file,
            "systemd_unit": systemd_unit,
            "xdg_entry": xdg_entry,
        }

    def _run_uninstall(
        self,
        home: Path,
        stub_bin: Path,
        *args: str,
        isolated_path: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(home)
        if isolated_path:
            # Expose essential tools and stub_bin, excluding system qdbus6 / kpackagetool6
            for tool in (
                "bash",
                "python3",
                "grep",
                "rm",
                "rmdir",
                "readlink",
                "dirname",
                "cat",
                "id",
                "pgrep",
                "head",
                "sed",
            ):
                resolved = shutil.which(tool)
                if resolved and not (stub_bin / tool).exists():
                    (stub_bin / tool).symlink_to(resolved)
            env["PATH"] = str(stub_bin)
        else:
            env["PATH"] = f"{stub_bin}:{env.get('PATH', '')}"
        return subprocess.run(
            ["bash", str(SCRIPTS_DIR / "uninstall.sh"), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_uninstall_aborts_on_symlinked_managed_directories(self) -> None:
        for name in ("plasma_package", "qml", "data", "cache", "state", "config"):
            with self.subTest(directory=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(home, stub_bin)

                managed_dirs = {
                    "plasma_package": home / ".local/share/plasma/wallpapers/org.ascii.wallpaper",
                    "qml": paths["qml_dir"],
                    "data": paths["video_symlink"].parent,
                    "cache": paths["atlas_file"].parent,
                    "state": paths["state_file"].parent,
                    "config": paths["config_file"].parent,
                }
                managed_dir = managed_dirs[name]
                managed_dir.parent.mkdir(parents=True, exist_ok=True)

                outside = root / f"outside-{name}"
                if managed_dir.exists():
                    (managed_dir / "guard_sentinel.txt").write_text(
                        "preserve", encoding="utf-8"
                    )
                    managed_dir.rename(outside)
                else:
                    outside.mkdir()
                    (outside / "guard_sentinel.txt").write_text(
                        "preserve", encoding="utf-8"
                    )

                managed_dir.symlink_to(outside, target_is_directory=True)

                proc = self._run_uninstall(home, stub_bin)

                self.assertNotEqual(proc.returncode, 0, proc.stdout)
                self.assertIn("Managed directory is a symlink", proc.stderr)
                self.assertTrue(managed_dir.is_symlink())
                self.assertEqual(
                    (outside / "guard_sentinel.txt").read_text(encoding="utf-8"),
                    "preserve",
                )
                kpkg_log = paths["kpkg_log"]
                kpkg_calls = (
                    kpkg_log.read_text(encoding="utf-8")
                    if kpkg_log.exists()
                    else ""
                )
                self.assertNotIn("--remove", kpkg_calls)


    def test_uninstall_aborts_when_restoration_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin, restore_fails=True)

            proc = self._run_uninstall(home, stub_bin)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("aborting uninstall", proc.stderr)
            # Nothing destructive happened (including kpackagetool6 --remove)
            self.assertNotIn("--remove", paths["kpkg_log"].read_text(encoding="utf-8") if paths["kpkg_log"].exists() else "")
            self.assertTrue(paths["qml_dir"].exists())
            self.assertTrue(paths["host_bin"].exists())
            self.assertTrue(paths["manifest_file"].exists())
            self.assertTrue(paths["cli_link"].is_symlink())
            self.assertTrue(paths["env_file"].exists())

    def test_uninstall_aborts_when_qdbus6_missing_while_plugin_installed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin, missing_qdbus6=True, plugin_installed=True)

            proc = self._run_uninstall(home, stub_bin, isolated_path=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("qdbus6 is unavailable", proc.stderr)
            self.assertNotIn("--remove", paths["kpkg_log"].read_text(encoding="utf-8") if paths["kpkg_log"].exists() else "")
            self.assertTrue(paths["qml_dir"].exists())
            self.assertTrue(paths["host_bin"].exists())
            self.assertTrue(paths["env_file"].exists())

    def test_uninstall_aborts_when_status_query_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin, status_query_fails=True)

            proc = self._run_uninstall(home, stub_bin)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Could not verify active Plasma desktop state", proc.stderr)
            self.assertNotIn("--remove", paths["kpkg_log"].read_text(encoding="utf-8") if paths["kpkg_log"].exists() else "")
            self.assertTrue(paths["qml_dir"].exists())
            self.assertTrue(paths["host_bin"].exists())
            self.assertTrue(paths["env_file"].exists())

    def test_uninstall_aborts_when_post_restore_verification_fails(self) -> None:
        for remove_state_file, expected_msg in (
            (False, "Restoration verification failed"),
            (True, "still active on a Plasma desktop"),
        ):
            with self.subTest(remove_state_file=remove_state_file), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(home, stub_bin, verification_stays_active=True)
                if remove_state_file:
                    paths["state_file"].unlink()

                proc = self._run_uninstall(home, stub_bin)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(expected_msg, proc.stderr)
                self.assertNotIn("--remove", paths["kpkg_log"].read_text(encoding="utf-8") if paths["kpkg_log"].exists() else "")
                self.assertTrue(paths["qml_dir"].exists())
                self.assertTrue(paths["host_bin"].exists())
                self.assertTrue(paths["env_file"].exists())

    def test_uninstall_preserves_unrelated_host_bin_without_matching_manifest(self) -> None:
        for mode in ("none", "mismatch"):
            with self.subTest(manifest_mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(home, stub_bin, host_bin_manifest_mode=mode)

                proc = self._run_uninstall(home, stub_bin)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(paths["host_bin"].exists())
                self.assertIn("ownership could not be verified", proc.stderr)
    def test_uninstall_aborts_when_package_directory_is_unconfirmed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"

            paths = self._setup_fake_home(
                home,
                stub_bin,
                plugin_installed=False,
                active_plugin="org.kde.image",
            )

            package_dir = (
                home / ".local/share/plasma/wallpapers/org.ascii.wallpaper"
            )
            package_dir.mkdir(parents=True)
            (package_dir / "metadata.json").write_text(
                '{"KPlugin":{"Id":"org.ascii.wallpaper"}}',
                encoding="utf-8",
            )

            proc = self._run_uninstall(home, stub_bin)

            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("package directory exists", proc.stderr)
            self.assertTrue(package_dir.exists())
            self.assertTrue(
                (package_dir / "metadata.json").exists()
            )
            self.assertNotIn(
                "--remove",
                paths["kpkg_log"].read_text(encoding="utf-8"),
            )

    def test_uninstall_is_idempotent_when_plugin_absent_and_inactive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(
                home,
                stub_bin,
                plugin_installed=False,
                active_plugin="org.kde.image",
            )
            # First run cleans remaining verified project artifacts cleanly
            proc1 = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc1.returncode, 0, proc1.stderr)
            # Second run succeeds idempotently when already absent and inactive
            proc2 = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertTrue(paths["config_file"].exists())
            self.assertTrue(paths["state_file"].exists())
            self.assertTrue(paths["systemd_unit"].exists())
            self.assertTrue(paths["xdg_entry"].exists())

    def test_default_uninstall_preserves_config_data_backup_and_unrelated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(
                home,
                stub_bin,
                restore_fails=False,
                user_modified_env=False,
                user_modified_config=True,
            )

            proc = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            # Verified project runtime artifacts removed
            self.assertFalse(paths["qml_dir"].exists())
            self.assertFalse(paths["host_bin"].exists())
            self.assertFalse(paths["cli_link"].exists())
            self.assertFalse(paths["env_file"].exists())

            # User config, data, backup, cache, and unrelated entries preserved by default
            self.assertTrue(paths["config_file"].exists())
            self.assertTrue(paths["video_symlink"].is_symlink())
            self.assertTrue(paths["user_video"].exists())
            self.assertTrue(paths["atlas_file"].exists())
            self.assertTrue(paths["state_file"].exists())
            self.assertTrue(paths["systemd_unit"].exists())
            self.assertTrue(paths["xdg_entry"].exists())

    def test_uninstall_preserves_user_modified_env_script_and_unverified_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(
                home,
                stub_bin,
                user_modified_env=True,
                wrong_qml_marker=True,
                foreign_cli_symlink=True,
            )

            proc = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            self.assertTrue(paths["env_file"].exists())
            self.assertIn("MY_CUSTOM_VAR", paths["env_file"].read_text(encoding="utf-8"))
            self.assertTrue(paths["qml_dir"].exists())
            self.assertTrue(paths["cli_link"].is_symlink())
            self.assertTrue(paths["systemd_unit"].exists())
            self.assertTrue(paths["xdg_entry"].exists())

    def test_uninstall_preserves_shebang_and_user_env_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin, user_modified_env=False)

            managed_lines = {
                ENV_OWNERSHIP_MARKER,
                'export QML_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"',
                'export QML2_IMPORT_PATH="$HOME/.local/lib/qt6/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"',
            }
            paths["env_file"].write_text(
                '#!/bin/sh\n'
                'export USER_SETTING="keep_me"\n'
                + "\n".join(managed_lines)
                + "\n",
                encoding="utf-8",
            )

            proc = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            self.assertTrue(paths["env_file"].exists())
            remaining = paths["env_file"].read_text(encoding="utf-8")
            self.assertIn("#!/bin/sh", remaining)
            self.assertIn('export USER_SETTING="keep_me"', remaining)
            for line in managed_lines:
                self.assertNotIn(line, remaining)

    def test_uninstall_preserves_unrelated_files_in_qml_module_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin)

            unrelated = paths["qml_dir"] / "unrelated-plugin-data.txt"
            unrelated.write_text("preserve me", encoding="utf-8")

            proc = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            self.assertTrue(unrelated.exists())
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "preserve me")
            self.assertTrue(paths["qml_dir"].exists())
            self.assertFalse((paths["qml_dir"] / "qmldir").exists())
            self.assertFalse((paths["qml_dir"] / "libasciiwallpaperplugin.so").exists())

    def test_full_cleanup_preserves_partial_or_wrongly_typed_config(self) -> None:
        invalid_configs = (
            {"VideoPath": "", "CharSize": 9},
            {
                "VideoPath": "",
                "CharSize": True,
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
            },
        )

        for config in invalid_configs:
            with self.subTest(config=config), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(
                    home, stub_bin, user_modified_config=False
                )
                paths["config_file"].write_text(
                    json.dumps(config), encoding="utf-8"
                )

                proc = self._run_uninstall(home, stub_bin, "--full-cleanup")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(paths["config_file"].exists())


    def test_full_cleanup_removes_cache_symlink_backup_but_preserves_user_config(self) -> None:
        has_samurai = (REPO_ROOT / "assets/Samurai_ascii.mp4").is_file()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin, user_modified_config=True)

            proc = self._run_uninstall(home, stub_bin, "--full-cleanup")
            self.assertEqual(proc.returncode, 0, proc.stderr)

            self.assertFalse(paths["qml_dir"].exists())
            self.assertFalse(paths["host_bin"].exists())
            self.assertFalse(paths["cli_link"].exists())
            self.assertFalse(paths["env_file"].exists())
            self.assertFalse(paths["atlas_file"].exists())
            self.assertFalse(paths["state_file"].exists())

            if has_samurai:
                self.assertFalse(paths["video_symlink"].exists())
                # Real repo asset was NOT harmed
                self.assertTrue((REPO_ROOT / "assets/Samurai_ascii.mp4").exists())
            # User-modified config, user video data, and unrelated entries remain intact
            self.assertTrue(paths["config_file"].exists())
            self.assertTrue(paths["user_video"].exists())
            self.assertTrue(paths["systemd_unit"].exists())
            self.assertTrue(paths["xdg_entry"].exists())

    def test_full_cleanup_removes_unmodified_default_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin, user_modified_config=False)

            proc = self._run_uninstall(home, stub_bin, "--full-cleanup")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(paths["config_file"].exists())
            self.assertTrue(paths["systemd_unit"].exists())
            self.assertTrue(paths["xdg_entry"].exists())

            # Repeated uninstall remains safe and idempotent when config is missing.
            proc_again = self._run_uninstall(home, stub_bin, "--full-cleanup")
            self.assertEqual(proc_again.returncode, 0, proc_again.stderr)
            self.assertFalse(paths["config_file"].exists())

    def test_full_cleanup_config_schema_matrix(self) -> None:
        current_defaults = {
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
            "TransitionsEnabled": True,
            "TransitionDurationMs": 1500,
            "TransitionMode": "shuffle",
            "TransitionSelectedId": 0,
            "TransitionIntensity": 1.0,
            "TransitionEasing": "InOutCubic",
            "TransitionQuality": 1,
            "TransitionDisabledIds": "",
            "TransitionOnStartup": True,
            "TransitionOnManual": True,
            "TransitionRepeatPolicy": "avoid_previous",
            "TransitionDirection": "forward",
            "TransitionDelayMs": 0,
            "TransitionSpeed": 1.0,
            "TransitionStrength": 1.0,
            "TransitionBackgroundFade": 0.0,
            "TransitionEdgeSoftness": 0.5,
            "TransitionNoiseIntensity": 1.0,
            "TransitionDistortion": 1.0,
            "TransitionZoomIntensity": 1.0,
            "TransitionMovementIntensity": 1.0,
            "TransitionColorBlend": 1.0,
            "TransitionParticleDensity": 1.0,
            "TransitionWaveFrequency": 1.0,
            "TransitionQualityMode": "manual",
            "TransitionRestrictExpensive": False,
            "TransitionActivePreset": "Cinematic",
            "TransitionCustomPresetsJson": "{}",
            "ApplyReason": "",
            "ApplySeq": 0,
        }
        qt_serialized_defaults = dict(current_defaults)
        qt_serialized_defaults["Density"] = 1
        qt_serialized_defaults["Brightness"] = 0
        qt_serialized_defaults["TransitionIntensity"] = 1

        cases = [
            ("current_pristine_defaults", json.dumps(current_defaults), False),
            ("qt_serialized_pristine_defaults", json.dumps(qt_serialized_defaults), False),
            (
                "modified_brightness",
                json.dumps({**current_defaults, "Brightness": 0.2}),
                True,
            ),
            (
                "modified_transition_duration",
                json.dumps({**current_defaults, "TransitionDurationMs": 2200}),
                True,
            ),
            (
                "custom_video_path",
                json.dumps({**current_defaults, "VideoPath": "/home/user/Videos/custom.mp4"}),
                True,
            ),
            (
                "unknown_user_key",
                json.dumps({**current_defaults, "UserCustomNote": "keep"}),
                True,
            ),
            ("malformed_json", "{not-valid-json", True),
        ]

        for label, raw_content, should_preserve in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(
                    home, stub_bin, user_modified_config=False
                )
                paths["config_file"].write_text(raw_content, encoding="utf-8")

                proc = self._run_uninstall(home, stub_bin, "--full-cleanup")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(paths["config_file"].exists(), should_preserve)

    def test_install_merge_colon_path_preserves_spaces_and_deduplicates(self) -> None:
        install_src = (SCRIPTS_DIR / "install.sh").read_text(encoding="utf-8")
        start = install_src.index("merge_colon_path() {")
        end = install_src.index("\nif command -v systemctl", start)
        func_def = install_src[start:end]

        script = f"""
set -euo pipefail
{func_def}
merge_colon_path "/home/user/.local/lib/qt6/qml" "/opt/My QML Plugins/qt6:/usr/lib/qt6/qml:/home/user/.local/lib/qt6/qml:/opt/My QML Plugins/qt6:/srv/With Spaces/qml"
"""
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
        self.assertEqual(
            proc.stdout,
            "/home/user/.local/lib/qt6/qml:/opt/My QML Plugins/qt6:/usr/lib/qt6/qml:/srv/With Spaces/qml",
        )

    def test_install_rollback_preserves_repository_reference_png(self) -> None:
        install_src = (SCRIPTS_DIR / "install.sh").read_text(encoding="utf-8")
        start = install_src.index("rollback_install() {")
        end = install_src.index("\ncleanup_on_exit() {", start)
        func_def = install_src[start:end]

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            assets = project / "assets"
            assets.mkdir(parents=True)
            reference = assets / "reference.png"
            reference.write_bytes(b"tracked reference artwork")

            script = f"""
set -euo pipefail
INSTALL_COMPLETE=0
ROLLBACK_DONE=0
MUTATIONS_STARTED=0
PROJECT_DIR={str(project)!r}
{func_def}
rollback_install
[[ -f "$PROJECT_DIR/assets/reference.png" ]]
echo ROLLBACK_PRESERVED_OK
"""
            proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
            self.assertEqual(proc.stdout.strip(), "ROLLBACK_PRESERVED_OK")
            self.assertTrue(reference.exists())

    def test_install_env_has_colon_entry_recognizes_colon_segments_not_prefixes(self) -> None:
        install_src = (SCRIPTS_DIR / "install.sh").read_text(encoding="utf-8")
        start = install_src.index("env_has_colon_entry() {")
        end = install_src.index("\nproc_env_has_qml_path() {", start)
        func_def = install_src[start:end]

        script = f"""
set -euo pipefail
{func_def}
target="/home/user/.local/lib/qt6/qml"
env_has_colon_entry "/opt/My QML/qml:$target:/srv/Qt 6/qml" "$target"
env_has_colon_entry "$target:/usr/lib/qt6/qml" "$target"
! env_has_colon_entry "/home/user/.local/lib/qt6/qml-other:/opt/qml" "$target"
! env_has_colon_entry "/opt/prefix/home/user/.local/lib/qt6/qml" "$target"
echo "MATCH_OK"
"""
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip(), "MATCH_OK")

    def test_install_assert_safe_under_home_rejects_symlinks_and_outside_paths(self) -> None:
        install_src = (SCRIPTS_DIR / "install.sh").read_text(encoding="utf-8")
        start = install_src.index("assert_safe_under_home() {")
        end = install_src.index("\nenv_has_colon_entry() {", start)
        func_def = install_src[start:end]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            outside = root / "outside"
            home.mkdir()
            outside.mkdir()
            (home / ".local/lib/qt6").mkdir(parents=True)
            (home / ".local/lib/qt6/qml").symlink_to(outside)

            script_ok = f"""
set -euo pipefail
fail() {{ printf '%s\\n' "$*" >&2; exit 1; }}
HOME="{home}"
{func_def}
assert_safe_under_home "{home}/.local/share/ascii-wallpaper"
echo "SAFE_OK"
"""
            ok_proc = subprocess.run(["bash", "-c", script_ok], capture_output=True, text=True, check=True)
            self.assertEqual(ok_proc.stdout.strip(), "SAFE_OK")

            script_sym = f"""
set -euo pipefail
fail() {{ printf '%s\\n' "$*" >&2; exit 1; }}
HOME="{home}"
{func_def}
assert_safe_under_home "{home}/.local/lib/qt6/qml/org/ascii/wallpaper"
"""
            bad_proc = subprocess.run(["bash", "-c", script_sym], capture_output=True, text=True, check=False)
            self.assertNotEqual(bad_proc.returncode, 0)
            self.assertIn("symlinked managed path", bad_proc.stderr)

    def test_uninstall_refuses_symlinked_parent_managed_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            outside = root / "outside_dir"
            (outside / "luffy").mkdir(parents=True)
            marker = outside / "luffy" / "keep.txt"
            marker.write_text("do not delete", encoding="utf-8")

            paths = self._setup_fake_home(home, stub_bin)
            parent_dir = home / ".local/lib/qt6/qml/org/ascii"
            shutil.rmtree(parent_dir)
            parent_dir.symlink_to(outside)

            proc = self._run_uninstall(home, stub_bin)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Refusing to follow symlinked managed directory", proc.stderr)
            self.assertTrue(marker.exists())
            self.assertEqual(marker.read_text(encoding="utf-8"), "do not delete")
            self.assertNotIn("--remove", paths["kpkg_log"].read_text(encoding="utf-8") if paths["kpkg_log"].exists() else "")

    def test_uninstall_reverts_systemd_env_preserving_existing_and_added_paths(self) -> None:
        for had1, expect_kept in ((False, False), (True, True)):
            with self.subTest(qml_import_had_dir=had1), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(home, stub_bin)

                qml_dir = str(home / ".local/lib/qt6/qml")
                manifest_data = json.loads(paths["manifest_file"].read_text(encoding="utf-8"))
                manifest_data["systemd_env"] = {
                    "updated": True,
                    "qml_dir": qml_dir,
                    "qml_import_had_dir": had1,
                    "qml2_import_had_dir": False,
                }
                paths["manifest_file"].write_text(json.dumps(manifest_data), encoding="utf-8")

                sys_env_file = root / "systemd-user-env.txt"
                sys_env_file.write_text(
                    "\n".join(
                        [
                            f"QML_IMPORT_PATH={qml_dir}:/opt/My QML Plugins/qml:/usr/lib/qt6/qml",
                            f"QML2_IMPORT_PATH={qml_dir}",
                            "UNRELATED_ENV=keep me",
                        ]
                    )
                    + "\n",
                    encoding="utf-8",
                )
                _make_executable(
                    stub_bin / "systemctl",
                    f"""#!/usr/bin/env python3
import pathlib, sys
env_file = pathlib.Path({str(sys_env_file)!r})
lines = [l for l in env_file.read_text(encoding="utf-8").splitlines() if l]
data = {{}}
for line in lines:
    k, v = line.split("=", 1)
    data[k] = v
args = sys.argv[1:]
if args == ["--user", "show-environment"]:
    for k, v in data.items():
        print(f"{{k}}={{v}}")
elif len(args) >= 2 and args[:2] == ["--user", "set-environment"]:
    for kv in args[2:]:
        k, v = kv.split("=", 1)
        data[k] = v
    env_file.write_text("\\n".join(f"{{k}}={{v}}" for k, v in data.items()) + "\\n", encoding="utf-8")
elif len(args) >= 2 and args[:2] == ["--user", "unset-environment"]:
    for k in args[2:]:
        data.pop(k, None)
    env_file.write_text("\\n".join(f"{{k}}={{v}}" for k, v in data.items()) + "\\n", encoding="utf-8")
""",
                )

                proc = self._run_uninstall(home, stub_bin)
                self.assertEqual(proc.returncode, 0, proc.stderr)

                final_lines = dict(
                    line.split("=", 1)
                    for line in sys_env_file.read_text(encoding="utf-8").splitlines()
                    if line
                )
                self.assertEqual(final_lines.get("UNRELATED_ENV"), "keep me")
                self.assertNotIn("QML2_IMPORT_PATH", final_lines)
                if expect_kept:
                    self.assertEqual(
                        final_lines.get("QML_IMPORT_PATH"),
                        f"{qml_dir}:/opt/My QML Plugins/qml:/usr/lib/qt6/qml",
                    )
                else:
                    self.assertEqual(
                        final_lines.get("QML_IMPORT_PATH"),
                        "/opt/My QML Plugins/qml:/usr/lib/qt6/qml",
                    )

    def test_full_cleanup_handles_empty_cache_dir_under_set_e(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin)
            paths["atlas_file"].unlink()

            proc = self._run_uninstall(home, stub_bin, "--full-cleanup")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(paths["atlas_file"].parent.exists())

    def test_uninstall_cleans_managed_xdg_and_hypr_entries_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            paths = self._setup_fake_home(home, stub_bin)

            cosmic_desktop = home / ".config/autostart/ascii-wallpaper-cosmic.desktop"
            cosmic_desktop.write_text(
                "[Desktop Entry]\nName=ASCII Live Wallpaper (COSMIC)\nX-ASCII-Wallpaper-Managed=true\n",
                encoding="utf-8",
            )
            custom_xfce = home / ".config/autostart/ascii-wallpaper-xfce.desktop"
            custom_xfce.write_text("[Desktop Entry]\nName=Custom User Entry\n", encoding="utf-8")

            proc = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(cosmic_desktop.exists())
            self.assertTrue(custom_xfce.exists())
            self.assertTrue(paths["xdg_entry"].exists())

    def test_uninstall_preserves_files_and_env_on_malformed_or_unowned_manifest(self) -> None:
        qml_dir_str = "__HOME__/.local/lib/qt6/qml"
        cases = (
            ("invalid_json", "{broken"),
            ("wrong_version", json.dumps({"version": 2, "project": "ASCII-Wallpaper"})),
            ("version_bool", json.dumps({"version": True, "project": "ASCII-Wallpaper"})),
            ("wrong_project", json.dumps({"version": 1, "project": "Other"})),
            (
                "non_bool_systemd_flag",
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "systemd_env": {
                            "updated": 1,
                            "qml_dir": qml_dir_str,
                            "qml_import_had_dir": False,
                            "qml2_import_had_dir": False,
                        },
                    }
                ),
            ),
            (
                "traversal_qml_dir",
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "systemd_env": {
                            "updated": True,
                            "qml_dir": "__HOME__/.local/lib/qt6/../../etc",
                            "qml_import_had_dir": False,
                            "qml2_import_had_dir": False,
                        },
                    }
                ),
            ),
            (
                "non_hex_sha256",
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "host_bin": {"path": "__HOST_BIN__", "sha256": "z" * 64},
                    }
                ),
            ),
            (
                "wrong_host_bin_path",
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "host_bin": {"path": "/tmp/elsewhere/ascii-wallpaper-host", "sha256": "a" * 64},
                    }
                ),
            ),
        )
        for label, template in cases:
            with self.subTest(manifest_case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                stub_bin = root / "bin"
                paths = self._setup_fake_home(home, stub_bin, host_bin_manifest_mode="none")
                sys_env_file = root / "systemd-env.txt"
                qml_dir = str(home / ".local/lib/qt6/qml")
                sys_env_file.write_text(f"QML_IMPORT_PATH={qml_dir}:/usr/lib/qt6/qml\n", encoding="utf-8")

                systemctl_stub = stub_bin / "systemctl"
                systemctl_stub.write_text(
                    f"""#!/usr/bin/env python3
import pathlib, sys
env_file = pathlib.Path({str(sys_env_file)!r})
data = dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines() if line)
args = sys.argv[1:]
if args == ["--user", "show-environment"]:
    for k, v in data.items():
        print(f"{{k}}={{v}}")
elif len(args) >= 2 and args[:2] == ["--user", "set-environment"]:
    for kv in args[2:]:
        k, v = kv.split("=", 1)
        data[k] = v
    env_file.write_text("\\n".join(f"{{k}}={{v}}" for k, v in data.items()) + "\\n", encoding="utf-8")
elif len(args) >= 2 and args[:2] == ["--user", "unset-environment"]:
    for k in args[2:]:
        data.pop(k, None)
    env_file.write_text("\\n".join(f"{{k}}={{v}}" for k, v in data.items()) + "\\n", encoding="utf-8")
""",
                    encoding="utf-8",
                )
                systemctl_stub.chmod(0o755)

                manifest_text = (
                    template.replace("__HOME__", str(home)).replace("__HOST_BIN__", str(paths["host_bin"].resolve()))
                )
                paths["manifest_file"].write_text(manifest_text, encoding="utf-8")

                proc = self._run_uninstall(home, stub_bin)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                # Host binary MUST NOT be removed against an invalid/unowned manifest
                self.assertTrue(paths["host_bin"].exists())
                # Systemd env MUST be preserved untouched
                self.assertEqual(
                    sys_env_file.read_text(encoding="utf-8").strip(),
                    f"QML_IMPORT_PATH={qml_dir}:/usr/lib/qt6/qml",
                )

    def _run_stubbed_install(
        self,
        *,
        home: Path,
        stub_bin: Path,
        sys_env_file: Path,
        kpkg_log: Path,
        activate_fails: bool = False,
        spawned_pids_out: list[int] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        stub_bin.mkdir(parents=True, exist_ok=True)
        plasma_pid_file = stub_bin / "plasma.pid"
        plasma_pids_log = stub_bin / "plasma_pids.log"
        for name, body in (
            (
                "cmake",
                f"""#!/usr/bin/env python3
import os, pathlib, sys
args = sys.argv[1:]
home = pathlib.Path(os.environ["HOME"])
if "--install" in args:
    qml_dir = home / ".local/lib/qt6/qml/org/ascii/wallpaper"
    qml_dir.mkdir(parents=True, exist_ok=True)
    (qml_dir / "qmldir").write_text("module org.ascii.wallpaper\\n", encoding="utf-8")
    (qml_dir / "libasciiwallpaperpluginplugin.so").write_text("elf\\n", encoding="utf-8")
    host_bin = home / ".local/bin/ascii-wallpaper-host"
    host_bin.parent.mkdir(parents=True, exist_ok=True)
    host_bin.write_text("#!/usr/bin/env sh\\nexit 0\\n", encoding="utf-8")
    host_bin.chmod(0o755)
sys.exit(0)
""",
            ),
            (
                "kpackagetool6",
                f"""#!/usr/bin/env python3
import os, pathlib, shutil, sys
log_file = pathlib.Path({str(kpkg_log)!r})
with log_file.open("a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
home = pathlib.Path(os.environ["HOME"])
pkg_dir = home / ".local/share/plasma/wallpapers/org.ascii.wallpaper"
args = sys.argv[1:]
if "--show" in args:
    show_idx = args.index("--show")
    req_id = args[show_idx + 1] if show_idx + 1 < len(args) else "org.ascii.wallpaper"
    target_dir = home / ".local/share/plasma/wallpapers" / req_id
    meta = target_dir / "metadata.json"
    sys.exit(0 if meta.is_file() and req_id in meta.read_text(encoding="utf-8") else 1)
if "--install" in args or "--upgrade" in args:
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "metadata.json").write_text('{{"KPlugin": {{"Id": "org.ascii.wallpaper"}}}}\\n', encoding="utf-8")
    shaders = pkg_dir / "contents/shaders"
    shaders.mkdir(parents=True, exist_ok=True)
    (shaders / "ascii.frag.qsb").write_text("qsb\\n", encoding="utf-8")
    sys.exit(0)
if "--list" in args:
    if pkg_dir.exists():
        print("org.ascii.wallpaper")
    sys.exit(0)
if "--remove" in args:
    rem_idx = args.index("--remove")
    rem_id = args[rem_idx + 1] if rem_idx + 1 < len(args) else "org.ascii.wallpaper"
    shutil.rmtree(home / ".local/share/plasma/wallpapers" / rem_id, ignore_errors=True)
    sys.exit(0)
sys.exit(0)
""",
            ),
            (
                "systemctl",
                f"""#!/usr/bin/env python3
import os, pathlib, signal, subprocess, sys, time
env_file = pathlib.Path({str(sys_env_file)!r})
pid_file = pathlib.Path({str(plasma_pid_file)!r})
pids_log = pathlib.Path({str(plasma_pids_log)!r})
data = {{}}
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line and "=" in line:
            k, v = line.split("=", 1)
            data[k] = v
args = sys.argv[1:]
if args == ["--user", "show-environment"]:
    for k, v in data.items():
        print(f"{{k}}={{v}}")
elif len(args) >= 2 and args[:2] == ["--user", "set-environment"]:
    for kv in args[2:]:
        k, v = kv.split("=", 1)
        data[k] = v
    env_file.write_text("\\n".join(f"{{k}}={{v}}" for k, v in data.items()) + ("\\n" if data else ""), encoding="utf-8")
elif len(args) >= 2 and args[:2] == ["--user", "unset-environment"]:
    for k in args[2:]:
        data.pop(k, None)
    env_file.write_text("\\n".join(f"{{k}}={{v}}" for k, v in data.items()) + ("\\n" if data else ""), encoding="utf-8")
elif args == ["--user", "restart", "plasma-plasmashell.service"]:
    if pid_file.exists():
        try:
            old_pid = int(pid_file.read_text(encoding="utf-8").strip())
            os.kill(old_pid, signal.SIGTERM)
            for _ in range(25):
                try:
                    os.kill(old_pid, 0)
                    time.sleep(0.02)
                except ProcessLookupError:
                    break
        except (OSError, ValueError):
            pass
    child_env = os.environ.copy()
    child_env.pop("QML_IMPORT_PATH", None)
    child_env.pop("QML2_IMPORT_PATH", None)
    child_env.update(data)
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        env=child_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    pid_file.write_text(str(proc.pid), encoding="utf-8")
    with pids_log.open("a", encoding="utf-8") as fh:
        fh.write(f"{{proc.pid}}\\n")
""",
            ),
            (
                "pgrep",
                f"""#!/usr/bin/env python3
import os, pathlib, sys
if sys.argv[1:] != ["-x", "plasmashell"]:
    sys.exit(1)
pid_file = pathlib.Path({str(plasma_pid_file)!r})
try:
    pid = int(pid_file.read_text(encoding="utf-8").strip())
    stat_text = pathlib.Path(f"/proc/{{pid}}/stat").read_text(encoding="utf-8", errors="replace")
    rparen = stat_text.rfind(")")
    state = stat_text[rparen + 2 :].split()[0] if rparen != -1 else ""
    if state == "Z":
        sys.exit(1)
    os.kill(pid, 0)
except (OSError, ValueError, IndexError):
    sys.exit(1)
print(pid)
sys.exit(0)
""",
            ),
            (
                "qdbus6",
                f"""#!/usr/bin/env python3
import json, pathlib, sys
script = sys.argv[-1]
state = pathlib.Path({str(stub_bin / 'active_plugin')!r})
if not any("evaluateScript" in arg for arg in sys.argv):
    sys.exit(0)
if "JSON.stringify" in script:
    cur = state.read_text(encoding="utf-8").strip() if state.exists() else "org.kde.image"
    print(json.dumps([{{"id": 213, "screen": 0, "wallpaperPlugin": cur, "general": {{}}}}]))
    sys.exit(0)
if {"True" if activate_fails else "False"} and "org.ascii.wallpaper" in script:
    print("simulated activation failure", file=sys.stderr)
    sys.exit(1)
if "org.ascii.wallpaper" in script:
    state.write_text("org.ascii.wallpaper", encoding="utf-8")
sys.exit(0)
""",
            ),
        ):
            p = stub_bin / name
            p.write_text(body, encoding="utf-8")
            p.chmod(0o755)

        env = os.environ.copy()
        env["HOME"] = str(home)
        env["XDG_CURRENT_DESKTOP"] = "KDE"
        env["KDE_SESSION_VERSION"] = "6"
        env.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
        env.pop("XDG_SESSION_DESKTOP", None)
        env.pop("QML_IMPORT_PATH", None)
        env.pop("QML2_IMPORT_PATH", None)
        env["DBUS_SESSION_BUS_ADDRESS"] = ""
        env["PATH"] = f"{stub_bin}:{env.get('PATH', '')}"

        initial_plasma_env = env.copy()
        initial_proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            env=initial_plasma_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        plasma_pid_file.write_text(str(initial_proc.pid), encoding="utf-8")
        with plasma_pids_log.open("a", encoding="utf-8") as fh:
            fh.write(f"{initial_proc.pid}\n")

        try:
            return subprocess.run(
                ["bash", str(SCRIPTS_DIR / "install.sh")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            if initial_proc.poll() is None:
                initial_proc.terminate()
                try:
                    initial_proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    initial_proc.kill()
                    initial_proc.wait(timeout=2)

            tracked_pids: set[int] = {initial_proc.pid}
            for pid_src in (plasma_pid_file, plasma_pids_log):
                if pid_src.exists():
                    for line in pid_src.read_text(encoding="utf-8").splitlines():
                        try:
                            tracked_pids.add(int(line.strip()))
                        except ValueError:
                            pass
            if spawned_pids_out is not None:
                spawned_pids_out.extend(sorted(tracked_pids))

            import time as _time
            for pid in tracked_pids:
                if pid <= 1:
                    continue
                try:
                    cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
                except OSError:
                    continue
                if b"time.sleep(60)" not in cmdline:
                    continue
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    continue
                deadline = _time.monotonic() + 1.5
                while _time.monotonic() < deadline:
                    try:
                        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
                        rparen = stat_text.rfind(")")
                        if rparen != -1 and stat_text[rparen + 2 :].split()[0] == "Z":
                            break
                        os.kill(pid, 0)
                        _time.sleep(0.02)
                    except OSError:
                        break
                else:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass

    @unittest.skipUnless(
        Path("/etc/os-release").exists() and Path("/usr/lib/qt6/qml/QtMultimedia").is_dir(),
        "Host Arch/QtMultimedia runtime required for stubbed install.sh harness",
    )
    def test_install_preserves_unrelated_video_symlink_and_rolls_back_on_failure(self) -> None:
        # 1. Pre-existing unrelated video symlink is preserved (never overwritten by ln -sfn)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            custom_target = root / "custom-user-video.mp4"
            custom_target.write_bytes(b"user-video")
            video_link = home / ".local/share/ascii-wallpaper/Samurai_ascii.mp4"
            video_link.parent.mkdir(parents=True, exist_ok=True)
            video_link.symlink_to(custom_target)

            sys_env_file = root / "sysenv.txt"
            sys_env_file.write_text("QML_IMPORT_PATH=/opt/existing\n", encoding="utf-8")
            kpkg_log = root / "kpkg.log"

            proc = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(video_link.is_symlink())
            self.assertEqual(video_link.resolve(), custom_target.resolve())
            if (REPO_ROOT / "assets/Samurai_ascii.mp4").is_file():
                self.assertIn("Preserving existing user symlink", proc.stderr)

        # 2. Failed activation triggers clean rollback of env, manifest, binary, qml dir, kpackage
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            env_file = home / ".config/plasma-workspace/env/ascii-wallpaper.sh"
            env_file.parent.mkdir(parents=True, exist_ok=True)
            env_file.write_text("#!/bin/sh\nexport USER_KEEP=1\n", encoding="utf-8")

            user_data_file = home / ".local/share/ascii-wallpaper/Samurai_ascii.mp4"
            user_data_file.parent.mkdir(parents=True, exist_ok=True)
            user_data_file.write_bytes(b"user-owned-regular-file")

            sys_env_file = root / "sysenv.txt"
            sys_env_file.write_text("QML_IMPORT_PATH=/opt/existing\n", encoding="utf-8")
            kpkg_log = root / "kpkg.log"

            proc = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Rollback complete", proc.stderr)

            # Pre-existing files & systemd env restored exactly
            self.assertEqual(env_file.read_text(encoding="utf-8"), "#!/bin/sh\nexport USER_KEEP=1\n")
            self.assertEqual(user_data_file.read_bytes(), b"user-owned-regular-file")
            final_sys_env = dict(
                line.split("=", 1) for line in sys_env_file.read_text(encoding="utf-8").splitlines() if line
            )
            self.assertEqual(final_sys_env.get("QML_IMPORT_PATH"), "/opt/existing")
            self.assertNotIn("QML2_IMPORT_PATH", final_sys_env)

            # Newly installed artifacts removed cleanly
            self.assertFalse((home / ".local/bin/ascii-wallpaper-host").exists())
            self.assertFalse((home / ".local/lib/qt6/qml/org/ascii/wallpaper").exists())
            self.assertFalse((home / ".local/state/ascii-wallpaper/install-manifest.json").exists())
            self.assertFalse((home / ".local/share/plasma/wallpapers/org.ascii.wallpaper").exists())
            self.assertIn("--remove org.ascii.wallpaper", kpkg_log.read_text(encoding="utf-8"))


    @unittest.skipUnless(
        Path("/etc/os-release").exists() and Path("/usr/lib/qt6/qml/QtMultimedia").is_dir(),
        "Host Arch/QtMultimedia runtime required for stubbed install.sh harness",
    )
    def test_install_manifest_writer_does_not_follow_predictable_temp_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"

            state_dir = home / ".local/state/ascii-wallpaper"
            state_dir.mkdir(parents=True, exist_ok=True)

            outside_target = root / "outside-target.txt"
            original_content = b"outside file must remain untouched"
            outside_target.write_bytes(original_content)

            # This was the predictable temporary filename used by the old writer.
            predictable_tmp = state_dir / "install-manifest.tmp"
            predictable_tmp.symlink_to(outside_target)

            sys_env_file = root / "systemd-env.txt"
            sys_env_file.write_text(
                "QML_IMPORT_PATH=/opt/existing\n",
                encoding="utf-8",
            )
            kpkg_log = root / "kpkg.log"

            proc = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=False,
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(outside_target.read_bytes(), original_content)
            self.assertTrue(predictable_tmp.is_symlink())
            self.assertEqual(predictable_tmp.resolve(), outside_target.resolve())

            manifest_file = state_dir / "install-manifest.json"
            self.assertTrue(manifest_file.is_file())

            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            self.assertEqual(manifest["project"], "ASCII-Wallpaper")
            self.assertEqual(manifest["version"], 1)
            self.assertEqual(
                manifest["host_bin"]["path"],
                str((home / ".local/bin/ascii-wallpaper-host").resolve()),
            )

    @unittest.skipUnless(
        Path("/etc/os-release").exists() and Path("/usr/lib/qt6/qml/QtMultimedia").is_dir(),
        "Host Arch/QtMultimedia runtime required for stubbed install.sh harness",
    )
    def test_fresh_install_upgrade_rollback_and_interrupted_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            sys_env_file = root / "systemd-env.txt"
            sys_env_file.write_text("QML_IMPORT_PATH=/opt/existing\n", encoding="utf-8")
            kpkg_log = root / "kpkg.log"
            spawned_pids: list[int] = []

            # 1. Fresh install succeeds cleanly and cleans up all dummy Plasma processes
            proc1 = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=False,
                spawned_pids_out=spawned_pids,
            )
            self.assertEqual(proc1.returncode, 0, proc1.stderr)
            self.assertTrue((home / ".local/bin/ascii-wallpaper-host").is_file())
            if (REPO_ROOT / "assets/Samurai_ascii.mp4").is_file():
                self.assertTrue((home / ".local/share/ascii-wallpaper/Samurai_ascii.mp4").is_symlink())
            else:
                self.assertFalse((home / ".local/share/ascii-wallpaper/Samurai_ascii.mp4").exists())
                self.assertIn("First run: select your own MP4", proc1.stdout)
            self.assertTrue((home / ".local/state/ascii-wallpaper/install-manifest.json").is_file())
            self.assertGreaterEqual(len(spawned_pids), 2)
            for pid in spawned_pids:
                cmdline_path = Path(f"/proc/{pid}/cmdline")
                if cmdline_path.exists():
                    self.assertNotIn(b"time.sleep(60)", cmdline_path.read_bytes())

            # 2. Failed upgrade rolls back to exact pre-upgrade contents
            env_file = home / ".config/plasma-workspace/env/ascii-wallpaper.sh"
            env_file.write_text(env_file.read_text(encoding="utf-8") + "export CUSTOM_AFTER=1\n", encoding="utf-8")
            pre_upgrade_env = env_file.read_text(encoding="utf-8")
            pre_upgrade_bin = (home / ".local/bin/ascii-wallpaper-host").read_bytes()
            pre_upgrade_manifest = (home / ".local/state/ascii-wallpaper/install-manifest.json").read_text(encoding="utf-8")

            proc2 = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=True,
            )
            self.assertNotEqual(proc2.returncode, 0)
            self.assertIn("Rollback complete", proc2.stderr)
            self.assertEqual(env_file.read_text(encoding="utf-8"), pre_upgrade_env)
            self.assertEqual((home / ".local/bin/ascii-wallpaper-host").read_bytes(), pre_upgrade_bin)
            self.assertEqual(
                (home / ".local/state/ascii-wallpaper/install-manifest.json").read_text(encoding="utf-8"),
                pre_upgrade_manifest,
            )

        # 3. Interrupted install recovery: partial package dir without metadata.json recovers;
        #    foreign metadata.json refuses overwrite
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            pkg_dir = home / ".local/share/plasma/wallpapers/org.ascii.wallpaper"
            pkg_dir.mkdir(parents=True, exist_ok=True)
            (pkg_dir / "partial-leftover.tmp").write_text("partial", encoding="utf-8")

            sys_env_file = root / "systemd-env.txt"
            sys_env_file.write_text("", encoding="utf-8")
            kpkg_log = root / "kpkg.log"

            proc_recover = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=False,
            )
            self.assertEqual(proc_recover.returncode, 0, proc_recover.stderr)
            self.assertIn("Recovering from incomplete prior package directory", proc_recover.stderr)
            self.assertFalse((pkg_dir / "partial-leftover.tmp").exists())
            self.assertTrue((pkg_dir / "metadata.json").is_file())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            pkg_dir = home / ".local/share/plasma/wallpapers/org.ascii.wallpaper"
            pkg_dir.mkdir(parents=True, exist_ok=True)
            (pkg_dir / "metadata.json").write_text('{"KPlugin":{"Id":"org.other.foreign"}}', encoding="utf-8")

            sys_env_file = root / "systemd-env.txt"
            sys_env_file.write_text("", encoding="utf-8")
            kpkg_log = root / "kpkg.log"

            proc_foreign = self._run_stubbed_install(
                home=home,
                stub_bin=stub_bin,
                sys_env_file=sys_env_file,
                kpkg_log=kpkg_log,
                activate_fails=False,
            )
            self.assertNotEqual(proc_foreign.returncode, 0)
            self.assertIn("not recognized as org.ascii.wallpaper", proc_foreign.stderr)
            self.assertIn("org.other.foreign", (pkg_dir / "metadata.json").read_text(encoding="utf-8"))

    def test_partial_uninstall_recovery_cleans_remaining_artifacts_and_temp_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            stub_bin = root / "bin"
            # Simulate an interrupted prior uninstall where kpackagetool6 --remove already ran
            paths = self._setup_fake_home(
                home,
                stub_bin,
                plugin_installed=False,
                active_plugin="org.kde.image",
            )
            # Re-create QML dir & leftover interrupted install temp file
            paths["qml_dir"].mkdir(parents=True, exist_ok=True)
            (paths["qml_dir"] / "qmldir").write_text("module org.ascii.wallpaper\n", encoding="utf-8")
            (paths["qml_dir"] / "libasciiwallpaperpluginplugin.so").write_text("elf\n", encoding="utf-8")
            leftover_tmp = paths["manifest_file"].parent / ".install-manifest.json.abc123.tmp"
            leftover_tmp.write_text("partial", encoding="utf-8")

            proc = self._run_uninstall(home, stub_bin)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(paths["qml_dir"].exists())
            self.assertFalse(paths["host_bin"].exists())
            self.assertFalse(paths["manifest_file"].exists())
            self.assertFalse(leftover_tmp.exists())
            self.assertFalse(paths["env_file"].exists())
            self.assertTrue(paths["config_file"].exists())
            self.assertTrue(paths["xdg_entry"].exists())


if __name__ == "__main__":
    unittest.main()
