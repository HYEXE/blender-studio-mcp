# Contributing to Blender Studio MCP

The MCP server and SDK are distributed under [GPL-3.0-or-later](LICENSE). Submit code you have the right to contribute under these terms. For a larger change, open an issue with a small example scene and the expected result first.

## Set up a development environment

Use Python 3.11 or later and uv. From the project root run the following commands.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
```

Blender integration is optional for pure Python changes. For SDK changes run the matching tests against a separate Blender process. See [the candidate guide](docs/phase-10.md) for an example. Report the operating system, Python, Blender and Blender Lab versions, profile, trust mode and whether tests used a real scene.

## Review checklist

- Preserve the public tool names and compatibility with existing profiles. Add coverage for error paths, old clients and read-only mode.
- Keep Blender-only imports inside the SDK. Give public functions a searchable docstring, a working example and a test in the appropriate process.
- Use new paths for artifacts. Never run an unreviewed script against another person's scene.
- Use original or approved test data. Keep private characters, environment files, machine paths, prompt logs and large binary outputs out of the repository. Use synthetic samples to demonstrate defects.
- Explain what changed and which visible behavior was verified. Document negative results and engine limits. Use [the security policy](SECURITY.md) for sensitive reports.
- Tests invoking external model services consume quota. Review their instructions and cost before running them. The standard unit suite does not launch Codex.

## Release boundaries

Read [third-party boundaries](THIRD_PARTY.md) and [the release checklist](docs/release.md). The distribution contains the independent front end and tests. The upstream application, third-party engines and model accounts are supplied separately.
