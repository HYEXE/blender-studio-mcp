# SPDX-License-Identifier: GPL-3.0-or-later

"""Typed SDK batch input. Validate the entire program before sending it to Blender."""

import math
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Label = Annotated[str, Field(min_length=1, max_length=63, pattern=r"\S")]
Coordinate = Annotated[float, Field(ge=-1e6, le=1e6)]
XYZ = Annotated[list[Coordinate], Field(min_length=3, max_length=3)]
Positive = Annotated[float, Field(ge=1e-6, le=1e6)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Key(Strict):
    frame: int = Field(ge=-1048574, le=1048574)
    location: XYZ | None = None
    rotation: XYZ | None = None
    scale: XYZ | None = None

    @model_validator(mode="after")
    def check_pose(self):
        if self.location is self.rotation is self.scale is None:
            raise ValueError("Each key needs location, rotation (radians) or scale")
        return self


Operation = Literal[
    "box",
    "cylinder",
    "sphere",
    "bevel",
    "material",
    "animate",
    "transform",
    "wood",
    "camera",
    "area_light",
    "chain",
    "ik",
    "bind",
    "place",
]
OPS = list(get_args(Operation))


class Step(Strict):
    op: Operation
    name: Label
    size: XYZ | None = None
    location: XYZ | None = None
    radius: Positive | None = None
    depth: Positive | None = None
    width: Positive | None = None
    segments: int | None = Field(None, ge=1, le=64)
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    roughness: float | None = Field(None, ge=0, le=1)
    metallic: float | None = Field(None, ge=0, le=1)
    clip: Label | None = None
    interpolation: Literal["LINEAR", "CONSTANT", "BEZIER"] | None = None
    keys: list[Key] | None = Field(None, min_length=1, max_length=240)

    rotation: XYZ | None = None
    scale: XYZ | None = None
    axis: Literal["X", "Y", "Z"] | None = None
    look_at: XYZ | None = None
    lens: float | None = Field(None, ge=1, le=5000)
    power: float | None = Field(None, ge=0, le=1e6)
    diameter: Positive | None = None
    points: list[XYZ] | None = Field(None, min_length=2, max_length=65)
    bone: str | None = Field(None, pattern=r"^Bone_([1-9]|[1-5][0-9]|6[0-4])$")
    target: Label | None = None
    chain_length: int | None = Field(None, ge=1, le=64)
    armature: Label | None = None
    obstacles: list[Label] | None = Field(None, max_length=32)
    floor: float | None = Field(None, ge=-1e6, le=1e6)
    max_move: Positive | None = None

    @field_validator("name", "clip", "target", "armature")
    @classmethod
    def label(cls, v):
        if v is not None and ("\0" in v or len(v.encode()) > 63):
            raise ValueError("Blender names must fit 63 UTF-8 bytes and contain no NUL")
        return v

    @model_validator(mode="after")
    def fields_for_operation(self):
        required, optional = {
            "box": ({"size"}, {"location"}),
            "cylinder": ({"radius", "depth"}, {"location"}),
            "sphere": ({"radius"}, {"location"}),
            "bevel": ({"width"}, {"segments"}),
            "material": ({"color"}, {"roughness", "metallic"}),
            "transform": (set(), {"location", "rotation", "scale"}),
            "wood": (set(), {"color", "roughness", "axis"}),
            "camera": ({"location", "look_at"}, {"lens"}),
            "area_light": ({"location", "look_at"}, {"power", "diameter"}),
            "chain": ({"points"}, set()),
            "ik": ({"bone", "target"}, {"chain_length"}),
            "bind": ({"armature", "bone"}, set()),
            "place": ({"max_move"}, {"obstacles", "floor"}),
            "animate": ({"clip", "keys"}, {"interpolation"}),
        }[self.op]
        fields = set(self.model_dump(exclude_none=True)) - {"op", "name"}
        if not required <= fields or fields - required - optional:
            raise ValueError(
                f"{self.op} requires {sorted(required)} and accepts {sorted(optional)}"
            )
        if self.op == "transform" and not fields:
            raise ValueError("transform needs location, rotation or scale")
        if self.look_at is not None and math.dist(self.look_at, self.location) < 1e-6:
            raise ValueError("Use distinct position and aim point")
        if self.points and any(
            math.dist(a, b) < 1e-4 for a, b in zip(self.points, self.points[1:])
        ):
            raise ValueError("Use distinct successive points")
        if self.obstacles and (
            self.name in self.obstacles or len(set(self.obstacles)) != len(self.obstacles)
        ):
            raise ValueError("Use distinct obstacles excluding the target")
        if self.size is not None and any(
            not math.isfinite(v) or not 1e-6 <= v <= 1e6 for v in self.size
        ):
            raise ValueError("Use positive full dimensions in size")
        if self.keys:
            frames = [k.frame for k in self.keys]
            if frames != sorted(set(frames)):
                raise ValueError("Use distinct keys in increasing frame order")
        return self


def program(steps, preflight=False):
    data = [s.model_dump(exclude_none=True) for s in steps]
    if len(repr(data).encode()) > 65536:
        raise ValueError("Split the batch into smaller calls (64 KiB limit)")
    return f"result = studio._batch.run({data!r}, preflight={preflight!r})"
