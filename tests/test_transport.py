import base64
import io
import sys
import unittest
from collections import Counter
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from image_transport import MODES, SOURCES, block, schedule, source


class TransportTest(unittest.TestCase):
    def test_each_condition_has_distinct_prompt(self):
        from image_transport import DISPLAY_PROMPT, PROMPT

        self.assertNotEqual(PROMPT, DISPLAY_PROMPT)
        self.assertIn("TEXT", DISPLAY_PROMPT)

    def test_counterbalance(self):
        sessions = list(schedule())
        self.assertEqual(len(set(sessions)), 18)
        for label in SOURCES:
            modes = [mode for subject, mode, n in sessions if subject == label]
            for i in range(3):
                self.assertEqual(Counter(modes[i::3]), Counter(MODES))

    def test_image_bytes(self):
        for label in SOURCES:
            raw = source(label)
            self.assertEqual(base64.b64decode(block(label, "text").text), raw)
            self.assertEqual(base64.b64decode(block(label, "native").data), raw)
            with (
                Image.open(io.BytesIO(raw)) as b,
                Image.open(Path(__file__).parents[1] / "docs" / (label + ".png")) as a,
            ):
                self.assertEqual(a.tobytes(), b.tobytes())
            compressed = base64.b64decode(block(label, "preview").data)
            self.assertLessEqual(len(compressed), 400000)
            with Image.open(io.BytesIO(compressed)) as frame:
                self.assertLessEqual(max(frame.size), 640)
