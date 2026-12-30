"""Run both builds on identical geometry inside a factory Blender outside timed AI trials."""

import importlib.util
import json
import sys
import time
from pathlib import Path
from statistics import median

import bpy
import numpy as np


def load(folder, name):
    spec = importlib.util.spec_from_file_location(name, folder / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run(sdk, pattern, axis):
    then = time.perf_counter()
    o = sdk.photo.ring("Metal", 0.03, 0.023, 0.012, axis=axis, teeth=108, rows=10, pattern=pattern)
    creation = (time.perf_counter() - then) * 1000
    mesh = o.data
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    corners = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", corners)
    report = sdk.validation.mesh(o)["meshes"][0]
    assert not any(
        report[k] for k in ("degenerate_faces", "non_manifold_edges", "inconsistent_winding")
    )
    bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    return creation, coords, corners


def measure(prev, candidate, dest):
    a, b = load(prev, "phase13baseline"), load(candidate, "phase13candidate")
    report = []
    for pattern in ("plain", "flute", "diamond"):
        for axis in "XYZ":
            values = [[], []]
            for i in range(7):
                pair = [run(sdk, pattern, axis) for sdk in ((a, b) if i % 2 == 0 else (b, a))]
                left, right = pair[:: (-1 if i % 2 else 1)]
                assert np.array_equal(left[2], right[2])
                diff = float(np.max(np.abs(left[1] - right[1])))
                assert diff < 1e-7
                if i:
                    values[0].append(left[0])
                    values[1].append(right[0])
            report.append(
                {
                    "pattern": pattern,
                    "axis": axis,
                    "vertices": len(left[1]) // 3,
                    "max_delta": diff,
                    "RC3_ms": median(values[0]),
                    "RC4_ms": median(values[1]),
                    "samples_ms": values,
                }
            )
    dest.write_text(json.dumps(report, indent=2))
    print("Matched topology", len(report))


if __name__ == "__main__":
    measure(*(Path(x) for x in sys.argv[sys.argv.index("--") + 1 :]))
