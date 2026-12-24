import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from compare import fixed, reviewed
from retry import correction
from three import SIDES


class Protocol(unittest.TestCase):
    def test_same_workloads_balanced(self):
        jobs = fixed(["source", "target"], 6)
        self.assertEqual(len(jobs), 270)
        for task in {j[0] for j in jobs}:
            calls = [j for j in jobs if j[0] == task]
            for i in range(3):
                for side in SIDES[:3]:
                    self.assertEqual(sum(j[1] == side for j in calls[i::3]), 2)
            self.assertEqual(
                next(j[3] for j in calls if j[1] == "Previous"),
                next(j[3] for j in calls if j[1] == "Studio"),
            )

    def test_review_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "sample.jsonl"
            p.write_text(
                json.dumps(
                    {
                        "side": "Previous",
                        "task": "keys",
                        "seed": 41,
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "execute",
                                        "arguments": {"blend_file": "example.blend"},
                                    }
                                }
                            ]
                        },
                    }
                )
            )
            with self.assertRaises(ValueError):
                reviewed(p, None)
            self.assertIsNone(reviewed(p, hashlib.sha256(p.read_bytes()).hexdigest())[0][3])

    def test_retry_only_reports_failures_and_evidence(self):
        row = {
            "checks": {"dimensions": False, "count": True},
            "state": {"objects": ["Cube"]},
            "error": "sample",
            "feedback": {"references": []},
        }
        original = {
            "message": {"role": "assistant", "tool_calls": [{"function": {"name": "execute"}}]}
        }
        history = correction(row, original)
        self.assertEqual(json.loads(history[1]["content"])["failed_checks"], ["dimensions"])
        self.assertIn("reset", history[-1]["content"])
