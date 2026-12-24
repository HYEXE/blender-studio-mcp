import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from mcp import types
from pydantic import ValidationError

from blender_studio_mcp.routes import Execute, Observe, Search, execution, observation
from blender_studio_mcp.server import Studio, check, lookup, output, render_reply, search


class Policies(unittest.TestCase):
    def test_default_denies_mutations(self):
        for action in ("python", "workspace", "space", "focus", "focus_data"):
            with self.subTest(action=action), self.assertRaises(PermissionError):
                execution(Execute(action=action), False)
        for kind in ("thumbnail", "render"):
            with self.subTest(kind=kind), self.assertRaises(PermissionError):
                observation(Observe(kind=kind), False)
        with self.assertRaises(PermissionError):
            observation(Observe(kind="datablocks", blend_file="/unknown.blend"), False)

    def test_strict_contract(self):
        for args in [
            {"trusted": True},
            {"kind": "unknown"},
            {"max_bytes": True},
            {"kind": "area", "target": "   "},
            {"code": "pass"},
        ]:
            with self.subTest(args=args), self.assertRaises(ValidationError):
                Observe(**args)
        for args in [
            {"query": " "},
            {"query": "bake", "limit": 21},
            {"query": "mesh", "index": -1},
        ]:
            with self.assertRaises(ValidationError):
                Search(**args)

    def test_incompatible_inputs(self):
        for args in [
            {"action": "workspace", "target": "Layout", "allow_edits": True},
            {"action": "space", "target": "X", "code": "pass"},
            {"code": " "},
            {"code": "pass", "target": "Cube"},
            {"action": "focus"},
        ]:
            with self.assertRaises(ValueError):
                execution(Execute(**args), True)
        for args in [
            {"kind": "object"},
            {"kind": "scene", "target": "A"},
            {"kind": "layout", "max_bytes": 50000},
            {"kind": "window", "blend_file": "a"},
        ]:
            with self.assertRaises(ValueError):
                observation(Observe(**args), True)

    def test_file_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.blend"
            path.touch()
            tool, args = execution(Execute(code="pass", blend_file=str(path)), True)
            self.assertEqual(tool, "execute_blender_code_for_cli")
            self.assertEqual(args, {"code": "pass", "blend_file": str(path)})
            for value in [
                "relative.blend",
                tmp,
                str(path.with_suffix(".txt")),
                str(path) + "2.blend",
            ]:
                with self.assertRaises(ValueError):
                    execution(Execute(code="pass", blend_file=value), True)

    def test_navigation_params(self):
        name, args = execution(Execute(action="space", target="VIEW_3D"), True)
        self.assertEqual(name, "jump_to_tab_by_space_type")
        self.assertEqual(args, {"space_type": "VIEW_3D", "allow_edits": False})
        name, args = observation(Observe(kind="area"), False)
        self.assertEqual(args, {"area_ui_type": "VIEW_3D", "size_limit_in_bytes": 600000})

    def test_render_filename_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blender_mcp" / "one.png"
            path.parent.mkdir()
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(750000))
            data = {"filepath": str(path)}
            with self.assertRaises(RuntimeError):
                render_reply(data, "two.png")
            self.assertFalse(check(render_reply(data, path.name))["inline"])

    def test_upstream_errors(self):
        with self.assertRaisesRegex(RuntimeError, "offline"):
            check(output({"status": "error", "message": "offline"}), nested=True)
        with self.assertRaisesRegex(RuntimeError, "tool failed"):
            check(
                types.CallToolResult(
                    isError=True, content=[types.TextContent(type="text", text="tool failed")]
                )
            )


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_no_fallthrough(self):
        session = AsyncMock()
        studio = Studio(session, False)
        with self.assertRaises(ValueError):
            await studio.dispatch("execute_blender_code", {})
        with self.assertRaises(PermissionError):
            await studio.dispatch("execute", {"code": "pass"})
        session.call_tool.assert_not_called()

    async def test_merge_and_index(self):
        call = AsyncMock(
            side_effect=[
                output({"hits": [{"index": 0}, {"index": 1}], "truncated": False}),
                output({"hits": [{"index": 0}], "truncated": False}),
            ]
        )
        hits = await search(call, Search(query="bevel", limit=2))
        self.assertTrue(hits["truncated"])
        self.assertEqual([h["scope"] for h in hits["hits"]], ["api", "manual"])
        with self.assertRaises(ValueError):
            await search(call, Search(query="bevel", index=1))
        call = AsyncMock(return_value=output({"hits": [], "truncated": False}))
        await search(call, Search(query="bevel", scope="api", index=10))
        self.assertEqual(call.call_args.args[1]["max_results"], 11)

    async def test_large_document_lookup(self):
        parent = "bpy.types.Object"
        partial = {"kind": "partial", "found": False, "parent": parent}
        hits = [
            {"path": "api/bpy.types.Other.rst", "text": ".. attribute:: location"},
            {"path": "api/bpy.types.Object.rst", "text": ".. attribute:: delta_location"},
            {"path": "api/bpy.types.Object.rst", "text": ".. attribute:: location\n\nXYZ"},
        ]
        call = AsyncMock(
            side_effect=[
                output(partial),
                output({"content": "File too large to inline (45 KB)"}),
                output({"hits": hits}),
            ]
        )
        result = await lookup(call, parent + ".location")
        self.assertEqual(result["content"], hits[2]["text"])
        self.assertEqual(call.call_args.args[1]["query"], "api/bpy.types.Object location")

    async def test_no_near_match(self):
        partial = {"kind": "partial", "found": False, "parent": "bpy.types.Scene"}
        call = AsyncMock(
            side_effect=[output(partial), output({"content": "   .. data:: frame_current_final"})]
        )
        self.assertEqual(await lookup(call, "bpy.types.Scene.frame_current"), partial)

    async def test_object_error_is_not_success(self):
        reply = output({"status": "ok", "result": {"status": "error", "message": "no object"}})
        session = AsyncMock()
        session.call_tool.return_value = reply
        with self.assertRaisesRegex(RuntimeError, "no object"):
            await Studio(session, False).dispatch("observe", {"kind": "object", "target": "A"})

    async def test_python_result_is_user_data(self):
        reply = output({"status": "ok", "result": {"status": "error", "message": "custom"}})
        session = AsyncMock()
        session.call_tool.return_value = reply
        result = await Studio(session, True).dispatch("execute", {"code": "result = {}"})
        self.assertIs(result, reply)
