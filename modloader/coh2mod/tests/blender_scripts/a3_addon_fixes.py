"""Inside background Blender: A3 Task 5 - Play folders from the preferences, Check list per asset,
an asset removed while the engine runs, a plain message when a model cannot be loaded."""
import os
import sys

import addon_utils
import bpy

addons, game, projects, fake_engine, srv, bs = sys.argv[sys.argv.index("--") + 1:][:6]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import engine, msgs, ops_stock  # noqa: E402

p = bpy.context.preferences.addons["coh2_tools"].preferences
s = bpy.context.scene.coh2_tools
p.game_dir, p.projects_dir = game, projects
s.new_id = "fixtest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}

# Play without the server folders (changed 2026-10-06, user OK): no flags, the engine uses the folders it
# stored in coh2mod.ini [play] or refuses itself (test_play). A fake engine echoes its argv; nothing starts.
p.engine = fake_engine
msgs.MESSAGES.clear()
assert bpy.ops.coh2.play() == {"FINISHED"}
said = msgs.MESSAGES[-1]["msg"]
assert said.startswith("play ") and "--server" not in said and "--battleserver" not in said, said

# Play passes the folders to the engine
p.server_dir, p.battleserver_dir = srv, bs
msgs.MESSAGES.clear()
assert bpy.ops.coh2.play() == {"FINISHED"}
said = msgs.MESSAGES[-1]["msg"]
assert f"--server {srv}" in said and f"--battleserver {bs}" in said, said
p.engine = ""

# two assets, each with its own Check list; the scene keeps the last one
assert bpy.ops.coh2.load_catalog() == {"FINISHED"}
names = [q.squad for q in s.squads]
for squad in ("conscript_squad_mp", "t_34_76_squad_mp"):
    s.squad_index, s.asset_name = names.index(squad), ""
    assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
vl = bpy.context.view_layer
c1, c2 = bpy.data.collections["my_conscript"], bpy.data.collections["my_t34_76"]
me = bpy.data.meshes.new("my_box")              # a new object without CoH2 info: an error naming it
me.from_pydata([(0, 0, 0), (0.1, 0, 0), (0, 0.1, 0)], [], [(0, 1, 2)])
c1.objects.link(bpy.data.objects.new("my_box", me))
vl.active_layer_collection = vl.layer_collection.children[c1.name]
assert bpy.ops.coh2.check() == {"FINISHED"}
assert any(i.level == "error" and i.where == "my_box" for i in c1.coh2_tools.issues)
vl.active_layer_collection = vl.layer_collection.children[c2.name]
assert bpy.ops.coh2.check() == {"FINISHED"}
assert not any(i.level == "error" for i in c2.coh2_tools.issues)
assert any(i.level == "error" for i in c1.coh2_tools.issues)      # still there: per asset (M6)
assert [i.msg for i in s.issues] == [i.msg for i in c2.coh2_tools.issues]

# Review Focus 1: the asset is removed while the engine checks it
real = engine.run
def run_and_delete(cmd, args, on_line=None):
    r = real(cmd, args, on_line)
    bpy.data.collections.remove(bpy.data.collections["my_t34_76"])
    return r
engine.run = run_and_delete
try:
    bpy.ops.coh2.check()
    raise AssertionError("a removed asset must end the check with an error")
except RuntimeError as e:
    assert "'my_t34_76' was removed while the engine checked it" in str(e), str(e)
finally:
    engine.run = real

# M8: a broken glTF gives a plain sentence, the Python details go to the console only
bad = os.path.join(projects, "broken.gltf")
with open(bad, "w") as f:
    f.write("this is not json")
try:
    ops_stock.import_asset(bpy.context, bad, "broken")
    raise AssertionError("a broken glTF must fail")
except RuntimeError as e:
    assert "could not load the model 'broken' from broken.gltf" in str(e) and "Expecting" not in str(e), str(e)
print("COH2-DONE")
