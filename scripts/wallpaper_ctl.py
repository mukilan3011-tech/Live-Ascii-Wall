#!/usr/bin/env python3
"""Unified backend selection and lifecycle dispatcher for ASCII Live Wallpaper."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Iterable, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
DEFAULT_VIDEO_PATH = PROJECT_DIR / "assets" / "luffy-h264.mp4"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from backends import (  # noqa: E402
    BackendError,
    BackendUnsupportedError,
    DesktopBackend,
    Plasma6Backend,
)
from desktop_env import (  # noqa: E402
    DesktopEnvInfo,
    DistroInfo,
    assess_compatibility,
    detect_desktop_env,
    detect_distro,
)

IMPLEMENTED_BACKENDS: dict[str, type[DesktopBackend]] = {
    "plasma6": Plasma6Backend,
}

PLANNED_BACKENDS: tuple[str, ...] = ()


def select_backend(
    *,
    override: str | None = None,
    env: Mapping[str, str] | None = None,
    os_release_path: Path = Path("/etc/os-release"),
    running_processes: Iterable[str] | None = None,
    backend_registry: Mapping[str, type[DesktopBackend]] | None = None,
) -> tuple[DesktopBackend, DistroInfo, DesktopEnvInfo]:
    distro = detect_distro(os_release_path=os_release_path)
    env_info = detect_desktop_env(env=env, running_processes=running_processes, override=override)
    compat = assess_compatibility(env_info, distro)

    registry = IMPLEMENTED_BACKENDS if backend_registry is None else backend_registry
    backend_cls = registry.get(env_info.desktop)
    if backend_cls is not None:
        if backend_cls is Plasma6Backend:
            backend = backend_cls()
        else:
            backend = backend_cls(env=env)
        supported, reason = backend.is_supported(env_info)
        if not supported:
            raise BackendUnsupportedError(reason)
        return backend, distro, env_info

    if env_info.desktop in PLANNED_BACKENDS:
        raise BackendUnsupportedError(
            f"Detected '{env_info.desktop}' (compositor={env_info.compositor}, session={env_info.session_type}) "
            f"on {distro.pretty_name}. {compat.reason} "
            f"For window-mode previewing right now, run 'ascii-wallpaper-host --backend window'. "
            f"Use '--backend plasma6' only if running inside KDE Plasma 6."
        )

    raise BackendUnsupportedError(
        f"Unsupported or unrecognized desktop environment '{env_info.desktop}' "
        f"(XDG_CURRENT_DESKTOP='{env_info.raw_xdg_current_desktop}', "
        f"XDG_SESSION_TYPE='{env_info.session_type}', "
        f"distro='{distro.pretty_name}'). "
        f"This release supports KDE Plasma 6 on Arch Linux only (supported backends: {', '.join(IMPLEMENTED_BACKENDS)})."
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="wallpaper_ctl.py",
        description="Unified ASCII Live Wallpaper backend dispatcher.",
    )
    p.add_argument(
        "--backend",
        default=None,
        help="Explicit backend override (supported: auto, plasma6).",
    )
    sub = p.add_subparsers(dest="command", required=True)

    p_detect = sub.add_parser("detect", help="Print detected distro, desktop, and backend compatibility.")
    p_detect.add_argument("--json", action="store_true", help="Output detection info as JSON.")

    p_status = sub.add_parser("status", help="Show active wallpaper status.")
    p_status.add_argument("--json", action="store_true", help="Output structured status JSON.")

    p_backup = sub.add_parser("backup", help="Backup current desktop wallpaper configuration.")
    p_backup.add_argument("--state-file", default=None)

    for cmd_name, help_text in (("start", "Activate ASCII wallpaper."), ("activate", "Alias for start.")):
        p_start = sub.add_parser(cmd_name, help=help_text)
        p_start.add_argument("--video-path", default=None)
        p_start.add_argument("--restart", action="store_true")
        p_start.add_argument("--state-file", default=None)

    for cmd_name, help_text in (
        ("stop", "Stop ASCII wallpaper and restore previous wallpaper."),
        ("restore", "Restore saved previous wallpaper."),
    ):
        p_stop = sub.add_parser(cmd_name, help=help_text)
        p_stop.add_argument("--state-file", default=None)

    p_restart = sub.add_parser("restart", help="Restart ASCII wallpaper.")
    p_restart.add_argument("--video-path", default=None)
    p_restart.add_argument("--state-file", default=None)

    p_val = sub.add_parser("validate-restore", help="Verify desktop matches saved previous wallpaper backup.")
    p_val.add_argument("--state-file", default=None)

    p_auto = sub.add_parser("autostart", help="Inspect or explain login persistence / autostart.")
    p_auto.add_argument("action", nargs="?", default="status", choices=("status", "enable", "disable"))
    p_auto.add_argument("--json", action="store_true", help="Output autostart status as JSON.")

    return p


def _handle_detect(args: argparse.Namespace) -> int:
    distro = detect_distro()
    env_info = detect_desktop_env(override=args.backend)
    compat = assess_compatibility(env_info, distro)
    payload = {
        "distro": distro.to_dict(),
        "desktop": env_info.to_dict(),
        "compatibility": compat.to_dict(),
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
    else:
        print(f"Distro       : {distro.pretty_name} (id={distro.id}, family={distro.family})")
        print(f"Desktop      : {env_info.desktop} (session={env_info.session_type}, compositor={env_info.compositor})")
        print(f"Compatibility: {compat.status_label} — {compat.reason}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args, unknown = parser.parse_known_args(list(argv) if argv is not None else None)

    if args.command == "detect":
        return _handle_detect(args)

    # Passthrough tuning options (e.g. --char-size, --density, --scanlines) only allowed on start/activate/restart
    if unknown and args.command not in ("start", "activate", "restart"):
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")

    try:
        backend, _distro, _env_info = select_backend(override=args.backend)
        state_file = Path(args.state_file) if getattr(args, "state_file", None) else None

        if args.command == "status":
            if args.json:
                print(json.dumps(backend.status(), indent=2))
            elif isinstance(backend, Plasma6Backend):
                backend.print_status()
            else:
                st = backend.status()
                details = st.get("details") or {}
                print(f"Backend        : {st['backend']}")
                print(f"State          : {details.get('state', 'unknown')} (active={st['active']}, paused={st['paused']})")
                if "layer_shell_supported" in details:
                    print(f"LayerShellQt   : {details['layer_shell_supported']}")
                elif "host_backend" in details:
                    print(
                        f"Host surface   : {details['host_backend']} "
                        f"(supported={details.get('host_capability_supported')})"
                    )
                if details.get("pids"):
                    print(f"Host PID(s)    : {', '.join(str(p) for p in details['pids'])}")
                if st.get("screens"):
                    print(f"Monitors ({len(st['screens'])})   :")
                    for m in st["screens"]:
                        res = f"{m.get('width', '?')}x{m.get('height', '?')}"
                        extra = f"scale={m['scale']}" if "scale" in m else (f"pos={m.get('x', 0)},{m.get('y', 0)}" if "x" in m else "")
                        print(f"  - {m.get('name', '?')}: {res} {extra}".rstrip())
                if details.get("monitor_query_note"):
                    print(f"Monitor note   : {details['monitor_query_note']}")
                if details.get("desktop_icons_caveat"):
                    print(f"Icons note     : {details['desktop_icons_caveat']}")
                if details.get("error"):
                    print(f"Error          : {details['error']}")
            return 0

        if args.command == "backup":
            backend.backup_previous(state_file=state_file)
            return 0

        if args.command in ("start", "activate"):
            video_path = args.video_path
            if video_path is None and DEFAULT_VIDEO_PATH.is_file():
                video_path = str(DEFAULT_VIDEO_PATH)
            backend.start(
                video_path=video_path,
                restart=bool(args.restart),
                extra_args=unknown,
                state_file=state_file,
            )
            return 0

        if args.command in ("stop", "restore"):
            backend.stop(state_file=state_file)
            return 0

        if args.command == "restart":
            video_path = args.video_path
            if video_path is None and DEFAULT_VIDEO_PATH.is_file():
                video_path = str(DEFAULT_VIDEO_PATH)
            backend.restart(
                video_path=video_path,
                extra_args=unknown,
                state_file=state_file,
            )
            return 0

        if args.command == "validate-restore":
            ok = backend.validate_restoration(state_file=state_file)
            if not ok:
                print("Restoration validation failed: live state does not match saved backup.", file=sys.stderr)
                return 1
            print("Restoration validation passed.")
            return 0

        if args.command == "autostart":
            if args.action == "status":
                st = backend.autostart_status()
                if args.json:
                    print(json.dumps(st, indent=2))
                else:
                    live_str = "unknown" if st.get("live_active") is None else str(st["live_active"])
                    print(f"Backend        : {st['backend']}")
                    print(f"Mechanism      : {st['mechanism']} (independent={st['independent_autostart']})")
                    if st["backend"] == "plasma6":
                        print(f"Persistence    : {'enabled' if st['persisted'] else 'disabled'} (live_active={live_str})")
                        if st.get("live_query_note"):
                            print(f"Live query     : {st['live_query_note']}")
                        print(
                            f"Plasma env     : {'present' if st['env_script_present'] else 'missing'} "
                            f"(managed={st['env_script_managed']})"
                        )
                    else:
                        print(f"Autostart      : {'enabled' if st['enabled'] else 'disabled'}")
                        if "hypr_conf_path" in st:
                            print(
                                f"Hypr config    : sourced={st['hypr_conf_sourced']} "
                                f"({st['hypr_conf_path']})"
                            )
                            print(
                                f"Include file   : {'present' if st['include_file_present'] else 'missing'} "
                                f"(managed={st['include_file_managed']}, {st['include_file_path']})"
                            )
                        elif "desktop_file_path" in st:
                            print(
                                f"Desktop entry  : {'present' if st['desktop_file_present'] else 'missing'} "
                                f"(managed={st.get('desktop_file_managed', False)}, {st['desktop_file_path']})"
                            )
                    print(
                        f"External units : systemd={st['systemd_unit_present']}, "
                        f"xdg_autostart={st['xdg_autostart_present']}"
                    )
                    print(f"Note           : {st['explanation']}")
                return 0
            if args.action == "enable":
                ok, msg = backend.autostart_enable()
                print(msg)
                return 0 if ok else 2
            if args.action == "disable":
                ok, msg = backend.autostart_disable()
                print(msg)
                return 0 if ok else 2

    except BackendUnsupportedError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except BackendError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
