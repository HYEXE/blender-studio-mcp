# SPDX-License-Identifier: GPL-3.0-or-later

"""Compose labeled Cycles tiles in the server, outside Blender's Python runtime."""

import base64
import io

from mcp import types
from PIL import Image, ImageDraw, ImageFont


def contact_sheet(data):
    tiles = data.pop("_studio_tiles")
    labels = data["labels"]
    columns = data["columns"]
    if not isinstance(tiles, list) or not 1 <= len(tiles) <= 12 or len(labels) != len(tiles):
        raise ValueError("Invalid contact sheet tiles")
    if type(columns) != int or not 1 <= columns <= min(3, len(tiles)):
        raise ValueError("Invalid columns")
    if any(not isinstance(s, str) or len(s) > 40 for s in labels):
        raise ValueError("Invalid labels")
    rows = (len(tiles) + columns - 1) // columns
    font = ImageFont.load_default(size=14)
    small = ImageFont.load_default(size=12)
    for i, (tile, label) in enumerate(zip(tiles, labels)):
        if not isinstance(tile, str) or len(tile) > 1000000:
            raise ValueError("Invalid tile")
        with Image.open(
            io.BytesIO(base64.b64decode(tile, validate=True)), formats=["PNG"]
        ) as source:
            if not 96 <= source.width <= 384 or source.width != source.height:
                raise ValueError("Invalid tile dimensions")
            if not i:
                size = source.width
                width = max(size, 206)
                sheet = Image.new(
                    "RGB", ((width + 8) * columns + 8, (size + 42) * rows + 8), "#16252B"
                )
                draw = ImageDraw.Draw(sheet)
            if source.width != size:
                raise ValueError("Mismatched tile sizes")
            left = 8 + (i % columns) * (width + 8)
            top = 8 + (i // columns) * (size + 42)
            image = source.convert("RGBA")
            draw.rectangle((left, top, left + width - 1, top + size - 1), fill="#EBEDEB")
            sheet.paste(image, (left + (width - size) // 2, top), image)
            draw.text((left + 4, top + size + 10), f"{i + 1:02d}", font=small, fill="#7DD6BE")
            draw.text((left + 30, top + size + 9), label, font=font, fill="#FCF8ED")
    buffer = io.BytesIO()
    sheet.save(buffer, "PNG")
    if buffer.tell() > 750000:
        buffer = io.BytesIO()
        sheet.quantize(colors=256, dither=Image.Dither.NONE).save(buffer, "PNG")
    if buffer.tell() > 750000:
        buffer = io.BytesIO()
        sheet.save(buffer, "JPEG", quality=85, optimize=True)
        if buffer.tell() > 750000:
            raise ValueError("Reduce contact sheet dimensions")
        mime = "image/jpeg"
    else:
        mime = "image/png"
    data["image_size"] = list(sheet.size)
    return types.ImageContent(
        type="image", mimeType=mime, data=base64.b64encode(buffer.getvalue()).decode("ascii")
    )
