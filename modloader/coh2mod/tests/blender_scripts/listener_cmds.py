"""Inside background Blender: A3 Task 6 - the listener's commands through listener.dispatch
(the socket half is tested in plain pytest; background Blender cannot run the listener's timers)."""
import sys

import addon_utils
import bpy

addons, game, projects, out = sys.argv[sys.argv.index("--") + 1:][:4]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import listener  # noqa: E402

p = bpy.context.preferences.addons["coh2_tools"].preferences
p.game_dir, p.projects_dir = game, projects


def ok(cmd, **params):
    r = listener.dispatch({"cmd": cmd, "params": params})
    assert r["ok"], (cmd, r)
    return r["result"]


def refused(cmd, **params):
    r = listener.dispatch({"cmd": cmd, "params": params})
    assert not r["ok"], (cmd, r)
    return r["error"]


# the checkbox in background Blender: a plain status, no crash, nothing listening
p.listener = True
assert "needs Blender with a window" in p.listener_error and not listener.running()
p.listener = False

# Review Focus 4: unknown command, wrong parameter, unknown field
assert "unknown command 'nope'" in refused("nope")
assert "unexpected keyword" in refused("status", bogus=1)
assert ok("status")["game_dir"] == game
s = bpy.context.scene.coh2_tools
s.new_id = "listentest"
assert bpy.ops.coh2.new_project() == {"FINISHED"}
assert ok("set_fields", project="listentest")["project"] == "listentest"
cat = ok("load_catalog", search="conscript")
assert cat["count"] > 0 and any(r["squad"] == "conscript_squad_mp" for r in cat["rows"])
res = ok("start_from_stock", squad="conscript_squad_mp")
assert [a["asset"] for a in res["assets"]] == ["my_conscript"]
assert "not in the asset box" in refused("set_fields", asset="my_conscript", workdir="C:\\")
assert ok("set_fields", asset="my_conscript", unit_key="listen_conscripts_mp")["assets"][0]["unit_key"] == "listen_conscripts_mp"
assert "not in the asset box" in refused("set_fields", asset="my_conscript", manpower=50)   # costs: Mod Editor
assert "no CoH2 asset named 'ghost'" in refused("check", asset="ghost")
chk = ok("check", asset="my_conscript")
assert not [i for i in chk["issues"] if i["level"] == "error"], chk
assert any("error(s)" in m["msg"] for m in chk["messages"])
ok("export", asset="my_conscript")
ok("build", preview=False, out_dir=out)
assert "no Blender window" in refused("screenshot")
print("COH2-DONE")
