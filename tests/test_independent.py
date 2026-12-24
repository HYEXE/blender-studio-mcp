import json
import sys
import tempfile
import unittest
from pathlib import Path

from blender_studio_mcp.production import produce, reuse_prefix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from independent_results import elapsed_union, failed, read


class UsageTests(unittest.TestCase):
    def test_semantic_error(self):
        self.assertTrue(
            failed({"status": "completed", "result": {"structured_content": {"status": "error"}}})
        )
        self.assertTrue(failed({"status": "failed", "error": None}))
        self.assertFalse(
            failed(
                {
                    "status": "completed",
                    "result": {"structured_content": {"result": {"status": "error"}}},
                }
            )
        )

    def test_timing_union(self):
        self.assertEqual(elapsed_union([(7, 10), (1, 2), (2, 4), (8, 9), (1, 3)]), 6)
        with self.assertRaises(ValueError):
            elapsed_union([(3, 2)])

    def test_no_double_count_or_estimates(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            counts = {
                "input_tokens": 150,
                "output_tokens": 40,
                "cached_input_tokens": 90,
                "reasoning_output_tokens": 16,
            }
            (folder / "metrics.json").write_text(
                json.dumps(
                    {
                        "usage": counts,
                        "exit": 0,
                        "model": "test",
                        "side": "Lab",
                        "effort": "high",
                        "prompt_sha256": "test",
                        "thread": "test",
                        "elapsed_s": 8,
                    }
                )
            )
            (folder / "quality.json").write_text('{"points":0,"pass":false}')
            m = {
                "type": "mcp_tool_call",
                "id": "a",
                "server": "blender",
                "tool": "observe",
                "status": "completed",
            }
            events = [
                {"type": "item.started", "item": m},
                {"type": "item.completed", "item": m},
                {"type": "turn.completed", "usage": counts},
            ]
            path = folder / "events.jsonl"
            path.write_text(
                "\n".join(json.dumps({"seconds": i, "event": e}) for i, e in enumerate(events))
            )
            row = read(folder)["summary"]
            self.assertEqual((row["total"], row["uncached_input"]), (190, 60))
            path.write_text("")
            with self.assertRaises(ValueError):
                read(folder)


class BranchTests(unittest.IsolatedAsyncioTestCase):
    async def test_copy_only_clean_prefix(self):
        import ast

        async def save(code):
            if code.startswith("result=studio.assembly.checkpoint"):
                Path(ast.parse(code).body[0].value.args[0].value).write_bytes(b"fixture")
            return {}

        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "original", Path(tmp) / "copy"
            plan = {"mesh": "box", "rig": "arm", "motion": "move"}
            await produce(save, plan, a)
            self.assertIsNone(reuse_prefix(dict(plan, mesh="new"), a, b))
            info = reuse_prefix(dict(plan, motion="new"), a, b)
            self.assertEqual(info["reused"], 2)
            self.assertEqual(info["label"], "rig")
            self.assertFalse((b / "motion.blend").exists())
            self.assertTrue((a / "motion.blend").exists())
            with self.assertRaises(FileExistsError):
                reuse_prefix(plan, a, b)
            (a / "mesh.blend").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                reuse_prefix(plan, a, Path(tmp) / "third")
