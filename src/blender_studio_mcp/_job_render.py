# SPDX-License-Identifier: GPL-3.0-or-later
"""Entry point run only by a disposable Blender process."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy


def render(job, folder):
    if Path(bpy.data.filepath).resolve() != job / "input.blend":
        raise ValueError("Wrong input snapshot")
    options = json.loads((job / "request.json").read_text(encoding="utf-8"))
    filename = Path(options.pop("path")).name
    spec = importlib.util.spec_from_file_location(
        "studio", Path(__file__).with_name("sdk") / "__init__.py"
    )
    sdk = importlib.util.module_from_spec(spec)
    sys.modules["studio"] = sdk
    spec.loader.exec_module(sdk)

    def progress(scene, *_):
        temp = job / "progress.tmp"
        temp.write_text(json.dumps({"camera": scene.camera.name}), encoding="utf-8")
        os.replace(temp, job / "progress.json")

    bpy.app.handlers.render_init.append(progress)
    result = sdk.product.deliver(folder / filename, **options)
    (folder / "receipt.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    render(*(Path(a) for a in sys.argv[sys.argv.index("--") + 1 :]))
