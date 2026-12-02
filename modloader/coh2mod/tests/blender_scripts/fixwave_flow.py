"""Inside background Blender: the A2 fix wave checks (I1, I2, I4, M1, M2).
An operator that reports an ERROR and returns CANCELLED raises RuntimeError with the message."""
import os
import sys

import addon_utils
import bpy

addons, game, projects = sys.argv[sys.argv.index("--") + 1:][:3]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.projects_dir = projects
s = bpy.context.scene.coh2_tools
s.new_id = "flowtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
proj = os.path.join(projects, "flowtest")


def refused(op, text, **kw):
    try:
        r = op(**kw)
    except RuntimeError as e:
        assert text in str(e) and "Traceback" not in str(e), str(e)
        return
    raise AssertionError(f"expected the refusal '{text}', got {r}")


def activate(coll):
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[coll.name]


def start(squad, name):
    s.squad_index = [q.squad for q in s.squads].index(squad)
    s.asset_name = name
    return bpy.ops.coh2.start_from_stock()


# M1: no game folder set -> plain words before the engine runs
p.game_dir = ""
refused(bpy.ops.coh2.load_catalog, "Set the Company of Heroes 2 folder in the add-on preferences")
p.game_dir = game
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
assert start("conscript_squad_mp", "fw_conscript") == {"FINISHED"}
coll = bpy.data.collections["fw_conscript"]
a = coll.coh2_tools
ob = next(o for o in coll.all_objects if o.type == "MESH" and "coh2" in o)
activate(coll)
p.game_dir = ""
refused(bpy.ops.coh2.check, "Set the Company of Heroes 2 folder in the add-on preferences")
refused(bpy.ops.coh2.export, "Set the Company of Heroes 2 folder in the add-on preferences")
p.game_dir = game

# I4: a modifier other than Armature is refused by Check and Export, and passes once removed
mod = ob.modifiers.new("Mirror", "MIRROR")
msg = f"object '{ob.name}' has a Mirror modifier; apply it first"
refused(bpy.ops.coh2.check, msg)
refused(bpy.ops.coh2.export, msg)
ob.modifiers.remove(mod)
assert all(m.type == "ARMATURE" for o in coll.all_objects for m in o.modifiers)
assert bpy.ops.coh2.check() == {"FINISHED"}
errors = [i.msg for i in s.issues if i.level == "error"]
assert not errors, errors

# M1: an empty unit key is refused in plain words before the engine runs
a.unit_key = ""
refused(bpy.ops.coh2.export, "Type a unit key")
a.unit_key = "fw_conscript_mp"
assert bpy.ops.coh2.export() == {"FINISHED"}

# I2: a copied asset collection shares the model identity -> refused
dup = coll.copy()
bpy.context.scene.collection.children.link(dup)
assert dup.coh2_tools.is_asset and dup.coh2_tools.asset == "fw_conscript" and dup.name != coll.name
activate(dup)
msg = f"'{dup.name}' is a copy of model fw_conscript; delete the copy, or use Start from stock with a new name"
refused(bpy.ops.coh2.check, msg)
refused(bpy.ops.coh2.export, msg)
activate(coll)
refused(bpy.ops.coh2.check, msg)            # the original names the copy too
bpy.data.collections.remove(dup)
activate(coll)
assert bpy.ops.coh2.check() == {"FINISHED"}

# M2: a model that is neither soldier nor vehicle gets a warning; the start still finishes
assert start("m1919a4_hmg_squad_mp", "fw_hmg") == {"FINISHED"}
assert bpy.data.collections["fw_hmg"].coh2_tools.kind == "prop"

# I1: a model name already used in the project is refused, and the edited PNG stays as it is
png = os.path.join(proj, "art", "fw_conscript", "conscript_dif.png")
with open(png, "rb") as f:
    orig = f.read()
edited = orig + b"edited by the modder"
with open(png, "wb") as f:
    f.write(edited)
for o in list(coll.all_objects):                # a fresh scene: the collection is gone, the folder is not
    bpy.data.objects.remove(o, do_unlink=True)
bpy.data.collections.remove(coll)
assert "fw_conscript" not in bpy.data.collections
try:
    start("conscript_squad_mp", "fw_conscript")
    raise AssertionError("a second start with the same model name must be refused")
except RuntimeError as e:
    assert "model name 'fw_conscript' is already used in this project; type another name" in str(e), str(e)
with open(png, "rb") as f:
    assert f.read() == edited
assert "fw_conscript" not in bpy.data.collections
# a recipe alone (no art folder) also marks the name as used
with open(os.path.join(proj, "units", "fw_recipe_only.toml"), "w", encoding="utf-8") as f:
    f.write("# hand-made\n")
refused(start, "model name 'fw_recipe_only' is already used in this project; type another name",
        squad="conscript_squad_mp", name="fw_recipe_only")
assert not os.path.exists(os.path.join(proj, "art", "fw_recipe_only"))
assert "fw_recipe_only" not in bpy.data.collections
with open(png, "wb") as f:
    f.write(orig)
print("COH2-DONE")
