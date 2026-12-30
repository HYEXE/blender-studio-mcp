# Blender Studio MCP · Configuration reference

[Overview](README.md) · [한국어](README.ko.md) · [GPL-3.0-or-later](LICENSE)

[1.0.0](docs/phase-15.md) includes the [production workflow](docs/phase-13.md) and [product photography](docs/phase-12.md) for 72 SDK functions. The public RC2 wheel provides 59. In the production profile, search for `plan` or a comma-separated list of SDK functions. Check camera framing with `delivery.visibility` and export an animated scene with `delivery.bundle`. A separate Blender process checks the GLB clip, timing and object marker positions before any new output names are published.

[Candidate guide](docs/phase-10.md) · [Contributing](CONTRIBUTING.md) · [Reproduction](benchmarks/README.md) · [Security](SECURITY.md)

## Recovery

Set STUDIO_RECOVERY_DIR to a private absolute path to retain per-session snapshots for trusted live edits. After an interruption, run `blender-studio-recover SESSION_DIRECTORY --output NEW_FILE.blend` and inspect the new copy in a separate Blender process. The original stays in place. The optional STUDIO_MAX_EXECUTIONS limit counts dispatched execute calls. The default is unlimited. See [recovery details](docs/phase-11.md).

## Prerequisites

- Python 3.11 or later, plus a Python package installer.
- A separate installation of [Blender Lab MCP](https://www.blender.org/lab/mcp-server/) with its matching Blender add-on. The tested distribution is `blender-mcp` 1.0.3 with the `blmcp` Python module. Projects with similar names may use incompatible protocols. This package does not include the upstream server or add-on.
- The local bridge must be running for scene operations. The SDK path must be readable from the same machine. Search uses local documents and the SDK catalog.

## Install the local build

Use a dedicated environment. From a source checkout with uv, run `uv sync --locked` and `uv run --locked blender-studio-mcp`. Alternatively, from a directory containing the locally built wheel, run the following commands.

```sh
python -m venv .venv
.venv/bin/python -m pip install ./blender_studio_mcp_server-1.0.1-py3-none-any.whl
.venv/bin/blender-studio-doctor
.venv/bin/blender-studio-mcp
```

On Windows use `.venv\Scripts\python.exe` and `.venv\Scripts\blender-studio-mcp.exe`. The server waits for JSON-RPC on stdin. Register it in your MCP client with absolute paths, replacing the sample values below. Keep your existing Blender entry unchanged if you still use it.

```json
{
  "mcpServers": {
    "blender_studio": {
      "command": "/absolute/path/to/.venv/bin/blender-studio-mcp",
      "env": {
        "STUDIO_BACKEND": "/absolute/path/to/blender-mcp",
        "BLENDER_PATH": "/absolute/path/to/blender",
        "BLENDER_MCP_PORT": "9876",
        "STUDIO_TRUSTED": "0"
      }
    }
  }
}
```

The backend is started as a child process. If `STUDIO_BACKEND` is unset, the server searches PATH and then `~/.local/bin/blender-mcp`. Use a trusted installation and set the absolute executable path explicitly. The add-on connection uses 127.0.0.1. Enabling both servers exposes both tool catalogs to clients that load all tools.

## Profiles and transport

The default full profile retains the Python, SDK and navigation actions. Set `STUDIO_PROFILE=guided` before launching to limit execute to validated SDK steps. Both profiles require `STUDIO_TRUSTED=1` for edits. Use this example on a disposable scene.

```json
{"steps":[{"op":"box","name":"Shelf","size":[1.4,0.35,0.05],"location":[0,0,1]},{"op":"bevel","name":"Shelf","width":0.01,"segments":3}]}
```

Batch supports box, cylinder, sphere, bevel, material, animate, transform, wood, camera, area_light, chain, ik, bind and place. Add `preflight: true` to check a plan without editing. Omit it to apply once. Use observe with kind=rig and an armature target to check the skeleton. See the [Guided workflow](docs/phase-7.md). Sizes are full dimensions. Give each new object a unique name. Bevel and material refer to new meshes in the same batch. An animate step needs clip and keys with ascending integer frame numbers and XYZ location, rotation or scale. It will not replace an existing action. Do not send a top-level result or navigation fields.

By default, trusted current-scene code calls go directly to the loopback Blender Lab add-on. Use `STUDIO_TRANSPORT=backend` to route through the original server. The upstream executable remains a prerequisite. No write is automatically retried. Compiled SDK files are reused inside Blender with fresh module globals. Only documentation results are cached by the server.

## First session (full profile)

1. Call `search` with `{"scope":"sdk","query":"modeling.box"}` for the signature and example.
2. Call `observe` with `{"kind":"scene"}` or `{"kind":"object","target":"Cube"}` to inspect the active scene.
3. Only in a trusted test session, change `STUDIO_TRUSTED` to `1` and restart. Call `execute` with this JSON.

```json
{"action":"sdk","code":"from studio import modeling, rendering\ntop = modeling.box('Top', (1.6, 0.8, 0.08), (0, 0, 0.76))\nmodeling.bevel(top, 0.015, 4)\nresult = rendering.preview(top)"}
```

4. Inspect the returned image. To compare angles, call `observe` with `{"kind":"sheet","targets":["Top"],"views":["front","top","perspective"]}`.

The default `python` action runs ordinary Blender Python. The `sdk` action makes `studio` available for one call. Assign a JSON-compatible dictionary to `result`. Variables do not persist across calls, but scene changes do. If a module called `studio` already exists, the SDK refuses the call.

## Trust boundary and limits

Read-only mode allows scene and window inspection, including potentially sensitive file paths and screenshots. It blocks arbitrary execution, UI navigation, renders, file opening, contact checks and contact sheets through this front end. Other clients and the original bridge retain their own permissions.

Trusted mode runs arbitrary Python with local user privileges. Neither the SDK nor a background Blender process provides OS isolation. Work on a copy and inspect the scene after an error or timeout before retrying. Position and action checkpoints cover specific edits only. They cannot restore whole files.

The reference environment is macOS, Blender 5.3.1 and Blender Lab MCP 1.0.3. Rig transfers require compatible hierarchies and quaternion FK bones. Export presets were checked by reimporting into Blender. Engine importers and other operating systems need separate testing.

## Development

Run `uv run --locked python -m unittest discover -s tests -v`, `uv run --locked ruff check .` and `uv run --locked ruff format --check .`. Blender tests require a matching executable and add-on. Source archives include benchmark instructions and Korean feature guides. No private character models, raw model conversations, or third-party executables are included.
