import bpy
from bpy.props import BoolProperty, CollectionProperty, FloatProperty, IntProperty, PointerProperty, StringProperty


class Coh2Squad(bpy.types.PropertyGroup):
    squad: StringProperty()
    label: StringProperty()
    kind: StringProperty()


class Coh2Gun(bpy.types.PropertyGroup):
    name: StringProperty()
    rgm: StringProperty()
    label: StringProperty()


class Coh2Building(bpy.types.PropertyGroup):
    """One row of `coh2mod catalog --buildings` (buildings spec 7)."""
    name: StringProperty()          # the map building's blueprint name
    set: StringProperty()
    label: StringProperty()


class Coh2Issue(bpy.types.PropertyGroup):
    level: StringProperty()
    msg: StringProperty()
    where: StringProperty()


class Coh2SoldierAnim(bpy.types.PropertyGroup):
    """One row of `coh2mod soldier-anims list` (soldier anims spec, Add-on)."""
    file: StringProperty()          # stock model rel without extension
    name: StringProperty()
    length: FloatProperty()
    keys: IntProperty()
    also_in: StringProperty()       # the other files' stems holding the same name, comma separated
    pick: BoolProperty(name="Pick", description="Import this animation")


class Coh2Scene(bpy.types.PropertyGroup):
    project: StringProperty(name="Project", description="Folder name under the mod projects folder")
    new_id: StringProperty(name="New mod id")
    search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"})
    squads: CollectionProperty(type=Coh2Squad)
    squad_index: IntProperty()
    every_squad: BoolProperty(name="Campaign and other units",
                              description="Also list squads that are not multiplayer units (no _mp at the end)")
    show_start: BoolProperty(name="Start another model",
                             description="Show the stock list again to start one more model in this file")
    issues: CollectionProperty(type=Coh2Issue)
    asset_name: StringProperty(name="Model name", description="Empty: my_<stock mesh>")
    guns: CollectionProperty(type=Coh2Gun)
    gun_index: IntProperty()
    gun_search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"})
    buildings: CollectionProperty(type=Coh2Building)
    building_index: IntProperty()
    building_search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"},
                                    description="Show buildings whose name or set holds this text")


class Coh2Asset(bpy.types.PropertyGroup):
    is_asset: BoolProperty()
    asset: StringProperty(name="Model name")
    kind: StringProperty()
    workdir: StringProperty(subtype="DIR_PATH")
    unit_key: StringProperty(name="Unit key")
    unit_name: StringProperty(name="In-game name")
    building: StringProperty(name="Building")
    slot: IntProperty(name="Slot", min=0, max=34,
                       description="Build-menu cell: row*10+column (11-14, 21-24, 31-34)")
    issues: CollectionProperty(type=Coh2Issue)
    anim_rga: StringProperty(name="Animation file", subtype="FILE_PATH",
                             description="Empty: the .rga beside the model. Else a stock .rga path or an .rga file")
    soldier_anims: CollectionProperty(type=Coh2SoldierAnim)
    soldier_anim_index: IntProperty()
    anim_search: StringProperty(name="Search", description="Show animations whose name holds this text",
                                options={"TEXTEDIT_UPDATE"})
    anim_file: StringProperty(name="File", description="Show animations of files whose path holds this text",
                              options={"TEXTEDIT_UPDATE"})
    anim_picked_only: BoolProperty(name="Picked only", description="Show only the ticked animations")


CLASSES = (Coh2Squad, Coh2Gun, Coh2Building, Coh2Issue, Coh2SoldierAnim, Coh2Scene, Coh2Asset)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    # Not "coh2": that key is the engine's plain info (scene extras / coll["coh2"]) and must not clash.
    bpy.types.Scene.coh2_tools = PointerProperty(type=Coh2Scene)
    bpy.types.Collection.coh2_tools = PointerProperty(type=Coh2Asset)


def unregister():
    del bpy.types.Collection.coh2_tools
    del bpy.types.Scene.coh2_tools
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
