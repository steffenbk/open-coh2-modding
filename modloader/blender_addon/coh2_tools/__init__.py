"""CoH2 Tools: start from a stock Company of Heroes 2 unit, edit it, export it into a mod, build,
preview and play (spec docs/superpowers/specs/2026-10-04-coh2-blender-addon-design.md)."""
bl_info = {
    "name": "CoH2 Tools",
    "author": "CoH2 Mod Loader",
    "version": (0, 10, 28),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > CoH2",
    "description": "Make Company of Heroes 2 unit mods from stock units",
    "category": "Import-Export",
}

import bpy  # noqa: E402

from . import listener, ops_anim, ops_export, ops_project, ops_stock, panel, prefs, props, runner  # noqa: E402

MODULES = (ops_project, ops_stock, ops_export, ops_anim, panel)


def register():
    bpy.utils.register_class(prefs.Coh2Prefs)
    props.register()
    for m in MODULES:
        for c in m.CLASSES:
            bpy.utils.register_class(c)
    bpy.app.handlers.load_pre.append(runner.free_on_load)
    if not bpy.app.background:
        bpy.app.timers.register(listener.autostart, first_interval=1.0)


def unregister():
    if bpy.app.timers.is_registered(listener.autostart):
        bpy.app.timers.unregister(listener.autostart)
    listener.stop()
    if runner.free_on_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(runner.free_on_load)
    runner.BUSY.clear()
    for m in reversed(MODULES):
        for c in reversed(m.CLASSES):
            bpy.utils.unregister_class(c)
    props.unregister()
    bpy.utils.unregister_class(prefs.Coh2Prefs)
