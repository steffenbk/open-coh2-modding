"""The CoH2 sidebar tab as numbered steps: 1 project, 2 start from stock (unit or gun), 3 your model, 4 build and
test. A step shows once the one before it is done (folders set, project picked); each says what to do next."""
import bpy

from . import prefs


def _ready(context):
    p = prefs.get(context)
    return bool(p.game_dir.strip() and p.projects_dir.strip())


def _has_project(context):
    return _ready(context) and bool(context.scene.coh2_tools.project.strip())


def _hint(layout, *lines):
    col = layout.column(align=True)
    for i, t in enumerate(lines):
        col.label(text=t, icon="INFO" if i == 0 else "BLANK1")


class COH2_PT_main(bpy.types.Panel):
    bl_label = "CoH2 Tools"
    bl_idname = "COH2_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CoH2"

    def draw(self, context):
        layout, s = self.layout, context.scene.coh2_tools
        from .runner import BUSY
        if BUSY:
            layout.label(text="Engine working... (see the status bar)", icon="TIME")
        if not _ready(context):
            box = layout.box()
            box.label(text="First set the game and mod projects folders", icon="ERROR")
            box.operator("preferences.addon_show", text="Open add-on preferences", icon="PREFERENCES").module = __package__
            return
        box = layout.box()
        box.label(text="1. Project (one mod)", icon="FILE_FOLDER")
        row = box.row(align=True)
        row.prop(s, "project", text="")
        row.operator_menu_enum("coh2.pick_project", "project", text="", icon="DOWNARROW_HLT")
        row = box.row(align=True)
        row.prop(s, "new_id", text="", placeholder="new mod id")
        row.operator("coh2.new_project", icon="ADD")
        if not s.project.strip():
            _hint(box, "Pick a project with the arrow,", "or type a new mod id and press New mod.")
        _last(layout)


LAST_ICON = {"error": "ERROR", "warning": "ERROR", "info": "CHECKMARK", "busy": "TIME"}


def _last(layout):
    """What the last CoH2 button said; Blender's status bar forgets it after a few seconds (UX audit 2026-10-24)."""
    from .msgs import LAST
    if not LAST:
        return
    box = layout.box()
    box.alert = LAST["level"] == "error"
    box.label(text=LAST["msg"][:200], icon=LAST_ICON.get(LAST["level"], "INFO"))


def _has_model(context):
    return any(c.coh2_tools.is_asset for c in bpy.data.collections)


class _Step:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CoH2"
    bl_parent_id = "COH2_PT_main"

    @classmethod
    def poll(cls, context):
        return _has_project(context)


class COH2_PT_stock(_Step, bpy.types.Panel):
    bl_label = "2. Start from a stock unit"
    bl_idname = "COH2_PT_stock"

    def draw(self, context):
        layout, s = self.layout, context.scene.coh2_tools
        # a model is already in this file: the long list would push step 3 (Check / Export) out of sight
        if _has_model(context) and not s.show_start:
            layout.label(text="This file has a model: see 3. Your model.", icon="CHECKMARK")
            layout.prop(s, "show_start", icon="ADD")
            return
        if not len(s.squads):
            _hint(layout, "Load the game's units once, then pick one", "to copy its model into your project.")
            layout.operator("coh2.load_catalog", icon="IMPORT")
            return
        layout.prop(s, "search", text="", icon="VIEWZOOM")
        layout.prop(s, "every_squad")
        layout.template_list("COH2_UL_squads", "", s, "squads", s, "squad_index", rows=6)
        layout.prop(s, "asset_name")
        layout.operator("coh2.start_from_stock", icon="ADD")
        layout.operator("coh2.load_catalog", text="Reload stock list", icon="FILE_REFRESH")


class COH2_PT_gun(_Step, bpy.types.Panel):
    bl_label = "2b. Or start from a stock gun"
    bl_idname = "COH2_PT_gun"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout, s = self.layout, context.scene.coh2_tools
        if not len(s.guns):
            _hint(layout, "A new look for a soldier's gun.", "Units pick it in the Mod Editor (Weapons).")
            layout.operator("coh2.load_guns", icon="IMPORT")
            return
        layout.prop(s, "gun_search", text="", icon="VIEWZOOM")
        layout.template_list("COH2_UL_guns", "", s, "guns", s, "gun_index", rows=5)
        layout.prop(s, "asset_name", text="Gun name")
        layout.operator("coh2.start_from_gun", icon="ADD")
        layout.operator("coh2.load_guns", text="Reload stock guns", icon="FILE_REFRESH")


class COH2_PT_building(_Step, bpy.types.Panel):
    bl_label = "2c. Or start from a map building"
    bl_idname = "COH2_PT_building"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout, s = self.layout, context.scene.coh2_tools
        if not len(s.buildings):
            _hint(layout, "Reshape and repaint a house from the maps.", "It becomes a new building in WorldBuilder.")
            layout.operator("coh2.load_buildings", icon="IMPORT")
            return
        layout.prop(s, "building_search", text="", icon="VIEWZOOM")
        layout.template_list("COH2_UL_buildings", "", s, "buildings", s, "building_index", rows=6)
        layout.prop(s, "asset_name")
        layout.operator("coh2.start_from_building", icon="ADD")
        _hint(layout, "Reshape pieces, don't delete them:", "each piece breaks off on its own when hit.")
        layout.operator("coh2.load_buildings", text="Reload map buildings", icon="FILE_REFRESH")


class COH2_PT_asset(_Step, bpy.types.Panel):
    bl_label = "3. Your model"
    bl_idname = "COH2_PT_asset"

    def draw(self, context):
        draw_asset(self.layout, context)


class COH2_PT_soldier_anims(_Step, bpy.types.Panel):
    bl_label = "Soldier animations"
    bl_idname = "COH2_PT_soldier_anims"
    bl_parent_id = "COH2_PT_asset"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        from .ops_export import active_asset
        coll = active_asset(context) if _has_project(context) else None
        return coll is not None and coll.coh2_tools.kind == "soldier"

    def draw(self, context):
        from .ops_export import active_asset
        draw_soldier_anims(self.layout, active_asset(context).coh2_tools)


class COH2_PT_build(_Step, bpy.types.Panel):
    bl_label = "4. Build and test"
    bl_idname = "COH2_PT_build"

    def draw(self, context):
        layout = self.layout
        layout.operator("coh2.play", icon="PLAY")
        layout.operator("coh2.build", icon="VIEWZOOM")
        layout.operator("coh2.open_editor", icon="PREFERENCES")
        _hint(layout, "Close the game and WorldBuilder first.", "Stats, weapons, sounds: Mod Editor.")


def draw_asset(layout, context):
    from .ops_export import active_asset
    coll = active_asset(context)
    if coll is None:
        _hint(layout, "Click an object of a CoH2 model", "(made with step 2) to check and export it.")
        return
    a = coll.coh2_tools
    layout.label(text=f"{a.asset} ({a.kind})", icon="OUTLINER_COLLECTION")
    if a.kind == "gun":          # v4: a gun has only its name; units pick it in the Mod Editor
        layout.prop(a, "asset", text="Gun name")
    elif a.kind == "building":   # no cost, build slot or in-game name: placed on maps in WorldBuilder
        layout.prop(a, "unit_key", text="Building key")
    else:
        col = layout.column(align=True)
        col.prop(a, "unit_key")
        col.prop(a, "unit_name")
        row = col.row(align=True)
        row.prop(a, "building")
        row.prop(a, "slot")
        # UX audit #10: the Mod Editor owns these once the unit exists; the export then keeps them
        layout.label(text="Name and build menu: first export only, then Mod Editor", icon="INFO")
    row = layout.row(align=True)
    row.operator("coh2.check", icon="CHECKMARK")
    row.operator("coh2.export", icon="EXPORT")
    for i in a.issues:
        row = layout.row()
        row.label(text=i.msg, icon="ERROR" if i.level == "error" else "INFO")
        if i.where:
            row.operator("coh2.select", text="", icon="RESTRICT_SELECT_OFF").where = i.where
    if not len(a.issues):
        _hint(layout, "Edit the model, then Check.", "Export to mod writes it into the project;",
              "then set its stats in the Mod Editor (step 4).")
    if a.kind not in ("gun", "building"):     # a building keeps its stock collapse animation (buildings spec 2)
        box = layout.box()
        box.label(text="Unit animations (.rga)")
        box.prop(a, "anim_rga")
        box.operator("coh2.import_anims")


def draw_soldier_anims(layout, a):
    """Soldier animations (shared motion files): list, filter, tick, import; Export to mod writes them."""
    from .ops_export import anims_collection
    layout.operator("coh2.list_soldier_anims")
    if len(a.soldier_anims):
        row = layout.row(align=True)
        row.prop(a, "anim_search", text="", icon="VIEWZOOM")
        row.prop(a, "anim_file", text="", icon="FILE")
        layout.prop(a, "anim_picked_only")
        layout.template_list("COH2_UL_soldier_anims", "", a, "soldier_anims", a, "soldier_anim_index", rows=6)
        layout.label(text=f"{sum(1 for x in a.soldier_anims if x.pick)} ticked")
    acoll = anims_collection(a.asset)
    if acoll is None:
        layout.operator("coh2.import_soldier_anims")
    else:
        layout.label(text=f"In '{acoll.name}'; Export to mod writes them", icon="ARMATURE_DATA")


CLASSES = (COH2_PT_main, COH2_PT_stock, COH2_PT_gun, COH2_PT_building, COH2_PT_asset, COH2_PT_soldier_anims,
           COH2_PT_build)
