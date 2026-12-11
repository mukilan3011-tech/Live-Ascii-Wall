from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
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
                "wallpaperplugin=org.ascii.luffy\n\n"
                "[Containments][42]\n"
                "wallpaperplugin=org.kde.image\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
            )
            fake_desktops = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.luffy", "general": {}}]
            with mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops):
                info = backend.autostart_status()

            self.assertEqual(info["backend"], "plasma6")
            self.assertEqual(info["mechanism"], "plasma6-native")
            self.assertFalse(info["independent_autostart"])
            self.assertTrue(info["persisted"])
            self.assertTrue(info["enabled"])
            self.assertTrue(info["live_active"])
            self.assertEqual(info["persisted_containments"], ["213"])
            self.assertTrue(info["env_script_present"])
            self.assertTrue(info["env_script_managed"])
            self.assertFalse(info["systemd_unit_present"])
            self.assertFalse(info["xdg_autostart_present"])
            self.assertIn("persists the active wallpaper", info["explanation"])

            # Verify no systemd units or XDG autostart files were created by status/enable/disable
            ok_enable, msg_enable = backend.autostart_enable()
            ok_disable, msg_disable = backend.autostart_disable()
            self.assertTrue(ok_enable)
            self.assertFalse(ok_disable)
            self.assertIn("natively", msg_enable)
            self.assertIn("ascii-wallpaper stop", msg_disable)
            self.assertFalse((home / ".config/systemd/user").exists())
            self.assertFalse((home / ".config/autostart").exists())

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

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
            )
            fake_desktops = [{"id": 1, "screen": 0, "wallpaperPlugin": "org.kde.image", "general": {}}]
            with mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops):
                info = backend.autostart_status()
                ok_enable, msg_enable = backend.autostart_enable()
                ok_disable, msg_disable = backend.autostart_disable()

            self.assertFalse(info["persisted"])
            self.assertFalse(info["enabled"])
            self.assertFalse(info["live_active"])
            self.assertEqual(info["persisted_containments"], [])
            self.assertFalse(info["env_script_present"])
            self.assertFalse(info["env_script_managed"])
            self.assertFalse(info["systemd_unit_present"])
            self.assertFalse(info["xdg_autostart_present"])
            self.assertFalse(ok_enable)
            self.assertTrue(ok_disable)
            self.assertIn("ascii-wallpaper start", msg_enable)
            self.assertIn("already inactive", msg_disable)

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

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
            )
            fake_desktops = [{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.luffy", "general": {}}]
            with mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops):
                info = backend.autostart_status()

            self.assertTrue(info["live_active"])
            self.assertFalse(info["persisted"])
            self.assertFalse(info["enabled"])
            self.assertEqual(info["persisted_containments"], [])
            self.assertEqual(info["mechanism"], "plasma6-native")
            self.assertFalse(info["independent_autostart"])

            with mock.patch.object(backend, "_query_live_desktops", return_value=fake_desktops):
                ok_enable, msg_enable = backend.autostart_enable()
                ok_disable, msg_disable = backend.autostart_disable()
            self.assertFalse(ok_enable)
            self.assertFalse(ok_disable)
            self.assertIn("not yet confirmed", msg_enable)
            self.assertIn("still active in the live Plasma session", msg_disable)

    def test_live_query_failure_does_not_claim_inactive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            applets_rc = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
            applets_rc.parent.mkdir(parents=True, exist_ok=True)
            applets_rc.write_text(
                "[Containments][213]\nwallpaperplugin=org.ascii.luffy\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)

            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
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
                "[Containments][213]\nwallpaperplugin=org.ascii.luffy\n",
                encoding="utf-8",
            )
            env_file = self._create_managed_env_script(home)
            backend = Plasma6Backend(
                applets_rc_path=applets_rc,
                plasma_env_file=env_file,
                systemd_user_dir=home / ".config/systemd/user",
                xdg_autostart_dir=home / ".config/autostart",
            )

            with (
                mock.patch(
                    "wallpaper_ctl.select_backend",
                    return_value=(backend, _distro_info(), _plasma_env_info()),
                ),
                mock.patch.object(
                    backend,
                    "_query_live_desktops",
                    return_value=[{"id": 213, "screen": 0, "wallpaperPlugin": "org.ascii.luffy", "general": {}}],
                ),
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = wallpaper_ctl.main(["autostart", "status", "--json"])
                self.assertEqual(rc, 0)
                parsed = json.loads(buf.getvalue())
                self.assertEqual(parsed["mechanism"], "plasma6-native")
                self.assertTrue(parsed["persisted"])

                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    rc_enable = wallpaper_ctl.main(["autostart", "enable"])
                self.assertEqual(rc_enable, 0)
                self.assertIn("Plasma 6", buf2.getvalue())

                buf3 = io.StringIO()
                with redirect_stdout(buf3):
                    rc_disable = wallpaper_ctl.main(["autostart", "disable"])
                self.assertEqual(rc_disable, 2)
                self.assertIn("ascii-wallpaper stop", buf3.getvalue())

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
        active_plugin: str = "org.ascii.luffy",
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
        qml_dir = home / ".local/lib/qt6/qml/org/ascii/luffy"
        if plugin_installed:
            qml_dir.mkdir(parents=True, exist_ok=True)
            (qml_dir / "qmldir").write_text(
                "module org.unrelated.other\n" if wrong_qml_marker else "module org.ascii.luffy\n",
                encoding="utf-8",
            )
            (qml_dir / "libasciiluffyplugin.so").write_text("elf", encoding="utf-8")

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
        video_symlink = data_dir / "luffy-h264.mp4"
        video_symlink.symlink_to(REPO_ROOT / "assets/luffy-h264.mp4")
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
                    "plasma_package": home / ".local/share/plasma/wallpapers/org.ascii.luffy",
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
                home / ".local/share/plasma/wallpapers/org.ascii.luffy"
            )
            package_dir.mkdir(parents=True)
            (package_dir / "metadata.json").write_text(
                '{"KPlugin":{"Id":"org.ascii.luffy"}}',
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
            self.assertFalse((paths["qml_dir"] / "libasciiluffyplugin.so").exists())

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
            self.assertFalse(paths["video_symlink"].exists())
            self.assertFalse(paths["state_file"].exists())

            # Real repo asset was NOT harmed
            self.assertTrue((REPO_ROOT / "assets/luffy-h264.mp4").exists())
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
assert_safe_under_home "{home}/.local/lib/qt6/qml/org/ascii/luffy"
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


if __name__ == "__main__":
    unittest.main()
