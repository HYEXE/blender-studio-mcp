# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from blender_studio_mcp import discovery, setup_client

ROOT = Path(__file__).resolve().parents[1]


class SetupTest(unittest.TestCase):
    def test_package_metadata(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        manifest = json.loads((ROOT / "server.json").read_text())
        package = manifest["packages"][0]
        self.assertEqual(project["name"], package["identifier"])
        self.assertEqual(
            project["scripts"][project["name"]], project["scripts"]["blender-studio-mcp"]
        )
        self.assertEqual(project["version"], package["version"])
        self.assertEqual(project["version"], manifest["version"])
        self.assertIn(
            "mcp-name: " + manifest["name"], (ROOT / "README.md").read_text(encoding="utf-8")
        )

    @patch.dict(
        os.environ,
        {
            "BLENDER_PATH": sys.executable,
            "STUDIO_BACKEND": sys.executable,
            "BLENDER_MCP_PORT": "9999",
            "STUDIO_TRUSTED": "1",
        },
    )
    def test_paths_and_read_only(self):
        self.assertEqual(discovery.blender_command(), sys.executable)
        config = setup_client.configuration(local=True)
        self.assertEqual(config["command"], sys.executable)
        self.assertEqual(config["env"]["STUDIO_TRUSTED"], "0")
        self.assertEqual(config["env"]["BLENDER_MCP_PORT"], "9999")
        with patch("shutil.which", return_value=sys.executable):
            self.assertEqual(
                setup_client.configuration()["args"],
                ["blender-studio-mcp-server@" + setup_client.version("blender-studio-mcp-server")],
            )
        with patch.dict(os.environ, {"BLENDER_MCP_PORT": "0"}), self.assertRaises(ValueError):
            setup_client.configuration(local=True)

    def test_fallback(self):
        with (
            patch.dict(os.environ, {"BLENDER_PATH": ""}),
            patch("shutil.which", return_value=None),
            patch.object(discovery, "candidates", return_value=[Path(sys.executable)]),
        ):
            self.assertEqual(discovery.blender_command(), sys.executable)
            with self.assertRaises(ValueError):
                setup_client.configuration()

    @patch("subprocess.run")
    @patch("shutil.which", return_value=sys.executable)
    def test_existing_config_and_preview(self, _, run):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, {"CODEX_HOME": home, "BLENDER_MCP_PORT": "9876"}),
        ):
            (Path(home) / "config.toml").write_text("[mcp_servers.blender-studio]\n")
            with self.assertRaises(ValueError):
                setup_client.register("codex", {})
            with patch("builtins.print"):
                setup_client.main(["--client", "codex", "--dry-run"])
            run.assert_not_called()
