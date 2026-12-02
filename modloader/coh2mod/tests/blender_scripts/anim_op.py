"""Inside background Blender: the Import animations button on a model asset (engine `anims` run by the add-on)."""
import sys

import addon_utils
import bpy

addons, game, model, rga_src, want = sys.argv[sys.argv.index("--") + 1:][:5]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import ops_anim, ops_stock  # noqa: E402

bpy.context.preferences.addons["coh2_tools"].preferences.game_dir = game
coll = ops_stock.import_asset(bpy.context, model, "m")
coll.coh2_tools.is_asset = True
coll.coh2_tools.kind = "soldier"
coll.coh2_tools.anim_rga = rga_src
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children["m"]
assert bpy.ops.coh2.import_anims() == {"FINISHED"}
arm = ops_anim.armature_of(coll)
names = sorted(a.name for a in bpy.data.actions)
assert names == sorted(want.split("|")), names
assert arm.animation_data.action.name in names and all(a.use_fake_user for a in bpy.data.actions)
coll.coh2_tools.anim_rga = "art/nope/nope.rga"
try:  # an ERROR report + CANCELLED raises RuntimeError in a script
    bpy.ops.coh2.import_anims()
    raise AssertionError("missing .rga did not cancel")
except RuntimeError as e:
    assert "no animation file" in str(e), e
assert sorted(a.name for a in bpy.data.actions) == names
print("COH2-DONE")
