# SPDX-License-Identifier: GPL-3.0-or-later

"""Focused SDK tool descriptions and a resumable client for trusted local production."""

import hashlib
import json
import re
from pathlib import Path

from mcp import types

from .catalog import catalog, sdk_hits
from .routes import require_trust

TASKS = {
    "interaction": "Use studio.interaction for handoff, reach, audit and preview. Finish with studio.delivery.bundle(absolute_blend_path, marker_object_names, frame=...) for a new blend, same-stem animated GLB and preview.png with automatic Blender readback.",
    "asset": "Use studio.modeling, materials and animation. Check camera with delivery.visibility and interaction.preview. Finish with studio.delivery.bundle(absolute_blend_path, marker_object_names, frame=...) for new blend, animated GLB and preview.png.",
    "model": "assembly.shell, modeling.box, materials.pbr, validation.mesh",
    "motion": "assembly.bake, assembly.sequence, clips.retarget, clips.evaluate, inspection.motion",
    "export": "delivery.bundle, delivery.duplicates, assembly.deliver, game.export_asset, export.load",
}


_STEPS = {
    "model": (
        "Build geometry and assign materials",
        ("modeling.box", "modeling.sphere", "modeling.cylinder", "modeling.bevel", "materials.pbr"),
    ),
    "motion": (
        "Animate poses or keyframes",
        ("animation.keyframe", "assembly.bake", "clips.retarget"),
    ),
    "interaction": (
        "Animate the prop first, then bind fresh hands to its sockets and audit",
        ("interaction.handoff", "interaction.reach", "interaction.audit"),
    ),
    "review": (
        "Inspect projection, occlusion and camera previews before writing",
        ("delivery.visibility", "interaction.preview"),
    ),
    "export": (
        "Write once and verify a single scene clip",
        ("delivery.bundle", "interaction.export_scene", "assembly.checkpoint"),
    ),
}
_TERMS = {
    "model": (
        "mesh",
        "material",
        "model",
        "primitive",
        "build",
        "모델",
        "재질",
        "만들",
        "제작",
        "건축",
        "제품",
        "환경",
        "product",
        "architecture",
        "landscape",
    ),
    "motion": ("animate", "motion", "keyframe", "rig", "애니", "동작", "리깅"),
    "interaction": (
        "interaction",
        "handoff",
        "transfer",
        "prop",
        "건네",
        "전달",
        "인계",
        "잡",
        "접촉",
    ),
    "review": (
        "review",
        "render",
        "preview",
        "camera",
        "occlusion",
        "렌더",
        "카메라",
        "가림",
        "미리",
    ),
    "export": ("deliver", "export", "glb", "save", "내보", "저장", "출력"),
}


def guidance(query, task):
    """Resolve specific names first, then goal phrases and related SDK groups."""
    q = query.casefold().strip()
    entries = {e["name"]: e for e in catalog()}
    names = list(
        dict.fromkeys(t.removeprefix("studio.").strip("()") for t in re.split(r"[,;\s]+", q) if t)
    )
    if names and all(n in entries for n in names):
        return {
            "hits": [{"scope": "sdk", **entries[n]} for n in names[:12]],
            "truncated": len(names) > 12,
        }
    if q in {"plan", "계획", "workflow"}:
        selected = {
            "asset": ["model", "motion", "review", "export"],
            "interaction": ["model", "interaction", "review", "export"],
            "model": ["model", "review"],
            "motion": ["motion", "review"],
            "export": ["export"],
        }[task]
    else:
        selected = [key for key, terms in _TERMS.items() if any(term in q for term in terms)]
    if not selected:
        return sdk_hits(query, 6)
    if "model" in selected and "export" in selected:
        selected = list(dict.fromkeys([*selected, "review"]))
        selected = [k for k in _STEPS if k in selected]
    if "interaction" in selected:
        selected = list(dict.fromkeys([*selected, "review", "export"]))
    wanted = list(dict.fromkeys(n for group in selected for n in _STEPS[group][1]))
    return {
        "plan": [_STEPS[group][0] for group in selected],
        "hits": [{"name": n, "signature": entries[n]["signature"]} for n in wanted],
        "truncated": False,
    }


def inventory(task, trusted):
    if task not in TASKS:
        raise ValueError("Invalid STUDIO_TASK")

    def tool(name, description, props, required):
        return types.Tool(
            name=name,
            description=description,
            inputSchema={
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
            annotations=types.ToolAnnotations(readOnlyHint=name != "execute"),
        )

    text = {"type": "string", "minLength": 1, "maxLength": 512}
    return [
        tool(
            "search",
            "Get a plan and grouped SDK signatures in one query. Describe your goal, use plan, or comma-separated function names.",
            {"query": text},
            ["query"],
        ),
        tool(
            "execute",
            ("Trusted SDK Python. Set result to a dict. " if trusted else "Disabled. ")
            + TASKS[task],
            {"code": {"type": "string", "minLength": 1, "maxLength": 65536}},
            ["code"],
        ),
        tool(
            "observe",
            "Omit target for the scene. Otherwise supply one exact object name.",
            {"target": text},
            [],
        ),
    ]


def route(name, args, trusted):
    if name == "search":
        return {"query": args["query"], "scope": "sdk", "limit": 3}
    if name == "execute":
        require_trust(trusted)
        return {"action": "sdk", "code": args["code"]}
    if name == "observe":
        return {"kind": "object", **args} if args else {"kind": "scene"}
    raise ValueError("Unknown production tool")


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _plan_digest(prefix):
    return hashlib.sha256(json.dumps(prefix).encode()).hexdigest()


def _check_stages(stages):
    if not stages or any(
        not re.fullmatch("[a-z][a-z0-9_]{0,31}", label)
        or not isinstance(code, str)
        or not code.strip()
        for label, code in stages.items()
    ):
        raise ValueError("Use a nonempty mapping of named stages and SDK code")


async def produce(execute, stages, folder, *, resume=None, verify=None):
    """Run trusted SDK stages once, checkpoint each success and resume in a freshly reopened file.

    execute is an async SDK code -> result dict adapter. verify(stage, result) is synchronous.
    """
    root = Path(folder).resolve()
    _check_stages(stages)
    if resume is not None and resume not in stages:
        raise ValueError("Unknown resume point")
    if resume is None:
        root.mkdir()
    records = {}
    prefix = []
    restoring = resume is not None
    for label, code in stages.items():
        prefix.append((label, code))
        plan = _plan_digest(prefix)
        file = root / (label + ".blend")
        record = root / (label + ".json")
        if restoring:
            row = json.loads(record.read_text())
            if row["plan"] != plan or row["sha256"] != _digest(file):
                raise ValueError("Stage or checkpoint changed")
            records[label] = row["result"]
            if resume == label:
                verified = await execute(
                    "import bpy\nresult={'file':bpy.data.filepath,'dirty':bpy.data.is_dirty}"
                )
                if verified["dirty"] or Path(verified["file"]).resolve() != file:
                    raise ValueError(
                        "Reopen the exact clean checkpoint in a separate Blender instance"
                    )
                restoring = False
            continue
        if file.exists() or record.exists() or file.is_symlink() or record.is_symlink():
            raise FileExistsError(label)
        result = await execute(code)
        if verify is not None and not verify(label, result):
            raise ValueError(f"Stage rejected: {label}")
        await execute(f"result=studio.assembly.checkpoint({str(file)!r})")
        row = {"plan": plan, "sha256": _digest(file), "result": result}
        with record.open("x", encoding="utf-8") as stream:
            json.dump(row, stream, ensure_ascii=False)
        records[label] = result
    return records


def reuse_prefix(stages, source, destination):
    """Copy only the matching checkpoint prefix to a fresh local branch.

    Reopen the returned file, then call produce with resume=label. Stage strings must
    contain all semantic inputs. External output files are not copied or validated.
    """
    import shutil

    _check_stages(stages)
    source = Path(source).resolve(strict=True)
    target = Path(destination).resolve()
    prefix = []
    copies = []
    for label, code in stages.items():
        prefix.append((label, code))
        record = source / (label + ".json")
        file = source / (label + ".blend")
        if not record.exists():
            break
        if record.is_symlink() or file.is_symlink():
            raise ValueError("Refusing symlinked checkpoint")
        row = json.loads(record.read_text(encoding="utf-8"))
        if row["plan"] != _plan_digest(prefix):
            break
        if _digest(file) != row["sha256"]:
            raise ValueError("Checkpoint changed")
        copies.append((file, record, row["sha256"]))
    if not copies:
        return None
    target.mkdir()
    for file, record, digest in copies:
        for src in (file, record):
            with src.open("rb") as original, (target / src.name).open("xb") as output:
                shutil.copyfileobj(original, output)
        if _digest(target / file.name) != digest:
            raise ValueError("Copy did not match its source")
    return {"label": file.stem, "file": str(target / file.name), "reused": len(copies)}
