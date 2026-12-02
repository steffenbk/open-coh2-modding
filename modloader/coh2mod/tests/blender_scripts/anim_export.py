"""Inside background Blender: model + its stock anims imported the add-on's way, one action edited (a bone +30 deg
at its last key), a new action keyed at frames 1..13, an action of another rig (keys a bone this armature lacks),
then the add-on's asset glTF export."""
import math
import sys

import addon_utils
import bpy
from mathutils import Quaternion

addons, model, anims, out, edit = sys.argv[sys.argv.index("--") + 1:][:5]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import ops_anim, ops_export, ops_stock  # noqa: E402

ctx = bpy.context
coll = ops_stock.import_asset(ctx, model, "m")
ops_anim.apply_anims(ctx, coll, anims)
arm = ops_anim.armature_of(coll)

act = bpy.data.actions[edit]
bone = next(fc.data_path.split('"')[1] for fc in act.fcurves if fc.data_path.endswith("rotation_quaternion"))
path = f'pose.bones["{bone}"].rotation_quaternion'
fcs = sorted((fc for fc in act.fcurves if fc.data_path == path), key=lambda fc: fc.array_index)
q = Quaternion([fc.keyframe_points[-1].co[1] for fc in fcs]) @ Quaternion((0, 1, 0), math.radians(30))
for fc, v in zip(fcs, q):
    fc.keyframe_points[-1].co[1] = v
    fc.update()

wave = bpy.data.actions.new("custom\\wave")
wave.use_fake_user = True
arm.animation_data.action = wave
pb = arm.pose.bones[bone]
pb.rotation_mode = "QUATERNION"
for frame, deg in ((1, 0), (13, 45)):
    pb.rotation_quaternion = Quaternion((1, 0, 0), math.radians(deg))
    pb.keyframe_insert("rotation_quaternion", frame=frame)

other = bpy.data.actions.new("other\\act")
other.use_fake_user = True
fc = other.fcurves.new('pose.bones["zzz_not_this_rig"].rotation_quaternion', index=0)
fc.keyframe_points.insert(1, 1.0)

ops_export.export_asset(ctx, coll, out)
print("COH2-DONE")
