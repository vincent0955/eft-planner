"""Clipboard / folder capture, with the Windows clipboard faked."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from eft_planner import capture  # noqa: E402


class Stop(Exception):
    pass


class Clipboard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_image_on_clipboard_is_saved(self):
        img = Image.new("RGB", (20, 10), "red")
        with mock.patch("PIL.ImageGrab.grabclipboard", return_value=img):
            path, fp = capture.grab_clipboard(self.tmp / "clip.png")
        self.assertTrue(path.exists())
        self.assertTrue(fp)

    def test_file_copied_in_explorer(self):
        f = self.tmp / "shot.png"
        Image.new("RGB", (5, 5)).save(f)
        with mock.patch("PIL.ImageGrab.grabclipboard", return_value=[str(self.tmp / "notes.txt"), str(f)]):
            path, _ = capture.grab_clipboard(self.tmp / "clip.png")
        self.assertEqual(path, f)

    def test_empty_clipboard(self):
        with mock.patch("PIL.ImageGrab.grabclipboard", return_value=None):
            self.assertEqual(capture.grab_clipboard(self.tmp / "clip.png"), (None, None))

    def test_watch_ignores_old_clipboard_and_fires_on_new(self):
        old, new = Image.new("RGB", (4, 4), "blue"), Image.new("RGB", (4, 4), "green")
        clips = iter([old, old, new])
        seen = []

        def on_image(p):
            seen.append(Image.open(p).getpixel((0, 0)))
            raise Stop

        with mock.patch("PIL.ImageGrab.grabclipboard", side_effect=lambda: next(clips)):
            with self.assertRaises(Stop):
                capture.watch(on_image, self.tmp / "clip.png", None, interval=0)
        self.assertEqual(seen, [(0, 128, 0)])  # only the new (green) image

    def test_watch_picks_up_new_game_screenshot(self):
        folder = self.tmp / "Screenshots"
        folder.mkdir()
        Image.new("RGB", (4, 4)).save(folder / "old.png")
        os.utime(folder / "old.png", (time.time() - 100, time.time() - 100))
        calls = {"n": 0}

        def fake_clip():
            calls["n"] += 1
            if calls["n"] == 2:  # while watching, the game saves a new screenshot
                Image.new("RGB", (4, 4)).save(folder / "new.png")
            return None

        def on_image(p):
            self.assertEqual(Path(p).name, "new.png")
            raise Stop

        with mock.patch("PIL.ImageGrab.grabclipboard", side_effect=fake_clip), \
             mock.patch("time.sleep"):
            with self.assertRaises(Stop):
                capture.watch(on_image, self.tmp / "clip.png", folder, interval=0)


if __name__ == "__main__":
    unittest.main()
