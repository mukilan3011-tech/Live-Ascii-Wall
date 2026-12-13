#!/usr/bin/env python3
"""Distro, display-server, compositor, and desktop-environment detection."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

TARGET_DISTROS = ("arch",)
TARGET_DESKTOPS = ("plasma6",)


@dataclass(frozen=True)
class DistroInfo:
    id: str
    raw_id: str
    id_like: tuple[str, ...]
    pretty_name: str
    version_id: str
    family: str
    supported: bool

    def to_dict(self) -> dict:
        data = asdict(self)
        data["id_like"] = list(self.id_like)
        return data


@dataclass(frozen=True)
class DesktopEnvInfo:
    desktop: str
    plasma_major: int | None
    session_type: str
    compositor: str
    raw_xdg_current_desktop: str
    raw_xdg_session_desktop: str
    confidence: str
    notes: tuple[str, ...]
    override_applied: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["notes"] = list(self.notes)
        return data


@dataclass(frozen=True)
class CompatibilityInfo:
    backend: str
    detected: bool
    implemented: bool
    verified: bool
    status_label: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def parse_os_release(os_release_path: Path = Path("/etc/os-release")) -> dict[str, str]:
    values: dict[str, str] = {}
    if not os_release_path.is_file():
        return values
    try:
        content = os_release_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        values[key.strip()] = val
    return values


def detect_distro(os_release_path: Path = Path("/etc/os-release")) -> DistroInfo:
    data = parse_os_release(os_release_path)
    raw_id = data.get("ID", "").strip().lower() or "unknown"
    id_like = tuple(tok.strip().lower() for tok in data.get("ID_LIKE", "").split() if tok.strip())
    pretty_name = data.get("PRETTY_NAME", "").strip() or raw_id
    version_id = data.get("VERSION_ID", "").strip()

    # Check exact ID before ID_LIKE so derivatives (Mint -> Ubuntu/Debian) retain exact ID.
    canonical_id = raw_id
    family = "unknown"
    if raw_id == "arch" or "arch" in id_like:
        family = "arch"
    elif raw_id == "fedora" or "fedora" in id_like:
        family = "fedora"
    elif raw_id in ("linuxmint", "ubuntu", "debian") or "debian" in id_like or "ubuntu" in id_like:
        family = "debian"
    elif raw_id in ("opensuse-tumbleweed", "opensuse-leap", "opensuse", "sles") or "suse" in id_like or "opensuse" in id_like:
        family = "suse"

    supported = raw_id in TARGET_DISTROS
    return DistroInfo(
        id=canonical_id,
        raw_id=raw_id,
        id_like=id_like,
        pretty_name=pretty_name,
        version_id=version_id,
        family=family,
        supported=supported,
    )


def detect_session_type(env: Mapping[str, str] | None = None) -> str:
    env_map = os.environ if env is None else env
    raw = env_map.get("XDG_SESSION_TYPE", "").strip().lower()
    if raw in ("wayland", "x11", "tty"):
        return raw
    if env_map.get("WAYLAND_DISPLAY", "").strip():
        return "wayland"
    if env_map.get("DISPLAY", "").strip():
        return "x11"
    return "unknown"


def _running_process_names() -> set[str]:
    names: set[str] = set()
    proc_dir = Path("/proc")
    if not proc_dir.is_dir():
        return names
    try:
        for entry in proc_dir.iterdir():
            if not entry.name.isdigit():
                continue
            comm = entry / "comm"
            try:
                names.add(comm.read_text(encoding="utf-8", errors="replace").strip())
            except OSError:
                continue
    except OSError:
        return names
    return names


def _tokenize_desktop(raw: str) -> list[str]:
    return [tok.strip().upper() for tok in raw.replace(";", ":").split(":") if tok.strip()]


def detect_desktop_env(
    env: Mapping[str, str] | None = None,
    running_processes: Iterable[str] | None = None,
    override: str | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> DesktopEnvInfo:
    env_map = os.environ if env is None else env
    session_type = detect_session_type(env_map)

    raw_current = env_map.get("XDG_CURRENT_DESKTOP", "").strip()
    raw_session = env_map.get("XDG_SESSION_DESKTOP", "").strip()
    tokens = _tokenize_desktop(raw_current) + _tokenize_desktop(raw_session)

    procs = set(running_processes) if running_processes is not None else _running_process_names()
    notes: list[str] = []

    effective_override = (override or env_map.get("ASCII_WALLPAPER_BACKEND", "")).strip().lower()
    if effective_override and effective_override != "auto":
        if effective_override == "kde":
            effective_override = "plasma6"
        comp_map = {
            "plasma6": "kwin_wayland" if session_type == "wayland" else "kwin_x11",
            "hyprland": "Hyprland",
            "gnome": "gnome-shell",
            "xfce": "xfwm4",
            "cinnamon": "muffin",
            "cosmic": "cosmic-comp",
        }
        notes.append(f"Explicit backend override applied: '{effective_override}'.")
        return DesktopEnvInfo(
            desktop=effective_override,
            plasma_major=6 if effective_override == "plasma6" else None,
            session_type=session_type,
            compositor=comp_map.get(effective_override, "unknown"),
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="high",
            notes=tuple(notes),
            override_applied=True,
        )

    hypr_sig = bool(env_map.get("HYPRLAND_INSTANCE_SIGNATURE", "").strip())
    procs_lower = {p.strip().lower() for p in procs}
    explicit_non_hypr_tokens = any(
        tok in tokens for tok in ("COSMIC", "KDE", "PLASMA", "X-CINNAMON", "CINNAMON", "XFCE", "GNOME")
    )
    # Recognize XFCE running on Wayland under a wlroots/Hyprland compositor cleanly when XFCE
    # is the declared desktop session and HYPRLAND is not in XDG desktop tokens.
    xfce_with_hyprland = (
        "XFCE" in tokens
        and "HYPRLAND" not in tokens
        and session_type == "wayland"
        and "hyprland" in procs_lower
        and ("xfce4-session" in procs_lower or not any(tok in tokens for tok in ("KDE", "GNOME", "COSMIC")))
    )
    # Active Hyprland tokens or live nested compositor process take precedence; ignore stale
    # HYPRLAND_INSTANCE_SIGNATURE if XDG_CURRENT_DESKTOP names another DE and Hyprland is not running.
    if (
        "HYPRLAND" in tokens
        or (not xfce_with_hyprland and hypr_sig and ("Hyprland" in procs or not explicit_non_hypr_tokens))
    ):
        if explicit_non_hypr_tokens:
            notes.append("Hyprland signature/process detected alongside other XDG desktop tokens.")
        return DesktopEnvInfo(
            desktop="hyprland",
            plasma_major=None,
            session_type="wayland" if session_type == "unknown" and hypr_sig else session_type,
            compositor="Hyprland",
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="high" if hypr_sig or "HYPRLAND" in tokens else "medium",
            notes=tuple(notes),
        )

    explicit_other_tokens = any(
        tok in tokens for tok in ("HYPRLAND", "COSMIC", "X-CINNAMON", "CINNAMON", "XFCE", "GNOME")
    )
    if "COSMIC" in tokens or ("cosmic-comp" in procs and not explicit_other_tokens):
        return DesktopEnvInfo(
            desktop="cosmic",
            plasma_major=None,
            session_type="wayland" if session_type == "unknown" else session_type,
            compositor="cosmic-comp",
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="high" if "COSMIC" in tokens else "medium",
            notes=tuple(notes),
        )

    kde_ver_raw = env_map.get("KDE_SESSION_VERSION", "").strip()
    kde_full = env_map.get("KDE_FULL_SESSION", "").strip().lower() == "true"
    kde_tokens = "KDE" in tokens or "PLASMA" in tokens
    if kde_tokens or ((kde_full or "plasmashell" in procs) and not explicit_other_tokens):
        plasma_major: int | None = None
        if kde_ver_raw.isdigit():
            plasma_major = int(kde_ver_raw)
        elif which_fn("kpackagetool6") and "plasmashell" in procs:
            plasma_major = 6
            notes.append("KDE_SESSION_VERSION unset; inferred Plasma 6 from running plasmashell and kpackagetool6.")

        if plasma_major == 6:
            desktop_name = "plasma6"
            confidence = "high" if ("KDE" in tokens or kde_ver_raw == "6") else "medium"
        elif plasma_major is not None:
            desktop_name = f"plasma{plasma_major}"
            confidence = "high"
            notes.append(f"Detected KDE Plasma {plasma_major}; only Plasma 6 is supported.")
        else:
            desktop_name = "plasma-unknown"
            confidence = "low"
            notes.append("Detected KDE session, but KDE_SESSION_VERSION could not be determined.")

        compositor = "kwin_wayland" if session_type == "wayland" else ("kwin_x11" if session_type == "x11" else "kwin")
        return DesktopEnvInfo(
            desktop=desktop_name,
            plasma_major=plasma_major,
            session_type=session_type,
            compositor=compositor,
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence=confidence,
            notes=tuple(notes),
        )

    if "X-CINNAMON" in tokens or "CINNAMON" in tokens or "cinnamon" in procs:
        return DesktopEnvInfo(
            desktop="cinnamon",
            plasma_major=None,
            session_type=session_type,
            compositor="muffin",
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="high" if ("X-CINNAMON" in tokens or "CINNAMON" in tokens) else "medium",
            notes=tuple(notes),
        )

    if "XFCE" in tokens or "xfce4-session" in procs or "xfwm4" in procs:
        xfce_comp = "xfwm4"
        if session_type == "wayland":
            if "labwc" in procs_lower:
                xfce_comp = "labwc"
            elif "wayfire" in procs_lower:
                xfce_comp = "wayfire"
            elif "sway" in procs_lower:
                xfce_comp = "sway"
            elif "hyprland" in procs_lower:
                xfce_comp = "Hyprland"
            else:
                xfce_comp = next(
                    (
                        comp
                        for comp in ("weston", "kwin_wayland", "mutter", "gnome-shell", "river", "niri", "cosmic-comp")
                        if comp in procs_lower
                    ),
                    "unknown-wayland",
                )
        return DesktopEnvInfo(
            desktop="xfce",
            plasma_major=None,
            session_type=session_type,
            compositor=xfce_comp,
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="high" if "XFCE" in tokens else "medium",
            notes=tuple(notes),
        )

    if "GNOME" in tokens or "UBUNTU:GNOME" in tokens or "gnome-shell" in procs:
        return DesktopEnvInfo(
            desktop="gnome",
            plasma_major=None,
            session_type=session_type,
            compositor="gnome-shell",
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="high" if "GNOME" in tokens else "medium",
            notes=tuple(notes),
        )

    if "Hyprland" in procs:
        return DesktopEnvInfo(
            desktop="hyprland",
            plasma_major=None,
            session_type="wayland" if session_type == "unknown" else session_type,
            compositor="Hyprland",
            raw_xdg_current_desktop=raw_current,
            raw_xdg_session_desktop=raw_session,
            confidence="medium",
            notes=tuple(notes),
        )

    notes.append("Could not match XDG_CURRENT_DESKTOP, XDG_SESSION_DESKTOP, or compositor processes to a target DE.")
    return DesktopEnvInfo(
        desktop="unknown",
        plasma_major=None,
        session_type=session_type,
        compositor="unknown",
        raw_xdg_current_desktop=raw_current,
        raw_xdg_session_desktop=raw_session,
        confidence="low",
        notes=tuple(notes),
    )


def assess_compatibility(env_info: DesktopEnvInfo, distro_info: DistroInfo) -> CompatibilityInfo:
    de = env_info.desktop
    if de == "plasma6":
        if distro_info.id == "arch":
            return CompatibilityInfo(
                backend="plasma6",
                detected=True,
                implemented=True,
                verified=True,
                status_label="verified",
                reason="KDE Plasma 6 on Arch Linux is implemented and verified.",
            )
        return CompatibilityInfo(
            backend="plasma6",
            detected=True,
            implemented=True,
            verified=False,
            status_label="unsupported",
            reason=(
                f"This release supports Arch Linux + KDE Plasma 6 only; "
                f"{distro_info.pretty_name} is not supported in this release."
            ),
        )

    if de in ("hyprland", "cosmic", "xfce", "cinnamon", "gnome"):
        return CompatibilityInfo(
            backend=de,
            detected=True,
            implemented=False,
            verified=False,
            status_label="unsupported",
            reason=(
                f"Desktop environment '{de}' (session '{env_info.session_type}', compositor '{env_info.compositor}') "
                f"is not supported in this release. This release supports KDE Plasma 6 on Arch Linux only."
            ),
        )

    return CompatibilityInfo(
        backend=de,
        detected=False,
        implemented=False,
        verified=False,
        status_label="unsupported",
        reason=f"Unsupported or unknown desktop environment '{de}' (session '{env_info.session_type}').",
    )


def probe_environment(
    env: Mapping[str, str] | None = None,
    os_release_path: Path = Path("/etc/os-release"),
    running_processes: Iterable[str] | None = None,
    override: str | None = None,
) -> dict:
    distro = detect_distro(os_release_path=os_release_path)
    desktop = detect_desktop_env(env=env, running_processes=running_processes, override=override)
    compat = assess_compatibility(desktop, distro)
    return {
        "distro": distro.to_dict(),
        "desktop": desktop.to_dict(),
        "compatibility": compat.to_dict(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect Linux distribution, desktop environment, and session type.")
    parser.add_argument("--json", action="store_true", help="Print detection details as JSON.")
    parser.add_argument("--backend", default=None, help="Explicit desktop backend override for testing.")
    args = parser.parse_args(argv)

    report = probe_environment(override=args.backend)
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    d = report["distro"]
    de = report["desktop"]
    c = report["compatibility"]
    print(f"Distro       : {d['pretty_name']} (id={d['id']}, family={d['family']}, target={d['supported']})")
    print(f"Desktop      : {de['desktop']} (confidence={de['confidence']}, override={de['override_applied']})")
    print(f"Session      : {de['session_type']} (compositor={de['compositor']})")
    print(f"Backend      : {c['backend']} [{c['status_label']}] (implemented={c['implemented']}, verified={c['verified']})")
    print(f"Details      : {c['reason']}")
    for note in de["notes"]:
        print(f"Note         : {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
