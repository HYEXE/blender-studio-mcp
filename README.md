<div align="center">

# Blender Studio MCP

**Give your AI assistant three tools to build, inspect and repair scenes in Blender.**

[![Release candidate](https://img.shields.io/badge/release-1.0.0rc2-ef8236)](https://github.com/HYEXE/blender-studio-mcp/releases/tag/v1.0.0rc2)
[![Verify distributions](https://github.com/HYEXE/blender-studio-mcp/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/HYEXE/blender-studio-mcp/actions/workflows/verify.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![License](https://img.shields.io/badge/license-GPL--3.0--or--later-28785d)](LICENSE)

[Quick start](#quick-start) · [Examples](#examples) · [Benchmarks](#benchmarks) · [Configuration](README.en.md) · [한국어](README.ko.md)

![AVERA R3, a silver rangefinder with a knurled focus ring, black leather and coated glass](docs/avera.png)

*AVERA R3 · 559 meshes · 1,012,924 triangles · Blender 5.3.1 / Cycles*

</div>

Blender Studio MCP connects a Model Context Protocol client to a local Blender session. Ask your assistant to inspect a scene, make a change and show you the result. The server starts **read-only**. When you enable edits, it can run a list of modeling steps or load the Blender-side Python SDK for one call.

The camera above was built with custom Python through RC2, checked with `validation.mesh` and saved with `assembly.checkpoint`. The render comes from the reopened file. The source model is separate from this distribution.

| Tool | Try asking |
| --- | --- |
| `search` | “Find the SDK function that checks whether an object stays in frame.” |
| `observe` | “Which meshes are in this scene? Is there an active camera?” |
| `execute` | “Create a beveled shelf, then show it from the front and above.” |

The SDK exposes **59 functions across 17 modules**. Search returns signatures and examples on demand. This independent project uses [Blender Lab MCP](https://www.blender.org/lab/mcp-server/) and has no affiliation with the Blender Foundation or Blender Studio.

## Quick start

### 1. Connect Blender

Install Python 3.11+, [uv](https://docs.astral.sh/uv/) and the **Blender Lab MCP server and matching add-on** separately. Enable the add-on and start its bridge on `127.0.0.1:9876` in a disposable scene. The reference setup uses macOS, Blender 5.3.1 and Blender Lab MCP 1.0.3 (`blmcp`).

### 2. Install this release

Use the repository below or the [release wheel](https://github.com/HYEXE/blender-studio-mcp/releases/tag/v1.0.0rc2). Another project uses the same executable name. Keep this checkout in its own environment and use absolute paths.

```sh
git clone --branch v1.0.0rc2 --depth 1 https://github.com/HYEXE/blender-studio-mcp.git
cd blender-studio-mcp
uv sync --locked
```

Set the two paths to the upstream server and Blender executable, then check the live connection.

```sh
export STUDIO_BACKEND="/absolute/path/to/blender-mcp"
export BLENDER_PATH="/absolute/path/to/blender"
.venv/bin/blender-studio-doctor --live
```

Look for `"read_scene": true` and `"trusted": false`. On Windows use `.venv\Scripts\blender-studio-doctor.exe` and set the same environment variables in PowerShell.

### 3. Register a local stdio server

Replace all three paths. Keep your existing Blender configuration intact. Select the Studio tools when testing these examples.

<details open>
<summary><strong>Codex · config.toml</strong></summary>

```toml
[mcp_servers.blender_studio]
command = "/absolute/path/to/blender-studio-mcp/.venv/bin/blender-studio-mcp"
startup_timeout_sec = 30
tool_timeout_sec = 360

[mcp_servers.blender_studio.env]
STUDIO_BACKEND = "/absolute/path/to/blender-mcp"
BLENDER_PATH = "/absolute/path/to/blender"
BLENDER_MCP_PORT = "9876"
STUDIO_TRUSTED = "0"
```

</details>

<details>
<summary><strong>Clients using mcpServers JSON</strong></summary>

```json
{
  "mcpServers": {
    "blender_studio": {
      "command": "/absolute/path/to/blender-studio-mcp/.venv/bin/blender-studio-mcp",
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

</details>

Restart your client and try this first.

> Use Blender Studio MCP to list the objects in my current scene. Find the signature for modeling.bevel. Leave the scene unchanged.

> [!WARNING]
> To edit, work on a copy, set `STUDIO_TRUSTED="1"` and restart the server. In the default profile this enables arbitrary Python with your local permissions. Even read-only calls can expose names, paths and screenshots. Other clients retain their own permissions. [Security guide](SECURITY.md)

## Examples

### Fix a floating object

![Before and after the orange sphere is moved clear of the green block and onto the floor](docs/comparison.png)

The [placement example](examples/placement.py) creates the two meshes, checks contact, limits the move to 0.75 scene units and returns a before-and-after image. Run it in a fresh scene with `execute(action="sdk", code=...)`. Use `apply=False` to inspect a proposed correction before keeping it.

### Make a shelf in one call

In a trusted `full` or `guided` session, send this input to `execute`. Check the plan first, then remove `preflight` and submit once to apply it.

```json
{
  "preflight": true,
  "steps": [
    {"op": "box", "name": "Shelf", "size": [1.4, 0.35, 0.05], "location": [0, 0, 1]},
    {"op": "bevel", "name": "Shelf", "width": 0.01, "segments": 3}
  ]
}
```

### Choose a workflow

| `STUDIO_PROFILE` | Best for | Starting point |
| --- | --- | --- |
| `full` (default) | Python, SDK, document search and viewport review | [Build a desk](examples/desk.py) |
| `guided` | Preflight and typed editing steps | [Batch operations](docs/phase-7.md) |
| `production` | Grouped SDK search, animation and verified GLB export | [Delivery walkthrough](docs/phase-10.md) |

**Recover interrupted work.** Set `STUDIO_RECOVERY_DIR` to a private absolute directory before starting a trusted session. Run `blender-studio-recover SESSION_DIRECTORY --output NEW_FILE.blend` to restore a snapshot into a new file. Inspect the scene after a timeout before retrying. [Recovery limits](docs/phase-11.md)

**Check animation exports.** The delivery helper opens the GLB in a fresh Blender process and compares the clip, timing and marker positions. Check the result in your target engine too. [Engine checks](docs/engines.md)

## Benchmarks

In a local test, each setup ran the same four briefs three times each, covering character animation, architecture, product and environment art. All 36 sessions passed the required scene checks. RC2 consumed fewer cumulative tokens in this sample, with more time spent waiting on MCP calls than either alternative.

| Setup | Passed | Mean session | Mean MCP wait | Total input + output tokens |
| --- | ---: | ---: | ---: | ---: |
| Blender Lab MCP 1.0.3 | 12/12 | 465.90 s | 125.57 s | 9,345,314 |
| Studio RC1 | 12/12 | 429.08 s | 125.10 s | 7,124,449 |
| Studio RC2 | 12/12 | 411.64 s | 136.18 s | 6,558,007 |

Independent Codex sessions requested GPT-6.3 Astra with high reasoning effort. Totals include cached input. Concurrent runs shared a machine and only RC2 enabled recovery. The checks measure technical completion. Visual quality, billing and performance on other tasks can differ. [Method and reproduction](benchmarks/README.md#phase-11--four-domain-release-comparison)

## Contributing

Start with the [contributor guide](CONTRIBUTING.md). A small reproducible scene, the profile and the first unexpected result help us investigate. [Report a bug](https://github.com/HYEXE/blender-studio-mcp/issues/new/choose) · [Changelog](CHANGELOG.md) · [Release checks](docs/release.md)

## License

The MCP server and Blender Studio SDK are free software under the [GNU General Public License, version 3 or later](LICENSE) (`GPL-3.0-or-later`). Blender and the upstream MCP server are installed separately. See [third-party notices](THIRD_PARTY.md).
