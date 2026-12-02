"""Inside background Blender: the whole modder flow for several stock squads in ONE file:
new project, start from stock, edit, check, export, build (no WorldBuilder)."""
import sys

import addon_utils
import bpy

addons, game, projects, squads, out = sys.argv[sys.argv.index("--") + 1:][:5]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "flowtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
names = [q.squad for q in s.squads]
for squad in squads.split(","):
    s.squad_index = names.index(squad)
    s.asset_name = ""
    assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
assets = [c for c in bpy.data.collections if c.coh2_tools.is_asset]
assert len(assets) == len(squads.split(","))
before = {c.name: c["coh2"].to_dict() for c in assets}
for coll in assets:
    ob = next(o for o in coll.all_objects if o.type == "MESH" and "coh2" in o)
    ob.data.vertices[0].co.z += 0.05                      # an edit
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[coll.name]
    assert bpy.ops.coh2.check() == {"FINISHED"}
    errors = [i.msg for i in s.issues if i.level == "error"]
    assert not errors, errors
    assert bpy.ops.coh2.export() == {"FINISHED"}
    assert "coh2" not in bpy.context.scene               # nothing left on the scene after an export
# exporting must not change any asset's own info
assert {c.name: c["coh2"].to_dict() for c in assets} == before
assert bpy.ops.coh2.build(preview=False, out_dir=out) == {"FINISHED"}
# Select finds a part by its engine part name even when the object was renamed
c0 = assets[0]
ob = next(o for o in c0.all_objects if o.type == "MESH" and "coh2" in o)
part = ob["coh2"]["part"]
ob.name = "renamed_by_modder"
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[c0.name]
assert bpy.ops.coh2.select(where=part) == {"FINISHED"} and bpy.context.view_layer.objects.active == ob
# a deleted info prop gives one plain sentence naming the asset, not a traceback
saved = c0["coh2"].to_dict()
del c0["coh2"]
try:
    bpy.ops.coh2.export()
    raise AssertionError("export without info must fail")
except RuntimeError as e:
    assert f"'{c0.name}' has no CoH2 info" in str(e) and "Traceback" not in str(e), str(e)
assert "coh2" not in bpy.context.scene
c0["coh2"] = saved
print("COH2-DONE")
