"""Inside background Blender: import a model glTF the add-on's way, put an anims glTF on it, write posed bone
heads (world space) at each action's first and last keyed frame to a JSON file."""
import json
import sys

import addon_utils
import bpy

addons, model, anims, out = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import ops_anim, ops_stock  # noqa: E402

ctx = bpy.context
coll = ops_stock.import_asset(ctx, model, "m")
n_objs, n_arms, n_colls = len(bpy.data.objects), len(bpy.data.armatures), len(bpy.data.collections)
names = ops_anim.apply_anims(ctx, coll, anims)
assert (len(bpy.data.objects), len(bpy.data.armatures), len(bpy.data.collections)) == (n_objs, n_arms, n_colls)
assert "coh2" not in ctx.scene
arm = ops_anim.armature_of(coll)
res = {"fps": ctx.scene.render.fps, "actions": {},
       "rest": {b.name: [list(arm.matrix_world @ b.head_local), list(arm.matrix_world @ b.tail_local)]
                for b in arm.data.bones}}
for name in names:
    act = bpy.data.actions[name]
    arm.animation_data.action = act
    for pb in arm.pose.bones:           # Blender keeps the last pose on bones this action does not key
        pb.location, pb.rotation_quaternion, pb.scale = (0, 0, 0), (1, 0, 0, 0), (1, 1, 1)
    frames = sorted({k.co[0] for fc in act.fcurves for k in fc.keyframe_points})
    poses = {}
    for f in (frames[0], frames[-1]):
        ctx.scene.frame_set(int(round(f)), subframe=f - int(round(f)))
        ctx.view_layer.update()
        poses[str(f)] = {pb.name: [list(arm.matrix_world @ pb.head), list(arm.matrix_world @ pb.tail)]
                         for pb in arm.pose.bones}
    res["actions"][name] = {"frames": [frames[0], frames[-1]], "poses": poses,
                            "bones": sorted({fc.data_path.split('"')[1] for fc in act.fcurves})}
with open(out, "w", encoding="utf-8") as f:
    json.dump(res, f)
print("COH2-DONE")
