"""Inside background Blender (UX audit 2026-10-24): the stock step folds once a model is in the file, the panel keeps
the last button's words, the stock list hides non-multiplayer squads unless asked, and Open in Mod Editor exists."""
import os
import sys

import addon_utils
import bpy

addons, projects = sys.argv[sys.argv.index("--") + 1:][:2]
sys.path.insert(0, addons)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import msgs, ops_stock, panel  # noqa: E402

DRAWN = []


class L:
    """Records labels, props and operators drawn (names only)."""
    alert = False

    def __getattr__(self, name):
        return lambda *a, **k: self._rec(name, a, k)

    def _rec(self, name, a, k):
        if name in ("box", "row", "column"):
            return L()
        if name == "label":
            DRAWN.append(("label", k.get("text", "")))
        elif name == "prop":
            DRAWN.append(("prop", a[1]))
        elif name == "operator":
            DRAWN.append(("op", a[0]))
            return type("Op", (), {})()
        return None


class Self:
    def __init__(self):
        self.layout = L()


def draw(cls):
    DRAWN.clear()
    cls.draw(Self(), bpy.context)
    return list(DRAWN)


p = bpy.context.preferences.addons["coh2_tools"].preferences
s = bpy.context.scene.coh2_tools
p.game_dir, p.projects_dir = r"G:\game", projects
os.makedirs(os.path.join(projects, "m"))
with open(os.path.join(projects, "m", "mod.toml"), "w") as f:
    f.write('[mod]\nid = "m"\n')
s.project = "m"

# no model yet: the stock step shows its load button
assert ("op", "coh2.load_catalog") in draw(panel.COH2_PT_stock), DRAWN
# a model in the file: the step folds to one line and a toggle
coll = bpy.data.collections.new("my_conscript")
bpy.context.scene.collection.children.link(coll)
coll.coh2_tools.is_asset, coll.coh2_tools.asset, coll.coh2_tools.kind = True, "my_conscript", "soldier"
d = draw(panel.COH2_PT_stock)
assert ("prop", "show_start") in d and ("op", "coh2.load_catalog") not in d, d
s.show_start = True
assert ("op", "coh2.load_catalog") in draw(panel.COH2_PT_stock), DRAWN

# step 4: Test in game first, then WorldBuilder, then Open in Mod Editor
d = [x for x in draw(panel.COH2_PT_build) if x[0] == "op"]
assert d == [("op", "coh2.play"), ("op", "coh2.build"), ("op", "coh2.open_editor")], d
assert bpy.ops.coh2.play.get_rna_type().name == "Test in game"

# the last button's words stay in the main panel
msgs.LAST.clear()
assert not any("boom" in t for k, t in draw(panel.COH2_PT_main) if k == "label")


class FakeOp:
    bl_label = "Check"

    def report(self, *a):
        pass


op = FakeOp()
msgs.say(op, "ERROR", "boom")
msgs.say(op, "INFO", "later info")                 # the same button's error stays
assert ("label", "boom") in draw(panel.COH2_PT_main), DRAWN

# stock list: multiplayer only unless ticked
for sq in ("conscript_squad_mp", "conscript_squad"):
    q = s.squads.add()
    q.squad, q.label = sq, "Conscript Infantry Squad (soviet, soldier)"
ul = ops_stock.COH2_UL_squads
inst = type("U", (), {"bitflag_filter_item": 1 << 30})()      # a UIList cannot be made outside a draw
flags, _ = ul.filter_items(inst, bpy.context, s, "squads")
assert [bool(f) for f in flags] == [True, False], flags
s.every_squad = True
flags, _ = ul.filter_items(inst, bpy.context, s, "squads")
assert all(flags), flags
print("COH2-DONE")
