"""Inside background Blender: Play with empty server/BattleServer prefs lets the engine use the folders it
already stored (coh2mod.ini [play]) instead of refusing (2026-10-06)."""
import sys

import addon_utils
import bpy

addons = sys.argv[sys.argv.index("--") + 1:][0]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import prefs

p = bpy.context.preferences.addons["coh2_tools"].preferences
said = []


class Op:
    def report(self, level, msg):
        said.append((level, msg))


p.server_dir = p.battleserver_dir = ""
assert prefs.play_args(Op(), p) == [], said
assert not [s for s in said if "ERROR" in s[0]], said
p.server_dir = "C:\srv\\"
assert prefs.play_args(Op(), p) == ["--server", "C:\srv"]
p.battleserver_dir = "C:\bs"
assert prefs.play_args(Op(), p) == ["--server", "C:\srv", "--battleserver", "C:\bs"]
print("COH2-DONE")
