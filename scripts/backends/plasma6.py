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

PLUGIN_ID = "org.ascii.wallpaper"
LEGACY_PLUGIN_ID = "org.ascii.luffy"
OUR_PLUGIN_IDS = (PLUGIN_ID, LEGACY_PLUGIN_ID)
DEFAULT_PLASMA_SCRIPT = Path(__file__).resolve().parent.parent / "plasma-wallpaper.py"
DEFAULT_STATE_FILE = Path.home() / ".local" / "state" / "ascii-wallpaper" / "previous-wallpaper.json"
DEFAULT_APPLETS_RC = Path.home() / ".config" / "plasma-org.kde.plasma.desktop-appletsrc"
DEFAULT_PLASMA_ENV_FILE = Path.home() / ".config" / "plasma-workspace" / "env" / "ascii-wallpaper.sh"
DEFAULT_AUTOSTART_PREF_FILE = Path.home() / ".local" / "state" / "ascii-wallpaper" / "autostart.json"
AUTOSTART_DESKTOP_NAME = "ascii-wallpaper.desktop"
AUTOSTART_MANAGED_MARKER = "X-ASCII-Wallpaper-Managed=true"
ENV_OWNERSHIP_MARKER = "# Managed by ASCII-Wallpaper installer"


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
        applets_rc_path: Path | None = None,
        plasma_env_file: Path | None = None,
        systemd_user_dir: Path | None = None,
        xdg_autostart_dir: Path | None = None,
        autostart_pref_file: Path | None = None,
    ) -> None:
        self.script_path = Path(script_path) if script_path else DEFAULT_PLASMA_SCRIPT
        self.default_state_file = Path(default_state_file) if default_state_file else DEFAULT_STATE_FILE
        self.python_executable = python_executable or sys.executable
        self.applets_rc_path = Path(applets_rc_path) if applets_rc_path else DEFAULT_APPLETS_RC
        self.plasma_env_file = Path(plasma_env_file) if plasma_env_file else DEFAULT_PLASMA_ENV_FILE
        self.systemd_user_dir = Path(systemd_user_dir) if systemd_user_dir else (Path.home() / ".config" / "systemd" / "user")
        self.xdg_autostart_dir = Path(xdg_autostart_dir) if xdg_autostart_dir else (Path.home() / ".config" / "autostart")
        self.autostart_pref_file = Path(autostart_pref_file) if autostart_pref_file else DEFAULT_AUTOSTART_PREF_FILE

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
        return (
            False,
            f"Plasma6Backend requires KDE Plasma 6 (detected desktop='{env_info.desktop}', "
            f"session='{env_info.session_type}').",
        )

    def _persisted_containment_ids(self) -> list[str]:
        """Inspect plasma-org.kde.plasma.desktop-appletsrc for persisted ASCII Wallpaper containments."""
        if not self.applets_rc_path.is_file():
            return []
        mod = _load_plasma_module(self.script_path)
        try:
            seen: list[str] = []
            for pid in OUR_PLUGIN_IDS:
                for cid in mod.find_persisted_wallpaper_containments(self.applets_rc_path, pid):
                    if cid not in seen:
                        seen.append(cid)
            return seen
        except OSError as exc:
            raise BackendCommandError(
                f"Cannot read Plasma containment configuration "
                f"{self.applets_rc_path}: {exc}"
            ) from exc

    def _read_backup_desktops(self, state_file: Path | None = None) -> list[dict[str, Any]]:
        sf = self._resolve_state_file(state_file)
        if not sf.is_file():
            return []
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        desktops = data.get("desktops", [])
        return desktops if isinstance(desktops, list) else []

    def _clear_persisted_containments(self, state_file: Path | None = None) -> list[str]:
        """Remove persisted org.ascii.luffy references from appletsrc using backup plugins when available."""
        if not self.applets_rc_path.exists():
            return []
        mod = _load_plasma_module(self.script_path)
        backup_desktops = self._read_backup_desktops(state_file)
        try:
            return list(
                mod.remove_persisted_plugin_references(
                    self.applets_rc_path,
                    backup_desktops=backup_desktops,
                    plugin_id=PLUGIN_ID,
                )
            )
        except Exception as exc:
            raise BackendCommandError(
                f"Failed to update Plasma containment configuration {self.applets_rc_path}: {exc}"
            ) from exc

    def _autostart_desktop_path(self) -> Path:
        return self.xdg_autostart_dir / AUTOSTART_DESKTOP_NAME

    def _read_autostart_pref(self) -> tuple[bool | None, bool]:
        """Return (enabled_or_none, pref_file_valid)."""
        pf = self.autostart_pref_file
        if pf.is_symlink():
            return None, False
        if not pf.is_file():
            return None, False
        try:
            data = json.loads(pf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None, False
        if not isinstance(data, dict) or not isinstance(data.get("enabled"), bool):
            return None, False
        return data["enabled"], True

    def _write_autostart_pref(self, enabled: bool) -> None:
        pf = self.autostart_pref_file
        if pf.is_symlink():
            raise BackendCommandError(f"Refusing to write symlinked autostart preference file: {pf}")
        mod = _load_plasma_module(self.script_path)
        payload = {
            "version": 1,
            "project": "ASCII-Wallpaper",
            "backend": self.name,
            "enabled": bool(enabled),
        }
        try:
            mod.atomic_write_text(pf, json.dumps(payload, indent=2) + "\n")
        except OSError as exc:
            raise BackendCommandError(f"Failed to write autostart preference file {pf}: {exc}") from exc

    def _is_managed_autostart_entry(self) -> bool:
        entry = self._autostart_desktop_path()
        if entry.is_symlink() or not entry.is_file():
            return False
        try:
            text = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return AUTOSTART_MANAGED_MARKER in text.splitlines()

    def _install_autostart_entry(self) -> None:
        entry = self._autostart_desktop_path()
        if entry.is_symlink():
            raise BackendCommandError(f"Refusing to overwrite symlinked autostart entry: {entry}")
        if entry.exists() and not self._is_managed_autostart_entry():
            raise BackendCommandError(
                f"Refusing to overwrite unmanaged autostart entry without ownership marker: {entry}"
            )
        mod = _load_plasma_module(self.script_path)
        import shlex

        exec_cmd = " ".join(
            shlex.quote(part)
            for part in (
                self.python_executable,
                str(self.script_path),
                "apply-login-policy",
                "--pref-file",
                str(self.autostart_pref_file),
                "--state-file",
                str(self.default_state_file),
            )
        )
        content = "\n".join(
            [
                "[Desktop Entry]",
                "Type=Application",
                "Name=ASCII Live Wallpaper (KDE Login Policy)",
                "Comment=Apply ASCII Wallpaper login preference on KDE Plasma 6",
                f"Exec={exec_cmd}",
                "OnlyShowIn=KDE;",
                "X-KDE-autostart-phase=2",
                "Terminal=false",
                "NoDisplay=true",
                AUTOSTART_MANAGED_MARKER,
            ]
        ) + "\n"
        try:
            mod.atomic_write_text(entry, content)
        except OSError as exc:
            raise BackendCommandError(f"Failed to write KDE login policy entry {entry}: {exc}") from exc

    def autostart_status(self) -> dict[str, Any]:
        persisted_ids = self._persisted_containment_ids()
        live_active: bool | None = None
        live_error = ""
        try:
            live_desktops = self._query_live_desktops()
            live_active = any(d.get("wallpaperPlugin") == PLUGIN_ID for d in live_desktops)
        except BackendCommandError as exc:
            live_error = str(exc)

        env_present = self.plasma_env_file.is_file()
        env_managed = False
        if env_present:
            try:
                env_managed = ENV_OWNERSHIP_MARKER in self.plasma_env_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                env_managed = False

        systemd_unit = self.systemd_user_dir / "ascii-wallpaper.service"
        xdg_entry = self._autostart_desktop_path()
        xdg_present = xdg_entry.exists() or xdg_entry.is_symlink()
        xdg_managed = self._is_managed_autostart_entry()
        pref_enabled, pref_valid = self._read_autostart_pref()
        applets_persisted = len(persisted_ids) > 0

        if pref_valid and pref_enabled is not None:
            effective_enabled = pref_enabled
            persistence_verified = xdg_managed
        else:
            effective_enabled = applets_persisted
            persistence_verified = False

        next_login_wallpaper = (
            f"ASCII Wallpaper ({PLUGIN_ID})" if effective_enabled else "Previous KDE wallpaper"
        )

        details: dict[str, Any] = {
            "backend": self.name,
            "mechanism": "plasma6-login-policy",
            "independent_autostart": True,
            "enabled": effective_enabled,
            "autostart_enabled": effective_enabled,
            "preference_valid": pref_valid,
            "persistence_verified": persistence_verified,
            "next_login_wallpaper": next_login_wallpaper,
            "persisted": applets_persisted,
            "will_restore_on_login": effective_enabled,
            "live_active": live_active,
            "persisted_containments": persisted_ids,
            "autostart_pref_path": str(self.autostart_pref_file),
            "env_script_present": env_present,
            "env_script_managed": env_managed,
            "env_script_path": str(self.plasma_env_file),
            "systemd_unit_present": systemd_unit.exists() or systemd_unit.is_symlink(),
            "xdg_autostart_present": xdg_present,
            "xdg_autostart_managed": xdg_managed,
            "xdg_autostart_path": str(xdg_entry),
            "explanation": (
                "Runtime wallpaper state ('start'/'stop') is decoupled from login persistence "
                "('autostart enable'/'disable') using a saved preference and a KDE login policy hook "
                "that survives Plasma's in-memory KConfig shutdown flush."
            ),
        }
        if live_error:
            details["live_query_note"] = (
                f"Live Plasma session query failed; live_active could not be verified ({live_error})"
            )
        return details

    def autostart_enable(self, state_file: Path | None = None) -> tuple[bool, str]:
        sf = self._resolve_state_file(state_file)
        st = self.autostart_status()

        # Keep live ASCII Wallpaper running uninterrupted if already active; activate only if stopped
        if st["live_active"] is False:
            try:
                self.start(state_file=sf)
            except (BackendCommandError, BackupMissingError, RestorationError) as exc:
                return (False, f"Failed to activate ASCII wallpaper while enabling autostart: {exc}")

        try:
            self._write_autostart_pref(True)
            self._install_autostart_entry()
        except BackendCommandError as exc:
            return (False, f"Failed to persist autostart enabled preference: {exc}")

        after = self.autostart_status()
        if not after["autostart_enabled"] or not after["persistence_verified"]:
            return (
                False,
                "Autostart preference could not be verified after writing KDE login policy files.",
            )
        return (
            True,
            "Autostart enabled and verified: ASCII Wallpaper will be active after the next KDE Plasma login.",
        )

    def autostart_disable(self, state_file: Path | None = None) -> tuple[bool, str]:
        _ = state_file
        try:
            self._write_autostart_pref(False)
            self._install_autostart_entry()
        except BackendCommandError as exc:
            return (False, f"Failed to persist autostart disabled preference: {exc}")

        after = self.autostart_status()
        if after["autostart_enabled"] or not after["persistence_verified"]:
            return (
                False,
                "Autostart disabled preference could not be verified after writing KDE login policy files.",
            )

        if after["live_active"] is True:
            return (
                True,
                "Autostart disabled and verified. ASCII Wallpaper remains running for this session, "
                "and your previous KDE wallpaper will be restored on the next login.",
            )
        return (
            True,
            "Autostart disabled and verified. Your previous KDE wallpaper will be active on the next login.",
        )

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

        active_screens = [d for d in desktops if d.get("wallpaperPlugin") in OUR_PLUGIN_IDS]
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
            if live.get("wallpaperPlugin") in OUR_PLUGIN_IDS:
                return False

            saved_image = (target.get("groups", {}).get("General") or {}).get("Image")
            if saved_image is not None:
                live_image = (live.get("general") or {}).get("Image")
                if live_image != saved_image:
                    return False

        return True
