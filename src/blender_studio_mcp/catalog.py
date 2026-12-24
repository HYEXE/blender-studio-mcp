# SPDX-License-Identifier: GPL-3.0-or-later

"""Discover the Blender-only SDK without importing bpy in the MCP process."""

import ast
import base64
import functools
from pathlib import Path

from mcp import types

SDK = Path(__file__).with_name("sdk")


@functools.cache
def catalog():
    entries = []
    for path in sorted(SDK.glob("*.py")):
        if path.stem.startswith("_"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in tree.body:
            if not isinstance(fn, ast.FunctionDef) or fn.name.startswith("_"):
                continue
            name = f"{path.stem}.{fn.name}"
            description, example = ast.get_docstring(fn).split("\nExample: ")
            entries.append(
                {
                    "name": name,
                    "signature": f"{name}({ast.unparse(fn.args)})",
                    "description": description,
                    "example": example,
                }
            )
    return entries


def sdk_hits(query, limit):
    terms = query.casefold().removeprefix("studio.").strip(".*").split()
    matches = []
    for entry in catalog():
        name = entry["name"]
        haystack = (entry["signature"] + " " + entry["description"]).casefold()
        if not all(t in haystack for t in terms):
            continue
        score = sum(
            10 if t == name else 5 if t in name.split(".") else 3 if t in name else 1 for t in terms
        )
        matches.append({"scope": "sdk", **entry, "score": score})
    matches.sort(key=lambda hit: -hit["score"])
    return {"hits": matches[:limit], "truncated": len(matches) > limit}


def sdk_script(code):
    # The bridge and Studio share the local filesystem. Load only for this call.
    # Keep bpy and Blender's Python environment out of the MCP interpreter.
    path = str(SDK.resolve() / "__init__.py")
    return f"""
def _studio_run():
    import importlib.util, sys
    if any(k == 'studio' or k.startswith('studio.') for k in sys.modules):
        raise RuntimeError('A studio module is already loaded in this Blender process')
    from pathlib import Path
    # Store compiled files only. Module globals and Blender IDs are never reused.
    root=Path({path!r}).parent
    # Keep previous releases on this bridge from invalidating this installation.
    cache=getattr(sys, "_blender_studio_compiled_v3", None)
    if not isinstance(cache,dict) or cache.get("root")!=str(root):
        cache={{"root":str(root)}}
        sys._blender_studio_compiled_v3=cache
    class Loader:
        def find_spec(self, fullname, path=None, target=None):
            if fullname=='studio':
                file=root/'__init__.py'
            elif fullname.startswith('studio.') and fullname.count('.')==1 and fullname[7:].isidentifier():
                file=root/(fullname[7:]+'.py')
                if not file.is_file():
                    return None
            else:
                return None
            return importlib.util.spec_from_file_location(fullname,file,loader=self,
                submodule_search_locations=[str(root)] if fullname=='studio' else None)
        def create_module(self, spec):
            return None
        def exec_module(self, module):
            file=Path(module.__file__)
            meta=file.stat()
            stamp=(meta.st_mtime_ns,meta.st_ctime_ns,meta.st_size,meta.st_ino)
            if cache.get(str(file),(None,))[0]!=stamp:
                cache[str(file)]=(stamp,compile(file.read_bytes(),str(file),'exec',dont_inherit=True))
            exec(cache[str(file)][1],module.__dict__)
    loader=Loader()
    try:
        sys.meta_path.insert(0,loader)
        try:
            import studio as sdk
        finally:
            sys.meta_path.remove(loader)
        ns = {{'studio':sdk, '__name__':'__main__', 'result':{{}}}}
        import bpy
        program = compile({code!r}, '<studio>', 'exec')
        # The --command bridge can lack a window, even in a valid view layer.
        windows = bpy.context.window_manager.windows
        if bpy.app.background and bpy.context.window is None and windows:
            with bpy.context.temp_override(window=windows[0]):
                exec(program, ns)
        else:
            exec(program, ns)
        return ns['result']
    finally:
        for key in tuple(sys.modules):
            if key == 'studio' or key.startswith('studio.'):
                del sys.modules[key]
result = _studio_run()
"""


def take_preview(result):
    encoded = result.pop("_studio_png", None)
    if encoded is None:
        return None
    if not isinstance(encoded, str) or len(encoded) > 1000000:
        raise ValueError("Invalid Studio preview size")
    data = base64.b64decode(encoded, validate=True)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid Studio PNG")
    return types.ImageContent(type="image", data=encoded, mimeType="image/png")
