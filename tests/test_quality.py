import base64
import io
import unittest
from unittest.mock import AsyncMock

from PIL import Image
from pydantic import ValidationError

from blender_studio_mcp.routes import Observe, observation
from blender_studio_mcp.server import Studio, output
from blender_studio_mcp.sheets import contact_sheet


def tile(width=128):
    stream = io.BytesIO()
    Image.new("RGBA", (width, width), "#13886C").save(stream, "PNG")
    return base64.b64encode(stream.getvalue()).decode()


class QualityContract(unittest.TestCase):
    def test_trust(self):
        for kind in ("sheet", "contacts"):
            with self.assertRaises(PermissionError):
                observation(Observe(kind=kind, targets=["Cube"]), False)

    def test_observation_requires_target_names(self):
        for args in [
            {"kind": "sheet"},
            {"kind": "contacts", "targets": ["Cube"], "views": ["front"]},
            {"kind": "scene", "frames": [1]},
            {"kind": "sheet", "target": "A", "targets": ["B"]},
            {"kind": "contacts", "targets": ["A"], "blend_file": "a.blend"},
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                observation(Observe(**args), True)

    def test_input_bounds(self):
        for args in [
            {"targets": []},
            {"targets": [" "]},
            {"targets": ["Mesh"] * 65},
            {"frames": [1.2]},
            {"frames": list(range(13))},
            {"views": ["front"] * 7},
        ]:
            with self.assertRaises(ValidationError):
                Observe(kind="sheet", **args)

    def test_quote_names(self):
        name = "Bob's Lamp\n42"
        tool, params = observation(Observe(kind="contacts", targets=[name]), True)
        self.assertEqual(tool, "execute_blender_code")
        compile(params["code"], "<check>", "exec")

    def test_columns(self):
        for cols in (0, 4, True):
            with self.assertRaises(ValueError):
                contact_sheet({"columns": cols, "labels": ["x"], "_studio_tiles": [tile()]})

    def test_invalid_image(self):
        for raw in ["not base64", tile(32), "x" * 1000001]:
            with self.assertRaises(ValueError):
                contact_sheet({"columns": 1, "labels": ["x"], "_studio_tiles": [raw]})

    def test_inconsistent_tiles(self):
        with self.assertRaises(ValueError):
            contact_sheet(
                {"columns": 2, "labels": ["x", "y"], "_studio_tiles": [tile(), tile(160)]}
            )


class QualityDispatch(unittest.IsolatedAsyncioTestCase):
    async def test_image_returned_once(self):
        session = AsyncMock()
        session.call_tool.return_value = output(
            {
                "status": "ok",
                "result": {
                    "columns": 2,
                    "labels": ["FRONT", "TOP"],
                    "_studio_tiles": [tile(), tile()],
                },
            }
        )
        result = await Studio(session, True).dispatch(
            "observe", {"kind": "sheet", "targets": ["Cube"]}
        )
        self.assertEqual([b.type for b in result.content], ["text", "image"])
        self.assertNotIn("_studio_tiles", result.content[0].text)
        self.assertNotIn("_studio_tiles", result.structuredContent)
        with Image.open(io.BytesIO(base64.b64decode(result.content[1].data))) as image:
            self.assertEqual(list(image.size), result.structuredContent["image_size"])
            self.assertEqual(image.getpixel((100, 50)), (19, 136, 108))
