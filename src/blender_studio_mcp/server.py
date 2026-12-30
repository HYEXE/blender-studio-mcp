# SPDX-License-Identifier: GPL-3.0-or-later

"""Local stdio frontend. Keep a single upstream MCP session alive for the client."""

import asyncio
import base64
import json
import os
import re
import shutil
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import timedelta
from itertools import zip_longest
from pathlib import Path

from jsonschema.validators import Draft202012Validator
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from . import guided, production
from .bridge import execute_local
from .catalog import sdk_hits, sdk_script, take_preview
from .discovery import backend_command, blender_command
from .jobs import Jobs
from .previews import PreviewPolicy
from .recovery import Journal
from .routes import (
    DOCS,
    SYMBOL,
    TOOLS,
    Execute,
    Observe,
    Search,
    execution,
    observation,
    schema_for,
)
from .sheets import contact_sheet


@asynccontextmanager
async def backend():
    port = int(os.environ.get("BLENDER_MCP_PORT", "9876"))
    if not 1024 <= port <= 65535:
        raise ValueError("Invalid BLENDER_MCP_PORT")
    env = {
        "BLENDER_MCP_HOST": "127.0.0.1",
        "BLENDER_MCP_PORT": str(port),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if (binary := blender_command()) != "blender":
        env["BLENDER_PATH"] = binary
    params = StdioServerParameters(command=backend_command(), env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


def output(data: dict) -> types.CallToolResult:
    return types.CallToolResult(
        structuredContent=data,
        content=[
            types.TextContent(
                type="text", text=json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            )
        ],
    )


def check(reply: types.CallToolResult, *, nested: bool = False) -> dict:
    if reply.isError:
        raise RuntimeError(
            next((b.text for b in reply.content if b.type == "text"), "Backend error")
        )
    data = reply.structuredContent
    if not isinstance(data, dict):
        raise TypeError("Expected structured response from Blender MCP 1.0.3")
    if nested:
        if data.get("status") != "ok":
            raise RuntimeError(data.get("message") or "Blender request failed")
        data = data.get("result")
        if not isinstance(data, dict):
            raise RuntimeError("Missing Blender result")
    return data


def summary(data: dict) -> dict:
    if data.get("status") == "error":
        raise RuntimeError(data.get("message") or "Blender operation failed")
    return data


def local_reference(parent, executable):
    """Read a large RST from the configured 1.0.3 virtualenv, if unambiguous."""
    if not re.fullmatch(r"bpy\.types\.[A-Za-z][A-Za-z0-9_]*", parent):
        return None
    try:
        command = Path(shutil.which(executable) or executable).resolve(strict=True)
        if command.name != "blender-mcp" or command.parent.name != "bin":
            return None
        root = command.parent.parent
        packages = list(root.glob("lib/python*/site-packages/blender_mcp-1.0.3.dist-info"))
        if len(packages) != 1 or not (root / "pyvenv.cfg").is_file():
            return None
        data = packages[0].parent / "blmcp" / "data" / "api"
        file = data / (parent + ".rst")
        if (
            file.resolve(strict=True) != file
            or not file.is_file()
            or file.stat().st_size > 1024 * 1024
        ):
            return None
        return file.read_text(encoding="utf-8")
    except (OSError, UnicodeError, RuntimeError):
        return None


async def lookup(call, query: str, executable=None) -> dict:
    data = check(await call(SYMBOL, {"identifier": query}))
    # In 1.0.3 the symbol parser sometimes sees just the enclosing RST class.
    parent, _, member = query.rpartition(".")
    if data.get("kind") != "partial" or data.get("parent") != parent or not member.isidentifier():
        return data
    document = check(await call(SYMBOL, {"identifier": parent}))
    content = document.get("content", "")
    pattern = re.compile(
        r"^( +)\.\. (?:attribute|data|method|classmethod|staticmethod):: "
        + re.escape(member)
        + r"(?:\(|\s|$)"
    )
    # Large RST files are summarized upstream. Search only this file and
    # require a matching directive, never a coincidental mention in prose.
    if executable and content.startswith("File too large to inline"):
        local = local_reference(parent, executable)
        if local and any(pattern.match(line) for line in local.splitlines()):
            content = local
    if content.startswith("File too large to inline"):
        hits = check(
            await call(DOCS["api"], {"query": f"api/{parent} {member}", "max_results": 20})
        )
        for hit in hits["hits"]:
            if hit["path"] != f"api/{parent}.rst":
                continue
            for block in re.split(r"(?m)(?=^\.\. \w+:: )", hit["text"]):
                if pattern.match(" " + block):
                    return {
                        "kind": "definition",
                        "found": True,
                        "identifier": query,
                        "source": parent,
                        "content": block.strip(),
                    }
        return data
    lines = content.splitlines()
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            end = i + 1
            while end < len(lines):
                next_line = lines[end]
                if next_line.strip() and not next_line.startswith(match[1] + " "):
                    break
                end += 1
            return {
                "kind": "definition",
                "found": True,
                "identifier": query,
                "source": parent,
                "content": "\n".join(lines[i:end]).strip(),
            }
    return data


async def search(call, req: Search) -> dict:
    query = req.query.strip()
    if req.scope == "sdk":
        if req.index is not None or req.context:
            raise ValueError("sdk accepts only query and limit")
        return sdk_hits(query, req.limit)
    if req.scope == "symbol":
        if req.index is not None or req.context or "limit" in req.model_fields_set:
            raise ValueError("symbol takes only query and scope")
        return await lookup(call, query, backend_command())
    if req.scope == "all" and req.index is not None:
        raise ValueError("Specify api or manual to expand an index")
    sources = DOCS if req.scope == "all" else {req.scope: DOCS[req.scope]}
    groups = []
    more = False
    for source, name in sources.items():
        args = {
            "query": query,
            "context": req.context,
            "index": req.index,
            "max_results": max(req.limit, (req.index or 0) + 1),
        }
        data = check(await call(name, args))
        more |= data["truncated"]
        groups.append([dict(hit, scope=source) for hit in data["hits"]])
    if req.scope == "all":
        local = sdk_hits(query, req.limit)
        groups.append(local["hits"])
        more |= local["truncated"]
    # Corpus-specific relevance scores have different scales. Interleave ranked lists.
    hits = [hit for pair in zip_longest(*groups) for hit in pair if hit is not None]
    return {"hits": hits[: req.limit], "truncated": more or len(hits) > req.limit}


def render_reply(data: dict, filename: str) -> types.CallToolResult:
    path = Path(data.get("filepath") or "")
    if not path.is_absolute() or path.name != filename or path.parent.name != "blender_mcp":
        raise RuntimeError("Unexpected Blender scratch output path")
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("Blender did not produce a regular image")
    reply = output(data)
    with path.open("rb") as stream:
        image = stream.read(750001)
    mime = "image/png" if image.startswith(b"\x89PNG\r\n\x1a\n") else None
    if image.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    if mime and len(image) <= 750000:
        reply.content.append(
            types.ImageContent(
                type="image", data=base64.b64encode(image).decode("ascii"), mimeType=mime
            )
        )
    else:
        return output(
            {
                **data,
                "inline": False,
                "reason": "Use the scratch file for large or non-PNG/JPEG renders",
            }
        )
    return reply


def _sdk_reply(data, *, wrap):
    image = contact_sheet(data) if "_studio_tiles" in data else take_preview(data)
    result = output({"result": data} if wrap else data)
    if image:
        result.content.append(image)
    return result


SCHEMAS = {name: schema_for(model) for name, model in TOOLS.items()}
VALIDATORS = {name: Draft202012Validator(schema) for name, schema in SCHEMAS.items()}


class Studio:
    def __init__(
        self,
        session: ClientSession,
        trusted: bool,
        *,
        direct_port=None,
        guided_only=False,
        task=None,
        journal=None,
        max_executions=0,
        jobs=None,
    ):
        self.session = session
        self.trusted = trusted
        self.lock = asyncio.Lock()
        self.direct_port = direct_port
        self.documents = OrderedDict()
        self.cache_bytes = 0
        self.guided_only = guided_only
        if max_executions < 0 or (journal is not None and not trusted):
            raise ValueError("Check trust and execution limits")
        self.journal = journal
        self.max_executions = max_executions
        self.executions = 0
        self.task = task
        self.jobs = jobs if task == "asset" and trusted else None
        self.previews = PreviewPolicy()
        self.last_scene = None
        self.validators = VALIDATORS
        if task is not None:
            self.validators = {
                t.name: Draft202012Validator(t.inputSchema)
                for t in production.inventory(task, trusted, jobs=self.jobs is not None)
            }
        if guided_only:
            self.validators = {**VALIDATORS, "execute": Draft202012Validator(guided.schema())}

    async def call(self, name, args):
        if name == "execute_blender_code" and self.direct_port is not None:
            return output(await execute_local(args["code"], self.direct_port, trusted=self.trusted))
        return await self.session.call_tool(name, args, read_timeout_seconds=timedelta(seconds=320))

    async def _save(self, code):
        return check(await self.call("execute_blender_code", {"code": code}), nested=True)

    async def _run(self, req, tool, params):
        snapshot = self.journal if tool == "execute_blender_code" and not req.preflight else None
        if self.max_executions and self.executions >= self.max_executions:
            raise RuntimeError("Session execution limit reached. No request sent.")
        if snapshot and not snapshot.latest:
            try:
                await snapshot.capture(self._save)
            except (OSError, TypeError, ValueError, RuntimeError) as exc:
                raise RuntimeError("Initial recovery save failed. No edit sent.") from exc
        self.executions += 1
        try:
            reply = await self.call(tool, params)
            if snapshot:
                check(reply, nested=True)
        except (OSError, TypeError, ValueError, RuntimeError) as exc:
            if snapshot:
                detail = (
                    str(exc).strip().splitlines()[-1][:175]
                    if str(exc).strip()
                    else type(exc).__name__
                )
                raise RuntimeError(f"{detail} Inspect before retry. {snapshot.hint()}") from exc
            raise
        if snapshot:
            try:
                await snapshot.capture(self._save)
            except (OSError, TypeError, ValueError, RuntimeError) as exc:
                raise RuntimeError(
                    f"Edit succeeded but recovery save failed. Do not repeat. {snapshot.hint()}"
                ) from exc
        return reply

    async def _find(self, req):
        key = (req.model_dump_json(), tuple(sorted(req.model_fields_set)))
        if key in self.documents:
            self.documents.move_to_end(key)
            return self.documents[key][0].model_copy(deep=True)
        reply = output(await search(self.call, req))
        size = len(reply.content[0].text.encode())
        if size <= 262144:
            self.documents[key] = (reply.model_copy(deep=True), size)
            self.cache_bytes += size
            while self.cache_bytes > 2097152 or len(self.documents) > 128:
                _, (_, n) = self.documents.popitem(last=False)
                self.cache_bytes -= n
        return reply

    async def handle(self, name, args):
        try:
            if name not in VALIDATORS:
                raise ValueError("Unknown tool")
            issue = next(self.validators[name].iter_errors(args), None)
            if issue:
                location = ".".join(map(str, issue.path)) or name
                raise ValueError(
                    f"Invalid {location}: {issue.validator} constraint. Check required fields and remove extras."
                )
            reply = await self.dispatch(name, args)
            if self.task == "asset" and name in ("execute", "observe"):
                reply = self.previews.apply(reply, compact=True)
            return reply
        except (
            ValidationError,
            ValueError,
            TypeError,
            RuntimeError,
            PermissionError,
            OSError,
        ) as exc:
            if isinstance(exc, PermissionError):
                hint = "This session is read-only. Do not retry a write."
            elif self.task is not None:
                hint = "Use SDK search(query), observe(target) or execute(code). Inspect before any repeat."
            elif self.guided_only and name == "execute":
                hint = "Send only steps, each with op and name. box needs size; animate needs clip and keys. No code, action or result field."
            elif name == "execute":
                hint = 'Use steps alone for SDK edits, e.g. {"steps":[{"op":"sphere","name":"Orb","radius":1}]}. Otherwise use action and code only. No result or allow_edits field. Check scene before retry.'
            elif name == "search":
                hint = (
                    "Use scope=sdk with query and optional limit, or scope=symbol with query only."
                )
            else:
                hint = "Use observe with kind=object and target, or kind=scene."
            if isinstance(exc, ValidationError):
                error = "; ".join(
                    ".".join(map(str, v["loc"])) + " " + v["msg"]
                    for v in exc.errors(include_input=False)[:3]
                )
            else:
                error = (
                    str(exc).strip().splitlines()[-1][:420]
                    if str(exc).strip()
                    else type(exc).__name__
                )
            return types.CallToolResult(
                isError=True, content=[types.TextContent(type="text", text=error + " " + hint)]
            )

    async def _snapshot(self, path, options):
        if self.max_executions and self.executions >= self.max_executions:
            raise RuntimeError("Session execution limit reached. No request sent.")
        code = f"""
import bpy
from pathlib import Path
scene=bpy.context.scene
for name in ({options["hero"]!r},{options["macro"]!r}):
    if name not in scene.objects or scene.objects[name].type!='CAMERA':
        raise ValueError('Missing delivery camera')
if any(p and not Path(p).is_absolute() for p in bpy.utils.blend_paths(packed=False)):
    raise ValueError('Pack relative assets before background delivery')
result=studio.assembly.checkpoint({str(path)!r})
"""
        self.executions += 1
        info = await self._save(sdk_script(code))
        if path.is_symlink() or not path.is_file() or path.stat().st_size != info.get("bytes"):
            raise ValueError("Incomplete job snapshot")

    async def _job(self, name, args):
        if not self.jobs:
            raise ValueError("Background delivery requires trusted asset mode and STUDIO_JOB_DIR")
        fields = set(args)
        if name == "observe" and "job_id" in fields and fields <= {"job_id", "wait_seconds"}:
            return output(await self.jobs.wait(args["job_id"], args.get("wait_seconds", 0)))
        if name == "execute" and fields == {"cancel_job"}:
            return output(self.jobs.cancel(args["cancel_job"]))
        if name == "execute" and fields == {"job_id", "delivery"}:
            async with self.lock:
                return output(
                    await self.jobs.submit(args["job_id"], args["delivery"], self._snapshot)
                )
        raise ValueError("Use either a delivery job, a status query or a cancellation alone")

    async def dispatch(self, name: str, args: dict) -> types.CallToolResult:
        if name not in TOOLS:
            raise ValueError("Unknown Studio tool")
        if (
            self.guided_only
            and name == "execute"
            and (set(args) - {"steps", "preflight"} or not args.get("steps"))
        ):
            raise ValueError("Guided mode allows only SDK steps")
        if self.task is not None and set(args).intersection(
            {"job_id", "delivery", "cancel_job", "wait_seconds"}
        ):
            return await self._job(name, args)
        if self.task is not None and name == "execute" and not args.get("code"):
            raise ValueError("Supply code or a delivery job")
        if self.task is not None:
            delta = name == "observe" and args.get("changes", False)
            args = production.route(name, args, self.trusted)
        req = TOOLS[name].model_validate(args)
        async with self.lock:
            if isinstance(req, Search):
                if self.task is not None:
                    return output(production.guidance(req.query, self.task))
                return await self._find(req)
            if isinstance(req, Execute):
                tool, params = execution(req, self.trusted)
                reply = await self._run(req, tool, params)
                if req.action == "sdk" or req.steps is not None:
                    data = check(reply, nested=not req.blend_file)
                    return _sdk_reply(data, wrap=True)
                if req.blend_file:
                    return output({"result": check(reply)})
                data = check(reply, nested=True)
                if req.action != "python":
                    summary(data)
                return reply
            if isinstance(req, Observe):
                tool, params = observation(req, self.trusted)
                reply = await self.call(tool, params)
                if req.kind in ("contacts", "sheet", "rig"):
                    return _sdk_reply(check(reply, nested=True), wrap=False)
                if req.kind in ("window", "area"):
                    if not reply.isError and not any(b.type == "image" for b in reply.content):
                        raise RuntimeError("Expected a screenshot")
                    return reply
                data = summary(check(reply, nested=not req.blend_file))
                if req.kind in ("thumbnail", "render"):
                    return render_reply(data, params["output_path"])
                if self.task == "asset" and req.kind == "scene":
                    previous = self.last_scene
                    self.last_scene = data
                    if delta and previous is not None:
                        return output(
                            {
                                "changed": {
                                    k: v
                                    for k, v in data.items()
                                    if previous.get(k) != v or k not in previous
                                },
                                "removed": sorted(previous.keys() - data.keys()),
                            }
                        )
                return output(data)
            raise TypeError("Unsupported input")


async def serve():
    trusted = os.environ.get("STUDIO_TRUSTED") == "1"
    profile = os.environ.get("STUDIO_PROFILE", "full")
    if profile not in ("full", "guided", "production"):
        raise ValueError("Set STUDIO_PROFILE to full, guided or production")
    restricted = profile == "guided"
    task = os.environ.get("STUDIO_TASK", "asset") if profile == "production" else None
    server = Server(
        "blender-studio-mcp",
        version="1.0.0",
        instructions="Inspect with observe({}) first. Batch edits. Default product.deliver(path) checks and corrects exposure without extra Cycles passes. Use delivery.bundle for animation. Return small dicts, no base64. Never replay uncertain edits."
        if task is not None
        else guided.GUIDE
        + (" Trusted steps enabled." if trusted else " Read-only. Writes and renders disabled.")
        if restricted
        else (
            "Inspect before editing. Never overwrite or delete without consent. "
            "Use observe(kind=object,target=NAME) for details. For creation and animation always use execute with ONLY steps, a JSON array of SDK operations. "
            'Example {"steps":[{"op":"box","name":"Panel","size":[3,2,1],"location":[0,0,0]},{"op":"bevel","name":"Panel","width":0.1,"segments":4}]}. '
            'Use one box step per part. Sizes are full dimensions. Animate an object with {"steps":[{"op":"animate","name":"Panel","clip":"Lift","interpolation":"LINEAR","keys":[{"frame":2,"location":[0,0,0]},{"frame":30,"location":[0,0,2]}]}]}. '
            "Names are returned automatically. Never pass result or allow_edits with steps. For other jobs search(scope=sdk), then execute(action=sdk,code=...). "
            + (
                "Trusted execution enabled."
                if trusted
                else "Read-only. Execution, renders and file opening disabled."
            )
        ),
    )

    @server.list_tools()
    async def list_tools():
        if task is not None:
            return production.inventory(task, trusted, jobs=studio.jobs is not None)
        return [
            types.Tool(
                name=name,
                description=guided.DESCRIPTION
                if name == "execute" and restricted
                else model.__doc__,
                inputSchema=guided.schema() if name == "execute" and restricted else SCHEMAS[name],
                annotations=types.ToolAnnotations(
                    readOnlyHint=name == "search" or (name == "observe" and not trusted)
                ),
            )
            for name, model in TOOLS.items()
        ]

    async with backend() as session, stdio_server() as streams:
        route = os.environ.get("STUDIO_TRANSPORT", "direct")
        if route not in ("direct", "backend"):
            raise ValueError("Use STUDIO_TRANSPORT=direct or backend")
        port = (
            int(os.environ.get("BLENDER_MCP_PORT", "9876"))
            if trusted and route == "direct"
            else None
        )
        directory = os.environ.get("STUDIO_RECOVERY_DIR")
        journal = (
            Journal(directory, int(os.environ.get("STUDIO_RECOVERY_KEEP", "3")))
            if trusted and directory
            else None
        )
        job_root = os.environ.get("STUDIO_JOB_DIR")
        jobs = (
            Jobs(job_root, blender_command()) if task == "asset" and trusted and job_root else None
        )
        studio = Studio(
            session,
            trusted,
            direct_port=port,
            jobs=jobs,
            guided_only=restricted,
            task=task,
            journal=journal,
            max_executions=int(os.environ.get("STUDIO_MAX_EXECUTIONS", "0")),
        )
        # handle validates against precompiled schemas, then Pydantic and operation rules.
        server.call_tool(validate_input=False)(studio.handle)
        await server.run(*streams, server.create_initialization_options())


def main():
    import sys

    if sys.argv[1:2] == ["doctor"]:
        from .doctor import main as doctor

        return doctor(sys.argv[2:])
    if sys.argv[1:2] == ["setup"]:
        from .setup_client import main as setup

        return setup(sys.argv[2:])
    if sys.argv[1:] in (["--help"], ["-h"]):
        print("blender-studio-mcp [doctor [--live] | setup --client {codex,claude,json}]")
        return
    asyncio.run(serve())


if __name__ == "__main__":
    main()
