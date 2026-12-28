"""Shared process, monitor, XDG-autostart, and host-lifecycle helpers for desktop backends."""

from __future__ import annotations

import datetime
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .base import (
    BackendCommandError,
    BackendStatus,
    BackendUnsupportedError,
    DesktopBackend,
)

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_BUILD_HOST_BIN = PROJECT_DIR / "build" / "ascii-wallpaper-host"
XDG_MANAGED_KEY = "X-ASCII-Wallpaper-Managed=true"

_XRANDR_CONN_RE = re.compile(
    r"^(?P<name>\S+)\s+connected(?:\s+primary)?\s+(?P<w>\d+)x(?P<h>\d+)\+(?P<x>-?\d+)\+(?P<y>-?\d+)"
)


def read_proc_cmdline(pid: int) -> list[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    if not raw:
        return []
    return [part.decode("utf-8", errors="replace") for part in raw.split(b"\x00") if part]


def read_proc_environ(pid: int) -> dict[str, str] | None:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return None
    env: dict[str, str] = {}
    for entry in raw.split(b"\x00"):
        if not entry:
            continue
        decoded = entry.decode("utf-8", errors="replace")
        if "=" in decoded:
            k, v = decoded.split("=", 1)
            env[k] = v
    return env


def read_proc_state_and_starttime(pid: int) -> tuple[str, int] | None:
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    rparen = stat_text.rfind(")")
    if rparen == -1:
        return None
    fields = stat_text[rparen + 2 :].split()
    if len(fields) <= 19:
        return None
    try:
        return fields[0], int(fields[19])
    except ValueError:
        return None


def read_proc_starttime(pid: int) -> int | None:
    res = read_proc_state_and_starttime(pid)
    return res[1] if res is not None else None


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    st = read_proc_state_and_starttime(pid)
    if st is not None and st[0] == "Z":
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def is_owned_host_cmdline(argv: Sequence[str], host_backend: str) -> bool:
    if not argv:
        return False
    exe_name = Path(argv[0]).name
    is_host_argv = exe_name == "ascii-wallpaper-host"
    if not is_host_argv and len(argv) >= 2:
        if (exe_name.startswith("python") or exe_name in ("sh", "bash", "env")) and Path(
            argv[1]
        ).name == "ascii-wallpaper-host":
            is_host_argv = True
    if not is_host_argv:
        return False
    for idx, arg in enumerate(argv):
        if arg == f"--backend={host_backend}":
            return True
        if arg == "--backend" and idx + 1 < len(argv) and argv[idx + 1] == host_backend:
            return True
    return False


def pidfd_exited(pidfd: int) -> bool:
    poller = select.poll()
    poller.register(pidfd, select.POLLIN | select.POLLHUP | select.POLLERR)
    return bool(poller.poll(0))


def open_verified_pidfds(
    pids: Sequence[int],
    *,
    expected_starttimes: Mapping[int, int | None],
    verify_fn: Callable[[int, int], bool],
    starttime_fn: Callable[[int], int | None] = read_proc_starttime,
    pidfd_open_fn: Callable[[int, int], int] | None = None,
    pidfd_send_fn: Callable[..., Any] | None = None,
    backend_label: str = "desktop",
) -> dict[int, int]:
    """Open Linux pidfds and re-verify UID, starttime, and process identity before signalling."""
    open_fn = pidfd_open_fn if pidfd_open_fn is not None else getattr(os, "pidfd_open", None)
    send_fn = pidfd_send_fn if pidfd_send_fn is not None else getattr(signal, "pidfd_send_signal", None)
    if not callable(open_fn) or not callable(send_fn):
        raise BackendCommandError(
            f"Safe {backend_label} shutdown requires Linux pidfd support. "
            "No processes were signalled and PID state was retained."
        )

    pidfds: dict[int, int] = {}
    uid = os.getuid()
    try:
        for pid in pids:
            try:
                fd = open_fn(pid, 0)
            except ProcessLookupError:
                continue
            except OSError as exc:
                raise BackendCommandError(
                    f"Could not safely open a process handle for PID {pid}: {exc}"
                ) from exc

            try:
                if pidfd_exited(fd):
                    continue

                try:
                    proc_uid = Path(f"/proc/{pid}").stat().st_uid
                except OSError as exc:
                    raise BackendCommandError(
                        f"Could not verify ownership of PID {pid}: {exc}"
                    ) from exc

                if proc_uid != uid:
                    continue

                recorded_st = expected_starttimes.get(pid)
                expected = (
                    recorded_st
                    if isinstance(recorded_st, int) and not isinstance(recorded_st, bool) and recorded_st > 0
                    else starttime_fn(pid)
                )
                if expected is None or isinstance(expected, bool) or not isinstance(expected, int) or expected <= 0:
                    raise BackendCommandError(
                        f"Could not verify the start time of PID {pid}."
                    )

                if not verify_fn(pid, expected):
                    continue

                if pidfd_exited(fd):
                    continue

                pidfds[pid] = fd
                fd = -1
            finally:
                if fd >= 0:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
        return pidfds
    except Exception:
        for fd in pidfds.values():
            try:
                os.close(fd)
            except OSError:
                pass
        raise


def terminate_verified_pidfds(
    pidfds: Mapping[int, int],
    *,
    managed_procs: dict[int, Any],
    state_file: Path,
    pidfd_send_fn: Callable[..., Any] | None = None,
    backend_label: str = "desktop",
) -> None:
    """Send SIGTERM then SIGKILL safely via already-verified pidfds and always close descriptors."""
    send_fn = pidfd_send_fn if pidfd_send_fn is not None else getattr(signal, "pidfd_send_signal", None)
    if pidfds and not callable(send_fn):
        for fd in pidfds.values():
            try:
                os.close(fd)
            except OSError:
                pass
        raise BackendCommandError(
            f"Safe {backend_label} shutdown requires Linux pidfd support. "
            "No processes were signalled and PID state was retained."
        )

    try:
        for pid, fd in pidfds.items():
            try:
                send_fn(fd, signal.SIGTERM)
            except ProcessLookupError:
                pass
            except OSError as exc:
                raise BackendCommandError(
                    f"Could not send SIGTERM to {backend_label} host PID {pid}: {exc}"
                ) from exc

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if all(pidfd_exited(fd) for fd in pidfds.values()):
                break
            time.sleep(0.05)

        for pid, fd in pidfds.items():
            if pidfd_exited(fd):
                continue
            try:
                send_fn(fd, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except OSError as exc:
                raise BackendCommandError(
                    f"Could not send SIGKILL to {backend_label} host PID {pid}: {exc}"
                ) from exc

        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if all(pidfd_exited(fd) for fd in pidfds.values()):
                break
            time.sleep(0.05)

        survivors = [pid for pid, fd in pidfds.items() if not pidfd_exited(fd)]
        if survivors:
            raise BackendCommandError(
                f"Could not confirm termination of {backend_label} wallpaper host "
                f"process(es): {', '.join(map(str, survivors))}. "
                f"PID state was retained at {state_file}."
            )

        for pid in pidfds:
            proc = managed_procs.get(pid)
            if proc is not None:
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired as exc:
                    raise BackendCommandError(
                        f"Could not reap {backend_label} wallpaper host process {pid}."
                    ) from exc
                managed_procs.pop(pid, None)
    finally:
        for fd in pidfds.values():
            try:
                os.close(fd)
            except OSError:
                pass


def parse_xrandr_monitors(output: str) -> list[dict[str, Any]]:
    monitors: list[dict[str, Any]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        m = _XRANDR_CONN_RE.match(line)
        if m:
            monitors.append(
                {
                    "name": m.group("name"),
                    "width": int(m.group("w")),
                    "height": int(m.group("h")),
                    "x": int(m.group("x")),
                    "y": int(m.group("y")),
                    "primary": " primary " in line,
                }
            )
    return monitors


class ManagedHostBackend(DesktopBackend):
    """Shared standalone-host lifecycle, ownership, and XDG-autostart base for X11/Wayland DEs."""

    name: str = ""
    host_backend: str = ""
    requires_wayland: bool = False
    requires_x11: bool = False
    autostart_desktop_filename: str = ""
    autostart_only_show_in: str = ""
    autostart_display_name: str = "ASCII Live Wallpaper"

    def __init__(
        self,
        *,
        host_bin: Path | None = None,
        state_dir: Path | None = None,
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
        self.state_dir = (
            Path(state_dir) if state_dir else (self.home_dir / ".local" / "state" / "ascii-wallpaper")
        )
        self.pid_state_file = self.state_dir / f"{self.name}-host.json"
        self.log_file = self.state_dir / f"{self.name}-host.log"
        self.systemd_user_dir = (
            Path(systemd_user_dir)
            if systemd_user_dir
            else (self.home_dir / ".config" / "systemd" / "user")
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
        return Path(which_path) if which_path else None

    def _resolve_cli_path(self) -> Path:
        if self._explicit_cli_path is not None:
            return self._explicit_cli_path
        installed_cli = self.home_dir / ".local" / "bin" / "ascii-wallpaper"
        if installed_cli.exists() and os.access(installed_cli, os.X_OK):
            return installed_cli
        return PROJECT_DIR / "scripts" / "ascii-wallpaper"

    def _autostart_desktop_file(self) -> Path:
        return self.xdg_autostart_dir / self.autostart_desktop_filename

    def _assert_safe_under_home(self, path: Path, *, allow_file_symlink: bool = False) -> None:
        home_real = self.home_dir.resolve()

        try:
            rel = path.relative_to(self.home_dir)
        except ValueError:
            absolute = Path(os.path.abspath(path))
            cur = Path(absolute.anchor)
            parts = absolute.parts[1:]

            for idx, part in enumerate(parts):
                cur = cur / part
                is_leaf = idx == len(parts) - 1
                if cur.is_symlink():
                    if is_leaf and allow_file_symlink:
                        continue
                    raise BackendCommandError(f"Refusing symlinked path component: {cur}")
            return

        cur = self.home_dir
        for idx, part in enumerate(rel.parts):
            cur = cur / part
            is_leaf = idx == len(rel.parts) - 1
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

    def _is_safe_path_no_raise(self, path: Path) -> bool:
        try:
            self._assert_safe_under_home(path)
            return True
        except BackendCommandError:
            return False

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

    def _active_host_backend_name(self, env: Mapping[str, str]) -> str:
        _ = env
        return self.host_backend

    def _query_host_supports_backend(self, host_bin: Path, target_backend: str) -> tuple[bool, str]:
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
        if target_backend not in combined:
            return (
                False,
                f"{host_bin} was built without '{target_backend}' support.",
            )
        return True, ""

    def _query_xrandr_monitors(self, env: Mapping[str, str]) -> tuple[list[dict[str, Any]], str]:
        xrandr_bin = shutil.which("xrandr", path=env.get("PATH"))
        if not xrandr_bin:
            return [], "xrandr not found; monitor count managed directly via Qt QScreen."
        if not env.get("DISPLAY"):
            return [], "DISPLAY is unset; skipping xrandr monitor query."
        try:
            proc = subprocess.run(
                [xrandr_bin, "--query"],
                env=dict(env),
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return [], f"xrandr query failed: {exc}"
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            return [], f"xrandr --query exited with {proc.returncode}: {err}"
        return parse_xrandr_monitors(proc.stdout), ""

    def _query_monitors(self, env: Mapping[str, str]) -> tuple[list[dict[str, Any]], str]:
        if env.get("DISPLAY"):
            return self._query_xrandr_monitors(env)
        return [], "Monitor count managed directly via Qt/Wayland QScreen."

    def _extra_status_details(self, env: Mapping[str, str]) -> dict[str, Any]:
        _ = env
        return {}

    def _read_pid_state(self) -> dict[str, Any] | None:
        if self.pid_state_file.is_symlink() or not self._is_safe_path_no_raise(self.pid_state_file):
            return None
        if not self.pid_state_file.is_file():
            return None
        try:
            data = json.loads(self.pid_state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _is_owned_state_record(self, state: dict[str, Any], *, expected_backend: str) -> bool:
        if not isinstance(state, dict):
            return False
        if state.get("version") != 1:
            return False
        if state.get("project") != "ASCII-Wallpaper":
            return False
        if state.get("desktop") != self.name:
            return False
        state_val = state.get("state")
        if state_val not in ("running", "failed"):
            return False
        pid = state.get("pid")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return False
        rec_backend = state.get("backend")
        if state_val == "running":
            if not isinstance(rec_backend, str) or rec_backend != expected_backend:
                return False
        elif "backend" in state:
            if not isinstance(rec_backend, str) or rec_backend != expected_backend:
                return False
        if "starttime" in state and state["starttime"] is not None:
            st_val = state["starttime"]
            if isinstance(st_val, bool) or not isinstance(st_val, int) or st_val <= 0:
                return False
        return True

    def _sibling_claimed_pids(self) -> set[int]:
        claimed: set[int] = set()
        if not self.state_dir.is_dir() or self.state_dir.is_symlink():
            return claimed
        try:
            for candidate in self.state_dir.glob("*-host.json"):
                if candidate == self.pid_state_file or candidate.is_symlink() or not candidate.is_file():
                    continue
                try:
                    data = json.loads(candidate.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(data, dict):
                    continue
                if data.get("version") != 1 or data.get("project") != "ASCII-Wallpaper":
                    continue
                other_desktop = data.get("desktop")
                if not isinstance(other_desktop, str) or not other_desktop or other_desktop == self.name:
                    continue
                if data.get("state") != "running":
                    continue
                pid = data.get("pid")
                if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 or not is_pid_alive(pid):
                    continue
                sibling_st = data.get("starttime")
                if isinstance(sibling_st, int) and not isinstance(sibling_st, bool) and sibling_st > 0:
                    actual_st = read_proc_starttime(pid)
                    if actual_st is None or actual_st != sibling_st:
                        continue
                claimed.add(pid)
        except OSError:
            pass
        return claimed

    def _matches_backend_proc_owner(self, pid: int) -> bool:
        proc_env = read_proc_environ(pid)
        if proc_env is None:
            return False
        owner = proc_env.get("ASCII_WALLPAPER_BACKEND_OWNER", "").strip().lower()
        if owner:
            return owner == self.name
        if pid in self._sibling_claimed_pids():
            return False
        # Legacy session host without ASCII_WALLPAPER_BACKEND_OWNER: ensure desktop session env does not belong elsewhere.
        if proc_env.get("HYPRLAND_INSTANCE_SIGNATURE") and self.name != "hyprland":
            return False
        raw_de = proc_env.get("XDG_CURRENT_DESKTOP", "").upper()
        if raw_de:
            tokens = {t.strip() for t in raw_de.replace(";", ":").split(":") if t.strip()}
            de_map = {
                "HYPRLAND": "hyprland",
                "COSMIC": "cosmic",
                "XFCE": "xfce",
                "X-CINNAMON": "cinnamon",
                "CINNAMON": "cinnamon",
                "KDE": "plasma6",
                "PLASMA": "plasma6",
                "GNOME": "gnome",
            }
            matched_backends = {de_map[t] for t in tokens if t in de_map}
            if matched_backends and self.name not in matched_backends:
                return False
        return True

    def _is_verified_owned_pid(
        self,
        pid: int,
        expected_starttime: int | None = None,
        expected_backend: str | None = None,
    ) -> bool:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return False
        if not is_pid_alive(pid):
            return False
        argv = read_proc_cmdline(pid)
        backend_to_match = expected_backend or self.host_backend
        if not is_owned_host_cmdline(argv, backend_to_match):
            return False
        if expected_starttime is not None:
            if isinstance(expected_starttime, bool) or not isinstance(expected_starttime, int) or expected_starttime <= 0:
                return False
            actual_start = read_proc_starttime(pid)
            if actual_start is None or actual_start != expected_starttime:
                return False
        if not self._matches_backend_proc_owner(pid):
            return False
        return True

    def _find_running_owned_pids_with_meta(
        self, host_backend_name: str | None = None
    ) -> list[tuple[int, int | None]]:
        results: list[tuple[int, int | None]] = []
        seen: set[int] = set()
        target_backend = host_backend_name or self.host_backend

        state = self._read_pid_state()
        if state is not None and self._is_owned_state_record(state, expected_backend=target_backend):
            if state.get("state") == "running":
                pid = state["pid"]
                st_raw = state.get("starttime")
                expected_st = st_raw if isinstance(st_raw, int) and not isinstance(st_raw, bool) else None
                # Always verify against the caller's target_backend, never trusting state["backend"] to override it.
                if self._is_verified_owned_pid(pid, expected_starttime=expected_st, expected_backend=target_backend):
                    results.append((pid, expected_st))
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
                    if self._is_verified_owned_pid(pid, expected_starttime=None, expected_backend=target_backend):
                        results.append((pid, read_proc_starttime(pid)))
                        seen.add(pid)
            except OSError:
                pass
        return results

    def _find_running_owned_pids(self, host_backend_name: str | None = None) -> list[int]:
        return [pid for pid, _ in self._find_running_owned_pids_with_meta(host_backend_name)]

    def _query_dbus_paused(self, env: Mapping[str, str]) -> bool | None:
        qdbus_bin = shutil.which("qdbus6", path=env.get("PATH"))
        if not qdbus_bin or not env.get("DBUS_SESSION_BUS_ADDRESS"):
            return None
        try:
            proc = subprocess.run(
                [
                    qdbus_bin,
                    "org.ascii.wallpaper.Control",
                    "/Control",
                    "org.freedesktop.DBus.Properties.Get",
                    "org.ascii.wallpaper.Control",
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

    def _check_runtime_display(self, env: Mapping[str, str], target_backend: str) -> str | None:
        session_type = env.get("XDG_SESSION_TYPE", "").strip().lower()
        if target_backend == "layer-shell":
            if session_type == "x11":
                return f"'{self.name}' layer-shell wallpaper requires Wayland, not X11."
            if not env.get("WAYLAND_DISPLAY"):
                return f"WAYLAND_DISPLAY is not set; '{self.name}' layer-shell wallpaper requires Wayland."
        elif target_backend == "x11-desktop":
            if session_type == "wayland":
                return f"'{self.name}' X11 desktop wallpaper cannot run natively on Wayland (XWayland rejected)."
            if not env.get("DISPLAY"):
                return f"DISPLAY is not set; '{self.name}' X11 desktop wallpaper requires an X11 DISPLAY."
        else:
            return f"Unsupported host backend '{target_backend}' for '{self.name}'."
        return None

    def _build_launch_env(self, host_bin: Path, target_backend: str) -> dict[str, str]:
        env = self._effective_env()
        env["ASCII_WALLPAPER_BACKEND_OWNER"] = self.name
        if target_backend == "layer-shell" and env.get("WAYLAND_DISPLAY") and env.get("QT_QPA_PLATFORM", "") in ("", "xcb"):
            env["QT_QPA_PLATFORM"] = "wayland"
        elif target_backend == "x11-desktop" and env.get("DISPLAY") and env.get("QT_QPA_PLATFORM", "") in ("", "wayland"):
            env["QT_QPA_PLATFORM"] = "xcb"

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
                    f"Unsupported option '{tok}' for {self.name} wallpaper host. "
                    f"Use 'ascii-wallpaper settings' or ~/.config/ascii-wallpaper/config.json to adjust visual parameters."
                )
        return forwarded

    def backup_previous(self, state_file: Path | None = None) -> None:
        # Standalone desktop overlay/layer backends never overwrite Plasma backups or DE wallpaper configs.
        _ = state_file

    def restore_previous(self, state_file: Path | None = None) -> None:
        _ = state_file
        self.stop()

    def validate_restoration(self, state_file: Path | None = None) -> bool:
        _ = state_file
        return len(self._find_running_owned_pids()) == 0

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

        env = self._effective_env()
        target_backend = self._active_host_backend_name(env)

        if restart:
            self.stop()
        elif self._find_running_owned_pids(target_backend):
            return

        display_err = self._check_runtime_display(env, target_backend)
        if display_err:
            raise BackendUnsupportedError(display_err)

        host_bin = self._resolve_host_bin()
        if host_bin is None:
            raise BackendCommandError(
                "Standalone host binary 'ascii-wallpaper-host' was not found. "
                "Build and install the project cleanly with CMake before starting."
            )

        cap_ok, cap_reason = self._query_host_supports_backend(host_bin, target_backend)
        if not cap_ok:
            raise BackendUnsupportedError(cap_reason)

        cmd: list[str] = [str(host_bin), "--backend", target_backend]
        if video_path:
            vp = Path(video_path).expanduser()
            if not vp.is_file():
                raise BackendCommandError(f"Video file does not exist: {vp}")
            cmd.extend(["--video", str(vp.resolve())])
        cmd.extend(self._prepare_extra_host_args(extra_args))

        self.state_dir.mkdir(parents=True, exist_ok=True)
        launch_env = self._build_launch_env(host_bin, target_backend)
        monitors, _ = self._query_monitors(launch_env)

        log_fd = os.open(
            self.log_file,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0),
            0o644,
        )
        with os.fdopen(log_fd, "w", encoding="utf-8") as log_handle:
            proc = self._popen_fn(
                cmd,
                env=launch_env,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        def _record_failure(rc: int) -> None:
            log_tail = self._tail_log()
            self._atomic_write_text(
                self.pid_state_file,
                json.dumps(
                    {
                        "version": 1,
                        "project": "ASCII-Wallpaper",
                        "desktop": self.name,
                        "backend": target_backend,
                        "state": "failed",
                        "pid": proc.pid,
                        "returncode": rc,
                        "error": log_tail or f"Host exited with code {rc}.",
                        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    },
                    indent=2,
                )
                + "\n",
            )
            raise BackendCommandError(
                f"{self.name} wallpaper host exited unexpectedly (code {rc}): {log_tail or f'see {self.log_file.name}'}",
                returncode=rc,
                stderr=log_tail,
            )

        deadline = time.monotonic() + self.startup_grace_sec
        while time.monotonic() < deadline:
            rc = proc.poll()
            if rc is not None:
                _record_failure(rc)
            time.sleep(0.05)

        final_rc = proc.poll()
        if final_rc is not None:
            _record_failure(final_rc)

        payload = {
            "version": 1,
            "project": "ASCII-Wallpaper",
            "desktop": self.name,
            "state": "running",
            "pid": int(proc.pid),
            "starttime": read_proc_starttime(int(proc.pid)),
            "backend": target_backend,
            "binary": str(host_bin),
            "display": env.get("DISPLAY", ""),
            "wayland_display": env.get("WAYLAND_DISPLAY", ""),
            "monitor_names": [m.get("name", "") for m in monitors if m.get("name")],
            "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self._managed_procs[int(proc.pid)] = proc
        self._atomic_write_text(self.pid_state_file, json.dumps(payload, indent=2) + "\n")

    def _reap_managed_procs(self, pids: Sequence[int]) -> None:
        for pid in pids:
            proc = self._managed_procs.get(pid)
            if proc is not None:
                try:
                    if proc.poll() is not None:
                        self._managed_procs.pop(pid, None)
                except Exception:
                    pass

    def _open_verified_pidfds(
        self,
        pids: Sequence[int],
        *,
        expected_starttimes: Mapping[int, int | None],
        expected_backend: str,
    ) -> dict[int, int]:
        return open_verified_pidfds(
            pids,
            expected_starttimes=expected_starttimes,
            verify_fn=lambda pid, expected_st: self._is_verified_owned_pid(
                pid, expected_starttime=expected_st, expected_backend=expected_backend
            ),
            starttime_fn=read_proc_starttime,
            pidfd_open_fn=getattr(os, "pidfd_open", None),
            pidfd_send_fn=getattr(signal, "pidfd_send_signal", None),
            backend_label=self.name,
        )

    def stop(self, *, state_file: Path | None = None) -> None:
        _ = state_file
        self._assert_safe_under_home(self.state_dir)
        self._assert_safe_under_home(self.pid_state_file)

        env = self._effective_env()
        target_backend = self._active_host_backend_name(env)
        owned_with_meta = self._find_running_owned_pids_with_meta(target_backend)
        expected_st_map: dict[int, int | None] = dict(owned_with_meta)
        owned_pids = [pid for pid, _ in owned_with_meta]

        pidfds: dict[int, int] = {}
        if owned_pids:
            pidfds = self._open_verified_pidfds(
                owned_pids,
                expected_starttimes=expected_st_map,
                expected_backend=target_backend,
            )
            terminate_verified_pidfds(
                pidfds,
                managed_procs=self._managed_procs,
                state_file=self.pid_state_file,
                pidfd_send_fn=getattr(signal, "pidfd_send_signal", None),
                backend_label=self.name,
            )

        signaled_pids = set(pidfds.keys())

        # Re-read and positively verify state file ownership before unlinking;
        # malformed, unrelated, or cross-backend state files must be preserved untouched.
        if self.pid_state_file.exists() and not self.pid_state_file.is_symlink():
            state = self._read_pid_state()
            if state is not None and self._is_owned_state_record(state, expected_backend=target_backend):
                rec_pid = state["pid"]
                rec_st = (
                    state.get("starttime")
                    if isinstance(state.get("starttime"), int) and not isinstance(state.get("starttime"), bool)
                    else None
                )
                stopped_by_us = rec_pid in signaled_pids and not is_pid_alive(rec_pid)
                dead_legit_host = not is_pid_alive(rec_pid) and rec_st is not None
                reused_or_unverified_live = is_pid_alive(rec_pid) and not self._is_verified_owned_pid(
                    rec_pid, expected_starttime=rec_st, expected_backend=target_backend
                )
                if state.get("state") == "failed" and not is_pid_alive(rec_pid):
                    self.pid_state_file.unlink()
                elif (stopped_by_us or dead_legit_host) and not reused_or_unverified_live:
                    self.pid_state_file.unlink()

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
        target_backend = self._active_host_backend_name(env)
        host_bin = self._resolve_host_bin()
        cap_ok = False
        cap_note = ""
        if host_bin is None:
            cap_note = "Standalone host binary 'ascii-wallpaper-host' not found."
        else:
            cap_ok, cap_note = self._query_host_supports_backend(host_bin, target_backend)

        owned_pids = self._find_running_owned_pids(target_backend)
        state_data = self._read_pid_state()
        monitors, monitor_note = self._query_monitors(env)
        display_err = self._check_runtime_display(env, target_backend)

        paused_prop = self._query_dbus_paused(env) if owned_pids else None
        is_active = len(owned_pids) > 0
        is_paused = bool(paused_prop) if is_active and paused_prop is not None else False
        is_running = is_active and not is_paused

        state_label = "stopped"
        failure_note = ""
        if is_active:
            state_label = "paused" if is_paused else "running"
        elif display_err or not cap_ok:
            state_label = "unsupported"
            failure_note = display_err or cap_note
        elif state_data is not None and self._is_owned_state_record(state_data, expected_backend=target_backend):
            if state_data.get("state") == "failed":
                state_label = "failed"
                failure_note = str(state_data.get("error", "Previous launch failed."))
            elif state_data.get("state") == "running":
                state_label = "failed"
                failure_note = self._tail_log(5) or f"Recorded host PID {state_data.get('pid')} is no longer running."

        details: dict[str, Any] = {
            "state": state_label,
            "host_backend": target_backend,
            "host_capability_supported": cap_ok,
            "host_bin": str(host_bin) if host_bin else None,
            "pids": owned_pids,
            "display": env.get("DISPLAY") or None,
            "wayland_display": env.get("WAYLAND_DISPLAY") or None,
            "monitor_count": len(monitors),
            "monitor_query_note": monitor_note or None,
            "state_file": str(self.pid_state_file),
            "log_file": str(self.log_file),
        }
        details.update(self._extra_status_details(env))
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

    def autostart_status(self) -> dict[str, Any]:
        desktop_file = self._autostart_desktop_file()
        safe_dir = self._is_safe_path_no_raise(self.xdg_autostart_dir)
        safe_file = safe_dir and not desktop_file.is_symlink() and self._is_safe_path_no_raise(desktop_file)

        present = False
        managed = False
        unsafe_symlink = not safe_dir or desktop_file.is_symlink()
        if safe_file and desktop_file.is_file():
            present = True
            try:
                content = desktop_file.read_text(encoding="utf-8", errors="replace")
                managed = XDG_MANAGED_KEY in content and "Exec=" in content
            except OSError:
                managed = False

        systemd_unit = self.systemd_user_dir / "ascii-wallpaper.service"
        enabled = bool(safe_file and present and managed)
        payload: dict[str, Any] = {
            "backend": self.name,
            "mechanism": "xdg-autostart",
            "independent_autostart": True,
            "enabled": enabled,
            "persisted": enabled,
            "desktop_file_path": str(desktop_file),
            "desktop_file_present": present,
            "desktop_file_managed": managed,
            "unsafe_symlink": unsafe_symlink,
            "systemd_unit_present": systemd_unit.exists() or systemd_unit.is_symlink(),
            "xdg_autostart_present": present,
            "explanation": (
                f"{self.name} autostart uses a single FreeDesktop XDG autostart entry "
                f"({desktop_file}) scoped to {self.autostart_only_show_in}."
            ),
        }
        if unsafe_symlink:
            payload["warning"] = f"Refusing to follow symlinked autostart path at {desktop_file}."
        return payload

    def autostart_enable(self) -> tuple[bool, str]:
        desktop_file = self._autostart_desktop_file()
        self._assert_safe_under_home(self.xdg_autostart_dir)
        self._assert_safe_under_home(desktop_file)
        if desktop_file.is_symlink():
            raise BackendCommandError(f"Refusing to overwrite or follow symlinked autostart file: {desktop_file}")

        if desktop_file.exists():
            existing = desktop_file.read_text(encoding="utf-8", errors="replace")
            if XDG_MANAGED_KEY not in existing:
                raise BackendCommandError(
                    f"Existing file at {desktop_file} is not managed by ASCII-Wallpaper; refusing to overwrite."
                )

        cli = self._resolve_cli_path()
        exec_line = f"{shlex.quote(str(cli))} --backend {self.name} start"
        content = "\n".join(
            [
                "[Desktop Entry]",
                "Type=Application",
                "Version=1.0",
                f"Name={self.autostart_display_name}",
                f"Comment=Start GPU-accelerated ASCII Live Wallpaper ({self.name})",
                f"Exec={exec_line}",
                f"OnlyShowIn={self.autostart_only_show_in}",
                "Terminal=false",
                "X-GNOME-Autostart-enabled=true",
                XDG_MANAGED_KEY,
                "",
            ]
        )
        self._atomic_write_text(desktop_file, content, mode=0o644)
        return True, f"Enabled {self.name} autostart via {desktop_file}."

    def autostart_disable(self) -> tuple[bool, str]:
        desktop_file = self._autostart_desktop_file()
        self._assert_safe_under_home(self.xdg_autostart_dir)
        if desktop_file.is_symlink():
            raise BackendCommandError(f"Refusing to delete or follow symlinked autostart file: {desktop_file}")
        self._assert_safe_under_home(desktop_file)

        if not desktop_file.exists():
            return True, f"{self.name} autostart is already disabled."

        existing = desktop_file.read_text(encoding="utf-8", errors="replace")
        if XDG_MANAGED_KEY not in existing:
            return (
                False,
                f"Preserved {desktop_file}: file does not carry the ASCII-Wallpaper ownership marker.",
            )

        desktop_file.unlink()
        return True, f"Disabled {self.name} autostart and removed {desktop_file}."
