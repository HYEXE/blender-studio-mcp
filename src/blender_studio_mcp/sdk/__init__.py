# SPDX-License-Identifier: GPL-3.0-or-later

"""Blender Studio SDK, loaded within a trusted execute(action='sdk') call."""

from . import _batch as _batch
from . import (
    animation,
    assembly,
    character,
    clips,
    delivery,
    export,
    game,
    inspection,
    interaction,
    materials,
    modeling,
    photo,
    product,
    rendering,
    repair,
    review,
    rigging,
    scene,
    validation,
)

__all__ = [
    "animation",
    "assembly",
    "character",
    "clips",
    "delivery",
    "export",
    "game",
    "inspection",
    "interaction",
    "materials",
    "modeling",
    "photo",
    "product",
    "rendering",
    "repair",
    "review",
    "rigging",
    "scene",
    "validation",
]
