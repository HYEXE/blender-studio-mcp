"""Run inside the Studio SDK on a separate factory scene."""

import tempfile
from pathlib import Path

import bpy
from studio import modeling, photo

s = bpy.context.scene
s.objects["Cube"].hide_render = True
s.objects["Light"].hide_render = True
s.render.resolution_x = 480
s.render.resolution_y = 320
s.render.resolution_percentage = 100
parts = []
for i, kind in enumerate(("brushed", "leather", "rubber", "glass", "paint", "ceramic")):
    m = photo.ring(
        "Ring" + str(i),
        0.03,
        0.022,
        0.013,
        axis="Y",
        pattern=["diamond", "flute", "plain"][i % 3],
        location=(0.068 * (i % 3 - 1), 0, 0.035 + i // 3 * 0.065),
    )
    mat = photo.finish(m, kind)
    assert mat == m.active_material
    parts.append(m)
floor = modeling.box("Floor", (3, 3, 0.01), (0, 0, -0.005))
photo.finish(floor, "paint", color="#403B39")
hero = photo.rig(parts, margin=0.08)
report = photo.audit(parts, margin=0.08)
assert report["framed"] and report["triangles"] > 90000, report
assert not any(
    report[k]
    for k in ("non_manifold_edges", "inconsistent_winding", "degenerate_faces", "loose_vertices")
), report
macro = photo.rig(parts[0], name="Macro", lights=False)
assert not photo.audit(parts)["framed"]
s.camera = hero
with tempfile.TemporaryDirectory() as temp:
    output = Path(temp) / "output.png"
    r = s.render

    def state():
        return (
            s.camera.name,
            r.filepath,
            r.engine,
            r.resolution_percentage,
            r.resolution_x,
            r.resolution_y,
            s.cycles.samples,
            s.cycles.use_denoising,
            s.view_settings.exposure,
            len(bpy.data.images),
        )

    initial = state()
    stats = photo.capture(str(output), camera=macro, width=240, height=160, samples=3)
    assert stats["final"]["size"] == [240, 160] and output.is_file() and state() == initial, (
        state(),
        initial,
    )
    payload = output.read_bytes()
    for op in [
        lambda: photo.capture(str(output)),
        lambda: photo.ring("Bad", 1, 2, 1),
        lambda: photo.finish(parts[0], "missing"),
        lambda: photo.rig([], margin=0.5),
    ]:
        try:
            op()
        except ValueError:
            pass
        else:
            raise AssertionError("Expected invalid input")
    assert state() == initial and output.read_bytes() == payload
result = {"report": report, "capture": stats}
print("Photo tests OK", result)
optic = photo.lens("Lens", 0.019, 0.003, location=(0, -0.04, 0.05))
bpy.context.view_layer.update()
assert abs(optic.dimensions.x - 0.038) < 1e-5
assert abs(optic.dimensions.y - 0.004) < 1e-5
assert photo.audit(optic)["non_manifold_edges"] == 0
with tempfile.TemporaryDirectory() as temp:
    output = Path(temp) / "test.blend"
    orig = state()
    first = photo.stills(output, width=192, height=128, samples=2)
    assert orig == state() and set(first["files"]) == {"test.blend", "hero.png", "macro.png"}
    try:
        photo.stills(output.with_name("other.blend"))
    except FileExistsError:
        pass
    else:
        raise AssertionError("Overwrite")
    s.view_settings.exposure = -4
    dim = photo.capture(output.with_name("dim.png"), width=192, height=128, samples=2)
    assert (
        dim["exposure"] > -4
        and dim["final"]["p95"] > dim["probe"]["p95"]
        and s.view_settings.exposure == -4
    )
    s.view_settings.exposure = orig[-2]
    assert state() == orig
    result["exposure"] = dim["exposure"]
