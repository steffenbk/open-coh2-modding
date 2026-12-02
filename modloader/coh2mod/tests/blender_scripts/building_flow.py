"""Inside background Blender: buildings spec 7 flow - load the map buildings, start from one, push one wall out,
check, export (import-art writes units\\<asset>.toml with [building.<key>])."""
import sys

import addon_utils
import bpy

addons, game, projects, BUILDING = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "flowtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}

assert bpy.ops.coh2.load_buildings() == {"FINISHED"}
print("COH2-INFO buildings", len(s.buildings))
s.building_index = next(i for i, b in enumerate(s.buildings) if b.name == BUILDING)
s.asset_name = "my_house"
assert bpy.ops.coh2.start_from_building() == {"FINISHED"}
coll = bpy.data.collections["my_house"]
a = coll.coh2_tools
assert a.kind == "building", a.kind
assert a.unit_key == "my_house" and a.building == "", (a.unit_key, a.building)

# push the +x side 1 m out on every mesh (glTF import: world +x)
meshes = [o for o in coll.all_objects if o.type == "MESH"]
xmax = max((o.matrix_world @ v.co).x for o in meshes for v in o.data.vertices)
moved = 0
for o in meshes:
    inv = o.matrix_world.inverted()
    for v in o.data.vertices:
        w = o.matrix_world @ v.co
        if w.x > xmax - 0.05:
            w.x += 1.0
            v.co = inv @ w
            moved += 1
print("COH2-INFO pushed", moved, "verts at x", xmax)
assert moved
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[coll.name]

assert bpy.ops.coh2.check() == {"FINISHED"}
errors = [i.msg for i in a.issues if i.level == "error"]
assert not errors, errors
print("COH2-INFO check", [i.msg for i in a.issues])

# an empty key is refused with the building wording
a.unit_key = ""
try:
    bpy.ops.coh2.export()
    raise SystemExit("export without a building key should be refused")
except RuntimeError as e:
    assert "building key" in str(e), str(e)
a.unit_key = "my_house"
assert bpy.ops.coh2.export() == {"FINISHED"}
print("COH2-DONE")
