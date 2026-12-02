import os

import bpy

from . import prefs
from .msgs import say
from .runner import EngineOp


def report(op, result):
    """Engine warnings/errors into Blender's report bar. True = the command failed."""
    for w in result.warnings:
        say(op, "WARNING", w["msg"] + (f" [{w['where']}]" if w.get("where") else ""))
    for e in result.errors:
        say(op, "ERROR", e["msg"] + (f" [{e['where']}]" if e.get("where") else ""))
    return result.code != 0


def project_dir(context):
    p, s = prefs.get(context), context.scene.coh2_tools
    if not p.projects_dir or not s.project:
        raise RuntimeError("Pick a project first (Project box)")
    d = os.path.join(bpy.path.abspath(p.projects_dir), s.project)
    if not os.path.isfile(os.path.join(d, "mod.toml")):
        raise RuntimeError(f"{d} is not a mod project (no mod.toml)")
    return d


_ITEMS = []          # Blender needs Python to keep the enum item strings alive
NONE = "__none__"    # the one item when the folder has no project


def project_items(self, context):
    """Folders of the mod projects folder that hold a mod.toml, as enum items for the picker."""
    root = bpy.path.abspath(prefs.get(context).projects_dir)
    try:
        names = sorted((n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "mod.toml"))),
                       key=str.lower)
    except OSError:
        names = []
    _ITEMS[:] = [(n, n, os.path.join(root, n)) for n in names] or [(NONE, "(no projects yet)", "Make one with New mod")]
    return _ITEMS


class COH2_OT_pick_project(bpy.types.Operator):
    bl_idname = "coh2.pick_project"
    bl_label = "Pick project"
    bl_description = "Pick one of the mod projects in the mod projects folder"
    bl_property = "project"

    project: bpy.props.EnumProperty(name="Project", items=project_items)

    def execute(self, context):
        if self.project == NONE:
            say(self, "ERROR", "No mod projects yet: type a mod id and press New mod")
            return {"CANCELLED"}
        context.scene.coh2_tools.project = self.project
        return {"FINISHED"}


class COH2_OT_new_project(EngineOp, bpy.types.Operator):
    bl_idname = "coh2.new_project"
    bl_label = "New mod"
    bl_description = "Make an empty mod project in the mod projects folder"

    def prepare(self, context):
        p, s = prefs.get(context), context.scene.coh2_tools
        if not p.projects_dir:
            say(self, "ERROR", "Set the mod projects folder in the add-on preferences")
            return None
        self._id = s.new_id.strip()
        if not self._id:
            say(self, "ERROR", "Type a mod id first")
            return None
        return ["new", os.path.join(bpy.path.abspath(p.projects_dir), self._id), self._id]

    def finish(self, context, result):
        if report(self, result):
            return {"CANCELLED"}
        context.scene.coh2_tools.project = self._id
        context.scene.coh2_tools.new_id = ""       # left filled it read like a second project field
        say(self, "INFO", f"New mod {self._id} made and picked")
        return {"FINISHED"}


CLASSES = (COH2_OT_pick_project, COH2_OT_new_project)
