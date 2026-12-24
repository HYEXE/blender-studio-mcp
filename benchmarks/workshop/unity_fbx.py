"""Additional FBX derived from a finished scene, outside the measured session."""

import sys
from pathlib import Path

import bpy


def export(project, run):
    project = project.resolve()
    assets = project / "Assets"
    file = assets / (run.name + ".fbx")
    if not assets.is_dir() or file.exists() or file.is_symlink():
        raise ValueError("Choose a fresh Unity test project")
    data = run / "scene"
    source = data / "scene.blend"
    if not source.is_file():
        source = data / "workshop.blend"
    bpy.ops.wm.open_mainfile(filepath=str(source.resolve()), use_scripts=False)

    if "FINISHED" not in bpy.ops.export_scene.fbx(
        filepath=str(file),
        object_types={"MESH", "EMPTY", "ARMATURE", "OTHER"},
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_UNITS",
        axis_forward="-Z",
        axis_up="Y",
        add_leaf_bones=False,
        bake_anim=True,
        bake_anim_use_all_actions=False,
        bake_anim_use_nla_strips=False,
        bake_anim_step=1,
        bake_anim_simplify_factor=0,
    ):
        raise RuntimeError("FBX export failed")


if __name__ == "__main__":
    if (
        not bpy.app.background
        or bpy.data.filepath
        or not {"--factory-startup", "--disable-autoexec"}.issubset(sys.argv)
    ):
        raise RuntimeError("Use an empty, isolated Blender process")
    project, *runs = sys.argv[sys.argv.index("--") + 1 :]
    for run in runs:
        export(Path(project), Path(run))
