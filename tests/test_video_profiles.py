import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import video_profiles  # noqa: E402


def _make_mp4(path: Path, color: str, size: str = "320x180") -> None:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={size}:d=1:r=10",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed to generate {path}: {proc.stderr}")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe required")
class TestVideoProfiles(unittest.TestCase):
    def test_auto_profiles_differ_for_dark_and_bright_videos_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "video-profiles.json"
            dark_mp4 = root / "dark.mp4"
            bright_mp4 = root / "bright.mp4"
            _make_mp4(dark_mp4, "#101218")
            _make_mp4(bright_mp4, "#e6ecf2")

            p_dark = video_profiles.get_or_create_profile(str(dark_mp4), store_path=store)
            p_bright = video_profiles.get_or_create_profile(str(bright_mp4), store_path=store)

            self.assertTrue(p_dark["valid"], p_dark["error"])
            self.assertTrue(p_bright["valid"], p_bright["error"])
            self.assertEqual(p_dark["mode"], "auto")
            self.assertEqual(p_bright["mode"], "auto")
            self.assertNotEqual(p_dark["hash"], p_bright["hash"])

            # Dark video should receive a higher brightness lift and lower gamma than bright video
            self.assertGreater(p_dark["autoProfile"]["Brightness"], p_bright["autoProfile"]["Brightness"])
            self.assertLess(p_dark["autoProfile"]["Gamma"], p_bright["autoProfile"]["Gamma"])
            self.assertGreater(p_dark["autoProfile"]["Density"], p_bright["autoProfile"]["Density"])

            # Cached load must reuse stored auto profile without re-running ffmpeg
            with mock.patch.object(video_profiles, "analyze_video", side_effect=AssertionError("should use cache")):
                p_dark_cached = video_profiles.get_or_create_profile(str(dark_mp4), store_path=store)
            self.assertEqual(p_dark_cached["autoProfile"], p_dark["autoProfile"])

    def test_independent_manual_profiles_switching_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "video-profiles.json"
            vid_a = root / "wallpaper_a.mp4"
            vid_b = root / "wallpaper_b.mp4"
            _make_mp4(vid_a, "#182030")
            _make_mp4(vid_b, "#b06030")

            # Generate auto profiles
            auto_a = video_profiles.get_or_create_profile(str(vid_a), store_path=store)
            auto_b = video_profiles.get_or_create_profile(str(vid_b), store_path=store)
            self.assertEqual(auto_a["mode"], "auto")
            self.assertEqual(auto_b["mode"], "auto")

            # Save manual edits for A only
            saved_a = video_profiles.save_manual_profile(
                str(vid_a),
                {"Brightness": 0.35, "Contrast": 1.85, "CharSize": 12},
                store_path=store,
            )
            self.assertEqual(saved_a["mode"], "custom")
            self.assertAlmostEqual(saved_a["activeProfile"]["Brightness"], 0.35)
            self.assertAlmostEqual(saved_a["activeProfile"]["Contrast"], 1.85)
            self.assertEqual(saved_a["activeProfile"]["CharSize"], 12)

            # Switch to B -> must NOT inherit A's manual edits
            loaded_b = video_profiles.get_or_create_profile(str(vid_b), store_path=store)
            self.assertEqual(loaded_b["mode"], "auto")
            self.assertEqual(loaded_b["activeProfile"], auto_b["autoProfile"])
            self.assertNotAlmostEqual(loaded_b["activeProfile"]["Brightness"], 0.35)

            # Switch back to A -> restores A's saved manual settings
            reloaded_a = video_profiles.get_or_create_profile(str(vid_a), store_path=store)
            self.assertEqual(reloaded_a["mode"], "custom")
            self.assertAlmostEqual(reloaded_a["activeProfile"]["Brightness"], 0.35)
            self.assertAlmostEqual(reloaded_a["activeProfile"]["Contrast"], 1.85)

            # Save manual edit on B, then reset A -> B's manual profile remains intact
            video_profiles.save_manual_profile(str(vid_b), {"Gamma": 1.9}, store_path=store)
            reset_a = video_profiles.reset_to_auto(str(vid_a), store_path=store)
            self.assertEqual(reset_a["mode"], "auto")
            self.assertEqual(reset_a["activeProfile"], auto_a["autoProfile"])
            self.assertIsNone(reset_a["manualProfile"])

            still_b = video_profiles.get_or_create_profile(str(vid_b), store_path=store)
            self.assertEqual(still_b["mode"], "custom")
            self.assertAlmostEqual(still_b["activeProfile"]["Gamma"], 1.9)

    def test_content_hash_identity_across_rename_and_content_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "video-profiles.json"
            orig = root / "original name.mp4"
            moved = root / "subdir with spaces" / "renamed #1.mp4"
            moved.parent.mkdir(parents=True, exist_ok=True)
            _make_mp4(orig, "#204080")

            video_profiles.save_manual_profile(str(orig), {"Contrast": 2.1}, store_path=store)
            orig_hash = video_profiles.compute_video_hash(orig)

            # Rename/move preserves identity and manual profile
            shutil.move(str(orig), str(moved))
            after_move = video_profiles.get_or_create_profile(str(moved), store_path=store)
            self.assertEqual(after_move["hash"], orig_hash)
            self.assertEqual(after_move["mode"], "custom")
            self.assertAlmostEqual(after_move["activeProfile"]["Contrast"], 2.1)

            # Replace file content at same path -> new hash, fresh auto profile
            _make_mp4(moved, "#d8c040")
            after_replace = video_profiles.get_or_create_profile(str(moved), store_path=store)
            self.assertNotEqual(after_replace["hash"], orig_hash)
            self.assertEqual(after_replace["mode"], "auto")

    def test_corrupted_store_and_symlink_safety_and_analysis_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "video-profiles.json"
            vid = root / "clip.mp4"
            _make_mp4(vid, "#505050")

            # Corrupted store recovers cleanly
            store.write_text("{broken-json", encoding="utf-8")
            prof = video_profiles.get_or_create_profile(str(vid), store_path=store)
            self.assertTrue(prof["valid"])
            self.assertEqual(prof["mode"], "auto")

            # Symlinked store is refused for writes
            outside = root / "outside.json"
            outside.write_text('{"keep": true}\n', encoding="utf-8")
            sym_store = root / "sym-profiles.json"
            sym_store.symlink_to(outside)
            with self.assertRaises(RuntimeError):
                video_profiles.save_manual_profile(str(vid), {"Brightness": 0.2}, store_path=sym_store)
            self.assertEqual(outside.read_text(encoding="utf-8"), '{"keep": true}\n')

            # Analysis failure falls back safely to defaults without crashing
            fresh_store = root / "fallback-store.json"
            with mock.patch.object(video_profiles, "_probe_video_meta", side_effect=RuntimeError("probe boom")):
                fb = video_profiles.get_or_create_profile(str(vid), store_path=fresh_store)
            self.assertTrue(fb["valid"])
            self.assertEqual(fb["activeProfile"], video_profiles.DEFAULT_VISUAL_PROFILE)
            self.assertIn("probe boom", fb["error"])

    def test_cli_json_interface_and_existing_config_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "video-profiles.json"
            config_json = root / "config.json"
            config_json.write_text('{"VideoPath": "/tmp/a.mp4", "FontFamily": "Hack"}\n', encoding="utf-8")
            vid = root / "cli_test.mp4"
            _make_mp4(vid, "#336699")

            out_load = subprocess.check_output(
                [sys.executable, str(SCRIPTS_DIR / "video_profiles.py"), "--store", str(store), "load", str(vid)],
                text=True,
            )
            parsed = json.loads(out_load)
            self.assertTrue(parsed["valid"])
            self.assertEqual(parsed["mode"], "auto")

            out_save = subprocess.check_output(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "video_profiles.py"),
                    "--store",
                    str(store),
                    "save-manual",
                    str(vid),
                    "--settings-json",
                    json.dumps({"Brightness": -0.15}),
                ],
                text=True,
            )
            parsed_save = json.loads(out_save)
            self.assertEqual(parsed_save["mode"], "custom")
            self.assertAlmostEqual(parsed_save["activeProfile"]["Brightness"], -0.15)

            # Separate profile store never touches config.json
            self.assertEqual(
                config_json.read_text(encoding="utf-8"),
                '{"VideoPath": "/tmp/a.mp4", "FontFamily": "Hack"}\n',
            )


if __name__ == "__main__":
    unittest.main()
