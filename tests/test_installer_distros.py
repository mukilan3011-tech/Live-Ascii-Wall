"""Isolated Arch-only installer tests for scripts/install.sh."""

from __future__ import annotations

import os
import pty
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "scripts" / "install.sh"


def _make_exe(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


class TestArchInstaller(unittest.TestCase):
    def _create_isolated_toolchain(
        self,
        stub_bin: Path,
        *,
        omit_bins: set[str] = (),
        pkg_mgr_name: str | None = None,
        libav_present: bool = True,
    ) -> Path:
        stub_bin.mkdir(parents=True, exist_ok=True)
        for util in (
            "bash",
            "cat",
            "chmod",
            "cp",
            "dirname",
            "env",
            "grep",
            "head",
            "id",
            "ln",
            "mkdir",
            "mktemp",
            "printf",
            "python3",
            "readlink",
            "rm",
            "rmdir",
            "sed",
            "seq",
            "sh",
            "sleep",
            "touch",
            "tr",
        ):
            resolved = shutil.which(util)
            if resolved and not (stub_bin / util).exists():
                (stub_bin / util).symlink_to(resolved)

        qt_qml = stub_bin.parent / "qt6_sys" / "qml"
        (qt_qml / "QtMultimedia").mkdir(parents=True, exist_ok=True)
        qt_libs = stub_bin.parent / "qt6_sys" / "lib"
        for comp in ("Qt6Core", "Qt6Gui", "Qt6DBus", "Qt6Quick", "Qt6Qml", "Qt6ShaderTools"):
            (qt_libs / "cmake" / comp).mkdir(parents=True, exist_ok=True)
            (qt_libs / "cmake" / comp / f"{comp}Config.cmake").write_text("# stub\n", encoding="utf-8")
        qt_bins = stub_bin.parent / "qt6_sys" / "bin"
        qt_bins.mkdir(parents=True, exist_ok=True)
        _make_exe(qt_bins / "qsb", "#!/usr/bin/env sh\nexit 0\n")
        _make_exe(
            stub_bin / "qtpaths6",
            f"""#!/usr/bin/env sh
case "$2" in
  QT_HOST_BINS|QT_HOST_LIBEXECS) echo {str(qt_bins)!r} ;;
  QT_INSTALL_QML) echo {str(qt_qml)!r} ;;
  QT_INSTALL_LIBS) echo {str(qt_libs)!r} ;;
esac
""",
        )

        for tool in ("kpackagetool6", "qdbus6", "cmake", "ninja", "g++", "ffmpeg"):
            if tool in omit_bins:
                continue
            _make_exe(stub_bin / tool, "#!/usr/bin/env sh\nexit 0\n")

        if "pkg-config" not in omit_bins:
            _make_exe(
                stub_bin / "pkg-config",
                f"#!/usr/bin/env sh\nexit {'0' if libav_present else '1'}\n",
            )

        _make_exe(stub_bin / "pgrep", "#!/bin/sh\necho 12345\nexit 0\n")

        if pkg_mgr_name and pkg_mgr_name not in omit_bins:
            _make_exe(stub_bin / pkg_mgr_name, "#!/usr/bin/env sh\nexit 0\n")

        return stub_bin

    def _run_install_dep_stage(
        self,
        *,
        os_release_content: str,
        stub_bin: Path,
        home: Path,
        tty_input: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        os_rel = stub_bin.parent / "os-release"
        os_rel.write_text(os_release_content, encoding="utf-8")

        env = {
            "HOME": str(home),
            "PATH": str(stub_bin),
            "XDG_CURRENT_DESKTOP": "KDE",
            "XDG_SESSION_DESKTOP": "KDE",
            "KDE_SESSION_VERSION": "6",
            "ASCII_WALLPAPER_OS_RELEASE": str(os_rel),
            "DBUS_SESSION_BUS_ADDRESS": "",
        }

        if tty_input is None:
            return subprocess.run(
                ["bash", str(INSTALL_SH)],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )

        master_fd, slave_fd = pty.openpty()
        try:
            proc = subprocess.Popen(
                ["bash", str(INSTALL_SH)],
                env=env,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                text=True,
                close_fds=True,
            )
            os.close(slave_fd)
            slave_fd = -1
            os.write(master_fd, tty_input.encode("utf-8"))
            chunks: list[bytes] = []
            while True:
                try:
                    data = os.read(master_fd, 4096)
                except OSError:
                    break
                if not data:
                    break
                chunks.append(data)
            rc = proc.wait(timeout=10)
            output = b"".join(chunks).decode("utf-8", errors="replace")
            return subprocess.CompletedProcess(args=["bash", str(INSTALL_SH)], returncode=rc, stdout=output, stderr=output)
        finally:
            if slave_fd >= 0:
                os.close(slave_fd)
            os.close(master_fd)

    def test_arch_detection_and_pacman_dependency_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            stub_bin = self._create_isolated_toolchain(
                root / "bin",
                omit_bins={"ninja", "g++"},
                pkg_mgr_name="pacman",
            )
            proc = self._run_install_dep_stage(
                os_release_content='ID=arch\nPRETTY_NAME="Arch Linux"\n',
                stub_bin=stub_bin,
                home=home,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("pkg_mgr=pacman", proc.stdout)
            self.assertIn("Non-interactive session refuses automatic package installation", proc.stderr)
            self.assertIn("sudo pacman -S --needed ninja gcc", proc.stderr)

        install_src = INSTALL_SH.read_text(encoding="utf-8")
        start = install_src.index("map_dep_packages() {")
        end = install_src.index("\ncollect_missing_deps() {", start)
        func_def = install_src[start:end]
        arch_matrix = {
            "cmake": "cmake",
            "ninja": "ninja",
            "g++": "gcc",
            "pkg-config": "pkgconf",
            "ffmpeg": "ffmpeg",
            "libav": "ffmpeg",
            "python3": "python",
            "kpackagetool6": "kpackage",
            "qdbus6": "qt6-tools",
            "qt6-base": "qt6-base",
            "qt6-declarative": "qt6-declarative",
            "qt6-shadertools": "qt6-shadertools",
            "qsb": "qt6-shadertools",
            "qtmultimedia": "qt6-multimedia qt6-multimedia-ffmpeg",
        }
        for dep, expected in arch_matrix.items():
            with self.subTest(dep=dep):
                out = subprocess.check_output(
                    ["bash", "-c", f"DISTRO_FAMILY=arch\n{func_def}\nmap_dep_packages {dep}"],
                    text=True,
                )
                self.assertEqual(out.strip(), expected)

    def test_has_qt6_cmake_pkg_requires_config_file(self) -> None:
        install_src = INSTALL_SH.read_text(encoding="utf-8")
        start = install_src.index("has_qt6_cmake_pkg() {")
        end = install_src.index("\nmap_dep_packages() {", start)
        func_def = install_src[start:end]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stub_bin = root / "bin"
            stub_bin.mkdir()
            qt_libs = root / "qt6_libs"
            _make_exe(
                stub_bin / "qtpaths6",
                f"#!/bin/sh\necho {str(qt_libs)!r}\n",
            )
            env = {"PATH": f"{stub_bin}:/usr/bin:/bin"}

            def probe(comp_name: str) -> int:
                proc = subprocess.run(
                    ["bash", "-c", f"{func_def}\nhas_qt6_cmake_pkg {comp_name}"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                return proc.returncode

            self.assertNotEqual(probe("Qt6TestIsolated"), 0)

            pkg_dir = qt_libs / "cmake" / "Qt6TestIsolated"
            pkg_dir.mkdir(parents=True)
            self.assertNotEqual(probe("Qt6TestIsolated"), 0)

            (pkg_dir / "Qt6TestIsolatedConfig.cmake").write_text("# config\n", encoding="utf-8")
            self.assertEqual(probe("Qt6TestIsolated"), 0)

    def test_individual_missing_qt6_component_detection(self) -> None:
        install_src = INSTALL_SH.read_text(encoding="utf-8")
        start = install_src.index("collect_missing_deps() {")
        end = install_src.index("\nQSB_BIN=\"\"", start)
        collect_def = install_src[start:end]

        script = f"""
set -euo pipefail
{collect_def}
find_qsb_bin() {{ echo /usr/bin/qsb; }}
has_qtmultimedia_qml() {{ return 0; }}
has_qt6_cmake_pkg() {{
    case "$1" in
        Qt6Quick|Qt6ShaderTools) return 1 ;;
        *) return 0 ;;
    esac
}}
MISSING_DEPS=()
collect_missing_deps
printf '%s\\n' "${{MISSING_DEPS[*]}}"
"""
        out = subprocess.check_output(["bash", "-c", script], text=True).strip()
        tokens = out.split()
        self.assertIn("qt6-declarative", tokens)
        self.assertIn("qt6-shadertools", tokens)
        self.assertNotIn("qt6-base", tokens)

    def test_non_arch_distros_rejected_cleanly(self) -> None:
        non_arch = (
            ("ubuntu", 'ID=ubuntu\nID_LIKE=debian\nPRETTY_NAME="Ubuntu 24.04"\n'),
            ("debian", 'ID=debian\nPRETTY_NAME="Debian 12"\n'),
            ("fedora", 'ID=fedora\nPRETTY_NAME="Fedora 41"\n'),
            ("opensuse", 'ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\nPRETTY_NAME="openSUSE Tumbleweed"\n'),
            ("endeavouros", 'ID=endeavouros\nID_LIKE=arch\nPRETTY_NAME="EndeavourOS"\n'),
            ("gentoo", 'ID=gentoo\nPRETTY_NAME="Gentoo"\n'),
        )
        for label, os_rel in non_arch:
            with self.subTest(distro=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                home = root / "home"
                home.mkdir()
                stub_bin = self._create_isolated_toolchain(root / "bin")
                proc = self._run_install_dep_stage(
                    os_release_content=os_rel,
                    stub_bin=stub_bin,
                    home=home,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("This release supports Arch Linux only", proc.stderr)

    def test_pacman_unavailable_reports_manual_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            stub_bin = self._create_isolated_toolchain(
                root / "bin",
                omit_bins={"ffmpeg", "pacman"},
                pkg_mgr_name=None,
                libav_present=False,
            )
            proc = self._run_install_dep_stage(
                os_release_content='ID=arch\nPRETTY_NAME="Arch Linux"\n',
                stub_bin=stub_bin,
                home=home,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Package manager 'pacman' is unavailable", proc.stderr)
            self.assertIn("ffmpeg", proc.stderr)

    def test_interactive_pacman_approval_declined_and_approved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            sudo_log = root / "sudo.log"
            stub_bin = self._create_isolated_toolchain(
                root / "bin",
                omit_bins={"ninja"},
                pkg_mgr_name="pacman",
            )
            _make_exe(
                stub_bin / "sudo",
                f"#!/usr/bin/env sh\necho \"$*\" >> {str(sudo_log)!r}\nexit 0\n",
            )
            proc = self._run_install_dep_stage(
                os_release_content='ID=arch\nPRETTY_NAME="Arch Linux"\n',
                stub_bin=stub_bin,
                home=home,
                tty_input="n\n",
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Package installation declined", proc.stderr)
            self.assertFalse(sudo_log.exists())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            sudo_log = root / "sudo.log"
            stub_bin = self._create_isolated_toolchain(
                root / "bin",
                omit_bins={"ninja"},
                pkg_mgr_name="pacman",
            )
            _make_exe(
                stub_bin / "sudo",
                f"""#!/usr/bin/env python3
import pathlib, sys
log = pathlib.Path({str(sudo_log)!r})
with log.open("a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
if "-S" in sys.argv:
    p = pathlib.Path({str(stub_bin / 'ninja')!r})
    p.write_text("#!/usr/bin/env sh\\nexit 0\\n", encoding="utf-8")
    p.chmod(0o755)
sys.exit(0)
""",
            )
            _make_exe(stub_bin / "cmake", "#!/usr/bin/env sh\necho 'stop_after_dep_check' >&2\nexit 42\n")

            proc = self._run_install_dep_stage(
                os_release_content='ID=arch\nPRETTY_NAME="Arch Linux"\n',
                stub_bin=stub_bin,
                home=home,
                tty_input="y\n",
            )
            self.assertEqual(proc.returncode, 42, proc.stdout)
            self.assertIn("[1/7] System and dependency checks complete.", proc.stdout)
            logged = sudo_log.read_text(encoding="utf-8")
            self.assertIn("pacman -S --needed ninja", logged)


if __name__ == "__main__":
    unittest.main()
