"""Import a model's .rga animations as actions on its armature (rga spec step 2): the engine writes a
skeleton-only glTF with the same bones as the model glTF (`coh2mod anims`), Blender's glTF importer turns its
animations into actions, and those move onto the model's armature (same bone names, same rest)."""
import json
import ntpath
import os
import tempfile
import traceback
import uuid

import bpy

from . import prefs
from .msgs import say
from .ops_export import ANIMS_OF, ANIMS_PROP, active_asset, anims_collection, anims_name
from .ops_project import project_dir, report
from .runner import EngineOp


def armature_of(coll):
    return next((o for o in coll.all_objects if o.type == "ARMATURE"), None)


def apply_anims(context, coll, path):
    """Import path's animations onto coll's armature. -> [action names]. Leaves nothing else behind."""
    arm = armature_of(coll)
    if arm is None:
        raise RuntimeError(f"'{coll.name}' has no armature to put animations on")
    scene, vl = context.scene, context.view_layer
    keep_info = scene["coh2"].to_dict() if "coh2" in scene else None
    old_active = vl.active_layer_collection
    tmp = bpy.data.collections.new("coh2_anim_import")
    scene.collection.children.link(tmp)
    vl.active_layer_collection = vl.layer_collection.children[tmp.name]
    objs, arms, acts = set(bpy.data.objects), set(bpy.data.armatures), set(bpy.data.actions)
    try:
        bpy.ops.import_scene.gltf(filepath=path)
        new = [a for a in bpy.data.actions if a not in acts]
        if not new:
            raise RuntimeError("the animation file holds no animations for this model's bones")
        # the importer names an action "<animation>_<armature object>" (Blender 4.2): back to the .rga name
        tail = ["_" + o.name for o in bpy.data.objects if o not in objs and o.type == "ARMATURE"]
        for a in new:
            t = next((t for t in tail if a.name.endswith(t)), "")
            a.name = a.name[:len(a.name) - len(t)] if t else a.name
    except Exception:
        traceback.print_exc()
        for a in [a for a in bpy.data.actions if a not in acts]:
            bpy.data.actions.remove(a)
        raise RuntimeError("could not read the animations (details: Window > Toggle System Console)") from None
    finally:
        for o in [o for o in bpy.data.objects if o not in objs]:
            bpy.data.objects.remove(o, do_unlink=True)
        for a in [a for a in bpy.data.armatures if a not in arms]:
            bpy.data.armatures.remove(a)
        bpy.data.collections.remove(tmp)
        vl.active_layer_collection = old_active
        if "coh2" in scene:
            del scene["coh2"]
        if keep_info is not None:
            scene["coh2"] = keep_info
    for a in new:
        a.use_fake_user = True          # kept in the .blend while not the armature's active action
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = new[0]
    return [a.name for a in new]


class COH2_OT_import_anims(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.import_anims"
    bl_label = "Import animations"
    bl_description = ("Put the stock model's animations (.rga) on this asset's armature as actions "
                      "(Animation file empty: the .rga beside the model)")

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        coll = active_asset(context)
        if coll is None:
            say(self, "ERROR", "Select an object of a CoH2 asset")
            return None
        if armature_of(coll) is None or "coh2" not in coll:
            say(self, "ERROR", f"'{coll.name}' has no bones to animate")
            return None
        a = coll.coh2_tools
        self._coll = coll.name
        self._tmp = tempfile.TemporaryDirectory(prefix="coh2_")
        self._gltf = os.path.join(self._tmp.name, "anims.gltf")
        args = ["anims", coll["coh2"]["model"], self._gltf, *prefs.game_args(p)]
        if a.anim_rga.strip():
            args += ["--rga", bpy.path.abspath(a.anim_rga.strip())]
        return args

    def finish(self, context, r):
        if report(self, r):
            return {"CANCELLED"}
        coll = bpy.data.collections.get(self._coll)
        if coll is None:                    # removed while the engine ran (the UI is live)
            say(self, "ERROR", f"'{self._coll}' is gone; nothing imported")
            return {"CANCELLED"}
        try:
            names = apply_anims(context, coll, self._gltf)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return {"CANCELLED"}
        say(self, "INFO", f"{len(names)} animations on {coll.name} (pick one in the Action editor)")
        return {"FINISHED"}


# ---- soldier animations (spec docs/superpowers/specs/2026-10-21-coh2-soldier-animations-design.md, Add-on) -------
# A soldier's anims live in shared motion files, not beside its model: the engine lists the files the soldier
# reaches, imports picked anims onto a union rig (collection "<asset> anims", rig + preview meshes) and Export to
# mod writes the rig's actions to art\<asset>\<asset>_anims.gltf. Each action carries coh2_file (stock model rel),
# coh2_anim (stock anim name), coh2_action (its name at import: a renamed or duplicated action is a new anim named
# after the action, added to coh2_file) and coh2_rig (the import it belongs to; a second asset's rig or an older
# import of this asset never goes into this asset's file).
def anims_source(coll):
    """What the engine's soldier-anims commands take for this asset: the stock model it was opened from (the
    build follows the unit's [...model] copy to the same model), else its stock squad."""
    info = coll["coh2"]
    copy = info.get("copy")
    if copy:
        return str(copy)
    unit = info.get("unit")
    return str(unit.get("squad")) if unit is not None and unit.get("squad") else None


def _soldier(op, context):
    """The selected soldier asset, or None after saying why not."""
    coll = active_asset(context)
    if coll is None:
        say(op, "ERROR", "Select an object of a CoH2 asset")
        return None
    if coll.coh2_tools.kind != "soldier" or "coh2" not in coll or not anims_source(coll):
        say(op, "ERROR", f"'{coll.name}' is not a soldier made with Start from stock")
        return None
    return coll


class _Plain(RuntimeError):
    """A sentence load_soldier_anims shows as it is (any other failure gets the generic one)."""


def reimport_msg(asset):
    return (f"'{anims_name(asset)}' is already in this file: delete it (Outliner, right-click > Delete Hierarchy) "
            "to import other animations, or duplicate an action there to make a new one")


def load_soldier_anims(context, asset, path):
    """Import the engine's soldier anims glTF into a new collection '<asset> anims' and mark its actions.
    -> the collection. Raises RuntimeError with one plain sentence; leaves nothing behind then."""
    name = anims_name(asset)
    if name in bpy.data.collections or anims_collection(asset) is not None:
        raise RuntimeError(reimport_msg(asset))
    try:
        with open(path, encoding="utf-8") as fh:
            g = json.load(fh)
        extras = g["scenes"][g.get("scene", 0)]["extras"]["coh2"]
        mapping = extras["soldier_anims"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError("the engine's animation file has no soldier animations") from None
    scene, vl = context.scene, context.view_layer
    keep_info = scene["coh2"].to_dict() if "coh2" in scene else None
    old_active = vl.active_layer_collection
    coll = bpy.data.collections.new(name)
    scene.collection.children.link(coll)
    vl.active_layer_collection = vl.layer_collection.children[coll.name]
    objs, acts = set(bpy.data.objects), set(bpy.data.actions)
    try:
        bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in objs]
        for o in new:              # the importer may put objects in the Scene Collection: move them into ours
            if o.users_collection and all(c.name != "glTF_not_exported" for c in o.users_collection):
                for c in list(o.users_collection):
                    c.objects.unlink(o)
                coll.objects.link(o)
        rig = next(o for o in new if o.type == "ARMATURE")
        # the importer names an action "<animation>_<object>" (cut at 63 characters) and stashes it on an NLA
        # track named after the glTF animation: the track gives the name back
        by_track = {t.name: t.strips[0].action for t in rig.animation_data.nla_tracks
                    if t.strips and t.strips[0].action is not None}
        lost = [n for n in mapping if n not in by_track]
        if lost:
            raise _Plain(f"animations missing after the glTF import: {lost[:3]}")
        rig_id = uuid.uuid4().hex
        order = []
        for n, v in mapping.items():
            act = by_track[n]
            act.name = n                # another action of that name: Blender adds .001, coh2_action keeps it
            act["coh2_file"], act["coh2_anim"] = v["file"], v["anim"]
            act["coh2_action"], act["coh2_rig"] = act.name, rig_id
            act.use_fake_user = True    # kept in the .blend while not the rig's active action
            order.append(act.name)
        for t in list(rig.animation_data.nla_tracks):
            rig.animation_data.nla_tracks.remove(t)
        rig.animation_data.action = by_track[next(iter(mapping))]
        rig.name = f"{asset} anim rig"
        coll[ANIMS_OF] = asset
        coll[ANIMS_PROP] = json.dumps({"rig_id": rig_id, "order": order, "extras": extras})
    except Exception as e:
        traceback.print_exc()
        for a in [a for a in bpy.data.actions if a not in acts]:
            bpy.data.actions.remove(a)
        for o in [o for o in bpy.data.objects if o not in objs]:
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.collections.remove(coll)
        if isinstance(e, _Plain):
            raise RuntimeError(str(e)) from None
        raise RuntimeError("could not load the soldier animations (details: Window > Toggle System Console)") from None
    finally:
        vl.active_layer_collection = old_active
        if "coh2" in scene:
            del scene["coh2"]
        if keep_info is not None:
            scene["coh2"] = keep_info
    return coll


class COH2_OT_list_soldier_anims(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.list_soldier_anims"
    bl_label = "List"
    bl_description = "List the animations this soldier can play (they live in shared files: pick a few)"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        coll = _soldier(self, context)
        if coll is None:
            return None
        try:
            proj = project_dir(context)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return None
        self._coll = coll.name
        return ["soldier-anims", "list", proj, anims_source(coll), *prefs.game_args(p)]

    def finish(self, context, r):
        if report(self, r):
            return {"CANCELLED"}
        coll = bpy.data.collections.get(self._coll)
        if coll is None:
            say(self, "ERROR", f"'{self._coll}' is gone; nothing listed")
            return {"CANCELLED"}
        a = coll.coh2_tools
        old = {(x.file, x.name) for x in a.soldier_anims if x.pick}      # a new list keeps the ticks
        a.soldier_anims.clear()
        for line in r.of("progress"):
            if "keys" not in line or "file" not in line:
                continue
            x = a.soldier_anims.add()
            x.file, x.name, x.length, x.keys = line["file"], line["name"], line["length"], line["keys"]
            x.also_in = ", ".join(ntpath.basename(f) for f in line.get("also_in") or [])
            x.pick = (x.file, x.name) in old
        say(self, "INFO", f"{len(a.soldier_anims)} animations in {len((r.result or {}).get('files') or [])} files")
        return {"FINISHED"}


class COH2_OT_import_soldier_anims(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.import_soldier_anims"
    bl_label = "Import picked"
    bl_description = "Put the ticked animations on a rig with this soldier's bones (collection '<asset> anims')"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        coll = _soldier(self, context)
        if coll is None:
            return None
        asset = coll.coh2_tools.asset
        if anims_name(asset) in bpy.data.collections or anims_collection(asset) is not None:
            say(self, "ERROR", reimport_msg(asset))
            return None
        picks = [[x.file, x.name] for x in coll.coh2_tools.soldier_anims if x.pick]
        if not picks:
            say(self, "ERROR", "Tick the animations to import first (List, then tick)")
            return None
        try:
            proj = project_dir(context)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return None
        self._coll, self._asset = coll.name, asset
        self._tmp = tempfile.TemporaryDirectory(prefix="coh2_")
        self._gltf = os.path.join(self._tmp.name, "soldier_anims.gltf")
        pick = os.path.join(self._tmp.name, "pick.json")
        with open(pick, "w", encoding="utf-8", newline="") as fh:       # names hold backslashes: JSON, never echo
            json.dump(picks, fh)
        return ["soldier-anims", "import", proj, anims_source(coll), self._gltf, "--pick", pick,
                *prefs.game_args(p)]

    def finish(self, context, r):
        if report(self, r):
            return {"CANCELLED"}
        if bpy.data.collections.get(self._coll) is None:
            say(self, "ERROR", f"'{self._coll}' is gone; nothing imported")
            return {"CANCELLED"}
        try:
            coll = load_soldier_anims(context, self._asset, self._gltf)
        except RuntimeError as e:
            say(self, "ERROR", str(e))
            return {"CANCELLED"}
        n = len(json.loads(coll[ANIMS_PROP])["order"])
        say(self, "INFO", f"{n} animations on '{coll.name}' (pick one in the Action editor; duplicate and rename "
                          "an action to make a new one)")
        return {"FINISHED"}


class COH2_UL_soldier_anims(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index):
        row = layout.row(align=True)
        row.prop(item, "pick", text="")
        row.label(text=item.name)
        sub = row.row()
        sub.alignment = "RIGHT"
        sub.label(text=f"{ntpath.basename(item.file)}  {item.length:.1f} s"
                       + (f"  (also in {item.also_in})" if item.also_in else ""))

    def filter_items(self, context, data, prop):
        items = getattr(data, prop)
        text, file = data.anim_search.lower(), data.anim_file.lower()
        flags = [self.bitflag_filter_item
                 if (not text or text in i.name.lower()) and (not file or file in i.file.lower())
                 and (i.pick or not data.anim_picked_only) else 0
                 for i in items]
        return flags, []


CLASSES = (COH2_OT_import_anims, COH2_OT_list_soldier_anims, COH2_OT_import_soldier_anims, COH2_UL_soldier_anims)
