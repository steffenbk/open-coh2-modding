"""Inside background Blender: the asset box has no cost fields any more (costs belong to the Mod Editor,
2026-10-06), and exporting keeps a cost the recipe already has."""
import os
import sys
import tomllib

import addon_utils
import bpy

addons, game, projects = sys.argv[sys.argv.index("--") + 1:][:3]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "costtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
s.squad_index = [q.squad for q in s.squads].index("conscript_squad_mp")
assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
coll = bpy.data.collections["my_conscript"]
a = coll.coh2_tools
for gone in ("manpower", "fuel", "munition"):
    assert gone not in a.bl_rna.properties, gone

from coh2_tools import listener
assert not {"manpower", "fuel", "munition"} & set(listener.ASSET_FIELDS)

bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[coll.name]
assert bpy.ops.coh2.export() == {"FINISHED"}
recipe = os.path.join(projects, "costtest", "units", "my_conscript.toml")
with open(recipe, encoding="utf-8") as f:
    text = f.read()
assert "cost =" not in text, text
head = "[unit.my_conscript_mp.soldier]\n"
assert head in text, text
with open(recipe, "w", encoding="utf-8") as f:                 # what the Mod Editor writes
    f.write(text.replace(head, head + "cost = { manpower = 99 }\n"))
assert bpy.ops.coh2.export() == {"FINISHED"}
with open(recipe, "rb") as f:
    u = tomllib.load(f)["unit"]["my_conscript_mp"]
assert u["soldier"]["cost"] == {"manpower": 99}, u
print("COH2-DONE")
