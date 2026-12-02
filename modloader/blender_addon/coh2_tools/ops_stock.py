import os
import shutil
import traceback

import bpy

from . import prefs
from .msgs import say
from .ops_project import project_dir, report
from .runner import EngineOp

CATALOG = {}          # squad -> catalog row (engine `catalog`)


def import_asset(context, path, name):
    """Import the engine's glTF into a new collection and move the scene's CoH2 info onto it, so
    several assets can live in one .blend (Review Focus 3)."""
    scene = context.scene
    coll = bpy.data.collections.new(name)
    scene.collection.children.link(coll)
    context.view_layer.active_layer_collection = context.view_layer.layer_collection.children[coll.name]
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=path)
        new = set(bpy.data.objects) - before
        # the importer may put objects in the Scene Collection: move the new ones into ours
        for o in new:
            if o.users_collection and all(c.name != "glTF_not_exported" for c in o.users_collection):
                for c in list(o.users_collection):
                    c.objects.unlink(o)
                coll.objects.link(o)
        if "coh2" not in scene:
            raise RuntimeError("the engine's glTF has no CoH2 info")
        coll["coh2"] = scene["coh2"].to_dict()      # plain ID property: the engine's info, nothing of ours
        del scene["coh2"]
    except Exception:
        traceback.print_exc()          # the details go to the Blender system console, never to the modder (M8)
        for o in set(bpy.data.objects) - before:
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.collections.remove(coll)
        if "coh2" in scene:
            del scene["coh2"]
        raise RuntimeError(f"could not load the model '{name}' from {os.path.basename(path)} "
                           "(details: Window > Toggle System Console)") from None
    return coll


class COH2_OT_load_catalog(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.load_catalog"
    bl_label = "Load stock list"
    bl_description = "Read the stock squads from the game (about 30 s the first time)"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        return ["catalog", *prefs.game_args(p)]

    def finish(self, context, r):
        s = context.scene.coh2_tools
        if report(self, r):
            return {"CANCELLED"}
        if not r.result or "rows" not in r.result:
            say(self, "ERROR", "The engine gave no stock list; check the Company of Heroes 2 folder")
            return {"CANCELLED"}
        CATALOG.clear()
        s.squads.clear()
        for row in sorted(r.result["rows"], key=lambda x: (x["name"] or x["squad"]).lower()):
            CATALOG[row["squad"]] = row
            q = s.squads.add()
            q.squad, q.kind = row["squad"], row["kind"]
            q.label = f"{row['name'] or row['squad']} ({row['faction']}, {row['kind']})"
        return {"FINISHED"}


class COH2_OT_start_from_stock(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.start_from_stock"
    bl_label = "Start from stock"
    bl_description = "Load the picked stock unit's model into a new collection"

    def prepare(self, context):
        p, s = prefs.get(context), context.scene.coh2_tools
        if prefs.game_missing(self, p):
            return None
        if not (0 <= s.squad_index < len(s.squads)):
            say(self, "ERROR", "Pick a stock unit in the list")
            return None
        row = CATALOG.get(s.squads[s.squad_index].squad)
        if row is None:       # the list lives in memory only: gone after the .blend was reopened
            say(self, "ERROR", "Load the stock list first (press Load stock list)")
            return None
        asset = (s.asset_name.strip() or f"my_{row['mesh']}").lower()
        if asset in bpy.data.collections:
            say(self, "ERROR", f"'{asset}' is already in this file; type another model name")
            return None
        try:
            proj = project_dir(context)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return None
        workdir = os.path.join(proj, "art", asset)
        # the work folder also holds the edited PNGs (import-art): a used name must never be opened again
        if os.path.exists(workdir) or os.path.exists(os.path.join(proj, "units", asset + ".toml")):
            say(self, "ERROR", f"model name '{asset}' is already used in this project; type another name")
            return None
        self._row, self._asset, self._workdir = row, asset, workdir
        self._gltf = os.path.join(workdir, f"{asset}_stock.gltf")
        return ["open", row["squad"], self._gltf, *prefs.game_args(p)]

    def finish(self, context, r):
        row, asset, workdir = self._row, self._asset, self._workdir
        # workdir did not exist (checked in prepare), so a failed start may remove it and the name stays free
        if report(self, r):
            shutil.rmtree(workdir, ignore_errors=True)
            return {"CANCELLED"}
        if asset in bpy.data.collections:          # made by hand while the engine ran (the UI is live, M7)
            shutil.rmtree(workdir, ignore_errors=True)
            say(self, "ERROR", f"'{asset}' appeared in this file while the model was loading; type another model name")
            return {"CANCELLED"}
        try:
            coll = import_asset(context, self._gltf, asset)
        except RuntimeError as e:
            shutil.rmtree(workdir, ignore_errors=True)
            say(self, "ERROR", str(e))
            return {"CANCELLED"}
        a = coll.coh2_tools
        a.is_asset, a.asset, a.kind, a.workdir = True, asset, coll["coh2"]["kind"], workdir
        a.unit_key, a.unit_name = f"{asset}_mp", f"{row['name'] or row['squad']} (mod)"
        a.building = row["building"] or ""
        a.slot = row["free_slots"][0] if row["free_slots"] else 0
        if a.kind not in ("soldier", "vehicle"):
            say(self, "WARNING", f"{row['squad']} is a {a.kind}; only soldiers and vehicles can go into a mod yet")
        return {"FINISHED"}


class COH2_UL_squads(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index):
        row = layout.row()
        row.label(text=item.label)
        row.label(text=item.squad)                 # look-alike names (two "Conscript Infantry Squad") differ here

    def filter_items(self, context, data, prop):
        items = getattr(data, prop)
        s = context.scene.coh2_tools
        text = s.search.lower()
        flags = [self.bitflag_filter_item
                 if (not text or text in i.label.lower() or text in i.squad.lower())
                 and (s.every_squad or i.squad.lower().endswith("_mp")) else 0
                 for i in items]
        return flags, []


GUNS = {}             # gun name -> engine `guns` row (v4)


class COH2_OT_load_guns(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.load_guns"
    bl_label = "Load stock guns"
    bl_description = "Read the stock soldier guns from the game (a minute or two the first time)"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        return ["guns", *prefs.game_args(p)]

    def finish(self, context, r):
        s = context.scene.coh2_tools
        if report(self, r):
            return {"CANCELLED"}
        if not r.result or "rows" not in r.result:
            say(self, "ERROR", "The engine gave no gun list; check the Company of Heroes 2 folder")
            return {"CANCELLED"}
        GUNS.clear()
        s.guns.clear()
        for row in r.result["rows"]:
            GUNS[row["name"]] = row
            g = s.guns.add()
            g.name, g.rgm = row["name"], row["rgm"]
            used = ", ".join(row["used_by"][:3]) + (" ..." if len(row["used_by"]) > 3 else "")
            g.label = f"{row['name']} (used by {used or '-'})"
        return {"FINISHED"}


def _is_marker(ob):
    c = ob.get("coh2")
    return hasattr(c, "get") and c.get("marker") is not None


class COH2_OT_start_from_gun(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.start_from_gun"
    bl_label = "Start from stock gun"
    bl_description = "Load the picked stock gun (mesh, bones, markers) into a new collection"

    def prepare(self, context):
        p, s = prefs.get(context), context.scene.coh2_tools
        if prefs.game_missing(self, p):
            return None
        if not (0 <= s.gun_index < len(s.guns)):
            say(self, "ERROR", "Pick a stock gun in the list")
            return None
        row = GUNS.get(s.guns[s.gun_index].name)
        if row is None:       # the list lives in memory only: gone after the .blend was reopened
            say(self, "ERROR", "Load the gun list first (press Load stock guns)")
            return None
        asset = (s.asset_name.strip() or f"my_{row['name']}").lower()
        if asset in bpy.data.collections:
            say(self, "ERROR", f"'{asset}' is already in this file; type another gun name")
            return None
        # Blender gives a second object of the same name a .001 suffix, which breaks the marker-name rule:
        # one gun per .blend file
        if any(_is_marker(o) for o in bpy.data.objects):
            say(self, "ERROR", "This file already holds gun markers (another gun); start the gun in a new "
                               "Blender file so the marker names stay exact")
            return None
        try:
            proj = project_dir(context)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return None
        workdir = os.path.join(proj, "art", "guns", asset)
        if os.path.exists(workdir) or os.path.exists(os.path.join(proj, "guns", asset + ".toml")):
            say(self, "ERROR", f"gun name '{asset}' is already used in this project; type another name")
            return None
        self._row, self._asset, self._workdir = row, asset, workdir
        self._gltf = os.path.join(workdir, f"{asset}_stock.gltf")
        return ["open", row["rgm"], self._gltf, *prefs.game_args(p)]

    def finish(self, context, r):
        asset, workdir = self._asset, self._workdir
        if report(self, r):
            shutil.rmtree(workdir, ignore_errors=True)
            return {"CANCELLED"}
        if asset in bpy.data.collections:          # made by hand while the engine ran (the UI is live, M7)
            shutil.rmtree(workdir, ignore_errors=True)
            say(self, "ERROR", f"'{asset}' appeared in this file while the gun was loading; type another gun name")
            return {"CANCELLED"}
        try:
            coll = import_asset(context, self._gltf, asset)
        except RuntimeError as e:
            shutil.rmtree(workdir, ignore_errors=True)
            say(self, "ERROR", str(e))
            return {"CANCELLED"}
        a = coll.coh2_tools
        a.is_asset, a.asset, a.kind, a.workdir = True, asset, "gun", workdir
        return {"FINISHED"}


class COH2_UL_guns(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index):
        layout.label(text=item.label)

    def filter_items(self, context, data, prop):
        items = getattr(data, prop)
        text = context.scene.coh2_tools.gun_search.lower()
        return [self.bitflag_filter_item if not text or text in i.label.lower() else 0 for i in items], []


BUILDINGS = {}        # map building blueprint name -> engine `catalog --buildings` row (buildings spec 7)


class COH2_OT_load_buildings(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.load_buildings"
    bl_label = "Load map buildings"
    bl_description = "Read the game's map buildings (about 30 s the first time)"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        return ["catalog", "--buildings", *prefs.game_args(p)]

    def finish(self, context, r):
        s = context.scene.coh2_tools
        if report(self, r):
            return {"CANCELLED"}
        if not r.result or "rows" not in r.result:
            say(self, "ERROR", "The engine gave no building list; check the Company of Heroes 2 folder")
            return {"CANCELLED"}
        BUILDINGS.clear()
        s.buildings.clear()
        for row in sorted(r.result["rows"], key=lambda x: (x["set"], x["building"])):
            BUILDINGS[row["building"]] = row
            b = s.buildings.add()
            b.name, b.set = row["building"], row["set"]
            b.label = f"{row['building']} ({row['set']})"
        return {"FINISHED"}


class COH2_OT_start_from_building(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.start_from_building"
    bl_label = "Start from map building"
    bl_description = "Load the picked map building's model into a new collection, to reshape and repaint"

    def prepare(self, context):
        p, s = prefs.get(context), context.scene.coh2_tools
        if prefs.game_missing(self, p):
            return None
        if not (0 <= s.building_index < len(s.buildings)):
            say(self, "ERROR", "Pick a map building in the list")
            return None
        row = BUILDINGS.get(s.buildings[s.building_index].name)
        if row is None:       # the list lives in memory only: gone after the .blend was reopened
            say(self, "ERROR", "Load the building list first (press Load map buildings)")
            return None
        asset = (s.asset_name.strip() or f"my_{row['building']}").lower()
        if asset in bpy.data.collections:
            say(self, "ERROR", f"'{asset}' is already in this file; type another model name")
            return None
        try:
            proj = project_dir(context)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return None
        workdir = os.path.join(proj, "art", asset)
        if os.path.exists(workdir) or os.path.exists(os.path.join(proj, "units", asset + ".toml")):
            say(self, "ERROR", f"model name '{asset}' is already used in this project; type another name")
            return None
        self._row, self._asset, self._workdir = row, asset, workdir
        self._gltf = os.path.join(workdir, f"{asset}_stock.gltf")
        return ["open", row["building"], self._gltf, *prefs.game_args(p)]

    def finish(self, context, r):
        row, asset, workdir = self._row, self._asset, self._workdir
        if report(self, r):
            shutil.rmtree(workdir, ignore_errors=True)
            return {"CANCELLED"}
        if asset in bpy.data.collections:          # made by hand while the engine ran (the UI is live, M7)
            shutil.rmtree(workdir, ignore_errors=True)
            say(self, "ERROR", f"'{asset}' appeared in this file while the model was loading; type another model name")
            return {"CANCELLED"}
        try:
            coll = import_asset(context, self._gltf, asset)
        except RuntimeError as e:
            shutil.rmtree(workdir, ignore_errors=True)
            say(self, "ERROR", str(e))
            return {"CANCELLED"}
        a = coll.coh2_tools
        a.is_asset, a.asset, a.kind, a.workdir = True, asset, "building", workdir
        a.unit_key, a.unit_name = asset, ""        # map buildings have no in-game name field
        a.building, a.slot = "", 0
        return {"FINISHED"}


class COH2_UL_buildings(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index):
        layout.label(text=item.label)

    def filter_items(self, context, data, prop):
        items = getattr(data, prop)
        text = context.scene.coh2_tools.building_search.lower()
        return [self.bitflag_filter_item if not text or text in i.label.lower() else 0 for i in items], []


CLASSES = (COH2_OT_load_catalog, COH2_OT_start_from_stock, COH2_UL_squads,
           COH2_OT_load_guns, COH2_OT_start_from_gun, COH2_UL_guns,
           COH2_OT_load_buildings, COH2_OT_start_from_building, COH2_UL_buildings)
