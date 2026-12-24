# SPDX-License-Identifier: GPL-3.0-or-later

"""Public input contracts and explicit routes to the Blender MCP 1.0.3 tools."""

from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .catalog import sdk_script
from .steps import OPS, Step, program

Name = Annotated[str, Field(min_length=1, max_length=512, pattern=r"\S")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Search(Input):
    """Search SDK signatures and examples with sdk, or English API/manual docs. Use symbol for bpy names or trailing .* . Index expands one hit in a single corpus."""

    query: Name
    scope: Literal["all", "api", "manual", "symbol", "sdk"] = "all"
    limit: int = Field(5, ge=1, le=20)
    context: int = Field(0, ge=0, le=3)
    index: int | None = Field(None, ge=0, lt=20)


class Execute(Input):
    """Prefer steps for SDK edits. Call with steps only. Advanced: action=sdk or python with code. Navigation uses target. Trust required."""

    preflight: bool = False
    steps: list[Step] | None = Field(None, min_length=1, max_length=64)
    action: Literal["batch", "sdk", "python", "workspace", "space", "focus", "focus_data"] = (
        "python"
    )
    code: str | None = Field(None, min_length=1, max_length=65536)
    blend_file: Name | None = None
    target: Name | None = None
    allow_edits: bool = False


class Observe(Input):
    """Inspect scene, object by target, or file summaries. Area target defaults to VIEW_3D. Trusted rig takes an armature target. Trusted sheet and contacts accept targets. Sheet also accepts views or frames. Renders and file opening require trust."""

    kind: Literal[
        "sheet",
        "rig",
        "contacts",
        "scene",
        "object",
        "datablocks",
        "missing_files",
        "libraries",
        "paths",
        "usage",
        "layout",
        "window",
        "area",
        "thumbnail",
        "render",
    ] = "scene"
    target: Name | None = None
    blend_file: Name | None = None
    targets: list[Name] | None = Field(None, min_length=1, max_length=64)
    views: list[Name] | None = Field(None, min_length=1, max_length=6)
    frames: list[int] | None = Field(None, min_length=1, max_length=12)
    max_bytes: int = Field(600000, ge=16384, le=780000)


TOOLS = {"search": Search, "execute": Execute, "observe": Observe}
DOCS = {"api": "search_api_docs", "manual": "search_manual_docs"}
SYMBOL = "get_python_api_docs"
ACTIONS = {
    "python": "execute_blender_code",
    "workspace": "jump_to_tab_by_name",
    "space": "jump_to_tab_by_space_type",
    "focus": "jump_to_view3d_object_by_name",
    "focus_data": "jump_to_view3d_object_data_by_name",
}
SUMMARIES = {
    "datablocks": "get_blendfile_summary_datablocks",
    "missing_files": "get_blendfile_summary_missing_files",
    "libraries": "get_blendfile_summary_of_linked_libraries",
    "paths": "get_blendfile_summary_path_info",
    "usage": "get_blendfile_summary_usage_guess",
}
VIEWS = {
    "scene": "get_objects_summary",
    "object": "get_object_detail_summary",
    "layout": "get_screenshot_of_window_as_json",
    "window": "get_screenshot_of_window_as_image",
    "area": "get_screenshot_of_area_as_image",
    "thumbnail": "render_thumbnail_to_path",
    "render": "render_viewport_to_path",
    **SUMMARIES,
}


def require_trust(trusted: bool) -> None:
    if not trusted:
        raise PermissionError("Disabled. Start with STUDIO_TRUSTED=1 only in a trusted workspace.")


def file_route(tool: str, path: str | None, args: dict) -> tuple[str, dict]:
    if path is None:
        return tool, args
    file = Path(path)
    if not file.is_absolute() or file.suffix.lower() != ".blend" or not file.is_file():
        raise ValueError("blend_file must be an existing absolute .blend path")
    return tool + "_for_cli", {**args, "blend_file": str(file)}


def execution(req: Execute, trusted: bool) -> tuple[str, dict]:
    require_trust(trusted)
    if req.steps is not None or req.action == "batch" or "preflight" in req.model_fields_set:
        if (
            not req.steps
            or req.model_fields_set - {"steps", "action", "preflight"}
            or ("action" in req.model_fields_set and req.action != "batch")
        ):
            raise ValueError(
                "Send only steps for a batch. Omit code, target, blend_file and allow_edits."
            )
        return ACTIONS["python"], {"code": sdk_script(program(req.steps, req.preflight))}
    tool = ACTIONS["python" if req.action == "sdk" else req.action]
    if req.action in ("python", "sdk"):
        if not (req.code and req.code.strip()) or req.target is not None or req.allow_edits:
            raise ValueError(
                "Use only action and code for Python or SDK. Put result inside code. Omit target and allow_edits."
            )
        code = sdk_script(req.code) if req.action == "sdk" else req.code
        return file_route(tool, req.blend_file, {"code": code})
    if not req.target or req.blend_file or req.code:
        raise ValueError("Navigation requires target and cannot take code or blend_file")
    if req.action == "workspace":
        if req.allow_edits:
            raise ValueError("workspace cannot take allow_edits")
        return tool, {"name": req.target}
    key = "space_type" if req.action == "space" else "name"
    return tool, {key: req.target, "allow_edits": req.allow_edits}


def observation(req: Observe, trusted: bool) -> tuple[str, dict]:
    if req.kind == "rig":
        require_trust(trusted)
        if not req.target or req.model_fields_set - {"kind", "target"}:
            raise ValueError("Use rig with target only")
        return ACTIONS["python"], {
            "code": sdk_script(f"result = studio.character.analyze({req.target!r})")
        }
    if req.kind in ("contacts", "sheet"):
        require_trust(trusted)
        if not req.targets or req.target or req.blend_file or "max_bytes" in req.model_fields_set:
            raise ValueError("Use targets for live sheet or contacts")
        if req.kind == "contacts":
            if req.frames or req.views:
                raise ValueError("Use sheet for views or frames")
            code = f"result = studio.inspection.contacts({req.targets!r})"
        else:
            code = f"result = studio.review.sheet({req.targets!r},views={req.views!r},frames={req.frames!r})"
        return ACTIONS["python"], {"code": sdk_script(code)}
    if req.targets or req.views or req.frames:
        raise ValueError("targets, views and frames require sheet or contacts")
    tool = VIEWS[req.kind]
    if req.target and req.kind not in ("object", "area"):
        raise ValueError("Only object and area accept target")
    if "max_bytes" in req.model_fields_set and req.kind not in ("window", "area"):
        raise ValueError("Only window and area accept max_bytes")
    if req.blend_file:
        require_trust(trusted)
        if req.kind not in SUMMARIES:
            raise ValueError("blend_file supports only " + ", ".join(SUMMARIES))
        return file_route(tool, req.blend_file, {})
    if req.kind == "object":
        if not req.target:
            raise ValueError("object requires target")
        return tool, {"name": req.target}
    if req.kind in ("window", "area"):
        args = {"size_limit_in_bytes": req.max_bytes}
        if req.kind == "area":
            args["area_ui_type"] = req.target or "VIEW_3D"
        return tool, args
    if req.kind in ("thumbnail", "render"):
        require_trust(trusted)
        return tool, {"output_path": f"studio-{uuid4().hex}.png"}
    return tool, {}


def _compact(schema):
    """Remove redundant display hints, retaining every validation constraint."""
    if isinstance(schema, list):
        return [_compact(v) for v in schema]
    if not isinstance(schema, dict):
        return schema
    return {
        k: _compact(v)
        for k, v in schema.items()
        if k != "title" and not (k == "default" and v is None)
    }


def schema_for(model):
    schema = _compact(model.model_json_schema())
    schema.pop("description", None)
    if model is Execute:
        props = schema["properties"]
        props["action"].pop("default", None)
        props["steps"] = {
            "type": "array",
            "minItems": 1,
            "maxItems": 64,
            "items": {
                "type": "object",
                "required": ["op", "name"],
                "properties": {
                    "op": {
                        "type": "string",
                        "enum": OPS,
                    },
                    "name": {"type": "string"},
                },
            },
        }
        schema.pop("$defs", None)
        # Keep navigation-only fields out of code/step examples.
        props["allow_edits"]["description"] = (
            "Only for space/focus/focus_data navigation; never send with steps or code."
        )
        props["steps"]["items"]["properties"].update(
            {
                "size": {"type": "array", "items": {"type": "number"}},
                "location": {"type": "array", "items": {"type": "number"}},
                **{
                    field: {"type": "array", "items": {"type": "number"}}
                    for field in ("rotation", "scale", "look_at")
                },
                **{
                    field: {"type": "number"}
                    for field in ("lens", "power", "diameter", "floor", "max_move")
                },
                **{field: {"type": "string"} for field in ("bone", "target", "armature")},
                "axis": {"enum": ["X", "Y", "Z"]},
                "points": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "number"}},
                },
                "chain_length": {"type": "integer"},
                "obstacles": {"type": "array", "items": {"type": "string"}},
                "radius": {"type": "number"},
                "depth": {"type": "number"},
                "width": {"type": "number"},
                "segments": {"type": "integer"},
                "color": {"type": "string"},
                "roughness": {"type": "number"},
                "metallic": {"type": "number"},
                "clip": {"type": "string"},
                "interpolation": {"enum": ["LINEAR", "BEZIER", "CONSTANT"]},
                "keys": {"type": "array", "items": {"type": "object", "required": ["frame"]}},
            }
        )
        props["steps"]["items"]["additionalProperties"] = False
        props["steps"]["items"]["description"] = (
            "box takes full XYZ size. Bevel or material must follow creation. Each key has frame and location, rotation (radians) or scale."
        )

        schema["anyOf"] = [
            {
                "required": ["steps"],
                "properties": {
                    "action": {"const": "batch"},
                    "target": False,
                    "code": False,
                    "allow_edits": False,
                    "blend_file": False,
                },
            },
            {
                "required": ["code"],
                "properties": {
                    "action": {"enum": ["python", "sdk"]},
                    "steps": False,
                    "preflight": False,
                    "allow_edits": {"const": False},
                    "target": {"type": "null"},
                },
            },
            {
                "required": ["action", "target"],
                "properties": {
                    "action": {"enum": ["workspace", "space", "focus", "focus_data"]},
                    "steps": False,
                    "preflight": False,
                    "code": {"type": "null"},
                    "blend_file": {"type": "null"},
                },
            },
        ]
    return schema
