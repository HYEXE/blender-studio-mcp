import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from blender_studio_mcp.catalog import catalog
from blender_studio_mcp.doctor import diagnose
from blender_studio_mcp.production import TASKS, guidance

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from independent import command
from repeated_results import METRICS, summarize


class CandidateTests(unittest.TestCase):
    def test_all_guides_resolve(self):
        names = {e["name"] for e in catalog()}
        for task in TASKS:
            result = guidance("plan", task)
            self.assertTrue(result["plan"])
            hits = [e["name"] for e in result["hits"]]
            self.assertEqual(len(hits), len(set(hits)))
            self.assertTrue(set(hits) <= names)

    def test_exact_and_related_search(self):
        q = guidance("studio.interaction.audit, delivery.bundle", "interaction")
        self.assertEqual([e["name"] for e in q["hits"]], ["interaction.audit", "delivery.bundle"])
        self.assertTrue(all(e["example"] for e in q["hits"]))
        q = guidance("두 캐릭터가 도구를 건네고 저장", "asset")
        self.assertTrue(
            {"interaction.handoff", "delivery.bundle", "delivery.visibility"}
            <= {e["name"] for e in q["hits"]}
        )
        self.assertEqual(guidance("nosuchthing", "model")["hits"], [])

    def test_limits(self):
        r = guidance(",".join(e["name"] for e in catalog()[:16]), "asset")
        self.assertEqual(len(r["hits"]), 12)
        self.assertTrue(r["truncated"])

    def test_frozen_commands(self):
        env = {
            "STUDIO_PREVIOUS": "previous",
            "STUDIO_CANDIDATE": "candidate",
            "BLENDER_PATH": "blender",
            "BLENDER_MCP_PORT": "14555",
        }
        with patch.dict(os.environ, env):
            for side, exe in [("Studio9", "previous"), ("Studio10", "candidate")]:
                cmd = command(side, Path.cwd(), "gpt-6.3-astra", "high", frozen=True)
                self.assertIn(f'mcp_servers.blender.command="{exe}"', cmd)
                self.assertIn("--ephemeral", cmd)
                self.assertIn("--approve-for-me", cmd)
                self.assertNotIn("PYTHONPATH", " ".join(cmd))

    def test_repeat_math(self):
        rows = [
            {
                **dict.fromkeys(METRICS, n),
                "strict": n < 3,
                "scene": True,
                "files": True,
                "glb": n < 3,
            }
            for n in (1, 2, 3)
        ]
        stats = summarize(rows)
        self.assertEqual(stats["strict"], 2)
        self.assertEqual(stats["total"]["sd"], 1)
        self.assertEqual(stats["total"]["sum"], 6)
        with self.assertRaises(ValueError):
            summarize(rows[:1])

    def test_doctor_configuration(self):
        with (
            patch.dict(os.environ, {"STUDIO_PROFILE": "production", "STUDIO_TASK": "typo"}),
            patch("blender_studio_mcp.doctor.version", return_value="local"),
        ):
            info = asyncio.run(diagnose())
            self.assertFalse(info["tests"]["configuration"])
            self.assertNotIn("read_scene", info["tests"])
