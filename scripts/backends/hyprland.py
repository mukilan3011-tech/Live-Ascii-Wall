"""Hyprland Wayland desktop backend using standalone LayerShellQt host."""

from __future__ import annotations

import datetime
import json
import os
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from desktop_env import DesktopEnvInfo

from .base import (
    BackendCommandError,
    BackendStatus,
    BackendUnsupportedError,
    DesktopBackend,
)

PLUGIN_ID = "org.ascii.luffy"
PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_BUILD_HOST_BIN = PROJECT_DIR / "build" / "ascii-wallpaper-host"
HYPR_INCLUDE_MARKER = "# Managed by ASCII-Wallpaper (Hyprland autostart)"
HYPR_SOURCE_BEGIN = "# BEGIN ASCII-WALLPAPER AUTOSTART (managed)"
HYPR_SOURCE_END = "# END ASCII-WALLPAPER AUTOSTART"
HYPR_SOURCE_SEPARATOR = "# ASCII-WALLPAPER MANAGED SEPARATOR"


def _read_proc_cmdline(pid: int) -> list[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    if not raw:
        return []
    return [part.decode("utf-8", errors="replace") for part in raw.split(b"\x00") if part]


def _read_proc_state_and_starttime(pid: int) -> tuple[str, int] | None:
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    rparen = stat_text.rfind(")")
    if rparen == -1:
        return None
    fields = stat_text[rparen + 2 :].split()
    # Field 0 after ')': process state ('R', 'S', 'Z', ...); field 19 after ')': starttime
    if len(fields) <= 19:
        return None
    try:
        return fields[0], int(fields[19])
    except ValueError:
        return None


def _read_proc_starttime(pid: int) -> int | None:
    res = _read_proc_state_and_starttime(pid)
    return res[1] if res is not None else None


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    st = _read_proc_state_and_starttime(pid)
    if st is not None and st[0] == "Z":
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _is_owned_layer_shell_cmdline(argv: Sequence[str]) -> bool:
    if not argv:
        return False
    exe_name = Path(argv[0]).name
    is_host_argv = exe_name == "ascii-wallpaper-host"
    if not is_host_argv and len(argv) >= 2:
        if (exe_name.startswith("python") or exe_name in ("sh", "bash", "env")) and Path(argv[1]).name == "ascii-wallpaper-host":
            is_host_argv = True
    if not is_host_argv:
        return False
    for idx, arg in enumerate(argv):
        if arg == "--backend=layer-shell":
            return True
        if arg == "--backend" and idx + 1 < len(argv) and argv[idx + 1] == "layer-shell":
            return True
    return False


class HyprlandBackend(DesktopBackend):
    """Hyprland Wayland wallpaper backend backed by ascii-wallpaper-host --backend layer-shell."""

    name = "hyprland"

    def __init__(
        self,
        *,
        host_bin: Path | None = None,
        state_dir: Path | None = None,
        hypr_conf_file: Path | None = None,
        hypr_include_file: Path | None = None,
        systemd_user_dir: Path | None = None,
        xdg_autostart_dir: Path | None = None,
        cli_path: Path | None = None,
        home_dir: Path | None = None,
        env: Mapping[str, str] | None = None,
        popen_fn: Callable[..., Any] | None = None,
        startup_grace_sec: float = 0.6,
    ) -> None:
        self.home_dir = Path(home_dir) if home_dir else Path.home()
        self._explicit_host_bin = Path(host_bin) if host_bin else None
        self.state_dir = Path(state_dir) if state_dir else (self.home_dir / ".local" / "state" / "ascii-wallpaper")
        self.pid_state_file = self.state_dir / "hyprland-host.json"
        self.log_file = self.state_dir / "hyprland-host.log"
        self.hypr_conf_file = Path(hypr_conf_file) if hypr_conf_file else (self.home_dir / ".config" / "hypr" / "hyprland.conf")
        self.hypr_include_file = (
            Path(hypr_include_file)
            if hypr_include_file
            else (self.home_dir / ".config" / "hypr" / "ascii-wallpaper.conf")
        )
        self.systemd_user_dir = (
            Path(systemd_user_dir) if systemd_user_dir else (self.home_dir / ".config" / "systemd" / "user")
        )
        self.xdg_autostart_dir = (
            Path(xdg_autostart_dir) if xdg_autostart_dir else (self.home_dir / ".config" / "autostart")
        )
        self._explicit_cli_path = Path(cli_path) if cli_path else None
        self._env = env
        self._popen_fn = popen_fn or subprocess.Popen
        self.startup_grace_sec = max(0.0, float(startup_grace_sec))
        self._managed_procs: dict[int, Any] = {}

    def _effective_env(self) -> dict[str, str]:
        base = os.environ.copy() if self._env is None else dict(self._env)
        if not base.get("DBUS_SESSION_BUS_ADDRESS"):
            bus = Path(f"/run/user/{os.getuid()}/bus")
            if bus.exists():
                base["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
        return base

    def _resolve_host_bin(self) -> Path | None:
        if self._explicit_host_bin is not None:
            return self._explicit_host_bin if self._explicit_host_bin.is_file() else None
        candidates = [
            self.home_dir / ".local" / "bin" / "ascii-wallpaper-host",
            DEFAULT_BUILD_HOST_BIN,
        ]
        for cand in candidates:
            if cand.is_file() and os.access(cand, os.X_OK):
                return cand
        which_path = shutil.which("ascii-wallpaper-host")
        if which_path:
            return Path(which_path)
        return None

    def _resolve_cli_path(self) -> Path:
        if self._explicit_cli_path is not None:
            return self._explicit_cli_path
        installed_cli = self.home_dir / ".local" / "bin" / "ascii-wallpaper"
        if installed_cli.exists() and os.access(installed_cli, os.X_OK):
            return installed_cli
        return PROJECT_DIR / "scripts" / "ascii-wallpaper"

    def _assert_safe_under_home(self, path: Path, *, allow_file_symlink: bool = False) -> None:
        home_real = self.home_dir.resolve()
        try:
            rel = path.relative_to(self.home_dir)
        except ValueError:
            # Allow explicitly injected non-home paths only if outside HOME was passed intentionally in tests;
            # wait: guard against accidental symlink escapes regardless.
            if not allow_file_symlink and path.is_symlink():
                raise BackendCommandError(f"Refusing symlinked path: {path}")
            return

        cur = self.home_dir
        parts = rel.parts
        for idx, part in enumerate(parts):
            cur = cur / part
            is_leaf = idx == len(parts) - 1
            if cur.is_symlink():
                if is_leaf and allow_file_symlink:
                    continue
                raise BackendCommandError(f"Refusing symlinked managed path under home: {cur}")

        if path.exists():
            resolved = path.resolve()
            try:
                resolved.relative_to(home_real)
            except ValueError as exc:
                raise BackendCommandError(
                    f"Managed path resolves outside home directory ({path} -> {resolved})."
                ) from exc

    def _atomic_write_text(self, target: Path, content: str, *, mode: int | None = None) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        existing_mode = None
        if target.exists():
            existing_mode = target.stat().st_mode & 0o777
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            final_mode = mode if mode is not None else (existing_mode if existing_mode is not None else 0o644)
            os.chmod(tmp_name, final_mode)
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _query_host_supports_layer_shell(self, host_bin: Path) -> tuple[bool, str]:
        help_env = self._effective_env()
        help_env["QT_QPA_PLATFORM"] = "offscreen"
        try:
            proc = subprocess.run(
                [str(host_bin), "--help"],
                env=help_env,
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except OSError as exc:
            return False, f"Failed to execute {host_bin} --help: {exc}"
        combined = f"{proc.stdout}\n{proc.stderr}"
        if proc.returncode != 0:
            return False, f"{host_bin} --help exited with code {proc.returncode}"
        if "layer-shell" not in combined:
            return (
                False,
                f"{host_bin} was built without LayerShellQt support (layer-shell backend unavailable).",
            )
        return True, ""

    def _query_hypr_monitors(self, env: Mapping[str, str] | None = None) -> tuple[list[dict[str, Any]], str]:
        eff_env = self._effective_env() if env is None else dict(env)
        hyprctl_bin = shutil.which("hyprctl", path=eff_env.get("PATH"))
        if not hyprctl_bin:
            return [], "hyprctl not found; monitor count managed directly via Qt/Wayland QScreen."
        if not eff_env.get("HYPRLAND_INSTANCE_SIGNATURE"):
            return [], "HYPRLAND_INSTANCE_SIGNATURE is unset; skipping hyprctl monitor query."
        try:
            proc = subprocess.run(
                [hyprctl_bin, "-j", "monitors"],
                env=eff_env,
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return [], f"hyprctl monitor query failed: {exc}"
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            return [], f"hyprctl -j monitors exited with {proc.returncode}: {err}"
        try:
            parsed = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError as exc:
            return [], f"Invalid JSON from hyprctl -j monitors: {exc}"
        if not isinstance(parsed, list):
            return [], "Unexpected non-list output from hyprctl -j monitors."
        active = [m for m in parsed if isinstance(m, dict) and not m.get("disabled", False)]
        return active, ""

    def _read_pid_state(self) -> dict[str, Any] | None:
        if not self.pid_state_file.is_file():
            return None
        try:
            data = json.loads(self.pid_state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _is_verified_owned_pid(self, pid: int, expected_starttime: int | None = None) -> bool:
        if not _is_pid_alive(pid):
            return False
        argv = _read_proc_cmdline(pid)
        if not _is_owned_layer_shell_cmdline(argv):
            return False
        if expected_starttime is not None:
            actual_start = _read_proc_starttime(pid)
            if actual_start is None or actual_start != expected_starttime:
                return False
        return True

    def _find_running_owned_pids(self) -> list[int]:
        pids: list[int] = []
        seen: set[int] = set()

        state = self._read_pid_state()
        if state:
            pid = state.get("pid")
            st = state.get("starttime")
            if isinstance(pid, int) and self._is_verified_owned_pid(
                pid, st if isinstance(st, int) else None
            ):
                pids.append(pid)
                seen.add(pid)

        proc_dir = Path("/proc")
        uid = os.getuid()
        if proc_dir.is_dir():
            try:
                for entry in proc_dir.iterdir():
                    if not entry.name.isdigit():
                        continue
                    pid = int(entry.name)
                    if pid in seen or pid == os.getpid():
                        continue
                    try:
                        if entry.stat().st_uid != uid:
                            continue
                    except OSError:
                        continue
                    if _is_owned_layer_shell_cmdline(_read_proc_cmdline(pid)):
                        pids.append(pid)
                        seen.add(pid)
            except OSError:
                pass
        return pids

    def _query_dbus_paused(self, env: Mapping[str, str]) -> bool | None:
        qdbus_bin = shutil.which("qdbus6", path=env.get("PATH"))
        if not qdbus_bin or not env.get("DBUS_SESSION_BUS_ADDRESS"):
            return None
        try:
            proc = subprocess.run(
                [
                    qdbus_bin,
                    "org.ascii.luffy.Control",
                    "/Control",
                    "org.freedesktop.DBus.Properties.Get",
                    "org.ascii.luffy.Control",
                    "paused",
                ],
                env=dict(env),
                capture_output=True,
                text=True,
                check=False,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if proc.returncode != 0:
            return None
        val = proc.stdout.strip().lower()
        if val == "true":
            return True
        if val == "false":
            return False
        return None

    def _tail_log(self, max_lines: int = 12) -> str:
        if not self.log_file.is_file():
            return ""
        try:
            lines = self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(lines[-max_lines:]).strip()

    def is_supported(self, env_info: DesktopEnvInfo) -> tuple[bool, str]:
        if env_info.desktop != "hyprland":
            return (
                False,
                f"HyprlandBackend requires Hyprland (detected desktop='{env_info.desktop}', "
                f"session='{env_info.session_type}').",
            )
        if env_info.session_type == "x11":
            return (
                False,
                "HyprlandBackend requires a Wayland session; X11 is not supported for zwlr_layer_shell_v1.",
            )
        return True, "Hyprland Wayland session detected."

    def backup_previous(self, state_file: Path | None = None) -> None:
        # Hyprland overlays a layer-shell surface cleanly over existing desktop backgrounds
        # without mutating Plasma's previous-wallpaper.json backup or Hyprland background tools.
        _ = state_file

    def restore_previous(self, state_file: Path | None = None) -> None:
        _ = state_file
        self.stop()

    def validate_restoration(self, state_file: Path | None = None) -> bool:
        _ = state_file
        return len(self._find_running_owned_pids()) == 0

    def _build_launch_env(self, host_bin: Path) -> dict[str, str]:
        env = self._effective_env()
        # Ensure Qt uses Wayland natively for LayerShellQt even if user env defaulted to xcb
        if env.get("WAYLAND_DISPLAY") and env.get("QT_QPA_PLATFORM", "") in ("", "xcb"):
            env["QT_QPA_PLATFORM"] = "wayland"

        qml_dir = str(self.home_dir / ".local" / "lib" / "qt6" / "qml")
        build_qml = str(host_bin.parent / "qml")
        for var in ("QML_IMPORT_PATH", "QML2_IMPORT_PATH"):
            parts = [p for p in env.get(var, "").split(":") if p]
            for add in (build_qml, qml_dir):
                if add not in parts and Path(add).is_dir():
                    parts.insert(0, add)
            if parts:
                env[var] = ":".join(parts)
        return env

    def _prepare_extra_host_args(self, extra_args: Sequence[str]) -> list[str]:
        forwarded: list[str] = []
        args_list = list(extra_args)
        i = 0
        while i < len(args_list):
            tok = args_list[i]
            if tok in ("--char-size", "--video"):
                if i + 1 >= len(args_list):
                    raise BackendCommandError(f"Option '{tok}' requires a value.")
                forwarded.extend([tok, args_list[i + 1]])
                i += 2
            elif tok.startswith("--char-size=") or tok.startswith("--video="):
                forwarded.append(tok)
                i += 1
            elif tok == "--client":
                forwarded.append(tok)
                i += 1
            else:
                raise BackendCommandError(
                    f"Unsupported option '{tok}' for Hyprland layer-shell host. "
                    f"Use 'ascii-wallpaper settings' or ~/.config/ascii-wallpaper/config.json to adjust visual parameters."
                )
        return forwarded

    def start(
        self,
        *,
        video_path: str | None = None,
        restart: bool = False,
        extra_args: Sequence[str] = (),
        state_file: Path | None = None,
    ) -> None:
        _ = state_file
        self._assert_safe_under_home(self.state_dir)
        self._assert_safe_under_home(self.pid_state_file)
        self._assert_safe_under_home(self.log_file)

        if restart:
            self.stop()
        else:
            running_pids = self._find_running_owned_pids()
            if running_pids:
                # Idempotent: keep single active host instance without spawning duplicates
                return

        env = self._effective_env()
        if not env.get("WAYLAND_DISPLAY"):
            raise BackendUnsupportedError(
                "WAYLAND_DISPLAY is not set; Hyprland layer-shell wallpaper requires an active Wayland session."
            )

        host_bin = self._resolve_host_bin()
        if host_bin is None:
            raise BackendCommandError(
                "Standalone host binary 'ascii-wallpaper-host' was not found. "
                "Build the project cleanly with CMake before starting the Hyprland backend."
            )

        layer_ok, layer_reason = self._query_host_supports_layer_shell(host_bin)
        if not layer_ok:
            raise BackendUnsupportedError(layer_reason)

        cmd: list[str] = [str(host_bin), "--backend", "layer-shell"]
        if video_path:
            vp = Path(video_path).expanduser()
            if not vp.is_file():
                raise BackendCommandError(f"Video file does not exist: {vp}")
            cmd.extend(["--video", str(vp.resolve())])
        cmd.extend(self._prepare_extra_host_args(extra_args))

        self.state_dir.mkdir(parents=True, exist_ok=True)
        launch_env = self._build_launch_env(host_bin)
        monitors, _ = self._query_hypr_monitors(launch_env)

        with self.log_file.open("w", encoding="utf-8") as log_handle:
            proc = self._popen_fn(
                cmd,
                env=launch_env,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        # Wait briefly to verify the process did not immediately crash on initialization
        deadline = time.monotonic() + self.startup_grace_sec
        while time.monotonic() < deadline:
            rc = proc.poll()
            if rc is not None:
                log_tail = self._tail_log()
                self._atomic_write_text(
                    self.pid_state_file,
                    json.dumps(
                        {
                            "version": 1,
                            "project": "ASCII-Wallpaper",
                            "state": "failed",
                            "pid": proc.pid,
                            "returncode": rc,
                            "error": log_tail or f"Host exited immediately with code {rc}.",
                            "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        },
                        indent=2,
                    )
                    + "\n",
                )
                raise BackendCommandError(
                    f"Hyprland wallpaper host exited unexpectedly (code {rc}): {log_tail or 'see hyprland-host.log'}",
                    returncode=rc,
                    stderr=log_tail,
                )
            time.sleep(0.05)

        final_rc = proc.poll()
        if final_rc is not None:
            log_tail = self._tail_log()
            self._atomic_write_text(
                self.pid_state_file,
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "state": "failed",
                        "pid": proc.pid,
                        "returncode": final_rc,
                        "error": log_tail or f"Host exited with code {final_rc}.",
                        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    },
                    indent=2,
                )
                + "\n",
            )
            raise BackendCommandError(
                f"Hyprland wallpaper host exited unexpectedly (code {final_rc}): {log_tail}",
                returncode=final_rc,
                stderr=log_tail,
            )

        payload = {
            "version": 1,
            "project": "ASCII-Wallpaper",
            "state": "running",
            "pid": int(proc.pid),
            "starttime": _read_proc_starttime(int(proc.pid)),
            "backend": "layer-shell",
            "binary": str(host_bin),
            "hyprland_instance_signature": env.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
            "wayland_display": env.get("WAYLAND_DISPLAY", ""),
            "monitor_names": [m.get("name", "") for m in monitors if m.get("name")],
            "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self._managed_procs[int(proc.pid)] = proc
        self._atomic_write_text(self.pid_state_file, json.dumps(payload, indent=2) + "\n")

    @staticmethod
    def _pidfd_exited(pidfd: int) -> bool:
        poller = select.poll()
        poller.register(
            pidfd,
            select.POLLIN | select.POLLHUP | select.POLLERR,
        )
        return bool(poller.poll(0))

    def _open_verified_pidfds(self, pids: Sequence[int]) -> dict[int, int]:
        if not callable(getattr(os, "pidfd_open", None)) or not callable(
            getattr(signal, "pidfd_send_signal", None)
        ):
            raise BackendCommandError(
                "Safe Hyprland shutdown requires Linux pidfd support. "
                "No processes were signalled and PID state was retained."
            )

        state = self._read_pid_state() or {}
        saved_pid = state.get("pid")
        saved_starttime = state.get("starttime")

        pidfds: dict[int, int] = {}

        try:
            for pid in pids:
                try:
                    fd = os.pidfd_open(pid, 0)
                except ProcessLookupError:
                    continue
                except OSError as exc:
                    raise BackendCommandError(
                        f"Could not safely open a process handle for PID {pid}: {exc}"
                    ) from exc

                try:
                    if self._pidfd_exited(fd):
                        continue

                    try:
                        proc_uid = Path(f"/proc/{pid}").stat().st_uid
                    except OSError as exc:
                        raise BackendCommandError(
                            f"Could not verify ownership of PID {pid}: {exc}"
                        ) from exc

                    if proc_uid != os.getuid():
                        continue

                    expected = (
                        saved_starttime
                        if pid == saved_pid and type(saved_starttime) is int
                        else _read_proc_starttime(pid)
                    )

                    if expected is None:
                        raise BackendCommandError(
                            f"Could not verify the start time of PID {pid}."
                        )

                    if not self._is_verified_owned_pid(pid, expected):
                        continue

                    # Reject the candidate if its original process exited
                    # while its /proc identity was being checked.
                    if self._pidfd_exited(fd):
                        continue

                    pidfds[pid] = fd
                    fd = -1
                finally:
                    if fd >= 0:
                        os.close(fd)

            return pidfds
        except Exception:
            for fd in pidfds.values():
                os.close(fd)
            raise

    def _reap_managed_procs(self, pids: Sequence[int]) -> None:
        for pid in pids:
            proc = self._managed_procs.get(pid)
            if proc is not None:
                try:
                    if proc.poll() is not None:
                        self._managed_procs.pop(pid, None)
                except Exception:
                    pass

    def stop(self, *, state_file: Path | None = None) -> None:
        _ = state_file
        self._assert_safe_under_home(self.state_dir)
        self._assert_safe_under_home(self.pid_state_file)

        owned_pids = self._find_running_owned_pids()
        pidfds = self._open_verified_pidfds(owned_pids)

        try:
            for pid, fd in pidfds.items():
                try:
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except OSError as exc:
                    raise BackendCommandError(
                        f"Could not send SIGTERM to Hyprland host PID {pid}: {exc}"
                    ) from exc

            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if all(self._pidfd_exited(fd) for fd in pidfds.values()):
                    break
                time.sleep(0.05)

            for pid, fd in pidfds.items():
                if self._pidfd_exited(fd):
                    continue
                try:
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except OSError as exc:
                    raise BackendCommandError(
                        f"Could not send SIGKILL to Hyprland host PID {pid}: {exc}"
                    ) from exc

            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if all(self._pidfd_exited(fd) for fd in pidfds.values()):
                    break
                time.sleep(0.05)

            survivors = [
                pid for pid, fd in pidfds.items()
                if not self._pidfd_exited(fd)
            ]

            if survivors:
                raise BackendCommandError(
                    "Could not confirm termination of Hyprland wallpaper host "
                    f"process(es): {', '.join(map(str, survivors))}. "
                    f"PID state was retained at {self.pid_state_file}."
                )

            for pid in pidfds:
                proc = self._managed_procs.get(pid)
                if proc is not None:
                    try:
                        proc.wait(timeout=1.0)
                    except subprocess.TimeoutExpired as exc:
                        raise BackendCommandError(
                            f"Could not reap Hyprland wallpaper host process {pid}."
                        ) from exc
                    self._managed_procs.pop(pid, None)

        finally:
            for fd in pidfds.values():
                try:
                    os.close(fd)
                except OSError:
                    pass

        if self.pid_state_file.exists():
            try:
                self.pid_state_file.unlink()
            except OSError as exc:
                raise BackendCommandError(
                    f"Could not remove Hyprland PID state file: {exc}"
                ) from exc

    def restart(
        self,
        *,
        video_path: str | None = None,
        extra_args: Sequence[str] = (),
        state_file: Path | None = None,
    ) -> None:
        self.start(video_path=video_path, restart=True, extra_args=extra_args, state_file=state_file)

    def status(self) -> dict[str, Any]:
        env = self._effective_env()
        host_bin = self._resolve_host_bin()
        layer_ok = False
        layer_note = ""
        if host_bin is None:
            layer_note = "Standalone host binary 'ascii-wallpaper-host' not found."
        else:
            layer_ok, layer_note = self._query_host_supports_layer_shell(host_bin)

        owned_pids = self._find_running_owned_pids()
        state_data = self._read_pid_state()
        monitors, monitor_note = self._query_hypr_monitors(env)
        wayland_display = env.get("WAYLAND_DISPLAY", "")
        hypr_sig = env.get("HYPRLAND_INSTANCE_SIGNATURE", "")

        paused_prop = self._query_dbus_paused(env) if owned_pids else None
        is_active = len(owned_pids) > 0
        is_paused = bool(paused_prop) if is_active and paused_prop is not None else False
        is_running = is_active and not is_paused

        state_label = "stopped"
        failure_note = ""
        if is_active:
            state_label = "paused" if is_paused else "running"
        elif not wayland_display or not layer_ok:
            state_label = "unsupported"
            if not wayland_display:
                failure_note = "WAYLAND_DISPLAY is unset."
            elif layer_note:
                failure_note = layer_note
        elif state_data and state_data.get("state") == "failed":
            state_label = "failed"
            failure_note = str(state_data.get("error", "Previous launch failed."))
        elif state_data and state_data.get("state") == "running":
            # State file indicates a host was running, but PID is no longer alive
            state_label = "failed"
            failure_note = self._tail_log(5) or f"Recorded host PID {state_data.get('pid')} is no longer running."

        details: dict[str, Any] = {
            "state": state_label,
            "layer_shell_supported": layer_ok,
            "host_bin": str(host_bin) if host_bin else None,
            "pids": owned_pids,
            "wayland_display": wayland_display or None,
            "hyprland_instance_signature": hypr_sig or None,
            "monitor_count": len(monitors),
            "monitor_query_note": monitor_note or None,
            "state_file": str(self.pid_state_file),
            "log_file": str(self.log_file),
        }
        if failure_note:
            details["error"] = failure_note

        return BackendStatus(
            backend=self.name,
            active=is_active,
            running=is_running,
            paused=is_paused,
            verified=False,
            screens=monitors,
            details=details,
        ).to_dict()

    def _source_line_for_hypr_conf(self) -> str:
        try:
            rel = self.hypr_include_file.relative_to(self.home_dir)
            return f"source = ~/{rel.as_posix()}"
        except ValueError:
            return f"source = {self.hypr_include_file}"

    def _is_hypr_conf_sourced(self) -> tuple[bool, int]:
        if not self.hypr_conf_file.is_file():
            return False, 0
        expected_resolved = self.hypr_include_file.resolve() if self.hypr_include_file.exists() else self.hypr_include_file
        source_count = 0
        try:
            lines = self.hypr_conf_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return False, 0
        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("source") and "=" in stripped:
                _, rhs = stripped.split("=", 1)
                rhs_clean = rhs.split("#", 1)[0].strip()
                if rhs_clean.startswith("~/"):
                    candidate = (self.home_dir / rhs_clean[2:])
                elif rhs_clean.startswith("$HOME/"):
                    candidate = (self.home_dir / rhs_clean[len("$HOME/") :])
                else:
                    candidate = Path(rhs_clean)
                try:
                    cand_resolved = candidate.resolve() if candidate.exists() else candidate
                except OSError:
                    cand_resolved = candidate
                if str(cand_resolved) == str(expected_resolved) or candidate == self.hypr_include_file:
                    source_count += 1
        return source_count > 0, source_count

    def autostart_status(self) -> dict[str, Any]:
        include_present = self.hypr_include_file.is_file()
        include_managed = False
        if include_present:
            try:
                text = self.hypr_include_file.read_text(encoding="utf-8", errors="replace")
                include_managed = HYPR_INCLUDE_MARKER in text and "exec-once" in text
            except OSError:
                include_managed = False

        sourced, source_count = self._is_hypr_conf_sourced()
        systemd_unit = self.systemd_user_dir / "ascii-wallpaper.service"
        xdg_entry = self.xdg_autostart_dir / "ascii-wallpaper.desktop"
        enabled = bool(include_present and include_managed and sourced)

        return {
            "backend": self.name,
            "mechanism": "hyprland-exec-once",
            "independent_autostart": True,
            "enabled": enabled,
            "persisted": enabled,
            "hypr_conf_path": str(self.hypr_conf_file),
            "hypr_conf_present": self.hypr_conf_file.is_file(),
            "hypr_conf_sourced": sourced,
            "hypr_source_count": source_count,
            "include_file_path": str(self.hypr_include_file),
            "include_file_present": include_present,
            "include_file_managed": include_managed,
            "systemd_unit_present": systemd_unit.exists() or systemd_unit.is_symlink(),
            "xdg_autostart_present": xdg_entry.exists() or xdg_entry.is_symlink(),
            "explanation": (
                "Hyprland autostart uses a single project-owned include file "
                f"({self.hypr_include_file}) sourced from {self.hypr_conf_file}."
            ),
        }

    def _strip_managed_hypr_lines(self, content: str) -> str:
        """Remove managed entries while preserving user content exactly."""
        lines = content.splitlines(keepends=True)
        begins = sum(line.strip() == HYPR_SOURCE_BEGIN for line in lines)
        ends = sum(line.strip() == HYPR_SOURCE_END for line in lines)

        if begins != ends or begins > 1:
            raise BackendCommandError(
                "Refusing to modify malformed or duplicated ASCII-Wallpaper "
                "Hyprland autostart markers."
            )

        out: list[str] = []
        in_block = False

        for line in lines:
            stripped = line.strip()

            if stripped == HYPR_SOURCE_BEGIN:
                if in_block:
                    raise BackendCommandError("Nested Hyprland autostart markers.")
                in_block = True
                continue

            if stripped == HYPR_SOURCE_END:
                if not in_block:
                    raise BackendCommandError("Unmatched Hyprland autostart end marker.")
                in_block = False
                continue

            if in_block:
                continue

            if stripped == HYPR_SOURCE_SEPARATOR:
                if out and out[-1].endswith("\r\n"):
                    out[-1] = out[-1][:-2]
                elif out and out[-1].endswith("\n"):
                    out[-1] = out[-1][:-1]
                continue

            out.append(line)

        if in_block:
            raise BackendCommandError("Unclosed Hyprland autostart marker block.")

        return "".join(out)

    @staticmethod
    def _is_generated_hypr_exec(line: str, exec_cmd: str) -> bool:
        """Match only the exact CLI invocation generated for this installation."""
        stripped = line.strip()
        if not stripped.startswith("exec-once") or "=" not in stripped:
            return False

        key, value = stripped.split("=", 1)
        if key.strip() != "exec-once":
            return False

        try:
            actual = shlex.split(value.strip())
            expected = shlex.split(exec_cmd)
        except ValueError:
            return False

        return bool(expected) and actual == expected

    def _update_managed_include(
        self, existing: str, exec_cmd: str, *, enable: bool
    ) -> str:
        """Add/remove our include entries without changing custom content."""
        lines = existing.splitlines(keepends=True)
        marker_indices = [
            i for i, line in enumerate(lines)
            if line.rstrip("\r\n") == HYPR_INCLUDE_MARKER
        ]

        if len(marker_indices) > 1:
            raise BackendCommandError("Duplicate ASCII-Wallpaper include markers.")

        if not marker_indices:
            if not enable:
                return existing

            separator = ""
            if existing and not existing.endswith("\n"):
                separator = f"\n{HYPR_SOURCE_SEPARATOR}\n"

            block = (
                f"{HYPR_INCLUDE_MARKER}\n"
                "# Managed via 'ascii-wallpaper autostart enable|disable'.\n"
                f"exec-once = {exec_cmd}\n"
            )
            return existing + separator + block

        out: list[str] = []

        for line in lines:
            stripped = line.strip()

            if line.rstrip("\r\n") == HYPR_INCLUDE_MARKER:
                if enable:
                    out.append(line)
                continue

            if stripped == "# Managed via 'ascii-wallpaper autostart enable|disable'.":
                continue

            if self._is_generated_hypr_exec(line, exec_cmd):
                continue

            if stripped == HYPR_SOURCE_SEPARATOR:
                if out and out[-1].endswith("\r\n"):
                    out[-1] = out[-1][:-2]
                elif out and out[-1].endswith("\n"):
                    out[-1] = out[-1][:-1]
                continue

            out.append(line)

        if enable:
            marker_index = next(
                i for i, line in enumerate(out)
                if line.rstrip("\r\n") == HYPR_INCLUDE_MARKER
            )
            out.insert(
                marker_index + 1,
                "# Managed via 'ascii-wallpaper autostart enable|disable'.\n",
            )
            out.insert(marker_index + 2, f"exec-once = {exec_cmd}\n")

        return "".join(out)

    def autostart_enable(self) -> tuple[bool, str]:
        self._assert_safe_under_home(self.hypr_conf_file.parent)
        self._assert_safe_under_home(self.hypr_conf_file)
        self._assert_safe_under_home(self.hypr_include_file)

        cli = self._resolve_cli_path()
        exec_cmd = f"{shlex.quote(str(cli))} --backend hyprland start"

        # Read and validate both files before modifying either one.
        existing_conf = ""
        if self.hypr_conf_file.exists():
            existing_conf = self.hypr_conf_file.read_text(
                encoding="utf-8", errors="replace"
            )

        cleaned = self._strip_managed_hypr_lines(existing_conf)

        existing_include = ""
        if self.hypr_include_file.exists():
            existing_include = self.hypr_include_file.read_text(
                encoding="utf-8", errors="replace"
            )

        include_content = self._update_managed_include(
            existing_include, exec_cmd, enable=True
        )

        source_line = self._source_line_for_hypr_conf()
        separator = ""
        if cleaned and not cleaned.endswith("\n"):
            separator = f"\n{HYPR_SOURCE_SEPARATOR}\n"

        new_conf = (
            f"{cleaned}{separator}{HYPR_SOURCE_BEGIN}\n"
            f"{source_line}\n"
            f"{HYPR_SOURCE_END}\n"
        )

        self._atomic_write_text(
            self.hypr_include_file, include_content, mode=0o644
        )
        self._atomic_write_text(self.hypr_conf_file, new_conf)

        return (
            True,
            f"Enabled Hyprland autostart via {self.hypr_include_file} "
            f"sourced in {self.hypr_conf_file}.",
        )

    def autostart_disable(self) -> tuple[bool, str]:
        self._assert_safe_under_home(self.hypr_conf_file.parent)
        self._assert_safe_under_home(self.hypr_conf_file)
        self._assert_safe_under_home(self.hypr_include_file)

        cli = self._resolve_cli_path()
        exec_cmd = f"{shlex.quote(str(cli))} --backend hyprland start"

        # Validate the Hyprland config before modifying either file.
        existing_conf = ""
        if self.hypr_conf_file.is_file():
            existing_conf = self.hypr_conf_file.read_text(
                encoding="utf-8", errors="replace"
            )

        updated_conf = self._strip_managed_hypr_lines(existing_conf)

        existing_include = ""
        if self.hypr_include_file.is_file():
            existing_include = self.hypr_include_file.read_text(
                encoding="utf-8", errors="replace"
            )

        updated_include = self._update_managed_include(
            existing_include, exec_cmd, enable=False
        )

        removed_any = False
        if updated_conf != existing_conf:
            self._atomic_write_text(self.hypr_conf_file, updated_conf)
            removed_any = True

        preserved_custom_include = False
        if updated_include != existing_include:
            if updated_include:
                self._atomic_write_text(self.hypr_include_file, updated_include)
                preserved_custom_include = True
            elif self.hypr_include_file.exists():
                self.hypr_include_file.unlink()
            removed_any = True
        elif updated_include:
            preserved_custom_include = True

        if preserved_custom_include:
            return (
                True,
                f"Disabled ASCII-Wallpaper autostart and preserved custom "
                f"entries in {self.hypr_include_file}.",
            )

        if removed_any:
            return (
                True,
                "Disabled Hyprland autostart and removed project-owned entries cleanly.",
            )

        return (True, "Hyprland autostart is already disabled.")
