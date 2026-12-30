import base64
import io
import json
import unittest
from unittest.mock import AsyncMock

from PIL import Image

from blender_studio_mcp.previews import PreviewPolicy
from blender_studio_mcp.server import Studio, output


def sample(fmt="PNG", size=(48, 32)):
    buf = io.BytesIO()
    Image.new("RGB", size, (25, 31, 45)).save(buf, fmt)
    return base64.b64encode(buf.getvalue()).decode()


class PayloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_nested(self):
        session = AsyncMock()
        pic = sample("PNG", (900, 600))
        session.call_tool.return_value = output(
            {
                "status": "ok",
                "result": {
                    "check": True,
                    "images": [{"file": "data:image/png;base64," + pic}, pic],
                },
            }
        )
        studio = Studio(session, True, task="asset")
        for count in (1, 0):
            r = await studio.handle("execute", {"code": "result={}"})
            self.assertFalse(r.isError)
            self.assertEqual(len(r.content), count + 1)
            self.assertTrue(r.structuredContent["result"]["check"])
            self.assertNotIn("iVBORw0", r.content[0].text)
            self.assertEqual(json.loads(r.content[0].text), r.structuredContent)
            if count:
                image = Image.open(io.BytesIO(base64.b64decode(r.content[1].data)))
                self.assertEqual(image.size, (640, 427))

    def test_jpeg_and_large_lists(self):
        r = PreviewPolicy().apply(
            output({"jpeg": "photo=" + sample("JPEG"), "objects": list(range(110))}), compact=True
        )
        self.assertEqual(r.content[1].mimeType, "image/jpeg")
        self.assertNotIn("/9j/", str(r.structuredContent))
        self.assertEqual(r.structuredContent["objects"]["omitted"], 98)

    def test_malformed_and_text(self):
        r = PreviewPolicy().apply(
            output({"bad": "iVBORw0KGgo" + "a" * 4096, "tag": "keep"}), compact=True
        )
        self.assertEqual(r.structuredContent["tag"], "keep")
        self.assertIn("invalid", r.structuredContent["bad"])
        self.assertEqual(len(r.content), 1)

    async def test_delta(self):
        session = AsyncMock()
        studio = Studio(session, False, task="asset")

        def snapshot(data):
            return output({"status": "ok", "result": data})

        session.call_tool.side_effect = [
            snapshot({"name": "test", "n": 1, "gone": 0}),
            snapshot({"name": "test", "n": 2}),
        ]
        self.assertEqual((await studio.handle("observe", {})).structuredContent["n"], 1)
        self.assertEqual(
            (await studio.handle("observe", {"changes": True})).structuredContent,
            {"changed": {"n": 2}, "removed": ["gone"]},
        )
        self.assertTrue(
            (await studio.handle("observe", {"changes": True, "target": "Box"})).isError
        )
