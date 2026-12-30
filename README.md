<div align="center">

# Blender Studio MCP

**Give your AI assistant three tools to build, inspect and repair scenes in Blender.**

[![Source](https://img.shields.io/badge/source-1.0.1-ef8236)](https://github.com/HYEXE/blender-studio-mcp/tree/v1.0.1)
[![Verify distributions](https://github.com/HYEXE/blender-studio-mcp/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/HYEXE/blender-studio-mcp/actions/workflows/verify.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/pyproject.toml)
[![License](https://img.shields.io/badge/license-GPL--3.0--or--later-28785d)](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/LICENSE)

[Live demo](https://hyexe.github.io/blender-studio-mcp/) · [Quick start](#quick-start) · [Examples](#examples) · [Benchmarks](#benchmarks) · [Configuration](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/README.en.md) · [한국어](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/README.ko.md)

![AVERA R3, a silver rangefinder with a knurled focus ring, black leather and coated glass](https://raw.githubusercontent.com/HYEXE/blender-studio-mcp/v1.0.1/docs/avera.png)

*AVERA R3 · 559 meshes · 1,012,924 triangles · Blender 5.3.1 / Cycles*

</div>

Blender Studio MCP connects a Model Context Protocol client to a local Blender session. Ask your assistant to inspect a scene, make a change and show you the result. The server starts **read-only**. When you enable edits, it can run a list of modeling steps or load the Blender-side Python SDK for one call.

The camera above was built with custom Python through RC2, checked with `validation.mesh` and saved with `assembly.checkpoint`. The render comes from the reopened file. The source model is separate from this distribution.

| Tool | Try asking |
| --- | --- |
| `search` | “Find the SDK function that checks whether an object stays in frame.” |
| `observe` | “Which meshes are in this scene? Is there an active camera?” |
| `execute` | “Create a beveled shelf, then show it from the front and above.” |

The SDK exposes **72 functions across 19 modules**. Search returns signatures and examples on demand. This independent project uses [Blender Lab MCP](https://www.blender.org/lab/mcp-server/) and has no affiliation with the Blender Foundation or Blender Studio.

## 1.0.1 · Product renders

This checkout includes a bounded preview cache, cropped review renders and automatic exposure correction from the same Cycles buffer. For long two-camera deliveries you can enable private background jobs with stable IDs, polling, reconnection and cancellation.

[Delivery and recovery](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/phase-15.md) · [Exposure controls](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/phase-14.md) · [Dial example](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/examples/product_series.py) · [Optics example](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/examples/studio_optics.py) · [Study protocol](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/benchmarks/products/rubric.md)

## Quick start

### 1. Connect Blender

Install Python 3.11+, [uv](https://docs.astral.sh/uv/) and the **Blender Lab MCP server and matching add-on** separately. Enable the add-on and start its bridge on `127.0.0.1:9876` in a disposable scene. The reference setup uses macOS, Blender 5.3.1 and Blender Lab MCP 1.0.3 (`blmcp`).

### 2. Choose one client

After the 1.0.1 [PyPI release](https://pypi.org/project/blender-studio-mcp-server/1.0.1/), run one command with uv. Check that the publisher links to HYEXE/blender-studio-mcp before installing.

```sh
uvx blender-studio-mcp-server@1.0.1 setup --client codex
# Or for Claude Code
uvx blender-studio-mcp-server@1.0.1 setup --client claude
```

This uses your client CLI to register a read-only user entry named `blender-studio`. Append `--dry-run` to preview it or use `--client json` for other clients. Setup discovers local executables and pins the version. Set `STUDIO_BACKEND`, `BLENDER_PATH` or `BLENDER_MCP_PORT` before setup for custom installations. Restart the client and ask “Which objects are in this scene?” To troubleshoot, run `uvx blender-studio-mcp-server@1.0.1 doctor --live` and look for `read_scene: true`.

**From source or before PyPI publication**, run these commands in the checkout. Keep the environment in place.

```sh
uv sync --locked
uv run --locked blender-studio-mcp setup --local --client codex
```

### Manual configuration (optional)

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
> To edit, work on a copy, set `STUDIO_TRUSTED="1"` and restart the server. In the default profile this enables arbitrary Python with your local permissions. Even read-only calls can expose names, paths and screenshots. Other clients retain their own permissions. [Security guide](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/SECURITY.md)

## Examples

### Fix a floating object

![Before and after the orange sphere is moved clear of the green block and onto the floor](https://raw.githubusercontent.com/HYEXE/blender-studio-mcp/v1.0.1/docs/comparison.png)

The [placement example](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/examples/placement.py) creates the two meshes, checks contact, limits the move to 0.75 scene units and returns a before-and-after image. Run it in a fresh scene with `execute(action="sdk", code=...)`. Use `apply=False` to inspect a proposed correction before keeping it.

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
| `full` (default) | Python, SDK, document search and viewport review | [Build a desk](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/examples/desk.py) |
| `guided` | Preflight and typed editing steps | [Batch operations](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/phase-7.md) |
| `production` | Grouped SDK search, animation and verified GLB export | [Delivery walkthrough](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/phase-10.md) |

**Recover interrupted work.** Set `STUDIO_RECOVERY_DIR` to a private absolute directory before starting a trusted session. Run `blender-studio-recover SESSION_DIRECTORY --output NEW_FILE.blend` to restore a snapshot into a new file. Inspect the scene after a timeout before retrying. [Recovery limits](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/phase-11.md)

**Check animation exports.** The delivery helper opens the GLB in a fresh Blender process and compares the clip, timing and marker positions. Check the result in your target engine too. [Engine checks](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/engines.md)

## Benchmarks

In a local test, each setup ran the same four briefs three times each, covering character animation, architecture, product and environment art. All 36 sessions passed the required scene checks. RC2 consumed fewer cumulative tokens in this sample, with more time spent waiting on MCP calls than either alternative.

| Setup | Passed | Mean session | Mean MCP wait | Total input + output tokens |
| --- | ---: | ---: | ---: | ---: |
| Blender Lab MCP 1.0.3 | 12/12 | 465.90 s | 125.57 s | 9,345,314 |
| Studio RC1 | 12/12 | 429.08 s | 125.10 s | 7,124,449 |
| Studio RC2 | 12/12 | 411.64 s | 136.18 s | 6,558,007 |

Independent Codex sessions requested GPT-6.3 Astra with high reasoning effort. Totals include cached input. Concurrent runs shared a machine and only RC2 enabled recovery. The checks measure technical completion. Visual quality, billing and performance on other tasks can differ. [Method and reproduction](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/benchmarks/README.md#phase-11--four-domain-release-comparison)

## Contributing

Start with the [contributor guide](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/CONTRIBUTING.md). A small reproducible scene, the profile and the first unexpected result help us investigate. [Report a bug](https://github.com/HYEXE/blender-studio-mcp/issues/new/choose) · [Changelog](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/CHANGELOG.md) · [Release checks](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/docs/release.md)

## License

The MCP server and Blender Studio SDK are free software under the [GNU General Public License, version 3 or later](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/LICENSE) (`GPL-3.0-or-later`). Blender and the upstream MCP server are installed separately. See [third-party notices](https://github.com/HYEXE/blender-studio-mcp/blob/v1.0.1/THIRD_PARTY.md).

<!-- mcp-name: io.github.HYEXE/blender-studio-mcp -->
