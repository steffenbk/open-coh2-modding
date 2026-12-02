"""Inside background Blender: makes the example project `blenderflow` for the in-game check (plan A2, Task 13).

Same flow as addon_flow.py (Conscripts + T-34 in one file), but with visible edits and a real build:
  - the Conscripts' `Hat` part is scaled by 2,
  - the T-34's `T34_76_Turret` part is raised by 0.3 on z,
  - then `coh2.build(preview=False)` writes the mod into <game>\\ModLoader\\mods\\blenderflow
    (the game and WorldBuilder must be closed).

Arguments after `--`: <addons folder holding coh2_tools> <game folder> <projects folder>.
Run it like the test fixture does (blender -b --factory-startup, own config folder) with the env vars
COH2MOD_ENGINE='"<python.exe>" -m coh2mod' and PYTHONPATH=<modloader>.
"""
import sys

import addon_utils
import bpy

addons, game, projects = sys.argv[sys.argv.index("--") + 1:][:3]
SQUADS = ("conscript_squad_mp", "t_34_76_squad_mp")
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "blenderflow"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
names = [q.squad for q in s.squads]
for squad in SQUADS:
    s.squad_index = names.index(squad)
    s.asset_name = ""
    assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
assets = [c for c in bpy.data.collections if c.coh2_tools.is_asset]
assert len(assets) == len(SQUADS)


def part_object(coll, part):
    """The mesh object of a stock part (found by its engine part name, as the Select button does)."""
    found = [o for o in coll.all_objects if o.type == "MESH" and o.get("coh2", {}).get("part") == part]
    assert len(found) == 1, (coll.name, part, sorted(o.name for o in coll.all_objects if o.type == "MESH"))
    return found[0]


for coll in assets:
    model = coll["coh2"]["model"].lower()
    if model.endswith("conscript.rgm"):
        ob = part_object(coll, "Hat")
        for v in ob.data.vertices:
            v.co *= 2
    elif model.endswith("t34_76.rgm"):
        ob = part_object(coll, "T34_76_Turret")
        for v in ob.data.vertices:
            v.co.z += 0.3
    else:
        raise AssertionError(f"unexpected asset {coll.name}: {model}")
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[coll.name]
    assert bpy.ops.coh2.check() == {"FINISHED"}
    errors = [i.msg for i in s.issues if i.level == "error"]
    assert not errors, errors
    for i in s.issues:
        print("CHECK", i.level, i.msg)
    assert bpy.ops.coh2.export() == {"FINISHED"}
# real mods folder: <game>\ModLoader\mods\blenderflow
assert bpy.ops.coh2.build(preview=False) == {"FINISHED"}
print("COH2-DONE")
