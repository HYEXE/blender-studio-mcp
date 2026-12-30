"""Run after opening a trusted static scene with Hero and Macro in background Blender."""

import importlib.util
import json
import sys
from pathlib import Path

import bpy


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def compare(prev, new, dest):
    sdk = load(new, "rc5_sdk")
    engines = {"RC4": load(prev, "rc4_sdk"), "RC5": sdk}
    dest.mkdir(parents=True, exist_ok=False)
    s = bpy.context.scene
    s.render.threads_mode = "FIXED"
    s.render.threads = 2
    records = []
    for case, ev in (("dark", -4), ("normal", 0), ("bright", 3)):
        for arm, module in engines.items():
            folder = dest / f"{case}-{arm}"
            folder.mkdir()
            s.view_settings.exposure = ev
            report = module.product.deliver(
                folder / "study.blend", width=480, height=320, samples=6
            )
            assert s.view_settings.exposure == ev
            for shot in report["shots"]:
                final = sdk.product.review(folder / shot["file"])
                records.append(
                    {
                        "case": case,
                        "arm": arm,
                        "view": shot["file"],
                        "initial_ev": ev,
                        "selected_ev": shot["exposure"],
                        "retry": "original" in shot,
                        "review": final,
                        "decision": shot.get("retry"),
                    }
                )
    (dest / "comparison.json").write_text(json.dumps(records, indent=2))
    print("Quality experiment", len(records))


if __name__ == "__main__":
    compare(*(Path(arg) for arg in sys.argv[sys.argv.index("--") + 1 :]))
