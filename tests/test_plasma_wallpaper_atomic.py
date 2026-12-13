"""Regression tests for safe atomic writes in plasma-wallpaper.py."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "plasma-wallpaper.py"
SPEC = importlib.util.spec_from_file_location("plasma_wallpaper", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
plasma = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plasma)


class TestPlasmaAtomicWrites(unittest.TestCase):
    def test_shared_config_writer_does_not_follow_predictable_temp_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "config.json"
            predictable_tmp = config.with_suffix(".tmp")
            outside_target = root / "outside-target.txt"
            outside_target.write_text("must remain unchanged", encoding="utf-8")
            predictable_tmp.symlink_to(outside_target)

            with mock.patch.object(plasma, "DEFAULT_CONFIG_FILE", config):
                plasma.sync_shared_config({"Brightness": 0.25})

            self.assertEqual(
                outside_target.read_text(encoding="utf-8"),
                "must remain unchanged",
            )
            self.assertTrue(predictable_tmp.is_symlink())
            self.assertEqual(
                json.loads(config.read_text(encoding="utf-8")),
                {"Brightness": 0.25},
            )

    def test_backup_writer_does_not_follow_predictable_temp_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state_file = root / "previous-wallpaper.json"
            predictable_tmp = state_file.with_suffix(".tmp")
            outside_target = root / "outside-target.txt"
            outside_target.write_text("must remain unchanged", encoding="utf-8")
            predictable_tmp.symlink_to(outside_target)

            desktops = [{
                "id": 213,
                "screen": 0,
                "wallpaperPlugin": "org.kde.image",
                "general": {"Image": "/home/test/Pictures/wallpaper.png"},
            }]

            with (
                mock.patch.object(plasma, "query_live_desktops", return_value=desktops),
                mock.patch.object(plasma, "parse_applets_wallpaper_sections", return_value={}),
            ):
                result = plasma.cmd_backup(Namespace(state_file=str(state_file)))

            self.assertEqual(result, 0)
            self.assertEqual(
                outside_target.read_text(encoding="utf-8"),
                "must remain unchanged",
            )
            self.assertTrue(predictable_tmp.is_symlink())

            saved = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["version"], 1)
            self.assertEqual(saved["desktops"][0]["wallpaperPlugin"], "org.kde.image")
            self.assertEqual(
                saved["desktops"][0]["groups"]["General"]["Image"],
                "/home/test/Pictures/wallpaper.png",
            )


if __name__ == "__main__":
    unittest.main()
