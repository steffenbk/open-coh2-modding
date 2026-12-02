"""Inside background Blender with factory settings: install the add-on ZIP as a modder does, then the
whole flow (Conscripts + T-34 in one file) with the engine that ships in the zip; then install the zip
again (an add-on update) and check the config folder survived (Review Focus 3 and 5)."""
import glob
import os
import sys

import addon_utils
import bpy

zip_path, game, projects, out, home = sys.argv[sys.argv.index("--") + 1:][:5]
os.environ.pop("COH2MOD_ENGINE", None)          # only the engine inside the zip may run
os.environ.pop("PYTHONPATH", None)
bpy.ops.wm.read_factory_settings(use_empty=True)
assert bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True) == {"FINISHED"}
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
import coh2_tools  # noqa: E402
from coh2_tools import prefs as cprefs  # noqa: E402

folder = os.path.dirname(os.path.abspath(coh2_tools.__file__))
user_scripts = os.path.abspath(os.environ["BLENDER_USER_SCRIPTS"])
assert os.path.normcase(folder).startswith(os.path.normcase(user_scripts)), folder
exe = os.path.join(folder, "engine", "coh2mod.exe")
assert os.path.isfile(exe)
p = bpy.context.preferences.addons["coh2_tools"].preferences
assert p.engine == "" and exe in cprefs.engine_cmd(p)
p.game_dir, p.projects_dir = game, projects
s = bpy.context.scene.coh2_tools
s.new_id = "flowtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
names = [q.squad for q in s.squads]
for squad in ("conscript_squad_mp", "t_34_76_squad_mp"):
    s.squad_index, s.asset_name = names.index(squad), ""
    assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
assets = [c for c in bpy.data.collections if c.coh2_tools.is_asset]
assert len(assets) == 2
vl = bpy.context.view_layer
for coll in assets:
    ob = next(o for o in coll.all_objects if o.type == "MESH" and "coh2" in o)
    ob.data.vertices[0].co.z += 0.05                      # an edit
    vl.active_layer_collection = vl.layer_collection.children[coll.name]
    assert bpy.ops.coh2.check() == {"FINISHED"}
    errors = [i.msg for i in coll.coh2_tools.issues if i.level == "error"]
    assert not errors, errors
    assert bpy.ops.coh2.export() == {"FINISHED"}
assert bpy.ops.coh2.build(preview=False, out_dir=out) == {"FINISHED"}

# the engine kept its files in the config folder, never in the add-on folder
caches = glob.glob(os.path.join(home, "catalog-*.json"))
assert caches, os.listdir(home)
left = [f for f in os.listdir(folder) if f.endswith((".ini", ".log", ".json"))]
assert not left, left

# an add-on update: install the zip again over the old one
stamp = {c: os.path.getmtime(c) for c in caches}
assert bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True) == {"FINISHED"}
assert os.path.isfile(exe)
assert {c: os.path.getmtime(c) for c in glob.glob(os.path.join(home, "catalog-*.json"))} == stamp
assert bpy.ops.coh2.load_catalog() == {"FINISHED"} and len(s.squads) == len(names)
print("COH2-DONE")
