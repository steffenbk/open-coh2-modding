"""Inside background Blender: the step panels draw without errors (every prop, operator and list they name
exists), their polls hide what does not apply, and the project picker lists the projects folder."""
import os
import sys

import addon_utils
import bpy

addons, projects = sys.argv[sys.argv.index("--") + 1:][:2]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import panel  # noqa: E402

DRAWN = []


class Op:
    """What layout.operator returns: takes any property the panel sets (where, module...), checked against the op."""
    def __init__(self, rna):
        object.__setattr__(self, "_rna", rna)

    def __setattr__(self, k, v):
        assert k in self._rna.properties, ("operator property", self._rna.identifier, k)


def _op(idname):
    mod, name = idname.split(".")
    assert hasattr(getattr(bpy.ops, mod), name), ("no operator", idname)
    return getattr(getattr(bpy.ops, mod), name).get_rna_type()


def _has(data, prop):
    assert prop in data.bl_rna.properties, ("no property", type(data).__name__, prop)


FUNCS = bpy.types.UILayout.bl_rna.functions
ICONS = {i.identifier for i in FUNCS["label"].parameters["icon"].enum_items}


def _kw(func, k):
    """Every keyword is a real parameter of UILayout.<func>, every icon a real icon name (Blender 4.2)."""
    params = FUNCS[func].parameters
    for name, v in k.items():
        assert name in params, ("no keyword", func, name)
        if name == "icon":
            assert v in ICONS, ("no icon", v)


class Layout:
    """Records what a panel draws and checks every name against the registered RNA."""
    alignment = "EXPAND"
    enabled = active = alert = True
    scale_y = 1.0

    def box(self):
        return Layout()

    def row(self, **k):
        _kw("row", k)
        return Layout()

    def column(self, **k):
        _kw("column", k)
        return Layout()

    def label(self, **k):
        _kw("label", k)
        DRAWN.append(("label", k.get("text", "")))

    def separator(self, **k):
        _kw("separator", k)

    def prop(self, data, prop, **k):
        _kw("prop", k)
        _has(data, prop)
        DRAWN.append(("prop", prop))

    def operator(self, idname, **k):
        _kw("operator", k)
        DRAWN.append(("op", idname))
        return Op(_op(idname))

    def operator_menu_enum(self, idname, prop, **k):
        _kw("operator_menu_enum", k)
        assert prop in _op(idname).properties, ("menu enum", idname, prop)
        DRAWN.append(("menu", idname))

    def template_list(self, listtype, list_id, data, prop, active_data, active_prop, **k):
        _kw("template_list", k)
        assert hasattr(bpy.types, listtype), listtype
        _has(data, prop)
        _has(active_data, active_prop)
        DRAWN.append(("list", listtype))


class Self:
    def __init__(self):
        self.layout = Layout()


def draw_all():
    """Draw every CoH2 panel whose poll passes; returns the bl_idnames drawn."""
    DRAWN.clear()
    shown = []
    for cls in panel.CLASSES:
        if hasattr(cls, "poll") and not cls.poll(bpy.context):
            continue
        if hasattr(cls, "draw_header"):
            cls.draw_header(Self(), bpy.context)
        cls.draw(Self(), bpy.context)
        shown.append(cls.bl_idname)
    return shown


p = bpy.context.preferences.addons["coh2_tools"].preferences
s = bpy.context.scene.coh2_tools

# no folders set: the main panel says so and offers the preferences; the step panels stay hidden
shown = draw_all()
assert shown == ["COH2_PT_main"], shown
assert ("op", "preferences.addon_show") in DRAWN, DRAWN

# folders set, no project: project step only, with the picker
p.game_dir, p.projects_dir = r"G:\game", projects
shown = draw_all()
assert ("menu", "coh2.pick_project") in DRAWN, DRAWN
assert "COH2_PT_stock" not in shown, shown

# the picker lists folders with a mod.toml (sorted), sets the scene's project
for name in ("beta", "alpha"):
    os.makedirs(os.path.join(projects, name))
    with open(os.path.join(projects, name, "mod.toml"), "w") as f:
        f.write(f'[mod]\nid = "{name}"\n')
os.makedirs(os.path.join(projects, "not_a_mod"))
from coh2_tools import ops_project  # noqa: E402
items = [i[0] for i in ops_project.project_items(None, bpy.context)]
assert items == ["alpha", "beta"], items
assert bpy.ops.coh2.pick_project(project="beta") == {"FINISHED"}
assert s.project == "beta"

# with a project: start steps and build step show; no asset yet -> asset panel tells what to do
shown = draw_all()
assert {"COH2_PT_stock", "COH2_PT_gun", "COH2_PT_asset", "COH2_PT_build"} <= set(shown), shown
assert "COH2_PT_soldier_anims" not in shown, shown
assert ("op", "coh2.load_catalog") in DRAWN and ("op", "coh2.build") in DRAWN, DRAWN

# a soldier asset: Check / Export and the soldier animations panel
coll = bpy.data.collections.new("my_conscript")
bpy.context.scene.collection.children.link(coll)
a = coll.coh2_tools
a.is_asset, a.asset, a.kind = True, "my_conscript", "soldier"
lc = bpy.context.view_layer.layer_collection.children[coll.name]
bpy.context.view_layer.active_layer_collection = lc
shown = draw_all()
assert "COH2_PT_soldier_anims" in shown, shown
assert ("op", "coh2.check") in DRAWN and ("op", "coh2.export") in DRAWN, DRAWN
assert ("op", "coh2.list_soldier_anims") in DRAWN, DRAWN

# a gun asset: no unit fields, no animations
a.kind = "gun"
shown = draw_all()
assert "COH2_PT_soldier_anims" not in shown, shown
assert ("prop", "unit_key") not in DRAWN and ("op", "coh2.import_anims") not in DRAWN, DRAWN

# the map building step (buildings spec 7): load button first, then list + start
assert "COH2_PT_building" in shown and ("op", "coh2.load_buildings") in DRAWN, DRAWN
b = s.buildings.add()
b.name, b.set, b.label = "multisub_3x3x2_01", "ardenes_rural", "multisub_3x3x2_01 (ardenes_rural)"
draw_all()
assert ("list", "COH2_UL_buildings") in DRAWN and ("op", "coh2.start_from_building") in DRAWN, DRAWN

# a building asset: key only (no name field in any map building), no build slot, no animations
a.kind = "building"
shown = draw_all()
assert ("prop", "unit_key") in DRAWN and ("prop", "unit_name") not in DRAWN, DRAWN
assert ("prop", "slot") not in DRAWN and ("op", "coh2.import_anims") not in DRAWN, DRAWN
assert "COH2_PT_soldier_anims" not in shown, shown
print("COH2-DONE")
