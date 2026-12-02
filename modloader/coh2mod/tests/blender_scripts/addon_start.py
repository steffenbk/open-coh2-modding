"""Inside background Blender: enable the add-on, make a project, start from a stock squad."""
import sys

import addon_utils
import bpy

addons, game, projects, squad = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "flowtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
s.squad_index = [q.squad for q in s.squads].index(squad)
assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
scene = bpy.context.scene
coll = bpy.data.collections["my_conscript"]
a = coll.coh2_tools
assert a.is_asset and a.kind == "soldier" and a.unit_key == "my_conscript_mp"
assert coll["coh2"]["model"].lower().endswith("conscript.rgm") and "coh2" not in scene
assert "workdir" not in coll["coh2"] and "is_asset" not in coll["coh2"]
s = scene.coh2_tools
assert s.project == "flowtest" and len(s.squads) > 100 and s.squads[s.squad_index].squad == squad
assert any(o.type == "ARMATURE" for o in coll.all_objects)
assert sum(1 for o in coll.all_objects if o.type == "MESH" and "coh2" in o) == 24

# a second asset in the same file keeps its own model info
from coh2_tools import ops_stock
other = next(r for r in ops_stock.CATALOG.values()
             if r["kind"] == "soldier" and r["mesh"] != ops_stock.CATALOG[squad]["mesh"])
s.squad_index = [q.squad for q in s.squads].index(other["squad"])
s.asset_name = "second_one"
assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
c2 = bpy.data.collections["second_one"]
assert c2["coh2"]["model"] != coll["coh2"]["model"] and c2["coh2"]["mesh"] == other["mesh"]
assert coll["coh2"]["model"].lower().endswith("conscript.rgm") and "coh2" not in scene
assert "workdir" not in c2["coh2"] and "coh2" not in scene

# a failed import cleans up after itself, so a retry works
n_objs, n_colls = len(bpy.data.objects), len(bpy.data.collections)
try:
    ops_stock.import_asset(bpy.context, projects + "\\nope.gltf", "broken")
    raise SystemExit("import of a missing file should fail")
except RuntimeError as e:
    assert "broken" in str(e), str(e)
assert "broken" not in bpy.data.collections and len(bpy.data.objects) == n_objs
assert len(bpy.data.collections) == n_colls and "coh2" not in scene

# the stock list is memory only: after it is gone the button says so in plain words
ops_stock.CATALOG.clear()
s.asset_name = "third_one"
try:
    bpy.ops.coh2.start_from_stock()
    raise SystemExit("start without the stock list should be refused")
except RuntimeError as e:
    assert "Load the stock list first" in str(e), str(e)
assert "third_one" not in bpy.data.collections
print("COH2-DONE")
