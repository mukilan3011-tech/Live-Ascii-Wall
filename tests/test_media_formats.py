import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
BUILD_HOST_BIN = REPO_ROOT / "build" / "ascii-wallpaper-host"
BUILD_RENDER_CHECK = REPO_ROOT / "build" / "ascii-render-check"


def _available_ffmpeg_encoders() -> set[str]:
    if not shutil.which("ffmpeg"):
        return set()
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return set()
    encoders: set[str] = set()
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            encoders.add(parts[1])
        elif len(parts) >= 2 and parts[0].startswith("A"):
            encoders.add(parts[1])
    return encoders


FFMPEG_ENCODERS = _available_ffmpeg_encoders()


def _generate_video(
    out_path: Path,
    codec: str,
    *,
    color: str = "blue",
    duration: str = "1.5",
    size: str = "320x180",
    with_audio: bool = False,
    fmt: str | None = None,
    extra_args: list[str] | None = None,
) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={size}:d={duration}:r=15",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"])
    cmd.extend(["-c:v", codec])
    if codec in {"libx264", "libx265", "libaom-av1", "libsvtav1", "libvpx", "libvpx-vp9", "mpeg4", "mpeg2video"}:
        cmd.extend(["-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-shortest"])
    if extra_args:
        cmd.extend(extra_args)
    if fmt:
        cmd.extend(["-f", fmt])
    cmd.append(str(out_path))
    subprocess.run(cmd, check=True, capture_output=True)


def _probe_via_render_check(path: Path) -> tuple[int, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        home_dir = Path(tmp) / "home"
        cache_dir = home_dir / ".cache" / "ascii-wallpaper"
        cache_dir.mkdir(parents=True, exist_ok=True)
        env = {
            **os.environ,
            "HOME": str(home_dir),
            "XDG_CACHE_HOME": str(home_dir / ".cache"),
            "QT_QPA_PLATFORM": "offscreen",
            "LIBGL_ALWAYS_SOFTWARE": "1",
        }
        proc = subprocess.run(
            [str(BUILD_RENDER_CHECK), "--probe-json", str(path)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        data = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
        return proc.returncode, data


@unittest.skipUnless(
    BUILD_RENDER_CHECK.is_file() and bool(shutil.which("ffmpeg")),
    "Built ascii-render-check and ffmpeg required for FFmpeg media probing tests",
)
class TestFFmpegMediaProbing(unittest.TestCase):
    """Section A: FFmpeg media probing tests (container, codec, metadata, edge cases)."""

    def test_containers_and_codecs_probed_accurately(self) -> None:
        cases = [
            ("h264.mp4", "libx264", "h264", "mov,mp4", None, []),
            ("h264.mkv", "libx264", "h264", "matroska", None, []),
            ("vp9.webm", "libvpx-vp9", "vp9", "webm", None, []),
            ("vp8.webm", "libvpx", "vp8", "webm", None, []),
            ("avi_mpeg4.avi", "mpeg4", "mpeg4", "avi", None, []),
            ("mpegts.ts", "libx264", "h264", "mpegts", None, []),
            ("quicktime.mov", "libx264", "h264", "mov", None, []),
            ("m4v_clip.m4v", "libx264", "h264", "mp4", None, []),
        ]
        if "libx265" in FFMPEG_ENCODERS:
            cases.append(("hevc.mkv", "libx265", "hevc", "matroska", None, []))
        if "libsvtav1" in FFMPEG_ENCODERS:
            cases.append(("av1.mkv", "libsvtav1", "av1", "matroska", None, []))
        elif "libaom-av1" in FFMPEG_ENCODERS:
            cases.append(("av1.mkv", "libaom-av1", "av1", "matroska", None, ["-cpu-used", "8"]))
        if "mpeg2video" in FFMPEG_ENCODERS:
            cases.append(("mpeg2.mpg", "mpeg2video", "mpeg2video", "mpeg", None, []))
        if "wmv2" in FFMPEG_ENCODERS:
            cases.append(("wmv_clip.wmv", "wmv2", "wmv2", "asf", None, []))
        if "flv" in FFMPEG_ENCODERS:
            cases.append(("flv_clip.flv", "flv", "flv1", "flv", None, []))
        if "libtheora" in FFMPEG_ENCODERS:
            cases.append(("ogv_clip.ogv", "libtheora", "theora", "ogg", None, []))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for fname, encoder, expected_codec, expected_container, fmt, extra in cases:
                with self.subTest(file=fname, encoder=encoder):
                    p = root / fname
                    _generate_video(p, encoder, with_audio=False, fmt=fmt, extra_args=extra)
                    rc, info = _probe_via_render_check(p)
                    self.assertEqual(rc, 0, f"{fname} failed: {info}")
                    self.assertTrue(info["valid"])
                    self.assertEqual(info["width"], 320)
                    self.assertEqual(info["height"], 180)
                    self.assertEqual(info["codec"], expected_codec)
                    self.assertIn(expected_container, info["container"])
                    self.assertTrue(info["ffmpegDecoderAvailable"])
                    self.assertEqual(info["validationBackend"], "ffmpeg")
                    self.assertGreater(info["fps"], 0.0)
                    self.assertGreater(info["durationMs"], 0)
                    self.assertFalse(info["hasAudio"])

    def test_renamed_extensionless_and_unicode_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            renamed = root / "actually_mkv.ogg"
            _generate_video(renamed, "libx264", fmt="matroska")
            rc1, info1 = _probe_via_render_check(renamed)
            self.assertEqual(rc1, 0, info1)
            self.assertTrue(info1["valid"])
            self.assertIn("matroska", info1["container"])

            no_ext = root / "extensionless_video"
            _generate_video(no_ext, "libx264", fmt="mp4")
            rc2, info2 = _probe_via_render_check(no_ext)
            self.assertEqual(rc2, 0, info2)
            self.assertTrue(info2["valid"])

            unicode_path = root / "壁纸 video #1 [test] (100%).mkv"
            _generate_video(unicode_path, "libx264")
            rc3, info3 = _probe_via_render_check(unicode_path)
            self.assertEqual(rc3, 0, info3)
            self.assertTrue(info3["valid"])
            self.assertEqual(info3["fileName"], unicode_path.name)

    def test_rejects_invalid_corrupt_audio_only_static_image_and_cover_art_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            empty = root / "empty.mp4"
            empty.write_bytes(b"")
            rc, info = _probe_via_render_check(empty)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            corrupt = root / "corrupt.mkv"
            corrupt.write_bytes(b"\x1a\x45\xdf\xa3corrupted-truncated-bytes")
            rc, info = _probe_via_render_check(corrupt)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            text_disguised = root / "fake.mp4"
            text_disguised.write_text("not a video", encoding="utf-8")
            rc, info = _probe_via_render_check(text_disguised)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            static_png = root / "still.png"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=160x90:d=0.1", "-vframes", "1", str(static_png)],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(static_png)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            static_bmp = root / "still.bmp"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=160x90:d=0.1", "-vframes", "1", str(static_bmp)],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(static_bmp)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            static_gif = root / "static.gif"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=green:s=160x90:d=0.1", "-vframes", "1", str(static_gif)],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(static_gif)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            # Animated GIF is intentionally supported as looping animated media
            anim_gif = root / "animated.gif"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=1.5", str(anim_gif)],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(anim_gif)
            self.assertEqual(rc, 0, info)
            self.assertTrue(info["valid"])
            self.assertEqual(info["codec"], "gif")

            audio_only = root / "audio_only.m4a"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0", str(audio_only)],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(audio_only)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            # Audio file with attached cover art must be rejected
            audio_cover = root / "audio_with_cover.mp3"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0",
                    "-i", str(static_png),
                    "-map", "0:a", "-map", "1:v",
                    "-c:v", "copy", "-disposition:v:0", "attached_pic",
                    str(audio_cover),
                ],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(audio_cover)
            self.assertNotEqual(rc, 0)
            self.assertFalse(info["valid"])

            # Video file WITH attached cover art must still succeed by selecting real video stream
            video_with_cover = root / "video_with_cover.mp4"
            raw_vid = root / "raw.mp4"
            _generate_video(raw_vid, "libx264")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-i", str(raw_vid),
                    "-i", str(static_png),
                    "-map", "0:v", "-map", "1:v",
                    "-c", "copy", "-disposition:v:1", "attached_pic",
                    str(video_with_cover),
                ],
                check=True,
                capture_output=True,
            )
            rc, info = _probe_via_render_check(video_with_cover)
            self.assertEqual(rc, 0, info)
            self.assertTrue(info["valid"])
            self.assertTrue(info["hasAttachedCoverArt"])

    def test_python_cli_validate_video_file_handles_extensionless_and_cover_art(self) -> None:
        spec = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPTS_DIR / "plasma-wallpaper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            no_ext = root / "no_ext_webm"
            _generate_video(no_ext, "libvpx-vp9", fmt="webm")
            self.assertEqual(mod.validate_video_file(str(no_ext)), str(no_ext.resolve()))

            static_png = root / "still.png"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=160x90:d=0.1", "-vframes", "1", str(static_png)],
                check=True,
                capture_output=True,
            )
            with self.assertRaises(RuntimeError):
                mod.validate_video_file(str(static_png))


@unittest.skipUnless(
    BUILD_HOST_BIN.is_file()
    and bool(shutil.which("ffmpeg"))
    and bool(shutil.which("dbus-run-session"))
    and bool(shutil.which("qdbus6")),
    "Built host, ffmpeg, dbus-run-session, and qdbus6 required for Qt Multimedia playback tests",
)
class TestQtMultimediaPlayback(unittest.TestCase):
    """Section B: Actual Qt Multimedia MediaPlayer playback integration tests."""

    def _verify_host_plays_video(self, video_path: Path) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home_dir = root / "home"
            cfg_dir = home_dir / ".config" / "ascii-wallpaper"
            data_dir = home_dir / ".local" / "share" / "ascii-wallpaper"
            state_dir = home_dir / ".local" / "state" / "ascii-wallpaper"
            cache_dir = home_dir / ".cache" / "ascii-wallpaper"
            runtime_dir = root / "runtime"
            for d in (cfg_dir, data_dir, state_dir, cache_dir, runtime_dir):
                d.mkdir(parents=True, exist_ok=True)
            runtime_dir.chmod(0o700)

            (cfg_dir / "config.json").write_text(json.dumps({"VideoPath": str(video_path)}), encoding="utf-8")

            driver = root / "driver.py"
            driver.write_text(
                f"""import json, os, subprocess, sys, threading, time
env = os.environ.copy()
host = subprocess.Popen(
    [{str(BUILD_HOST_BIN)!r}, "--backend", "window"],
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)
stdout_lines, stderr_lines = [], []
io_lock = threading.Lock()
def _drain(stream, bucket):
    for line in stream:
        with io_lock:
            bucket.append(line)
t_out = threading.Thread(target=_drain, args=(host.stdout, stdout_lines), daemon=True)
t_err = threading.Thread(target=_drain, args=(host.stderr, stderr_lines), daemon=True)
t_out.start()
t_err.start()

def _qdbus(prop):
    return subprocess.run(
        ["qdbus6", "org.ascii.wallpaper.Control", "/Control", f"org.ascii.wallpaper.Control.{{prop}}"],
        env=env,
        capture_output=True,
        text=True,
    )

try:
    last = {{}}
    for _ in range(100):
        if host.poll() is not None:
            break
        vp = _qdbus("videoPath")
        pl = _qdbus("playing")
        dur = _qdbus("durationMs")
        err = _qdbus("errorText")
        last = {{
            "videoPath": (vp.returncode, vp.stdout.strip()),
            "playing": (pl.returncode, pl.stdout.strip()),
            "durationMs": (dur.returncode, dur.stdout.strip()),
            "errorText": (err.returncode, err.stdout.strip()),
        }}
        dur_val = int(dur.stdout.strip()) if dur.returncode == 0 and dur.stdout.strip().isdigit() else -1
        if (
            vp.returncode == 0
            and {video_path.name!r} in vp.stdout
            and pl.returncode == 0
            and pl.stdout.strip().lower() == "true"
            and dur_val > 0
            and err.returncode == 0
            and err.stdout.strip() == ""
        ):
            sys.exit(0)
        time.sleep(0.1)
    with io_lock:
        err_txt = "".join(stderr_lines)
    raise RuntimeError(f"Qt Multimedia failed to play {video_path.name}: state={{host.poll()}} dbus={{last}}\\n{{err_txt}}")
finally:
    host.terminate()
    try:
        host.wait(timeout=5)
    except subprocess.TimeoutExpired:
        host.kill()
        host.wait()
    t_out.join(timeout=2)
    t_err.join(timeout=2)
""",
                encoding="utf-8",
            )
            env = {
                **os.environ,
                "HOME": str(home_dir),
                "XDG_CONFIG_HOME": str(home_dir / ".config"),
                "XDG_DATA_HOME": str(home_dir / ".local" / "share"),
                "XDG_STATE_HOME": str(home_dir / ".local" / "state"),
                "XDG_CACHE_HOME": str(home_dir / ".cache"),
                "XDG_RUNTIME_DIR": str(runtime_dir),
                "QT_QPA_PLATFORM": "offscreen",
                "LIBGL_ALWAYS_SOFTWARE": "1",
            }
            proc = subprocess.run(
                ["dbus-run-session", "--", sys.executable, str(driver)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_qt_multimedia_plays_diverse_containers_and_codecs(self) -> None:
        cases = [
            ("play_h264.mp4", "libx264", None, []),
            ("play_h264.mkv", "libx264", None, []),
            ("play_vp9.webm", "libvpx-vp9", None, []),
            ("play_vp8.webm", "libvpx", None, []),
            ("play_mpeg4.avi", "mpeg4", None, []),
            ("play_h264.ts", "libx264", None, []),
            ("play_h264.mov", "libx264", None, []),
            ("extensionless_mkv", "libx264", "matroska", []),
            ("壁纸 clip #1.mkv", "libx264", None, []),
        ]
        if "libx265" in FFMPEG_ENCODERS:
            cases.append(("play_hevc.mkv", "libx265", None, []))
        if "libsvtav1" in FFMPEG_ENCODERS:
            cases.append(("play_av1.mkv", "libsvtav1", None, []))
        elif "libaom-av1" in FFMPEG_ENCODERS:
            cases.append(("play_av1.mkv", "libaom-av1", None, ["-cpu-used", "8"]))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for fname, encoder, fmt, extra in cases:
                with self.subTest(file=fname, encoder=encoder):
                    p = root / fname
                    _generate_video(p, encoder, duration="2.0", fmt=fmt, extra_args=extra)
                    self._verify_host_plays_video(p)

            # Animated GIF is intentionally supported and verified via real Qt Multimedia playback
            with self.subTest(file="animated.gif", encoder="gif"):
                anim_gif = root / "animated.gif"
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=2.0", str(anim_gif)],
                    check=True,
                    capture_output=True,
                )
                self._verify_host_plays_video(anim_gif)
