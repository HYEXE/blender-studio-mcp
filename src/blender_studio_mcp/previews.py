# SPDX-License-Identifier: GPL-3.0-or-later
"""Bound photographic payloads at the production MCP boundary."""

import base64
import binascii
import hashlib
import io
import json
import re
from collections import OrderedDict

from mcp import types
from PIL import Image

_BLOB = re.compile(
    r"(?:data:image/(?:png|jpe?g);base64,)?(?:iVBORw0KGgo|/9j/)[A-Za-z0-9+/]{32,}={0,2}"
)
_MAX_INPUT = 8_000_000


def thumbnail(raw):
    """Strip ancillary data and fit an untrusted PNG/JPEG to a review-sized image."""
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
        if image.width * image.height > 16_000_000 or getattr(image, "n_frames", 1) != 1:
            raise ValueError("Expected one image up to 16 MP")
        image.thumbnail((640, 640), Image.Resampling.LANCZOS)
        img = image.convert("RGBA" if image.has_transparency_data else "RGB")
        img.info.clear()
        out = io.BytesIO()
        mime = "image/png" if img.mode == "RGBA" else "image/jpeg"
        if mime == "image/png":
            img.save(out, "PNG")
            if out.tell() > 400000:
                img.thumbnail((288, 288), Image.Resampling.LANCZOS)
                out = io.BytesIO()
                img.save(out, "PNG")
        else:
            img.save(out, "JPEG", quality=84)
        if out.tell() > 400000:
            raise ValueError("Preview too large")
        return types.ImageContent(
            type="image", mimeType=mime, data=base64.b64encode(out.getvalue()).decode()
        )


class PreviewPolicy:
    def __init__(self):
        self.seen = OrderedDict()

    def apply(self, reply, *, compact=False):
        """Move image-valued fields out of both JSON representations. Never open paths."""
        if reply.isError or not isinstance(reply.structuredContent, dict):
            return reply
        images = []
        pending = {}
        changed = False

        def attach(text):
            nonlocal changed
            changed = True
            if len(text) > _MAX_INPUT:
                return "[preview omitted: too large]"
            try:
                raw = base64.b64decode(text.split(",", 1)[-1], validate=True)
                key = hashlib.sha256(raw).hexdigest()[:20]
                if key in self.seen or key in pending:
                    return f"[duplicate image {key}]"
                if len(images) >= 2:
                    return "[preview omitted: two-image limit]"
                block = thumbnail(raw)
            except (ValueError, binascii.Error, OSError, SyntaxError, Image.DecompressionBombError):
                return "[preview omitted: invalid or oversized image]"
            images.append(block)
            pending[key] = None
            return f"[image {len(images)} {key}]"

        budget = 256

        def visit(x, depth=0):
            nonlocal changed, budget
            if compact and (depth > 14 or budget <= 0):
                changed = True
                return "[truncated]"
            budget -= 1
            if isinstance(x, str):
                v = _BLOB.sub(lambda match: attach(match.group()), x)
                if compact and len(v) > 2000:
                    changed = True
                    return v[:1980] + "… [truncated]"
                return v
            if isinstance(x, list):
                if compact and len(x) > 32:
                    changed = True
                    return {
                        "count": len(x),
                        "first": [visit(y, depth + 1) for y in x[:12]],
                        "omitted": len(x) - 12,
                    }
                return [visit(y, depth + 1) for y in x]
            if isinstance(x, dict):
                out = {}
                for k, y in x.items():
                    if compact and (len(out) >= 64 or budget <= 0):
                        changed = True
                        out["_studio_omitted"] = len(x) - len(out)
                        break
                    out[k] = visit(y, depth + 1)
                return out
            return x

        refs = [attach(block.data) for block in reply.content if block.type == "image"]
        data = visit(reply.structuredContent)
        if refs and not images:
            data["_studio_previews"] = refs
        if not changed and not compact:
            return reply
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if compact and len(text) > 12000:
            data = {"_studio_truncated": True, "chars": len(text), "sample": text[:4096]}
            text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        self.seen.update(pending)
        while len(self.seen) > 24:
            self.seen.popitem(last=False)
        return types.CallToolResult(
            structuredContent=data, content=[types.TextContent(type="text", text=text), *images]
        )
