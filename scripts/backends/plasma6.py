"""KDE Plasma 6 backend adapter delegating directly to scripts/plasma-wallpaper.py."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from desktop_env import DesktopEnvInfo

from .base import (
    BackendCommandError,
    BackendStatus,
    BackupMissingError,
    DesktopBackend,
    RestorationError,
)

PLUGIN_ID = "org.ascii.luffy"
DEFAULT_PLASMA_SCRIPT = Path(__file__).resolve().parent.parent / "plasma-wallpaper.py"
DEFAULT_STATE_FILE = Path.home() / ".local" / "state" / "ascii-wallpaper" / "previous-wallpaper.json"


def _load_plasma_module(script_path: Path):
    spec = importlib.util.spec_from_file_location("_ascii_plasma_wallpaper", script_path)
    if spec is None or spec.loader is None:
        raise BackendCommandError(f"Unable to load Plasma helper module at {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Plasma6Backend(DesktopBackend):
    """Thin delegating wrapper around the existing scripts/plasma-wallpaper.py tool."""

    name = "plasma6"

    def __init__(
        self,
        script_path: Path | None = None,
        default_state_file: Path | None = None,
        python_executable: str | None = None,
    ) -> None:
        self.script_path = Path(script_path) if script_path else DEFAULT_PLASMA_SCRIPT
        self.default_state_file = Path(default_state_file) if default_state_file else DEFAULT_STATE_FILE
        self.python_executable = python_executable or sys.executable

    def _dbus_env(self) -> dict[str, str]:
        env = os.environ.copy()
        if not env.get("DBUS_SESSION_BUS_ADDRESS"):
            bus = Path(f"/run/user/{os.getuid()}/bus")
            if bus.exists():
                env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
        return env

    def _resolve_state_file(self, state_file: Path | None) -> Path:
        return Path(state_file) if state_file is not None else self.default_state_file

    def _run_delegate(self, args: Sequence[str], *, capture: bool = True) -> subprocess.CompletedProcess[str]:
        if not self.script_path.is_file():
            raise BackendCommandError(f"Plasma helper script not found: {self.script_path}")

        cmd = [self.python_executable, str(self.script_path), *args]
        proc = subprocess.run(
            cmd,
            env=self._dbus_env(),
            capture_output=capture,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip() if capture else f"exit code {proc.returncode}"
            raise BackendCommandError(
                f"plasma-wallpaper.py {' '.join(args)} failed: {err}",
                returncode=proc.returncode,
                stderr=proc.stderr or "",
            )
        return proc

    def _query_live_desktops(self) -> list[dict[str, Any]]:
        mod = _load_plasma_module(self.script_path)
        try:
            desktops = mod.query_live_desktops()
        except Exception as exc:
            raise BackendCommandError(f"Failed to query Plasma desktops: {exc}") from exc
        return list(desktops or [])

    def is_supported(self, env_info: DesktopEnvInfo) -> tuple[bool, str]:
        if env_info.desktop == "plasma6":
            return True, "KDE Plasma 6 detected."
        return False, f"Plasma6Backend requires KDE Plasma 6, detected '{env_info.desktop}'."

    def backup_previous(self, state_file: Path | None = None) -> None:
        sf = self._resolve_state_file(state_file)
        self._run_delegate(["backup", "--state-file", str(sf)], capture=False)

    def restore_previous(self, state_file: Path | None = None) -> None:
        sf = self._resolve_state_file(state_file)
        if not sf.is_file():
            raise BackupMissingError(f"Previous wallpaper backup not found at {sf}")
        try:
            self._run_delegate(["restore", "--state-file", str(sf)], capture=False)
        except BackendCommandError as exc:
            raise RestorationError(str(exc)) from exc

    def start(
        self,
        *,
        video_path: str | None = None,
        restart: bool = False,
        extra_args: Sequence[str] = (),
        state_file: Path | None = None,
    ) -> None:
        sf = self._resolve_state_file(state_file)
        self.backup_previous(state_file=sf)

        activate_args: list[str] = ["activate"]
        if restart:
            activate_args.append("--restart")
        if video_path is not None:
            activate_args.extend(["--video-path", video_path])
        activate_args.extend(extra_args)
        self._run_delegate(activate_args, capture=False)

    def stop(self, *, state_file: Path | None = None) -> None:
        self.restore_previous(state_file=state_file)

    def restart(
        self,
        *,
        video_path: str | None = None,
        extra_args: Sequence[str] = (),
        state_file: Path | None = None,
    ) -> None:
        self.start(video_path=video_path, restart=True, extra_args=extra_args, state_file=state_file)

    def print_status(self) -> None:
        """Print the existing plasma-wallpaper.py status dashboard directly."""
        self._run_delegate(["status"], capture=False)

    def status(self) -> dict[str, Any]:
        desktops = self._query_live_desktops()
        if not desktops:
            return BackendStatus(
                backend=self.name,
                active=False,
                running=False,
                paused=False,
                verified=True,
                screens=[],
                details={"pluginId": PLUGIN_ID, "desktopCount": 0},
            ).to_dict()

        active_screens = [d for d in desktops if d.get("wallpaperPlugin") == PLUGIN_ID]
        any_active = len(active_screens) > 0
        all_paused = any_active and all(
            str((d.get("general") or {}).get("Paused", "false")).lower() == "true"
            for d in active_screens
        )

        return BackendStatus(
            backend=self.name,
            active=any_active,
            running=any_active and not all_paused,
            paused=all_paused,
            verified=True,
            screens=desktops,
            details={
                "pluginId": PLUGIN_ID,
                "desktopCount": len(desktops),
                "activeScreens": len(active_screens),
            },
        ).to_dict()

    def validate_restoration(self, state_file: Path | None = None) -> bool:
        sf = self._resolve_state_file(state_file)
        if not sf.is_file():
            raise BackupMissingError(f"Previous wallpaper backup not found at {sf}")

        try:
            backup = json.loads(sf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RestorationError(f"Failed to read backup file {sf}: {exc}") from exc

        saved_desktops = backup.get("desktops", [])
        if not saved_desktops:
            raise RestorationError(f"Backup file {sf} contains no saved desktops.")

        live_desktops = self._query_live_desktops()
        if not live_desktops:
            return False

        by_id = {d["id"]: d for d in saved_desktops}
        by_screen = {d["screen"]: d for d in saved_desktops}

        for idx, live in enumerate(live_desktops):
            cid = live.get("id")
            scr = live.get("screen")
            target = by_id.get(cid) or by_screen.get(scr) or saved_desktops[min(idx, len(saved_desktops) - 1)]
            expected_plugin = target.get("wallpaperPlugin") or "org.kde.image"
            if live.get("wallpaperPlugin") != expected_plugin:
                return False
            if live.get("wallpaperPlugin") == PLUGIN_ID:
                return False

            saved_image = (target.get("groups", {}).get("General") or {}).get("Image")
            if saved_image is not None:
                live_image = (live.get("general") or {}).get("Image")
                if live_image != saved_image:
                    return False

        return True
