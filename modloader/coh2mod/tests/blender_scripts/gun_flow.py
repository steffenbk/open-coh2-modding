"""Inside background Blender: v4 gun flow - load the stock guns, start from one, make it long, move the muzzle
marker, check, export (import-art writes guns\\<name>.toml)."""
import sys

import addon_utils
import bpy

addons, game, projects, GUN = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "flowtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}

assert bpy.ops.coh2.load_guns() == {"FINISHED"}
s.gun_index = next(i for i, g in enumerate(s.guns) if g.name == GUN)
s.asset_name = "long_mosin"
assert bpy.ops.coh2.start_from_gun() == {"FINISHED"}
coll = bpy.data.collections["long_mosin"]
assert coll.coh2_tools.kind == "gun", coll.coh2_tools.kind
muzzle = next(o for o in coll.all_objects if o.type == "EMPTY" and o.name.startswith("marker_mosin_nagant_sniper_muzzle"))
print("COH2-INFO muzzle", muzzle.name, list(muzzle.keys()), muzzle.parent_type, muzzle.parent_bone,
      tuple(muzzle.matrix_world.translation))
print("COH2-INFO markers", sorted(o.name for o in coll.all_objects if o.type == "EMPTY"))

# a second gun in the same file is refused (marker names must stay exact)
s.asset_name = "second_gun"
try:
    bpy.ops.coh2.start_from_gun()
    raise SystemExit("a second gun in one file should be refused")
except RuntimeError as e:
    assert "already holds gun markers" in str(e), str(e)
assert "second_gun" not in bpy.data.collections

# make it long: game -x is forward; Blender (glTF import) shows game -x as world +x (FLIP), so stretch +x
before = muzzle.matrix_world.translation.x
for o in coll.all_objects:
    if o.type == "MESH":
        for v in o.data.vertices:
            if v.co.x > 0.1:
                v.co.x = 0.1 + 2 * (v.co.x - 0.1)
mw = muzzle.matrix_world.copy()
mw.translation.x += 0.65
muzzle.matrix_world = mw
print("COH2-INFO muzzle world x", before, "->", muzzle.matrix_world.translation.x)
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[coll.name]

# a renamed marker is refused before any export
name = muzzle.name
muzzle.name = "renamed_marker"
try:
    bpy.ops.coh2.check()
    raise SystemExit("check with a renamed marker should be refused")
except RuntimeError as e:
    assert "was renamed" in str(e), str(e)
muzzle.name = name

assert bpy.ops.coh2.check() == {"FINISHED"}
errors = [i.msg for i in coll.coh2_tools.issues if i.level == "error"]
assert not errors, errors
print("COH2-INFO check", [i.msg for i in coll.coh2_tools.issues])
assert bpy.ops.coh2.export() == {"FINISHED"}
print("COH2-DONE")
