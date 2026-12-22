"""Unit tests for scripts/desktop_env.py."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from desktop_env import (  # noqa: E402
    assess_compatibility,
    detect_desktop_env,
    detect_distro,
    detect_session_type,
    probe_environment,
)


class TestDistroDetection(unittest.TestCase):
    def _write_release(self, tmpdir: str, text: str) -> Path:
        p = Path(tmpdir) / "os-release"
        p.write_text(text, encoding="utf-8")
        return p

    def test_arch_linux(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(d, 'NAME="Arch Linux"\nID=arch\nPRETTY_NAME="Arch Linux"\n')
            info = detect_distro(p)
            self.assertEqual(info.id, "arch")
            self.assertEqual(info.family, "arch")
            self.assertTrue(info.supported)

    def test_fedora(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(d, 'ID=fedora\nVERSION_ID=41\nPRETTY_NAME="Fedora Linux 41"\n')
            info = detect_distro(p)
            self.assertEqual(info.id, "fedora")
            self.assertEqual(info.family, "fedora")
            self.assertEqual(info.version_id, "41")
            self.assertFalse(info.supported)

    def test_ubuntu(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(d, 'ID=ubuntu\nID_LIKE=debian\nVERSION_ID="24.04"\nPRETTY_NAME="Ubuntu 24.04 LTS"\n')
            info = detect_distro(p)
            self.assertEqual(info.id, "ubuntu")
            self.assertEqual(info.family, "debian")
            self.assertFalse(info.supported)

    def test_debian(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(d, 'ID=debian\nVERSION_ID="12"\nPRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\n')
            info = detect_distro(p)
            self.assertEqual(info.id, "debian")
            self.assertEqual(info.family, "debian")
            self.assertFalse(info.supported)

    def test_linux_mint_not_misclassified_as_ubuntu(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(
                d,
                'ID=linuxmint\nID_LIKE="ubuntu debian"\nVERSION_ID="22"\nPRETTY_NAME="Linux Mint 22"\n',
            )
            info = detect_distro(p)
            self.assertEqual(info.id, "linuxmint")
            self.assertEqual(info.family, "debian")
            self.assertFalse(info.supported)

    def test_pop_os_derivative_has_debian_family_but_not_supported(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(
                d,
                'NAME="Pop!_OS"\nID=pop\nID_LIKE="ubuntu debian"\nVERSION_ID="22.04"\nPRETTY_NAME="Pop!_OS 22.04 LTS"\n',
            )
            info = detect_distro(p)
            self.assertEqual(info.id, "pop")
            self.assertEqual(info.family, "debian")
            self.assertFalse(info.supported)

    def test_arch_derivative_has_arch_family_but_not_supported(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = self._write_release(
                d,
                'NAME="EndeavourOS"\nID=endeavouros\nID_LIKE=arch\nPRETTY_NAME="EndeavourOS"\n',
            )
            info = detect_distro(p)
            self.assertEqual(info.id, "endeavouros")
            self.assertEqual(info.family, "arch")
            self.assertFalse(info.supported)

    def test_missing_os_release(self) -> None:
        info = detect_distro(Path("/nonexistent/os-release"))
        self.assertEqual(info.id, "unknown")
        self.assertEqual(info.family, "unknown")
        self.assertFalse(info.supported)

    def test_opensuse_family_detection(self) -> None:
        for raw_id, id_like, pretty in (
            ("opensuse-tumbleweed", "opensuse suse", "openSUSE Tumbleweed"),
            ("opensuse-leap", "suse opensuse", "openSUSE Leap 15.6"),
        ):
            with self.subTest(raw_id=raw_id), tempfile.TemporaryDirectory() as d:
                p = self._write_release(
                    d,
                    f'ID="{raw_id}"\nID_LIKE="{id_like}"\nPRETTY_NAME="{pretty}"\n',
                )
                info = detect_distro(p)
                self.assertEqual(info.id, raw_id)
                self.assertEqual(info.family, "suse")
                self.assertFalse(info.supported)


class TestSessionAndDesktopDetection(unittest.TestCase):
    def test_session_type_fallbacks(self) -> None:
        self.assertEqual(detect_session_type({"XDG_SESSION_TYPE": "wayland"}), "wayland")
        self.assertEqual(detect_session_type({"XDG_SESSION_TYPE": "x11"}), "x11")
        self.assertEqual(detect_session_type({"WAYLAND_DISPLAY": "wayland-1"}), "wayland")
        self.assertEqual(detect_session_type({"DISPLAY": ":0"}), "x11")
        self.assertEqual(detect_session_type({}), "unknown")

    def test_kde_plasma_6(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "KDE", "KDE_SESSION_VERSION": "6", "XDG_SESSION_TYPE": "wayland"},
            running_processes={"plasmashell", "kwin_wayland"},
        )
        self.assertEqual(info.desktop, "plasma6")
        self.assertEqual(info.plasma_major, 6)
        self.assertEqual(info.compositor, "kwin_wayland")
        self.assertEqual(info.confidence, "high")

    def test_kde_plasma_5_not_treated_as_plasma6(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "KDE", "KDE_SESSION_VERSION": "5", "XDG_SESSION_TYPE": "x11"},
            running_processes={"plasmashell"},
        )
        self.assertEqual(info.desktop, "plasma5")
        self.assertEqual(info.plasma_major, 5)
        self.assertEqual(info.compositor, "kwin_x11")

    def test_hyprland(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "Hyprland", "HYPRLAND_INSTANCE_SIGNATURE": "abc123", "WAYLAND_DISPLAY": "wayland-1"},
            running_processes={"Hyprland"},
        )
        self.assertEqual(info.desktop, "hyprland")
        self.assertEqual(info.session_type, "wayland")
        self.assertEqual(info.compositor, "Hyprland")

    def test_gnome(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland"},
            running_processes={"gnome-shell"},
        )
        self.assertEqual(info.desktop, "gnome")
        self.assertEqual(info.compositor, "gnome-shell")

    def test_xfce(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "XFCE", "XDG_SESSION_TYPE": "x11"},
            running_processes={"xfce4-session", "xfwm4"},
        )
        self.assertEqual(info.desktop, "xfce")
        self.assertEqual(info.compositor, "xfwm4")

    def test_cinnamon_not_misclassified_as_gnome(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "X-Cinnamon", "XDG_SESSION_TYPE": "x11"},
            running_processes={"cinnamon"},
        )
        self.assertEqual(info.desktop, "cinnamon")
        self.assertEqual(info.compositor, "muffin")

    def test_cosmic(self) -> None:
        info = detect_desktop_env(
            env={"XDG_CURRENT_DESKTOP": "COSMIC", "XDG_SESSION_TYPE": "wayland"},
            running_processes={"cosmic-comp"},
        )
        self.assertEqual(info.desktop, "cosmic")
        self.assertEqual(info.compositor, "cosmic-comp")

    def test_unknown_desktop_safe(self) -> None:
        info = detect_desktop_env(env={}, running_processes=set(), which_fn=lambda _x: None)
        self.assertEqual(info.desktop, "unknown")
        self.assertEqual(info.confidence, "low")
        self.assertTrue(len(info.notes) > 0)

    def test_stale_env_and_nested_session_safety(self) -> None:
        # Stale HYPRLAND_INSTANCE_SIGNATURE without running Hyprland must not hijack COSMIC
        cosmic = detect_desktop_env(
            env={
                "XDG_CURRENT_DESKTOP": "COSMIC",
                "XDG_SESSION_TYPE": "wayland",
                "HYPRLAND_INSTANCE_SIGNATURE": "stale-sig",
            },
            running_processes={"cosmic-comp"},
        )
        self.assertEqual(cosmic.desktop, "cosmic")

        # Stale KDE_FULL_SESSION must not hijack XFCE
        xfce = detect_desktop_env(
            env={
                "XDG_CURRENT_DESKTOP": "XFCE",
                "XDG_SESSION_TYPE": "x11",
                "KDE_FULL_SESSION": "true",
                "KDE_SESSION_VERSION": "6",
            },
            running_processes={"xfce4-session", "xfwm4"},
        )
        self.assertEqual(xfce.desktop, "xfce")
        self.assertEqual(xfce.compositor, "xfwm4")

        # Live nested Hyprland (signature AND running Hyprland process) wins inside KDE
        nested_hypr = detect_desktop_env(
            env={
                "XDG_CURRENT_DESKTOP": "KDE",
                "KDE_SESSION_VERSION": "6",
                "HYPRLAND_INSTANCE_SIGNATURE": "live-nested",
                "WAYLAND_DISPLAY": "wayland-1",
            },
            running_processes={"plasmashell", "Hyprland"},
        )
        self.assertEqual(nested_hypr.desktop, "hyprland")

    def test_explicit_override_and_compatibility_distinction(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            os_rel = Path(d) / "os-release"
            os_rel.write_text('ID=fedora\nPRETTY_NAME="Fedora Linux 41"\n', encoding="utf-8")

            report = probe_environment(
                env={"XDG_CURRENT_DESKTOP": "KDE", "KDE_SESSION_VERSION": "6", "XDG_SESSION_TYPE": "wayland"},
                os_release_path=os_rel,
                running_processes={"plasmashell"},
            )
            compat = report["compatibility"]
            # Non-Arch distro is not supported in this Arch + Plasma 6 release
            self.assertTrue(compat["implemented"])
            self.assertFalse(compat["verified"])
            self.assertEqual(compat["status_label"], "unsupported")

            hypr = detect_desktop_env(env={}, running_processes=set(), override="hyprland")
            self.assertTrue(hypr.override_applied)
            self.assertEqual(hypr.desktop, "hyprland")
            # Hyprland is not yet implemented -> unsupported
            hypr_fedora = assess_compatibility(hypr, detect_distro(os_rel))
            self.assertTrue(hypr_fedora.detected)
            self.assertFalse(hypr_fedora.implemented)
            self.assertFalse(hypr_fedora.verified)
            self.assertEqual(hypr_fedora.status_label, "unsupported")

            arch_rel = Path(d) / "arch-release"
            arch_rel.write_text('ID=arch\nPRETTY_NAME="Arch Linux"\n', encoding="utf-8")
            hypr_arch = assess_compatibility(hypr, detect_distro(arch_rel))
            self.assertTrue(hypr_arch.detected)
            self.assertFalse(hypr_arch.implemented)
            self.assertFalse(hypr_arch.verified)
            self.assertEqual(hypr_arch.status_label, "unsupported")

    def test_xfce_compositor_detection_and_conflicts(self) -> None:
        # All 4 supported XFCE Wayland compositors agree with XfceBackend
        for proc_name, expected_comp in (
            ("labwc", "labwc"),
            ("wayfire", "wayfire"),
            ("sway", "sway"),
            ("Hyprland", "Hyprland"),
        ):
            with self.subTest(compositor=proc_name):
                env = {
                    "XDG_CURRENT_DESKTOP": "XFCE",
                    "XDG_SESSION_TYPE": "wayland",
                    "WAYLAND_DISPLAY": "wayland-1",
                }
                if proc_name == "Hyprland":
                    env["HYPRLAND_INSTANCE_SIGNATURE"] = "xfce-hypr"
                info = detect_desktop_env(
                    env=env,
                    running_processes={"xfce4-session", proc_name},
                )
                self.assertEqual(info.desktop, "xfce")
                self.assertEqual(info.session_type, "wayland")
                self.assertEqual(info.compositor, expected_comp)

        # XFCE + unsupported Wayland compositor (weston) even with stale compositor env vars
        unsupported = detect_desktop_env(
            env={
                "XDG_CURRENT_DESKTOP": "XFCE",
                "XDG_SESSION_DESKTOP": "labwc",
                "XDG_SESSION_TYPE": "wayland",
                "WAYLAND_DISPLAY": "wayland-1",
                "LABWC_PID": "99999",
                "SWAYSOCK": "/tmp/stale-sway.sock",
                "WAYFIRE_CONFIG_FILE": "/tmp/stale-wf.ini",
                "HYPRLAND_INSTANCE_SIGNATURE": "stale-hypr",
            },
            running_processes={"xfce4-session", "weston"},
        )
        self.assertEqual(unsupported.desktop, "xfce")
        self.assertEqual(unsupported.compositor, "weston")

        # Stale HYPRLAND_INSTANCE_SIGNATURE inside KDE without running Hyprland stays kde
        kde = detect_desktop_env(
            env={
                "XDG_CURRENT_DESKTOP": "KDE",
                "KDE_SESSION_VERSION": "6",
                "XDG_SESSION_TYPE": "wayland",
                "HYPRLAND_INSTANCE_SIGNATURE": "stale-sig",
            },
            running_processes={"plasmashell", "kwin_wayland"},
        )
        self.assertEqual(kde.desktop, "plasma6")


if __name__ == "__main__":
    unittest.main()
