"""Compare fixed stills across two installed SDKs in a disposable Blender."""

import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import bpy


def _load(root, name):
    spec = importlib.util.spec_from_file_location(name, root / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def measure(previous, candidate, directory, sources):
    if not __debug__:
        raise RuntimeError("Run with assertions")
    a = _load(previous, "rc5_fixed")
    b = _load(candidate, "v1_fixed")
    directory.mkdir(parents=True, exist_ok=False)
    combos = [("RC5", a, False), ("V1", b, True), ("RC5", a, True), ("V1", b, False)]
    rows = []
    for index, source in enumerate(sources):
        task = source.parent.name.split("-")[0]
        bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False, load_ui=False)
        scene = bpy.context.scene
        scene.render.threads_mode = "FIXED"
        scene.render.threads = 2
        baseline = scene.view_settings.exposure
        original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        starts = []

        def count(s, *args, events=starts):
            events.append(s.camera.name)

        bpy.app.handlers.render_init.append(count)
        for j, (case, change) in enumerate((("original", 0), ("dark", -4), ("bright", 3))):
            scene.view_settings.exposure = baseline + change
            exposure = scene.view_settings.exposure
            offset = (index + j) % len(combos)
            for arm, impl, auto in combos[offset:] + combos[:offset]:
                starts.clear()
                with tempfile.TemporaryDirectory() as tmp:
                    start = time.monotonic()
                    report = impl.product.deliver(
                        Path(tmp) / "product.blend", width=480, height=320, samples=6, correct=auto
                    )
                    elapsed = time.monotonic() - start
                    assert scene.view_settings.exposure == exposure
                    if arm == "V1" or not auto:
                        assert len(starts) == 2, starts
                    record = {
                        "source": original_hash,
                        "task": task,
                        "case": case,
                        "arm": arm,
                        "enabled": auto,
                        "initial_ev": exposure,
                        "seconds": elapsed,
                        "renders": len(starts),
                        "views": [],
                    }
                    for shot in report["shots"]:
                        file = Path(tmp) / shot["file"]
                        result = b.product.review(file)
                        name = f"{task}-{case}-{arm}-{'auto' if auto else 'manual'}-{file.name}"
                        shutil.copyfile(file, directory / name)
                        record["views"].append(
                            {
                                "name": name,
                                "selected_ev": shot["exposure"],
                                "attempted": "retry" in shot,
                                "accepted": shot.get("retry", {}).get("accepted", False),
                                "original": shot.get("original"),
                                "exports": shot.get("retry", {}).get("exports", []),
                                "final": result,
                            }
                        )
                    rows.append(record)
            print(task, case, len(rows), flush=True)
            (directory / "measurements.json").write_text(json.dumps(rows, indent=2))
        bpy.app.handlers.render_init.remove(count)
    print("PAIRED", len(rows))


if __name__ == "__main__":
    prev, new, out, *inputs = [Path(x).resolve() for x in sys.argv[sys.argv.index("--") + 1 :]]
    measure(prev, new, out, inputs)
