# Release 1.0.1

PyPI distribution: `blender-studio-mcp-server`. The Python import and the existing blender-studio-mcp command stay unchanged.

The server and SDK use [GPL-3.0-or-later](../LICENSE). Distribute the source archive alongside the wheel and SHA256SUMS in the [GitHub release](https://github.com/HYEXE/blender-studio-mcp/releases). Keep the release marked as a prerelease while its version contains rc. Use a tag matching the package version prefixed with v.

Blender and Blender Lab MCP are separate prerequisites. Review [third-party boundaries](../THIRD_PARTY.md). An [unrelated project](https://just-rice.github.io/blender-studio/) also uses the same command. Use a dedicated environment and absolute paths for all launchers. When migrating, point the client to the new environment, run the doctor with --live and keep the previous environment until a read-only scene check succeeds. Do not overwrite the upstream executable.

## Local checks

Use a clean checkout with Python 3.11+ and uv. Keep any custom output directory empty before the build.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
uv build
uv run --locked python scripts/check_dist.py dist
uvx --from twine==7.0.0 twine check --strict dist/*.whl dist/*.tar.gz
uvx check-wheel-contents==0.6.3 dist/*.whl
```

Verify wheel installation from a separate working directory with the source directory off PYTHONPATH. Also rebuild from the sdist. The distribution checker compares SDK sources, blocks unexpected files and writes SHA256SUMS. A marker scan does not replace human review. Do not package .blend files, proprietary models, model transcripts, local configuration files or credentials. Run Blender integration tests separately on supported desktop installations.

## CI and distribution

The read-only GitHub Actions workflow checks Python 3.11 through 3.14 on Ubuntu, Windows and macOS. It does not launch Blender or paid model sessions. Inspect the job results for the release commit before relying on platform coverage.

Configure the PyPI trusted publisher for HYEXE/blender-studio-mcp, workflow `publish.yml`, environment `pypi`. Limit the environment to approved release tags. Keep the package version, server.json, README ownership marker and release tag aligned. Review the archive file list before publishing.

After the tag is pushed and verification passes, manually dispatch Publish to PyPI and MCP Registry on that tag with the same tag as input. The workflow publishes the distributions via OIDC, verifies the README marker on PyPI and uses GitHub OIDC for the registry. Confirm both public records. If the registry step fails, retry only the failed jobs. Never overwrite a PyPI version.
