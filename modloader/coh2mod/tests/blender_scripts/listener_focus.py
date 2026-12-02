"""Inside background Blender: the editor's "Open in Blender" (2026-10-24) - listener command focus and
from_editor (the command line the editor starts Blender with)."""
import os
import sys

import addon_utils
import bpy

addons, projects = sys.argv[sys.argv.index("--") + 1:][:2]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import listener  # noqa: E402

p = bpy.context.preferences.addons["coh2_tools"].preferences
p.projects_dir = projects
s = bpy.context.scene.coh2_tools
mymod = os.path.join(projects, "mymod")

coll = bpy.data.collections.new("my_conscript")
bpy.context.scene.collection.children.link(coll)
coll.coh2_tools.is_asset = True
other = bpy.data.collections.new("other")
bpy.context.scene.collection.children.link(other)
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children["other"]

r = listener.dispatch({"cmd": "focus", "params": {"project_dir": mymod, "asset": "my_conscript"}})
assert r["ok"] and r["result"] == {"project": "mymod", "asset": "my_conscript"}, r
assert s.project == "mymod"
assert bpy.context.view_layer.active_layer_collection.collection == coll

# an asset this file does not have: project only, no error
r = listener.dispatch({"cmd": "focus", "params": {"project_dir": os.path.join(projects, "two"), "asset": "gone"}})
assert r["ok"] and r["result"] == {"project": "two", "asset": None}, r

# a project outside the add-on's projects folder is refused, the field is kept
r = listener.dispatch({"cmd": "focus", "params": {"project_dir": os.path.join(os.path.dirname(projects), "x", "m")}})
assert not r["ok"] and "mod projects folder" in r["error"], r
assert s.project == "two"

# started by the editor: blender.exe [file] -- --coh2-project <dir> --coh2-asset <asset>
s.project = ""
assert listener.from_editor(["blender.exe", "--", "--coh2-project", mymod, "--coh2-asset", "my_conscript"]) == \
    {"project": "mymod", "asset": "my_conscript"}
assert s.project == "mymod"
assert listener.from_editor(["blender.exe", "x.blend"]) is None
assert listener.from_editor(["b", "--", "--coh2-project", "C:\\elsewhere\\m"]) is None     # printed, not raised
print("COH2-DONE")
