"""Inside background Blender: A3 Task 4 - engine buttons share runner.EngineOp; one run at a time;
every button message is recorded in msgs.MESSAGES; temp folders are removed."""
import glob
import os
import sys
import tempfile

import addon_utils
import bpy

addons, game, projects = sys.argv[sys.argv.index("--") + 1:][:3]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import msgs, ops_export, ops_project, ops_stock, runner  # noqa: E402

for cls in (ops_project.COH2_OT_new_project, ops_stock.COH2_OT_load_catalog, ops_stock.COH2_OT_start_from_stock,
            ops_export.COH2_OT_check, ops_export.COH2_OT_export, ops_export.COH2_OT_build, ops_export.COH2_OT_play):
    assert issubclass(cls, runner.EngineOp) and hasattr(cls, "invoke") and hasattr(cls, "modal"), cls

p = bpy.context.preferences.addons["coh2_tools"].preferences
# a message from a refused button is recorded
msgs.MESSAGES.clear()
try:
    bpy.ops.coh2.load_catalog()
    raise AssertionError("no game folder must be refused")
except RuntimeError:
    pass
assert msgs.MESSAGES[-1] == {"level": "error", "msg": "Set the Company of Heroes 2 folder in the add-on preferences"}

# Review Focus 2: a second engine button while one runs is refused, nothing else happens
p.game_dir, p.projects_dir = game, projects
runner.BUSY.append("coh2.build")
try:
    bpy.ops.coh2.load_catalog()
    raise AssertionError("a busy engine must refuse")
except RuntimeError as e:
    assert "still working" in str(e), str(e)
assert len(bpy.context.scene.coh2_tools.squads) == 0
runner.BUSY.clear()

# the waiting path still works end to end and leaves no temp folder behind
before = set(glob.glob(os.path.join(tempfile.gettempdir(), "coh2_*")))
s = bpy.context.scene.coh2_tools
s.new_id = "runnertest"
assert bpy.ops.coh2.new_project() == {"FINISHED"} and s.project == "runnertest"
assert bpy.ops.coh2.load_catalog() == {"FINISHED"} and len(s.squads) > 300
s.squad_index = [q.squad for q in s.squads].index("conscript_squad_mp")
assert bpy.ops.coh2.start_from_stock() == {"FINISHED"}
assert bpy.ops.coh2.check() == {"FINISHED"} and not runner.BUSY
assert set(glob.glob(os.path.join(tempfile.gettempdir(), "coh2_*"))) == before
print("COH2-DONE")
