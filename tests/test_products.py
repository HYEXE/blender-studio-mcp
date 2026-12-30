import sys
import unittest
from pathlib import Path

from blender_studio_mcp.production import guidance

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from photo_run import BRIEF
from products.adoption import choices
from products_results import split, summary
from products_run import TASKS, VERSIONS, brief


class ProductTests(unittest.TestCase):
    def test_briefs(self):
        self.assertEqual(brief("camera"), BRIEF.read_bytes())
        self.assertEqual(len({brief(t) for t in TASKS}), 5)
        for t in TASKS:
            self.assertIn(b"960", brief(t))
            self.assertIn(b"scene.blend", brief(t))
        with self.assertRaises(ValueError):
            brief("invalid")

    def test_contract(self):
        names = {
            "product.radial",
            "product.stage",
            "product.preflight",
            "product.surface",
            "product.deliver",
        }
        for q in ["product", "studio.product", "plan"]:
            self.assertTrue(names <= {x["name"] for x in guidance(q, "asset")["hits"]})

    def test_interval_partition(self):
        parts = split(
            [
                (1, 3, "inspect_s"),
                (2, 7, "execute_other_s"),
                (4, 5, "preview_s"),
                (5, 6, "full_render_s"),
                (6, 6.5, "save_s"),
            ],
            10,
        )
        self.assertEqual(sum(parts.values()), 10)
        self.assertEqual(parts["non_mcp_s"], 4)
        self.assertEqual(parts["inspect_s"], 1)
        self.assertEqual(parts["execute_other_s"], 2.5)
        with self.assertRaises(ValueError):
            split([(1, 2, "save_s")], 5)

    def test_render_outlives_timeout(self):
        spans = [(1, 5, "execute_other_s"), (4, 8, "full_render_s"), (7, 9, "inspect_s")]
        with self.assertRaises(ValueError):
            split(spans, 10, timeouts=[])
        with self.assertRaises(ValueError):
            split(spans, 10, timeouts=[2])
        parts = split(spans, 10, timeouts=[5])
        self.assertEqual(parts.pop("after_timeout_s"), 2)
        self.assertEqual(parts["full_render_s"], 4)
        self.assertEqual(parts["non_mcp_s"], 2)
        self.assertEqual(sum(parts.values()), 10)

    def test_auto_evidence(self):
        self.assertEqual(choices("P=studio.product\nP.deliver(file,correct=False)"), ["off"])
        self.assertEqual(
            choices("from studio.product import deliver as d\nd(file,correct=True)"), ["on"]
        )
        self.assertEqual(choices("studio.product.deliver(file)"), ["default"])
        self.assertEqual(choices("product.deliver(file,**kw)"), ["dynamic"])
        self.assertEqual(choices("studio.assembly.deliver(*values)"), [])
        self.assertEqual(choices("if True:"), [])

    def test_unmatched(self):
        records = [
            {
                "session_hash": str((a, t, n)),
                "setup": {"cli": "test"},
                "summary": {"task": t, "arm": a, "trial": n},
            }
            for a in VERSIONS
            for t in TASKS
            for n in (1, 2, 3)
        ]
        self.assertEqual(len(records), 45)
        with self.assertRaises(ValueError):
            summary(records[1:])
        records[-1]["session_hash"] = records[0]["session_hash"]
        with self.assertRaises(ValueError):
            summary(records)
