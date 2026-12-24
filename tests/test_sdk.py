import ast
import base64
import unittest
from unittest.mock import AsyncMock

from blender_studio_mcp.catalog import catalog, sdk_hits, sdk_script, take_preview
from blender_studio_mcp.routes import Execute, Search, execution
from blender_studio_mcp.server import Studio, output, search


class SDKContract(unittest.TestCase):
    def test_catalog_examples_and_signatures(self):
        entries = catalog()
        self.assertEqual(len(entries), 59)
        self.assertEqual(len({e["name"] for e in entries}), len(entries))
        for entry in entries:
            with self.subTest(name=entry["name"]):
                self.assertIn(entry["name"], entry["example"])
                ast.parse(entry["example"])
                self.assertTrue(entry["signature"].startswith(entry["name"] + "("))
                self.assertEqual(
                    sdk_hits("studio." + entry["name"], 1)["hits"][0],
                    dict(entry, scope="sdk", score=10),
                )

    def test_local_search(self):
        self.assertEqual(sdk_hits("나뭇결", 3)["hits"][0]["name"], "materials.wood")
        self.assertEqual(sdk_hits("modeling.*", 2)["truncated"], True)
        self.assertEqual(sdk_hits("missing.func", 1)["hits"], [])

    def test_sdk_requires_explicit_trust(self):
        with self.assertRaises(PermissionError):
            execution(Execute(action="sdk", code="pass"), False)
        with self.assertRaises(ValueError):
            execution(Execute(action="sdk", code="pass", target="Cube"), True)
        code = "from studio import scene\nresult = {'name': scene.get('Cube').name}"
        self.assertEqual(execution(Execute(code=code), True)[1]["code"], code)
        wrapped = execution(Execute(action="sdk", code=code), True)[1]["code"]
        self.assertEqual(wrapped, sdk_script(code))
        compile(wrapped, "<test>", "exec")

    def test_malformed_image(self):
        for value in ("not base64", "eA==", "A" * 1000001):
            with self.assertRaises(ValueError):
                take_preview({"_studio_png": value})


class SDKTools(unittest.IsolatedAsyncioTestCase):
    async def test_catalog_needs_no_blender(self):
        session = AsyncMock()
        reply = await Studio(session, False).dispatch(
            "search", {"scope": "sdk", "query": "rendering.preview"}
        )
        self.assertEqual(reply.structuredContent["hits"][0]["name"], "rendering.preview")
        session.call_tool.assert_not_called()

    async def test_invalid_search_options(self):
        for opts in ({"index": 1}, {"context": 1}):
            with self.assertRaises(ValueError):
                await search(AsyncMock(), Search(scope="sdk", query="*", **opts))

    async def test_preview_is_single_image_block(self):
        session = AsyncMock()
        encoded = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
        session.call_tool.return_value = output(
            {"status": "ok", "result": {"_studio_png": encoded, "resolution": 64}}
        )
        reply = await Studio(session, True).dispatch("execute", {"action": "sdk", "code": "pass"})
        self.assertEqual(reply.structuredContent, {"result": {"resolution": 64}})
        self.assertNotIn(encoded, reply.content[0].text)
        self.assertEqual(reply.content[1].data, encoded)
