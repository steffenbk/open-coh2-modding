import json
import os
import tempfile

import bpy
from bpy.props import BoolProperty, StringProperty

from . import blend_index, prefs
from .msgs import say
from .ops_project import project_dir, report
from .runner import EngineOp


ANIMS_PROP = "coh2_anims"     # soldier anims collection: JSON {rig_id, order, extras (the import's coh2 extras)}
ANIMS_OF = "coh2_anims_of"    # soldier anims collection: the asset name


def anims_name(asset):
    return f"{asset} anims"


def anims_collection(asset):
    """The asset's soldier anims collection ('<asset> anims', made by Import picked), or None."""
    return next((c for c in bpy.data.collections if c.get(ANIMS_OF) == asset and ANIMS_PROP in c), None)


def _asset_of(c):
    """c itself when it is an asset; the asset of a soldier anims collection; else None."""
    if c.coh2_tools.is_asset:
        return c
    asset = c.get(ANIMS_OF)
    if asset:
        return next((x for x in bpy.data.collections if x.coh2_tools.is_asset and x.coh2_tools.asset == asset), None)
    return None


def active_asset(context):
    """The CoH2 asset collection of the active collection or the active object (the soldier anims rig counts as
    its asset's)."""
    coll = _asset_of(context.view_layer.active_layer_collection.collection)
    if coll is not None:
        return coll
    ob = context.active_object
    for c in (ob.users_collection if ob else []):
        a = _asset_of(c)
        if a is not None:
            return a
    return None


def _keyed(act, names):
    return sorted({fc.data_path.split('"')[1] for fc in act.fcurves if fc.data_path.startswith('pose.bones["')}
                  & names)


def keyed_bones(coll):
    """{action name: [bones it keys]} for actions keying a bone of coll's armature. The glTF exporter writes every
    bone into every action; the engine keeps only these (anims layer in game, a rest channel would freeze the
    bones another anim moves). Soldier anims actions (coh2_file) go only into the anims glTF."""
    arm = next((o for o in coll.all_objects if o.type == "ARMATURE"), None)
    if arm is None:
        return {}
    names = {b.name for b in arm.data.bones}
    out = {}
    for act in bpy.data.actions:
        if "coh2_file" in act:
            continue
        bones = _keyed(act, names)
        if bones:
            out[act.name] = bones
    return out


def soldier_anims_map(acoll):
    """(actions, {glTF anim: {file, anim, bones}}) of a soldier anims collection: the imported actions in import
    order, then the new ones (renamed or duplicated: name != coh2_action) by name. Only this import's actions
    (coh2_rig); actions keying no rig bone are left out."""
    info = json.loads(acoll[ANIMS_PROP])
    arm = next((o for o in acoll.all_objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError(f"'{acoll.name}' has lost its rig; import the animations again")
    names = {b.name for b in arm.data.bones}
    mine = {a.name: a for a in bpy.data.actions if a.get("coh2_rig") == info["rig_id"] and "coh2_file" in a}
    first = [mine[n] for n in info["order"] if n in mine and mine[n].get("coh2_action") == n]
    acts, out = [], {}
    for a in first + sorted((a for a in mine.values() if a not in first), key=lambda a: a.name):
        bones = _keyed(a, names)
        if not bones:
            continue
        new = a.name != a.get("coh2_action")
        out[a.name] = {"file": str(a["coh2_file"]), "anim": a.name if new else str(a["coh2_anim"]), "bones": bones}
        acts.append(a)
    return acts, out


def export_soldier_anims(context, acoll, path):
    """The rig + its actions (no preview meshes) to path, scene extras coh2 {soldier_anims, rig, rig_files, ...}
    (rig and rig_files copied from the import). -> number of animations (0: nothing written). Raises RuntimeError
    with one plain sentence."""
    acts, mapping = soldier_anims_map(acoll)
    if not acts:
        return 0
    info = json.loads(acoll[ANIMS_PROP])
    arm = next(o for o in acoll.all_objects if o.type == "ARMATURE")
    scene = context.scene
    ad = arm.animation_data or arm.animation_data_create()
    old_action, muted = ad.action, []
    for t in ad.nla_tracks:          # the modder's own NLA strips stay out of the file
        for st in t.strips:
            if not st.mute:
                st.mute = True
                muted.append(st)
    tmp = bpy.data.collections.new("coh2_anims_export")
    scene.collection.children.link(tmp)
    tmp.objects.link(arm)
    tracks = []
    try:
        # one NLA track per action, named after it: the glTF animation takes the track's name, and only these
        # are written (export_anim_single_armature off); unsampled, so the keys keep their times
        ad.action = None
        for a in acts:
            t = ad.nla_tracks.new()
            t.name = a.name
            t.strips.new(a.name, int(a.frame_range[0]), a)
            tracks.append(t)
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLTF_SEPARATE", collection=tmp.name,
                                  export_extras=False, export_skins=False, export_image_format="NONE",
                                  export_animations=True, export_animation_mode="ACTIONS",
                                  export_anim_single_armature=False, export_force_sampling=False,
                                  export_anim_slide_to_zero=True)
    except RuntimeError as e:
        raise RuntimeError(f"'{acoll.name}' could not be exported to glTF") from e
    finally:
        for t in tracks:
            ad.nla_tracks.remove(t)
        ad.action = old_action
        for st in muted:
            st.mute = False
        tmp.objects.unlink(arm)
        bpy.data.collections.remove(tmp)
    try:
        with open(path, encoding="utf-8") as fh:
            g = json.load(fh)
        got = {a.get("name") for a in g.get("animations", [])}
        lost = [n for n in mapping if n not in got]
        if lost:
            raise RuntimeError(f"'{acoll.name}': Blender wrote no keys for {', '.join(lost[:3])}")
        g["animations"] = [a for a in g.get("animations", []) if a.get("name") in mapping]
        x = info["extras"]
        coh2 = {k: x[k] for k in ("schema", "asset", "rig", "rig_files") if k in x}
        coh2["soldier_anims"] = mapping
        for sc in g.get("scenes", []):
            sc["extras"] = {"coh2": coh2}
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(g, fh, ensure_ascii=False)      # no indent: actions make thousands of accessors
    except (OSError, ValueError, KeyError) as e:
        raise RuntimeError(f"'{acoll.name}' was exported but the file could not be finished") from e
    return len(mapping)


def export_asset(context, coll, path):
    """glTF of one asset collection with ITS CoH2 info as scene extras (several assets per .blend).
    Images are not exported: the engine reads the PNGs in the asset's work folder.
    Raises RuntimeError with one plain sentence naming the asset."""
    name = coll.name
    if "coh2" not in coll:
        raise RuntimeError(f"'{name}' has no CoH2 info; make it again with Start from stock")
    try:
        info = coll["coh2"].to_dict()      # a plain copy; never keep the IDProperty reference
    except (AttributeError, TypeError) as e:
        raise RuntimeError(f"'{name}' has damaged CoH2 info; make it again with Start from stock") from e
    for img in bpy.data.images:
        if img.is_dirty and img.filepath:
            try:
                img.save()
            except RuntimeError as e:
                raise RuntimeError(f"the picture '{img.name}' could not be saved ({name} not exported)") from e
    anims = keyed_bones(coll)
    if anims:
        info = dict(info, anims=anims)
    scene = context.scene
    scene["coh2"] = info
    try:
        # actions go along (rga spec step 3); slide_to_zero: a new action starting at frame 1 still starts at 0
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLTF_SEPARATE", collection=name,
                                  export_extras=True, export_attributes=True, export_image_format="NONE",
                                  export_animations=True, export_animation_mode="ACTIONS",
                                  export_anim_slide_to_zero=True)
    except RuntimeError as e:
        raise RuntimeError(f"'{name}' could not be exported to glTF") from e
    finally:
        if "coh2" in scene:
            del scene["coh2"]
    # The exporter also writes every registered add-on group (stock list, project, issues). The file
    # must carry only this asset's engine info.
    try:
        with open(path, encoding="utf-8") as fh:
            g = json.load(fh)
        for sc in g.get("scenes", []):
            sc["extras"] = {"coh2": info}
        # soldier anims actions key the same metarig_* bones but belong to the anims glTF only
        rig_acts = {a.name for a in bpy.data.actions if "coh2_file" in a}
        if rig_acts and g.get("animations"):
            g["animations"] = [a for a in g["animations"] if a.get("name") not in rig_acts]
            if not g["animations"]:
                del g["animations"]
        # indented, 52 tank actions made the JSON 7.3 MB (20k accessors): keep the indent only without actions
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(g, fh, indent=None if g.get("animations") else 4, ensure_ascii=False)
    except (OSError, ValueError) as e:
        raise RuntimeError(f"'{name}' was exported but the file could not be finished") from e


def refusals(coll):
    """Plain sentences for what the glTF export would get wrong without saying so (empty = fine)."""
    asset = coll.coh2_tools.asset
    others = [c for c in bpy.data.collections
              if c != coll and c.coh2_tools.is_asset and c.coh2_tools.asset == asset]
    if others:
        # a copied collection carries the same model name: it would overwrite the original's files
        copy = coll if coll.name != asset else others[0]      # Start from stock names the original <asset>
        return [f"'{copy.name}' is a copy of model {asset}; delete the copy, or use Start from stock with a new name"]
    # the exporter does not apply modifiers (export_apply stays off); Armature is the skinning itself
    kinds = bpy.types.Modifier.bl_rna.properties["type"].enum_items
    out = []
    for ob in sorted(coll.all_objects, key=lambda o: o.name):
        m = next((m for m in ob.modifiers if m.type != "ARMATURE"), None)
        if m is not None:
            out.append(f"object '{ob.name}' has a {kinds[m.type].name} modifier; apply it first")
        # v4: the glTF importer keeps a marker node's extras as the object's "coh2" property. A duplicated marker
        # (Blender names it .001) carries the same extras, so the engine would see one marker twice
        c = ob.get("coh2")
        marker = c.get("marker") if hasattr(c, "get") else None
        if marker is not None and ob.name != marker:
            out.append(f"marker '{ob.name}' was renamed; give it back its name {marker}")
    return out


def _exported(context, op, tmp):
    coll = active_asset(context)
    if coll is None:
        say(op, "ERROR", "Select an object of a CoH2 asset (made with Start from stock)")
        return None, None
    bad = refusals(coll)
    if bad:
        for msg in bad:
            say(op, "ERROR", msg)
        return None, None
    path = os.path.join(tmp, coll.coh2_tools.asset + ".gltf")
    try:
        export_asset(context, coll, path)
    except RuntimeError as e:
        say(op, "ERROR", str(e))
        return None, None
    return coll, path


def _info(op, result, fallback):
    say(op, "INFO", (result.result or {}).get("msg") or fallback)


def _project(op, context):
    """The project folder, or None after saying why not."""
    try:
        return project_dir(context)
    except RuntimeError as e:
        say(op, "ERROR", str(e))
        return None


class COH2_OT_check(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.check"
    bl_label = "Check"
    bl_description = "List problems the game would have with this asset"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        self._tmp = tempfile.TemporaryDirectory(prefix="coh2_")
        coll, path = _exported(context, self, self._tmp.name)
        if coll is None:
            return None
        self._asset = coll.name
        return ["check", path, "--textures", coll.coh2_tools.workdir, *prefs.game_args(p)]

    def finish(self, context, r):
        s = context.scene.coh2_tools
        coll = bpy.data.collections.get(self._asset)
        if coll is None or not coll.coh2_tools.is_asset:     # removed while the engine ran (the UI is live, M7)
            say(self, "ERROR", f"'{self._asset}' was removed while the engine checked it; check again")
            return {"CANCELLED"}
        # the asset's own list (the panel shows it, M6); the scene keeps the last check (older scripts read it)
        lists = (coll.coh2_tools.issues, s.issues)
        for lst in lists:
            lst.clear()
        for line in r.errors + r.warnings:
            for lst in lists:
                i = lst.add()
                i.level, i.msg, i.where = line["type"], line["msg"], line.get("where") or ""
        if r.code == 2:
            report(self, r)
            return {"CANCELLED"}
        say(self, "INFO", f"{len(r.errors)} error(s), {len(r.warnings)} warning(s)")
        return {"FINISHED"}


class COH2_OT_select(bpy.types.Operator):
    bl_idname = "coh2.select"
    bl_label = "Select"
    bl_description = "Select the object or bone this problem is about"
    where: StringProperty()

    def execute(self, context):
        coll = active_asset(context)
        objs = list(coll.all_objects) if coll else list(context.scene.objects)
        def is_part(o):
            c = o.get("coh2")
            return o.name == self.where or (hasattr(c, "get") and c.get("part") == self.where)
        in_asset = set(coll.all_objects) if coll else set()
        cands = [o for o in context.scene.objects if is_part(o)]
        cands.sort(key=lambda o: (o not in in_asset, o.name != self.where))
        ob = cands[0] if cands else None
        if ob is None:
            for arm in (o for o in objs if o.type == "ARMATURE"):
                b = next((b for b in arm.data.bones if b.name == self.where
                          or b.get("coh2", {}).get("bone") == self.where), None)
                if b:
                    ob = arm
                    arm.data.bones.active = b
                    break
        if ob is None:
            say(self, "WARNING", f"'{self.where}' is not in the scene")
            return {"CANCELLED"}
        if ob.name not in context.view_layer.objects:
            say(self, "WARNING", f"'{ob.name}' is hidden from this view layer, so it cannot be selected")
            return {"CANCELLED"}
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        return {"FINISHED"}


class COH2_OT_export(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.export"
    bl_label = "Export to mod"
    bl_description = "Check, then write the model and its unit recipe into the project"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        proj = _project(self, context)
        if proj is None:
            return None
        sel = active_asset(context)
        if sel is not None and sel.coh2_tools.kind != "gun" and not sel.coh2_tools.unit_key.strip():
            if sel.coh2_tools.kind == "building":
                say(self, "ERROR", "Type a building key in the asset box (the game's name for the new building, "
                                   f"e.g. {sel.coh2_tools.asset})")
            else:
                say(self, "ERROR", "Type a unit key in the asset box (the game's name for the new unit, "
                                   f"e.g. {sel.coh2_tools.asset}_mp)")
            return None
        self._tmp = tempfile.TemporaryDirectory(prefix="coh2_")
        coll, path = _exported(context, self, self._tmp.name)
        if coll is None:
            return None
        a = coll.coh2_tools
        self._blend = (proj, a.asset, "" if a.kind == "gun" else a.unit_key, bpy.data.filepath)
        if a.kind == "gun":          # v4: a gun asks only its name; import-art writes guns\<name>.toml
            self._done = f"gun {a.asset} exported to {os.path.basename(proj)}"
            return ["import-art", proj, path, "--asset", a.asset, "--textures", a.workdir, *prefs.game_args(p)]
        self._done = f"{a.asset} exported to {os.path.basename(proj)}"
        # --keep-editor-fields: an existing unit keeps the Mod Editor's name, build menu place and cost (UX audit #10)
        args = ["import-art", proj, path, "--asset", a.asset, "--unit", a.unit_key, "--name", a.unit_name,
                "--textures", a.workdir, "--keep-editor-fields", *prefs.game_args(p)]
        if a.building:
            args += ["--building", a.building, "--slot", str(a.slot)]
        acoll = anims_collection(a.asset) if a.kind == "soldier" else None
        if acoll is not None:          # soldier anims: art\<asset>\<asset>_anims.gltf + the recipe table
            anims = os.path.join(self._tmp.name, a.asset + "_anims.gltf")
            try:
                n = export_soldier_anims(context, acoll, anims)
            except RuntimeError as e:
                say(self, "ERROR", str(e))
                return None
            if n:
                args += ["--anims", anims]
                self._done += f" with {n} soldier animations"
        return args

    def finish(self, context, r):
        if report(self, r):
            return {"CANCELLED"}
        proj, asset, unit, blend = self._blend
        if blend:                    # an unsaved file has no path: the editor then opens the project only
            try:
                blend_index.remember(proj, asset, unit, blend)
            except OSError:
                pass
        say(self, "INFO", self._done)
        return {"FINISHED"}


class COH2_OT_build(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.build"
    bl_label = "Build + open WorldBuilder"
    bl_description = "Build the mod and open WorldBuilder with it (to place buildings on a map)"
    preview: BoolProperty(default=True)
    out_dir: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        proj = _project(self, context)
        if proj is None:
            return None
        args = ["preview" if self.preview else "build", proj, *prefs.game_args(p)]
        if self.out_dir:
            args += ["--out", self.out_dir]
        return args

    def finish(self, context, r):
        if report(self, r):
            return {"CANCELLED"}
        _info(self, r, "Built the mod")
        return {"FINISHED"}


class COH2_OT_play(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.play"
    bl_label = "Test in game"          # same words as the Mod Editor's button (UX audit 2026-10-24)
    bl_description = "Build, start the private server and BattleServer, then the game with the mod"

    def prepare(self, context):
        p = prefs.get(context)
        if prefs.game_missing(self, p):
            return None
        proj = _project(self, context)
        if proj is None:
            return None
        return ["play", proj, *prefs.game_args(p), *prefs.play_args(self, p)]

    def finish(self, context, r):
        if report(self, r):
            return {"CANCELLED"}
        _info(self, r, "Started the game with the mod")
        return {"FINISHED"}


class COH2_OT_open_editor(bpy.types.Operator):
    bl_idname = "coh2.open_editor"
    bl_label = "Open in Mod Editor"
    bl_description = "Open this project in the Mod Editor (browser page) for stats, weapons, sounds and build menus"

    def execute(self, context):
        import subprocess
        from . import engine
        proj = _project(self, context)
        if proj is None:
            return {"CANCELLED"}
        argv = engine.argv_of(prefs.engine_cmd(prefs.get(context))) + ["editor", proj, *prefs.game_args(prefs.get(context))]
        try:
            # no stdin: the frozen engine hangs inheriting one; the editor outlives this button
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            say(self, "ERROR", f"cannot start the Mod Editor ({argv[0]}): {e}")
            return {"CANCELLED"}
        say(self, "INFO", f"The Mod Editor opens {os.path.basename(proj)} in your browser")
        return {"FINISHED"}


CLASSES = (COH2_OT_check, COH2_OT_select, COH2_OT_export, COH2_OT_build, COH2_OT_play, COH2_OT_open_editor)
