import sys
import unittest
from pathlib import Path

from blender_studio_mcp.production import guidance

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from photo_results import VERSIONS, mentions, summarize


class PhotoContract(unittest.TestCase):
    def test_mentions(self):
        self.assertEqual(
            mentions("P = studio.photo\nP.stills(path)\nstudio.photo.ring()\nother.mesh()"),
            {"stills", "ring"},
        )
        self.assertFalse(mentions("P.audit(x)"))

    def test_production_discovery(self):
        names = {
            f"photo.{name}"
            for name in ("ring", "lens", "finish", "rig", "audit", "capture", "stills")
        }
        for query in ("photo", "studio.photo.*", "제품 사진", "실사", "plan"):
            hits = guidance(query, "asset")["hits"]
            self.assertTrue(names <= {entry["name"] for entry in hits})
        self.assertEqual(guidance("photo.stills", "asset")["hits"][0]["name"], "photo.stills")
        self.assertIn(
            "delivery.bundle", {entry["name"] for entry in guidance("plan", "asset")["hits"]}
        )

    def setUp(self):
        self.records = []
        for arm in VERSIONS:
            for trial in (1, 2, 3):
                row = {
                    "arm": arm,
                    "trial": trial,
                    "success": trial != 3,
                    "total": 100,
                    "input_tokens": 80,
                    "cached_input_tokens": 60,
                    "output_tokens": 20,
                    "reasoning_output_tokens": 5,
                    "uncached_plus_output": 40,
                    "seconds": trial,
                    "mcp_seconds": 0.5,
                    "calls": 2,
                    "errors": 0,
                    "checks": 15 if trial != 3 else 14,
                }
                self.records.append(
                    {"session_hash": arm + str(trial), "setup": {"cli": "same"}, "summary": row}
                )

    def test_failure_is_counted_and_missing_tokens_are_unknown(self):
        self.records[0]["summary"]["total"] = None
        stats = summarize(self.records)
        self.assertEqual(stats["Lab"]["usage_count"], 2)
        self.assertIsNone(stats["Lab"]["total"]["sum"])
        self.assertEqual(stats["RC2"]["total"]["sum"], 300)
        self.assertEqual(stats["RC3"]["passes"], 2)
        self.assertEqual(stats["RC3"]["seconds"]["mean"], 2)

    def test_duplicate_and_missing_sessions_rejected(self):
        with self.assertRaises(ValueError):
            summarize(self.records[:-1])
        self.records[-1]["session_hash"] = self.records[0]["session_hash"]
        with self.assertRaises(ValueError):
            summarize(self.records)
