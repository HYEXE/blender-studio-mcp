import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from jsonschema import Draft202012Validator
from mcp import types
from pydantic import ValidationError

from blender_studio_mcp import guided
from blender_studio_mcp.routes import Execute, Observe, execution, observation
from blender_studio_mcp.server import Studio, local_reference, lookup, output
from blender_studio_mcp.steps import OPS
from blender_studio_mcp.workflow import run_guided

BOX = {"op": "box", "name": "Block", "size": [1, 2, 3]}
PLAN = {"steps": [BOX]}
PREFLIGHT = output({"result": {"preflight": True, "objects": ["Block"], "actions": []}})
DONE = output({"result": {"objects": ["Block"], "actions": []}})
ERROR = types.CallToolResult(
    isError=True, content=[types.TextContent(type="text", text="collision")]
)


class Contract(unittest.TestCase):
    def test_schema(self):
        schema = guided.schema()
        Draft202012Validator.check_schema(schema)
        self.assertEqual(len(OPS), 14)
        self.assertEqual(schema["properties"]["steps"]["items"]["properties"]["op"]["enum"], OPS)
        self.assertTrue(Draft202012Validator(schema).is_valid(dict(PLAN, preflight=True)))
        self.assertIn("preflight=True", execution(Execute(**PLAN, preflight=True), True)[1]["code"])
        with self.assertRaises(ValueError):
            execution(Execute(code="pass", preflight=True), True)
        with self.assertRaises(PermissionError):
            execution(Execute(**PLAN, preflight=True), False)

    def test_invalid_steps(self):
        for fields in [
            {"op": "chain", "points": [[1, 2, 3], [1, 2, 3]]},
            {"op": "ik", "bone": "Bone_0", "target": "Mesh"},
            {"op": "ik", "bone": "Bone_2", "target": "Mesh", "chain_length": 0},
            {"op": "bind", "armature": "Arm", "bone": "Bone_65"},
            {"op": "camera", "location": [0] * 3, "look_at": [0] * 3},
            {"op": "area_light", "location": [1] * 3, "look_at": [0] * 3, "power": -2},
            {"op": "wood", "axis": "W"},
            {"op": "transform"},
            {"op": "place", "max_move": 1, "obstacles": ["Block"]},
            {"op": "place", "max_move": 1, "obstacles": ["A", "A"]},
            {"op": "place", "max_move": 1, "obstacles": ["A"], "code": "pass"},
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                Execute(steps=[dict(name="Block", **fields)])

    def test_rig(self):
        with self.assertRaises(PermissionError):
            observation(Observe(kind="rig", target="Arm"), False)
        with self.assertRaises(ValueError):
            observation(Observe(kind="rig", target="Arm", frames=[1]), True)
        code = observation(Observe(kind="rig", target="Arm'"), True)[1]["code"]
        compile(code, "test", "exec")
        self.assertIn("character.analyze", code)

    def test_local_reference(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            (root / "pyvenv.cfg").touch()
            binary = root / "bin/blender-mcp"
            binary.parent.mkdir()
            binary.touch()
            site = root / "lib/python3.13/site-packages"
            (site / "blender_mcp-1.0.3.dist-info").mkdir(parents=True)
            file = site / "blmcp/data/api/bpy.types.Object.rst"
            file.parent.mkdir(parents=True)
            file.write_text("sample")
            self.assertEqual(local_reference("bpy.types.Object", str(binary)), "sample")
            for name in ("bpy.types.Other", "bpy.types../Object", "bpy.types.Object.rst"):
                self.assertIsNone(local_reference(name, str(binary)))
            (file.parent / "bpy.types.Link.rst").symlink_to(file)
            self.assertIsNone(local_reference("bpy.types.Link", str(binary)))


class Workflow(unittest.IsolatedAsyncioTestCase):
    async def test_large_reference_fallback(self):
        parent = "bpy.types.Object"
        calls = AsyncMock(
            side_effect=[
                output({"kind": "partial", "parent": parent}),
                output({"content": "File too large to inline"}),
                output({"hits": []}),
            ]
        )
        with patch(
            "blender_studio_mcp.server.local_reference",
            return_value="   .. attribute:: delta_location",
        ):
            result = await lookup(calls, parent + ".location", "blender-mcp")
        self.assertEqual(result["kind"], "partial")
        self.assertEqual(calls.await_count, 3)

    async def test_replan_no_python(self):
        client = AsyncMock()
        client.call_tool.side_effect = [
            output({"scene_name": "private"}),
            PREFLIGHT,
            DONE,
            output({"name": "Block"}),
        ]
        revision = AsyncMock(return_value=PLAN)
        result = await run_guided(client, {"code": "pass"}, revise=revision)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(
            [c.args[0] for c in client.call_tool.await_args_list],
            ["observe", "execute", "execute", "observe"],
        )
        self.assertNotIn("code", client.call_tool.await_args_list[1].args[1])
        revision.assert_awaited_once()

    async def test_replan_limit(self):
        client = AsyncMock()
        client.call_tool.side_effect = [ERROR, output({}), ERROR]
        revise = AsyncMock(return_value=PLAN)
        result = await run_guided(client, PLAN, revise=revise)
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(len(result["errors"]), 2)
        revise.assert_awaited_once()

    async def test_no_replay(self):
        for error in (TimeoutError(), ERROR):
            client = AsyncMock()
            client.call_tool.side_effect = [PREFLIGHT, error]
            revise = AsyncMock()
            with self.assertRaises((RuntimeError, TimeoutError)):
                await run_guided(client, PLAN, revise=revise)
            self.assertEqual(client.call_tool.await_count, 2)
            revise.assert_not_called()

    async def test_verifier(self):
        client = AsyncMock()
        client.call_tool.side_effect = [PREFLIGHT, DONE, output({"name": "Block"})]
        result = await run_guided(client, PLAN, verify=lambda result, obs: False)
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(client.call_tool.await_count, 3)

    async def test_readonly(self):
        revise = AsyncMock()
        client = AsyncMock()
        client.call_tool.side_effect = Studio(AsyncMock(), False, guided_only=True).handle
        result = await run_guided(client, PLAN, revise=revise)
        self.assertEqual(result["status"], "rejected")
        revise.assert_not_called()
