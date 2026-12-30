import json
import sys
import tomllib
import unittest
from pathlib import Path

from scripts.check_dist import PROJECT, VERSION, check_license, validate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from cases import CASES, plan
from replay import jobs


class ReleaseTests(unittest.TestCase):
    def test_version_in_lock(self):
        packages = tomllib.loads((ROOT / "uv.lock").read_text())["package"]
        self.assertEqual(
            [p["version"] for p in packages if p["name"] == PROJECT["name"]], [VERSION]
        )

    def test_distribution_license(self):
        metadata = b"License-Expression: GPL-3.0-or-later\nLicense-File: LICENSE\n\n"
        text = (ROOT / "LICENSE").read_bytes()
        self.assertIn(b"END OF TERMS AND CONDITIONS", text)
        check_license(metadata, text)
        for wrong, body in [
            (b"", text),
            (metadata.replace(b"or-later", b"only"), text),
            (metadata, b""),
        ]:
            with self.assertRaises(ValueError):
                check_license(wrong, body)

    def test_foreign_payloads_excluded(self):
        for file in [
            "../note.md",
            "docs/asset.glb",
            "example.fbx",
            "demo.blend",
            "docs/keys.env",
            "assets/bridge.mcpb",
            "dist/.private",
        ]:
            with self.assertRaises(ValueError):
                validate(file, b"data", wheel=False)
        with self.assertRaises(ValueError):
            validate("docs/note.md", b"/Us" + b"ers/someone/file", wheel=False)
        with self.assertRaises(ValueError):
            validate("examples/demo.py", b"pass", wheel=True)

    def test_plans(self):
        self.assertEqual(len(CASES), 15)
        for name in CASES:
            for side in ["Blender", "Studio"]:
                tool, args = plan(name, side)
                if "code" in args:
                    compile(args["code"], f"{side}/{name}", "exec")
                self.assertTrue(tool)

    def test_replay_does_not_route_file_or_other_tools(self):
        for name, args in [
            ("execute", {"blend_file": "/a.blend"}),
            ("other", {}),
            ("execute_blender_code", {}),
        ]:
            raw = json.dumps(
                {
                    "side": "Studio",
                    "task": "table",
                    "seed": 42,
                    "message": {"tool_calls": [{"function": {"name": name, "arguments": args}}]},
                }
            )
            self.assertIsNone(next(jobs(raw))[3])

    def test_no_duplicate_trials(self):
        raw = json.dumps({"side": "Blender", "task": "keys", "seed": 1, "message": {}})
        with self.assertRaises(ValueError):
            list(jobs(raw + "\n" + raw))
