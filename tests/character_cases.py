"""Executed after examples/character_motion.py inside the disposable Blender process."""

import bpy
from mathutils import Vector
from studio import character, clips, game, inspection, scene

actor, avatar, cat, rabbit, handle = (
    globals()[k] for k in ("actor", "avatar", "cat", "rabbit", "handle")
)
activate = globals()["activate"]
summary = globals()["result"]
settings = bpy.context.scene
settings.frame_start = 0
settings.frame_end = 42


def fingerprint(action):
    curves = action.layers[0].strips[0].channelbags[0].fcurves
    return {
        (c.data_path, c.array_index): [
            (tuple(k.co), tuple(k.handle_left), tuple(k.handle_right), k.interpolation)
            for k in c.keyframe_points
        ]
        for c in curves
    }


def point(rig, name):
    return rig.matrix_world @ rig.pose.bones[name].head


def run_checks():
    source = character.analyze(actor)
    dest = character.analyze(avatar)
    assert len(source["bones"]) == 27 and len(dest["bones"]) == 25
    assert source["forward_local"][1] < -0.9
    assert summary["transfer"]["mapped"] == 25
    assert set(character.mapping(actor, avatar)["unmapped"]) == {"tailBend", "tailTip"}
    original = actor.animation_data.action
    source_keys = fingerprint(original)
    grip_clip = avatar.animation_data.action
    expected = fingerprint(bpy.data.actions[summary["checkpoint"]["backup"]])
    assert fingerprint(grip_clip) != expected
    frames = range(43)
    metrics = clips.evaluate(avatar, "wristL", frames, prop=handle)
    assert metrics["max_error"] < 1e-4, metrics
    reference = {}
    for frame in (0, 8, 12, 25, 42):
        settings.frame_set(frame)
        reference[str(frame)] = [list(point(avatar, name)) for name in ["wristL", "wristR"]]
    assert (Vector(reference["0"][1]) - Vector(reference["8"][1])).length > 0.2
    assert not inspection.motion([0, 10, 20, 30, 42], hand=(avatar, "wristL", "head"), prop=handle)[
        "flagged_frames"
    ]
    clips.restore(summary["checkpoint"])
    assert fingerprint(avatar.animation_data.action) == expected
    before = avatar.animation_data.action
    action_count = len(bpy.data.actions)
    settings.frame_set(3, subframe=0.25)
    try:
        clips.hand_contact(avatar, ["armL", "elbowL", "wristL"], handle, range(5), grip=(9, 9, 9))
    except ValueError as exc:
        assert "Unreachable" in str(exc)
    else:
        raise AssertionError("Unreachable target accepted")
    assert avatar.animation_data.action == before and len(bpy.data.actions) == action_count
    assert settings.frame_current_final == 3.25 and fingerprint(before) == expected
    # A native GLB key at 4.00755 used to consume the requested key at frame 4.
    activate(avatar, "wave")
    native = avatar.animation_data.action
    keys = fingerprint(native)
    assert any(
        4 < co[0] < 4.01
        for (path, _), points in keys.items()
        if "armL" in path
        for co, *_ in points
    )
    old_position = handle.location.copy()
    handle.location = (-0.29, -0.122, 0.48)
    corrected = clips.hand_contact(
        avatar,
        ["armL", "elbowL", "wristL"],
        handle,
        range(43),
        grip=(0, 0.012, 0),
        pole=(-0.6, 0, 0.2),
        tolerance=1e-4,
    )
    assert corrected["after_max"] < 1e-4 and fingerprint(native) == keys
    assert all(
        co[0].is_integer()
        for (path, _), points in fingerprint(avatar.animation_data.action).items()
        if "armL" in path and "rotation_quaternion" in path
        for co, *_ in points
        if 0 <= co[0] <= 42
    )
    handle.location = old_position
    activate(actor, "sit")
    sit = clips.retarget(actor, avatar, range(20), name="Rabbit.Sit")
    sit["pelvis"] = clips.evaluate(avatar, "pelvis", range(20))
    assert sit["pelvis"]["z_range"][1] - sit["pelvis"]["z_range"][0] > 0.2
    activate(actor, "walk")
    walk = clips.retarget(actor, avatar, range(25), name="Rabbit.Walk")
    for frame in (0, 24):
        avatar.location.y = -0.03 * frame
        avatar.keyframe_insert(data_path="location", frame=frame)
    for fc in avatar.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
        if fc.data_path == "location":
            for key in fc.keyframe_points:
                key.interpolation = "LINEAR"
    stance = range(7, 17)
    pre = clips.evaluate(avatar, "shoeR", stance)
    outside = {}
    for f in [0, 6, 17, 24]:
        settings.frame_set(f)
        outside[f] = point(avatar, "shoeR").copy()
    locked = clips.foot_lock(
        avatar,
        ["thighR", "shinR", "shoeR"],
        stance,
        anchor=(0.122, -0.387, 0.068),
        pole=(0.2, -1.4, 0.15),
    )
    post = clips.evaluate(avatar, "shoeR", stance)
    assert pre["max_xy_drift"] > 0.02 and post["max_xy_drift"] < 1e-4, (pre, post)
    for f, pos in outside.items():
        settings.frame_set(f)
        assert (pos - point(avatar, "shoeR")).length < 1e-4
    assert fingerprint(original) == source_keys
    # Revert the object-level travel channels for the waving clip.
    avatar.location = (0, 0, 0)
    avatar.animation_data.action = grip_clip
    actor.animation_data.action = original
    settings.frame_set(8)
    baseline = character.weights(rabbit)
    assert baseline["issues"] == 0
    damaged = scene.duplicate(rabbit, "Test damaged skin")
    for g in damaged.vertex_groups:
        g.remove([0, 1])
    damaged.vertex_groups[0].add([1], 0.3, "REPLACE")
    damaged.vertex_groups[1].add([1], 0.1, "REPLACE")
    report = character.weights(damaged, fix=True)
    assert report["issues"] == 2 and report["unweighted"] == 1 and report["remaining"] == 0
    assert character.weights(damaged)["issues"] == 2 and not character.weights(rabbit)["issues"]
    damaged.hide_render = True
    damaged.hide_set(True)
    copied = scene.get(report["repaired"])
    copied.hide_render = True
    copied.hide_set(True)
    lod = game.lod(rabbit)
    assert lod["source_triangles"] == 24892
    for level in lod["levels"]:
        mesh = scene.get(level["mesh"])
        assert mesh.find_armature() == avatar and not character.weights(mesh)["issues"]
        mesh.hide_render = True
        mesh.hide_set(True)
    return {
        "rig_counts": [len(source["bones"]), len(dest["bones"])],
        "walk": walk,
        "sit": sit,
        "lock": locked,
        "before": pre,
        "after": post,
        "wave": summary["transfer"],
        "grip": summary["grip"],
        "fractional": corrected,
        "hand": metrics,
        "restored": True,
        "rejected_unreachable": True,
        "weights": report,
        "lod": lod,
        "reference": reference,
    }


result = run_checks()
