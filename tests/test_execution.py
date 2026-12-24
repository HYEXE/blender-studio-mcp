import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from blender_studio_mcp.bridge import execute_local
from blender_studio_mcp.routes import Execute, execution
from blender_studio_mcp.server import SCHEMAS, Studio, output

SPHERE = {"op": "sphere", "radius": 0.5, "name": "Orb"}


class ProgramTests(unittest.TestCase):
    def test_three_portable_schemas(self):
        self.assertEqual(set(SCHEMAS), {"execute", "observe", "search"})
        for schema in SCHEMAS.values():
            Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(SCHEMAS["execute"])
        for args in [
            {"steps": [SPHERE]},
            {"action": "batch", "steps": [SPHERE]},
            {"action": "sdk", "code": "result={}"},
            {"action": "focus", "target": "Cube", "allow_edits": True},
        ]:
            self.assertTrue(validator.is_valid(args))
        for field in ("allow_edits", "result", "code", "target"):
            self.assertFalse(validator.is_valid({"steps": [SPHERE], field: True}))

    def test_operations_validate_whole_sequence(self):
        for step in [
            dict(SPHERE, segments=2),
            dict(SPHERE, radius=0),
            dict(SPHERE, location=[0, 1]),
            dict(SPHERE, name="글" * 31),
            dict(SPHERE, name="bad\x00"),
            dict(SPHERE, name="   "),
            dict(SPHERE, radius=float("nan")),
            {"op": "bevel", "name": "Orb"},
            {"op": "unknown", "name": "a"},
            {"op": "animate", "name": "Orb", "clip": "A", "keys": [{"frame": 3}]},
            {
                "op": "animate",
                "name": "Orb",
                "clip": "A",
                "keys": [{"frame": 2, "scale": [1] * 3}] * 2,
            },
        ]:
            with self.subTest(step=step), self.assertRaises(ValidationError):
                Execute(steps=[SPHERE, step])

    def test_batch_limits(self):
        for steps in [[], [SPHERE] * 65]:
            with self.assertRaises(ValidationError):
                Execute(steps=steps)
        with self.assertRaises(PermissionError):
            execution(Execute(steps=[SPHERE]), False)

    def test_exclusive_routes(self):
        for other in (
            {"code": "pass"},
            {"action": "python"},
            {"allow_edits": True},
            {"target": "Cube"},
            {"blend_file": "a.blend"},
        ):
            with self.assertRaises(ValueError):
                execution(Execute(steps=[SPHERE], **other), True)

    def test_quoted_identifier(self):
        request = Execute(steps=[dict(SPHERE, name="O'Hare\\New\nline")])
        code = execution(request, True)[1]["code"]
        compile(code, "<test>", "exec")


class DispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_action_hints_without_execution(self):
        session = AsyncMock()
        studio = Studio(session, True, direct_port=1234)
        with patch("blender_studio_mcp.server.execute_local") as send:
            for args in [
                {"code": "pass", "allow_edits": True},
                {"code": "pass", "result": "secret input"},
                {"steps": [SPHERE, {"op": "box", "name": "Obj"}]},
            ]:
                response = await studio.handle("execute", args)
                self.assertTrue(response.isError)
                self.assertIn("steps", response.content[0].text)
                self.assertNotIn("secret input", response.content[0].text)
            send.assert_not_called()
        session.call_tool.assert_not_called()

    async def test_read_only(self):
        backend = AsyncMock()
        response = await Studio(backend, False, direct_port=9876).handle(
            "execute", {"steps": [SPHERE]}
        )
        self.assertTrue(response.isError)
        self.assertIn("read-only", response.content[0].text)
        backend.call_tool.assert_not_called()

    async def test_direct_never_replays_errors(self):
        backend = AsyncMock()
        studio = Studio(backend, True, direct_port=12345)
        with patch("blender_studio_mcp.server.execute_local", side_effect=TimeoutError) as send:
            reply = await studio.handle("execute", {"code": "pass"})
            self.assertTrue(reply.isError)
            send.assert_awaited_once()
        backend.call_tool.assert_not_called()

    async def test_do_not_cache_scene(self):
        backend = AsyncMock()
        backend.call_tool.side_effect = [
            output({"status": "ok", "result": {"count": n}}) for n in [1, 2]
        ]
        studio = Studio(backend, False)
        for n in [1, 2]:
            self.assertEqual((await studio.dispatch("observe", {})).structuredContent["count"], n)

    async def test_search_is_session_scoped(self):
        backend = AsyncMock()
        backend.call_tool.return_value = output({"found": True, "content": "sample"})
        studio = Studio(backend, False)
        args = {"query": "bpy.types.Object", "scope": "symbol"}
        reply = await studio.handle("search", args)
        reply.structuredContent.clear()
        self.assertTrue((await studio.handle("search", args)).structuredContent["found"])
        backend.call_tool.assert_awaited_once()
        await Studio(backend, False).handle("search", args)
        self.assertEqual(backend.call_tool.await_count, 2)
        for i in range(131):
            await studio.handle("search", dict(args, query=f"bpy.{i}"))
        self.assertEqual(len(studio.documents), 128)
        self.assertLessEqual(studio.cache_bytes, 2097152)

    async def test_bridge_frame_and_close(self):
        writer = MagicMock()
        writer.drain = AsyncMock()
        writer.wait_closed = AsyncMock()
        reader = asyncio.StreamReader()
        reader.feed_data(b'{"status":"ok","result":{}}\x00')
        with patch(
            "asyncio.open_connection", new_callable=AsyncMock, return_value=(reader, writer)
        ) as connect:
            self.assertEqual(
                await execute_local("result={}", 9988, trusted=True), {"status": "ok", "result": {}}
            )
            self.assertEqual(connect.await_args.args, ("127.0.0.1", 9988))
        raw = writer.write.call_args.args[0]
        self.assertEqual(raw[-1], 0)
        self.assertEqual(json.loads(raw[:-1])["type"], "execute")
        writer.close.assert_called_once()

    async def test_bridge_denies_read_only_and_wrong_ports(self):
        with self.assertRaises(PermissionError):
            await execute_local("pass", 9876, trusted=False)
        with self.assertRaises(ValueError):
            await execute_local("pass", 80, trusted=True)


class GuidedTests(unittest.IsolatedAsyncioTestCase):
    async def test_guided_has_no_python_route(self):
        backend = AsyncMock()
        studio = Studio(backend, True, guided_only=True)
        for args in [
            {"action": "python", "code": "pass"},
            {"code": "pass"},
            {"action": "sdk", "code": "pass"},
            {"steps": [SPHERE], "code": "pass"},
            {"action": "focus", "target": "Cube"},
        ]:
            reply = await studio.handle("execute", args)
            self.assertTrue(reply.isError)
            self.assertIn("steps", reply.content[0].text)
        backend.call_tool.assert_not_called()

    async def test_guided_denied_by_default(self):
        backend = AsyncMock()
        studio = Studio(backend, False, guided_only=True)
        reply = await studio.handle("execute", {"steps": [SPHERE]})
        self.assertTrue(reply.isError)
        backend.call_tool.assert_not_called()

    async def test_guided_typed_route(self):
        backend = AsyncMock()
        backend.call_tool.return_value = output(
            {"status": "ok", "result": {"objects": ["Orb"], "actions": []}}
        )
        result = await Studio(backend, True, guided_only=True).handle(
            "execute", {"steps": [SPHERE]}
        )
        self.assertEqual(result.structuredContent["result"]["objects"], ["Orb"])
        backend.call_tool.assert_awaited_once()

    async def test_cache_byte_budget_and_errors(self):
        mock = AsyncMock()
        mock.call_tool.side_effect = [
            RuntimeError("unavailable"),
            output({"found": True, "content": "z" * 280000}),
        ]
        studio = Studio(mock, False)
        self.assertTrue(
            (await studio.handle("search", {"query": "abc", "scope": "symbol"})).isError
        )
        self.assertFalse(
            (await studio.handle("search", {"query": "abc", "scope": "symbol"})).isError
        )
        self.assertEqual(studio.cache_bytes, 0)
