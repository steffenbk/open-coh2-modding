"""Inside background Blender: Conscripts from stock, list its soldier anims, pick 3 (rifle_new IDLE, IDLE2, one
basemotion anim), import them, turn metarig_rarmupper1 +30 deg at the last key of IDLE, duplicate IDLE2 as
custom\\wave and give it Bezier keys on a bone stock does not key (plus a force-sampled reference export of it),
add a second asset's anim rig (own import, own new action), then Export to mod. Writes a JSON note
for the test (args: addons game projects note.json)."""
import json
import math
import os
import sys
import tempfile

import addon_utils
import bpy
from mathutils import Quaternion

addons, game, projects, note = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import engine, ops_anim, prefs  # noqa: E402

RIFLE_NEW = "art\\armies\\Common\\weapons\\rifle_new\\rifle_new"
BASEMOTION = "art\\armies\\Common\\base\\basemotion\\basemotion"
IDLE = "ready\\stand\\stop\\calm_idles\\stand_idle_01"
IDLE2 = "ready\\stand\\stop\\calm_idles\\stand_idle_02"
BONE = "metarig_rarmupper1"

ctx = bpy.context
p = ctx.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = ctx.scene.coh2_tools
s.new_id = "animtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
s.squad_index = [q.squad for q in s.squads].index("conscript_squad_mp")
s.asset_name = ""
assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
coll = bpy.data.collections["my_conscript"]
ctx.view_layer.active_layer_collection = ctx.view_layer.layer_collection.children[coll.name]

# list + pick
assert bpy.ops.coh2.list_soldier_anims() == {"FINISHED"}
a = coll.coh2_tools
rows = list(a.soldier_anims)
assert len(rows) > 4000, len(rows)
third = next(r for r in rows if r.file == BASEMOTION and not r.also_in and r.keys > 50)
for r in rows:
    r.pick = (r.file, r.name) in ((RIFLE_NEW, IDLE), (RIFLE_NEW, IDLE2), (BASEMOTION, third.name))
assert sum(r.pick for r in rows) == 3
assert bpy.ops.coh2.import_soldier_anims() == {"FINISHED"}

acoll = bpy.data.collections["my_conscript anims"]
rig = ops_anim.armature_of(acoll)
assert rig is not None and any(o.type == "MESH" for o in acoll.all_objects)          # rig + preview meshes
acts = {x.name: x for x in bpy.data.actions if "coh2_file" in x}
assert set(acts) == {IDLE, IDLE2, third.name}, sorted(acts)
for x in acts.values():
    assert x["coh2_action"] == x.name and x["coh2_anim"] == x.name
assert acts[IDLE]["coh2_file"] == RIFLE_NEW and acts[third.name]["coh2_file"] == BASEMOTION

# edit: +30 deg about the bone's Y at the last key of IDLE
act = acts[IDLE]
path = f'pose.bones["{BONE}"].rotation_quaternion'
fcs = sorted((fc for fc in act.fcurves if fc.data_path == path), key=lambda fc: fc.array_index)
assert len(fcs) == 4 and len(fcs[0].keyframe_points) > 1, len(fcs)
q = Quaternion([fc.keyframe_points[-1].co[1] for fc in fcs]) @ Quaternion((0, 1, 0), math.radians(30))
for fc, v in zip(fcs, q):
    fc.keyframe_points[-1].co[1] = v
    fc.update()

# new anim: a duplicate, renamed
wave = acts[IDLE2].copy()
wave.name = "custom\\wave"
wave.use_fake_user = True
assert wave["coh2_file"] == RIFLE_NEW

# fix round 1: Bezier keys on a fresh bone the stock anim does not key (exports as CUBICSPLINE when unsampled)
keyed = {fc.data_path.split('"')[1] for fc in wave.fcurves if fc.data_path.startswith("pose.bones[")}
fresh = sorted(b.name for b in rig.pose.bones if b.name not in keyed and b.parent is not None
               and "rifle" not in b.name.lower() and "weapon" not in b.name.lower())[0]
f0 = int(wave.frame_range[0])
ad = rig.animation_data or rig.animation_data_create()
old = ad.action
ad.action = wave
pb = rig.pose.bones[fresh]
pb.rotation_mode = "QUATERNION"
for df, q in ((0, Quaternion()), (10, Quaternion((1, 0, 0), math.radians(40))),
              (20, Quaternion((0, 0.6, 0.8), math.radians(-25)))):
    pb.rotation_quaternion = q
    assert pb.keyframe_insert("rotation_quaternion", frame=f0 + df)
bez = [fc for fc in wave.fcurves if fc.data_path == f'pose.bones["{fresh}"].rotation_quaternion']
assert len(bez) == 4
for fc in bez:
    for kp in fc.keyframe_points:
        kp.interpolation = "BEZIER"
    fc.update()
pb.rotation_quaternion = Quaternion()
ad.action = old

# reference: the same action exported sampled every frame (Blender's evaluated pose, in glTF space)
ref_gltf = os.path.join(os.path.dirname(note), "wave_sampled.gltf")
tmpc = bpy.data.collections.new("coh2_ref_export")
ctx.scene.collection.children.link(tmpc)
tmpc.objects.link(rig)
ad.action = None
tr = ad.nla_tracks.new()
tr.name = wave.name
tr.strips.new(wave.name, int(wave.frame_range[0]), wave)
bpy.ops.export_scene.gltf(filepath=ref_gltf, export_format="GLTF_SEPARATE", collection=tmpc.name,
                          export_extras=False, export_skins=False, export_image_format="NONE",
                          export_animations=True, export_animation_mode="ACTIONS",
                          export_anim_single_armature=False, export_force_sampling=True,
                          export_anim_slide_to_zero=True)
ad.nla_tracks.remove(tr)
ad.action = old
tmpc.objects.unlink(rig)
bpy.data.collections.remove(tmpc)
fps = ctx.scene.render.fps / ctx.scene.render.fps_base

# a second asset's anim rig with its own actions (Review Focus): never in my_conscript's anims glTF
tmp = tempfile.mkdtemp(prefix="coh2_other_")
pick = os.path.join(tmp, "pick.json")
with open(pick, "w", encoding="utf-8", newline="") as f:
    json.dump([[RIFLE_NEW, IDLE]], f)
other_gltf = os.path.join(tmp, "other.gltf")
r = engine.run(prefs.engine_cmd(p), ["soldier-anims", "import", os.path.join(projects, "animtest"),
                                     coll["coh2"]["copy"], other_gltf, "--pick", pick, *prefs.game_args(p)])
assert r.code == 0, r.lines
ocoll = ops_anim.load_soldier_anims(ctx, "my_other", other_gltf)
other_acts = [x for x in bpy.data.actions if x.get("coh2_rig") == json.loads(ocoll["coh2_anims"])["rig_id"]]
assert len(other_acts) == 1 and other_acts[0].name != IDLE, [x.name for x in other_acts]
own = other_acts[0].copy()
own.name = "custom\\other"
own.use_fake_user = True

# Export to mod with the soldier asset active
ctx.view_layer.active_layer_collection = ctx.view_layer.layer_collection.children[coll.name]
assert bpy.ops.coh2.export() == {"FINISHED"}
assert "coh2" not in ctx.scene
with open(note, "w", encoding="utf-8", newline="") as f:
    json.dump({"third": third.name, "other": [x.name for x in other_acts] + [own.name],
               "fresh": fresh, "fps": fps, "ref": ref_gltf}, f)
print("COH2-DONE")
