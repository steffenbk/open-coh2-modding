"""Run inside Blender (Text Editor > Run Script): export the collection "CoH2_export" (armature +
meshes weighted to the metarig_* bones) as glTF for the CoH2 mod tools.

Workflow:
  1. File > Import > glTF: the rig from  python rgm_to_gltf.py <stock.rgm> coh2_rig.gltf <dif.png>
     (gives coh2_armature with the game's 29 bones in the game's bind pose).
  2. Put your character in the same pose/size, parent it to coh2_armature (Ctrl+P > With Automatic
     Weights, or a Data Transfer modifier from the stock "conscript" mesh), fix weights.
     Bone names must stay metarig_*; do not move the armature bones (the game keeps its own skeleton).
  3. Move armature + your meshes into a collection named "CoH2_export", run this script.
  4. python make_new_unit_mod.py --character=<the exported .gltf>
One texture is used at full size (1024); several get packed into a 4x4 atlas.
"""
import bpy
import os

COLLECTION = "CoH2_export"
OUT = os.path.join(os.path.dirname(bpy.data.filepath) or os.path.expanduser("~"), "coh2_character.gltf")

col = bpy.data.collections.get(COLLECTION)
if col is None:
    raise SystemExit(f'no collection named "{COLLECTION}"')
arms = [o for o in col.all_objects if o.type == "ARMATURE"]
if len(arms) != 1 or not all(b.name.startswith("metarig_") for b in arms[0].data.bones):
    raise SystemExit("the collection needs exactly one armature with metarig_* bones")
lc = next(l for l in bpy.context.view_layer.layer_collection.children if l.collection == col)
bpy.context.view_layer.active_layer_collection = lc
bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLTF_SEPARATE", use_active_collection=True,
                          export_skins=True, export_animations=False, export_apply=True)
print("CoH2 export written:", OUT)
