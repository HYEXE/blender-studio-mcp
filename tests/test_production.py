import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from jsonschema import Draft202012Validator

from blender_studio_mcp.production import TASKS, inventory, produce, route
from blender_studio_mcp.server import Studio, output


class ProductionTests(unittest.IsolatedAsyncioTestCase):
    def test_compact_tools(self):
        for task in TASKS:
            tools = inventory(task, True)
            self.assertEqual([t.name for t in tools], ["search", "execute", "observe"])
            for t in tools:
                Draft202012Validator.check_schema(t.inputSchema)
            self.assertIn(TASKS[task], tools[1].description)
        with self.assertRaises(ValueError):
            inventory("unknown", True)

    async def test_readonly_rejects_writes(self):
        backend = AsyncMock()
        client = Studio(backend, False, task="motion")
        hit = await client.handle("search", {"query": "assembly.bake"})
        self.assertEqual(hit.structuredContent["hits"][0]["name"], "assembly.bake")
        for args in [{"code": "pass"}, {"action": "python", "code": "pass"}, {"steps": []}]:
            self.assertTrue((await client.handle("execute", args)).isError)
        backend.call_tool.assert_not_called()

    async def test_production_only_accepts_code(self):
        backend = AsyncMock()
        backend.call_tool.return_value = output({"status": "ok", "result": {"made": True}})
        client = Studio(backend, True, task="asset")
        reply = await client.handle("execute", {"code": "result={'made':True}"})
        self.assertEqual(reply.structuredContent["result"], {"made": True})
        self.assertIn("_studio_run", backend.call_tool.await_args.args[1]["code"])
        for field in ("blend_file", "target", "steps", "preflight", "action"):
            self.assertTrue(
                (await client.handle("execute", {"code": "pass", field: "bad"})).isError
            )
        backend.call_tool.assert_awaited_once()
        self.assertEqual(route("observe", {}, False), {"kind": "scene"})
        self.assertEqual(
            route("observe", {"target": "Arm"}, False), {"kind": "object", "target": "Arm"}
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "stages"
        self.jobs = {"body": "one", "rig": "two"}
        self.calls = []
        self.dirty = False

    async def execute(self, code):
        if code.startswith("result=studio.assembly.checkpoint"):
            file = ast.parse(code).body[0].value.args[0].value
            Path(file).write_bytes(b"fixture")
            return {}
        if "is_dirty" in code:
            return {"file": str(self.root / "body.blend"), "dirty": self.dirty}
        self.calls.append(code)
        return {"step": code}

    async def test_resume_at_verified_boundary(self):
        await produce(self.execute, {"body": "one"}, self.root)
        results = await produce(self.execute, self.jobs, self.root, resume="body")
        self.assertEqual(results["rig"]["step"], "two")
        self.assertEqual(self.calls, ["one", "two"])
        with self.assertRaises(FileExistsError):
            await produce(self.execute, self.jobs, self.root, resume="body")
        self.assertEqual(len(self.calls), 2)

    async def test_changed_input_and_checkpoint(self):
        await produce(self.execute, {"body": "one"}, self.root)
        with self.assertRaises(ValueError):
            await produce(self.execute, {"body": "changed"}, self.root, resume="body")
        self.dirty = True
        with self.assertRaises(ValueError):
            await produce(self.execute, self.jobs, self.root, resume="body")
        self.dirty = False
        (self.root / "body.blend").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            await produce(self.execute, self.jobs, self.root, resume="body")
        self.assertEqual(self.calls, ["one"])

    async def test_rejection_stops_without_writing(self):
        with self.assertRaises(ValueError):
            await produce(self.execute, self.jobs, self.root, verify=lambda k, d: False)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(self.calls, ["one"])

    async def test_validation_and_no_retries(self):
        for stages in ({}, {"../x": "bad"}, {"0": "bad"}):
            with self.assertRaises(ValueError):
                await produce(self.execute, stages, self.root)
        execute = AsyncMock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            await produce(execute, self.jobs, self.root)
        execute.assert_awaited_once()
