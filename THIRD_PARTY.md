# Distribution boundary

Blender Studio MCP is an independent project. Blender Lab's MCP server and its Blender extension are separate prerequisites. They are not copied into the wheel or source distribution. The tested upstream 1.0.3 bundle manifest and installed server source identify GPL-3.0-or-later. Consult [upstream](https://projects.blender.org/lab/blender_mcp) for its license and source.

The runtime imports the Python MCP SDK, Pydantic, jsonschema and Pillow. The package manager resolves them separately. Blender supplies bpy, bmesh and mathutils in its own process. tiktoken and Ollama are optional measurement tools only.

No distribution rights for the private test characters, their motion, the reference Blender bundle, or local model weights are included. Character-specific tests require separately supplied assets. Review the licensing of new assets before adding them to a release.
