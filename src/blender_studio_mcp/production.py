# SPDX-License-Identifier: GPL-3.0-or-later

"""Focused SDK tool descriptions and a resumable client for trusted local production."""

import hashlib
import json
import re
from pathlib import Path

from mcp import types

from .catalog import catalog, sdk_hits
from .jobs import ID, Delivery
from .routes import require_trust

TASKS = {
    "interaction": "Use studio.interaction for handoff, reach, audit and preview. Finish with studio.delivery.bundle(absolute_blend_path, marker_object_names, frame=...) for a new blend, same-stem animated GLB and preview.png with automatic Blender readback.",
    "asset": "Search product once. Batch changes, one optional interaction.preview(1,width=384,samples=3). Finish with result=studio.product.deliver(path). Keep automatic correction enabled unless manual exposure is requested: it reuses the same render. Python globals reset.",
    "model": "assembly.shell, modeling.box, materials.pbr, validation.mesh",
    "motion": "assembly.bake, assembly.sequence, clips.retarget, clips.evaluate, inspection.motion",
    "export": "delivery.bundle, delivery.duplicates, assembly.deliver, game.export_asset, export.load",
}


_PRODUCT = (
    "product.preflight",
    "product.review",
    "product.radial",
    "product.surface",
    "product.stage",
    "product.deliver",
)
_PHOTO = (
    "photo.ring",
    "photo.lens",
    "photo.stills",
    "photo.finish",
    "photo.rig",
    "photo.audit",
    "photo.capture",
    "assembly.checkpoint",
)
_STEPS = {
    "photo": (
        "Machine details, apply finishes, fit cameras after setting aspect, audit and render stills",
        _PHOTO,
    ),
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
    "photo": (
        "photo",
        "studio lighting",
        "photoreal",
        "knurl",
        "실사",
        "널링",
        "접사",
        "제품 사진",
        "스튜디오 조명",
    ),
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
    if q in ("product", "studio.product", "product.*", "studio.product.*", "제품 제작"):
        return {
            "hits": [
                {
                    "name": n,
                    "signature": entries[n]["signature"],
                    "description": entries[n]["description"].split(". ")[0],
                }
                for n in (*_PRODUCT, "photo.ring", "photo.lens", "photo.audit")
            ],
            "truncated": False,
        }
    if q in ("photo", "photo.*", "studio.photo", "studio.photo.*"):
        return {"hits": [{"scope": "sdk", **entries[n]} for n in _PHOTO], "truncated": False}
    if q in {"plan", "계획", "workflow"}:
        selected = {
            "asset": ["model", "photo", "motion", "review", "export"],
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
    if task == "asset" and "photo" in selected:
        wanted = list(dict.fromkeys((*_PRODUCT, *wanted)))
    return {
        "plan": [_STEPS[group][0] for group in selected],
        "hits": [{"name": n, "signature": entries[n]["signature"]} for n in wanted],
        "truncated": False,
    }


def inventory(task, trusted, *, jobs=False):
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
    tools = [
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
            "Scene or one object. changes=true returns changed scene fields since previous observe."
            if task == "asset"
            else "Scene or one exact object.",
            {"target": text, "changes": {"type": "boolean"}}
            if task == "asset"
            else {"target": text},
            [],
        ),
    ]

    if jobs and trusted and task == "asset":
        key = {"type": "string", "pattern": ID}
        launch, watch = tools[1:]
        launch.description += " For long paired stills submit job_id + delivery instead of code. Retry only the same ID and options. cancel_job stops a private worker before publication."
        launch.inputSchema["properties"].update(
            job_id=key, delivery=Delivery.model_json_schema(), cancel_job=key
        )
        launch.inputSchema["required"] = []
        watch.description += (
            " For job status and final receipt pass job_id with optional wait_seconds."
        )
        watch.inputSchema["properties"].update(
            job_id=key, wait_seconds={"type": "integer", "minimum": 0, "maximum": 20}
        )
    return tools


def route(name, args, trusted):
    if name == "search":
        return {"query": args["query"], "scope": "sdk", "limit": 3}
    if name == "execute":
        require_trust(trusted)
        return {"action": "sdk", "code": args["code"]}
    if name == "observe":
        if args.get("changes") and "target" in args:
            raise ValueError("Scene changes cannot target one object")
        args = {k: v for k, v in args.items() if k != "changes"}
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
