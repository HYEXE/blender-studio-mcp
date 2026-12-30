"""Run against an installed Blender MCP and a disposable Blender child only."""

import asyncio
import base64
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from blender_studio_mcp.routes import ACTIONS, DOCS, SUMMARIES, SYMBOL, VIEWS
from blender_studio_mcp.server import backend, backend_command, check

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def frontend(trusted, profile="full", *, recovery=None):
    env = {
        "PYTHONPATH": str(ROOT / "src"),
        "STUDIO_BACKEND": backend_command(),
        "STUDIO_PROFILE": profile,
        "STUDIO_TRANSPORT": os.environ.get("STUDIO_TRANSPORT", "direct"),
        "STUDIO_TRUSTED": "1" if trusted else "0",
        "BLENDER_MCP_PORT": os.environ["BLENDER_MCP_PORT"],
        "BLENDER_PATH": os.environ["BLENDER_PATH"],
    }
    if recovery is not None:
        env["STUDIO_RECOVERY_DIR"] = str(recovery)
    params = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "blender_studio_mcp.server"], env=env
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


@contextmanager
def disposable(directory, gui=False, *, instances=None, trace=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ["BLENDER_MCP_PORT"] = str(port)
    os.environ.setdefault("BLENDER_PATH", "blender")
    identifier = "Studio-" + secrets.token_hex(8)
    fixture = directory / "fixture.blend"
    setup = f"""
import bpy
scene = bpy.context.scene
scene.name = {identifier!r}
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.render.resolution_x = 320
scene.render.resolution_y = 240
scene.render.image_settings.file_format = 'PNG'
scene.cycles.samples = 12
bpy.ops.wm.save_as_mainfile(filepath={str(fixture)!r}, copy=True)
"""
    blender = [os.environ["BLENDER_PATH"], "--background", "--disable-autoexec"]
    subprocess.run(
        [*blender, "--factory-startup", "--python-exit-code", "1", "--python-expr", setup],
        check=True,
        timeout=180,
    )
    args = [
        *blender,
        str(fixture),
        "--command",
        "blender_mcp",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    if trace is not None:
        if gui:
            raise ValueError("Timing requires background mode")
        args[args.index("--command") : args.index("--command")] = [
            "--python-exit-code",
            "1",
            "--python",
            str(trace),
        ]
    if gui:
        # Use a separate process. Never persist this instance's bridge port.
        launch = f"""
import bpy
bpy.ops.wm.read_homefile(filepath={str(fixture)!r}, use_splash=False)
bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.show_splash = False
prefs = bpy.context.preferences.addons['bl_ext.user_default.mcp'].preferences
prefs.host = '127.0.0.1'
prefs.port = {port}
bpy.ops.blmcp.server_start()
"""
        args = [
            blender[0],
            "--disable-autoexec",
            "--window-geometry",
            "40",
            "40",
            "1000",
            "720",
            "--python-exit-code",
            "1",
            "--python-expr",
            launch,
        ]
    with (directory / "blender.log").open("w+") as log:
        proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, cwd=directory)
        try:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError("Blender exited during startup")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Blender MCP did not start")
            if instances is not None:
                instances.append(proc)
            yield fixture, identifier
        except BaseException:
            log.seek(0)
            print(log.read()[-2500:], file=sys.stderr)
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def size(tools):
    return len(
        json.dumps(
            [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
    )


async def compare(fixture, identifier):
    async with backend() as old, frontend(False) as readonly, frontend(True) as studio:
        original = (await old.list_tools()).tools
        new = (await studio.list_tools()).tools
        expected = {
            *DOCS.values(),
            SYMBOL,
            *ACTIONS.values(),
            *VIEWS.values(),
            *(n + "_for_cli" for n in [ACTIONS["python"], *SUMMARIES.values()]),
        }
        assert {t.name for t in original} == expected, "Backend tool surface changed"
        assert [t.name for t in new] == ["search", "execute", "observe"]
        print("tools, bytes:", len(original), size(original), "->", len(new), size(new), flush=True)

        async def observe(**kwargs):
            return check(await studio.call_tool("observe", kwargs))

        scene = check(await readonly.call_tool("observe", {}))
        assert scene["scene_name"] == identifier
        assert scene == check(await old.call_tool(VIEWS["scene"], {}), nested=True)
        assert (await readonly.call_tool("execute", {"code": "result={}"})).isError
        assert (await readonly.call_tool("observe", {"kind": "thumbnail"})).isError
        assert (await readonly.call_tool("observe", {"kind": "scene", "code": "pass"})).isError
        assert (await studio.call_tool("observe", {"kind": "object", "target": identifier})).isError
        print("scene, missing object, trust and extra-field checks OK", flush=True)

        member = "bpy.types.Scene.frame_current"
        resolved = check(await studio.call_tool("search", {"scope": "symbol", "query": member}))
        assert resolved["found"] and "attribute:: frame_current" in resolved["content"]
        assert "frame_current_final" not in resolved["content"]
        symbol = "bpy.ops.mesh.primitive_cube_add"
        doc = check(await studio.call_tool("search", {"scope": "symbol", "query": symbol}))
        assert doc["found"] and doc == check(await old.call_tool(SYMBOL, {"identifier": symbol}))
        hits = check(await studio.call_tool("search", {"query": "bevel", "limit": 4}))["hits"]
        assert len(hits) == 4 and {h["scope"] for h in hits} == {"api", "manual", "sdk"}
        for scope, tool in DOCS.items():
            top = check(await old.call_tool(tool, {"query": "bevel", "max_results": 4}))["hits"][0]
            assert dict(top, scope=scope) in hits
        print("symbol and both documentation corpora OK", flush=True)

        code = """
import bpy
cube = bpy.data.objects['Cube']
cube.location.x = 0.5
mat = bpy.data.materials.new('StudioTeal')
mat.diffuse_color = (0.015, 0.48, 0.4, 1)
shader = next(node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
shader.inputs['Base Color'].default_value = mat.diffuse_color
cube.data.materials.clear()
cube.data.materials.append(mat)
bevel = cube.modifiers.new('StudioEdge','BEVEL')
bevel.width = 0.15
bevel.segments = 5
bpy.context.view_layer.update()
result = {'name':cube.name, 'vertices':len(cube.data.vertices)}
"""
        created = check(await studio.call_tool("execute", {"code": code}), nested=True)
        assert created == {"name": "Cube", "vertices": 8}
        obj = await observe(kind="object", target="Cube")
        assert obj == check(await old.call_tool(VIEWS["object"], {"name": "Cube"}), nested=True)
        assert obj["location"][0] == 0.5 and obj["materials"] == ["StudioTeal"]
        assert obj["modifiers"][0]["name"] == "StudioEdge"
        assert (await studio.call_tool("execute", {"code": "raise ValueError('expected')"})).isError
        print("live execution, detail comparison and Python error OK", flush=True)

        for kind, name in SUMMARIES.items():
            current = await observe(kind=kind)
            reference = check(await old.call_tool(name, {}), nested=True)
            assert current.keys() == reference.keys() and current["status"] == "ok"
            saved = await observe(kind=kind, blend_file=str(fixture))
            assert saved["status"] == "ok"
            print(kind, "live + CLI OK", flush=True)
        cli = check(
            await studio.call_tool(
                "execute",
                {
                    "blend_file": str(fixture),
                    "code": "import bpy\nresult={'scene':bpy.context.scene.name}",
                },
            )
        )
        assert cli["result"]["scene"] == identifier
        print("CLI execution OK", flush=True)
        for kind in ("thumbnail", "render"):
            result = await studio.call_tool("observe", {"kind": kind})
            data = check(result)
            image = next(b for b in result.content if b.type == "image")
            raw = base64.b64decode(image.data, validate=True)
            assert raw.startswith(b"\x89PNG") and raw == Path(data["filepath"]).read_bytes()
            if dest := os.environ.get("STUDIO_TEST_PREVIEW"):
                with (Path(dest) / f"{kind}.png").open("xb") as f:
                    f.write(raw)
            print(kind, len(raw), "bytes OK", flush=True)


async def gui_checks(fixture, identifier):
    async with frontend(True) as studio:
        scene = check(await studio.call_tool("observe", {}))
        assert scene["scene_name"] == identifier
        layout = check(await studio.call_tool("observe", {"kind": "layout"}))
        assert layout["areas"] and layout["scene"] == identifier
        for action, target in [
            ("workspace", "Layout"),
            ("space", "VIEW_3D"),
            ("focus", "Cube"),
            ("focus_data", "Cube"),
        ]:
            result = check(
                await studio.call_tool("execute", {"action": action, "target": target}), nested=True
            )
            assert result["status"] == "ok" and not result.get("message"), result
            print(action, "OK", flush=True)
        await asyncio.sleep(0.8)
        for kind in ["window", "area"]:
            response = await studio.call_tool("observe", {"kind": kind})
            assert not response.isError, response.content[0].text
            image = next(b for b in response.content if b.type == "image")
            raw = base64.b64decode(image.data, validate=True)
            assert raw.startswith(b"\x89PNG")
            if dest := os.environ.get("STUDIO_TEST_PREVIEW"):
                with (Path(dest) / f"{kind}.png").open("xb") as f:
                    f.write(raw)
            print(kind, len(raw), "bytes OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O for assertion checks")
    gui = "--gui" in sys.argv
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp), gui) as inputs:
        asyncio.run(gui_checks(*inputs) if gui else compare(*inputs))
