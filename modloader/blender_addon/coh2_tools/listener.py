"""MCP listener (spec section 4): the panel's buttons over 127.0.0.1 for Claude, through the coh2-blender
MCP server. Off by default (add-on preferences). No command runs arbitrary code: Claude presses the same
buttons and reads the same Check list as a modder. Commands run on Blender's main thread (a timer)."""
import os
import queue
import tempfile
import traceback

import bpy

from . import blend_index, listener_net, msgs, my_defaults, ops_stock, prefs, runner
from .ops_export import active_asset

PORT = 9877
ASSET_FIELDS = {"unit_key": str, "unit_name": str, "building": str, "slot": int}   # costs: Mod Editor
_server = None


def _asset(name):
    coll = bpy.data.collections.get(name) if name else None
    if coll is None or not coll.coh2_tools.is_asset:
        raise ValueError(f"no CoH2 asset named '{name}' in this file" if name else "name the asset (its collection)")
    return coll


def _activate(context, coll):
    """Make the asset the active collection, as a modder clicking it would."""
    def find(lc):
        if lc.collection == coll:
            return lc
        for ch in lc.children:
            hit = find(ch)
            if hit:
                return hit
        return None
    lc = find(context.view_layer.layer_collection)
    if lc is None:
        raise ValueError(f"'{coll.name}' is not in this view layer")
    context.view_layer.active_layer_collection = lc


def _button(op, **kw):
    """Press a panel button; return its messages. A refused button raises ValueError with its errors."""
    msgs.MESSAGES.clear()
    try:
        res = op(**kw)
    except RuntimeError:
        res = {"CANCELLED"}
    words = list(msgs.MESSAGES)
    if "FINISHED" not in res:
        raise ValueError("; ".join(m["msg"] for m in words if m["level"] == "error") or "the button was refused")
    return words


def _issues(coll):
    return [{"level": i.level, "msg": i.msg, "where": i.where} for i in coll.coh2_tools.issues]


def status(context):
    p, s = prefs.get(context), context.scene.coh2_tools
    return {"blender": bpy.app.version_string, "file": bpy.data.filepath or None, "game_dir": p.game_dir,
            "projects_dir": p.projects_dir, "project": s.project, "stock_list": len(s.squads),
            "busy": bool(runner.BUSY)}


def scene(context):
    out = []
    for c in bpy.data.collections:
        if not c.coh2_tools.is_asset:
            continue
        a = c.coh2_tools
        meshes = [o for o in c.all_objects if o.type == "MESH"]
        out.append({"asset": c.name, "model": a.asset, "kind": a.kind,
                    **{k: getattr(a, k) for k in ASSET_FIELDS},
                    "objects": len(meshes), "vertices": sum(len(o.data.vertices) for o in meshes),
                    "issues": _issues(c)})
    act = active_asset(context)
    return {"assets": out, "active": act.name if act else None, "project": context.scene.coh2_tools.project}


def set_fields(context, project=None, asset=None, **fields):
    if project is not None:
        context.scene.coh2_tools.project = str(project)
    if fields:
        a = _asset(asset).coh2_tools
        for k, v in fields.items():
            if k not in ASSET_FIELDS:
                raise ValueError(f"'{k}' is not in the asset box (fields: {', '.join(ASSET_FIELDS)})")
            setattr(a, k, ASSET_FIELDS[k](v))
    return scene(context)


def focus(context, project_dir, asset=""):
    """The Mod Editor's "Open in Blender": pick the project (a folder of the mod projects folder) and make the
    asset active when this file has it. An asset not in this file is only noted."""
    root = bpy.path.abspath(prefs.get(context).projects_dir)
    d = os.path.abspath(project_dir)
    if not root or os.path.normcase(os.path.dirname(d)) != os.path.normcase(os.path.abspath(root)):
        raise ValueError(f"{d} is not in the add-on's mod projects folder ({root or 'not set'}): "
                         "set that folder in the add-on preferences")
    context.scene.coh2_tools.project = os.path.basename(d)
    shown = None
    coll = bpy.data.collections.get(asset) if asset else None
    if coll is not None and coll.coh2_tools.is_asset:
        _activate(context, coll)
        shown = coll.name
    return {"project": os.path.basename(d), "asset": shown}


def load_catalog(context, search=""):
    words = _button(bpy.ops.coh2.load_catalog)
    t = search.lower()
    rows = [{"squad": q.squad, "label": q.label, "kind": q.kind} for q in context.scene.coh2_tools.squads
            if not t or t in q.label.lower() or t in q.squad.lower()]
    return {"count": len(rows), "rows": rows[:100], "messages": words}


def start_from_stock(context, squad, asset_name=""):
    s = context.scene.coh2_tools
    if not s.squads or not ops_stock.CATALOG:
        _button(bpy.ops.coh2.load_catalog)
    names = [q.squad for q in s.squads]
    if squad not in names:
        raise ValueError(f"'{squad}' is not in the stock list (load_catalog with a search finds the name)")
    s.squad_index, s.asset_name = names.index(squad), asset_name
    return {"messages": _button(bpy.ops.coh2.start_from_stock), **scene(context)}


def check(context, asset):
    _activate(context, _asset(asset))
    words = _button(bpy.ops.coh2.check)
    return {"messages": words, "issues": _issues(_asset(asset))}


def export(context, asset):
    _activate(context, _asset(asset))
    return {"messages": _button(bpy.ops.coh2.export)}


def build(context, preview=True, out_dir=""):
    # out_dir: tests only (build somewhere else than the game's mods folder), like the CLI's --out
    return {"messages": _button(bpy.ops.coh2.build, preview=bool(preview), out_dir=str(out_dir))}


def play(context):
    return {"messages": _button(bpy.ops.coh2.play)}


def screenshot(context, max_size=1000):
    """The 3D viewport drawn offscreen (a window grab is black when Blender is not in front)."""
    win = next((w for w in context.window_manager.windows
                if any(a.type == "VIEW_3D" for a in w.screen.areas)), None)
    if win is None or bpy.app.background:      # blender -b still lists a window, but cannot draw
        raise ValueError("no Blender window with a 3D viewport")
    import gpu                 # after the window check: importing gpu fails in blender -b
    import numpy as np
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    space = area.spaces.active
    scale = min(1.0, max_size / max(region.width, region.height))
    w, h = max(1, int(region.width * scale)), max(1, int(region.height * scale))
    off = gpu.types.GPUOffScreen(w, h)
    try:
        off.draw_view3d(win.scene, win.view_layer, space, region, space.region_3d.view_matrix,
                        space.region_3d.window_matrix, do_color_management=True)
        buf = off.texture_color.read()
    finally:
        off.free()
    buf.dimensions = w * h * 4
    px = np.asarray(buf, dtype=np.float32) / 255.0
    path = os.path.join(tempfile.gettempdir(), "coh2view_listener.png")   # not coh2_*: runner_checks counts those
    img = bpy.data.images.new("coh2_listener_view", w, h, alpha=True)
    try:
        img.pixels.foreach_set(px.ravel())
        img.filepath_raw, img.file_format = path, "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    return {"path": path, "width": w, "height": h}


COMMANDS = {"status": status, "scene": scene, "set_fields": set_fields, "focus": focus, "load_catalog": load_catalog,
            "start_from_stock": start_from_stock, "check": check, "export": export, "build": build,
            "play": play, "screenshot": screenshot}


def dispatch(req):
    fn = COMMANDS.get(req.get("cmd"))
    if fn is None:
        return {"ok": False, "error": f"unknown command '{req.get('cmd')}' (known: {', '.join(COMMANDS)})"}
    params = req.get("params") or {}
    if not isinstance(params, dict):
        return {"ok": False, "error": "params must be an object"}
    try:
        return {"ok": True, "result": fn(bpy.context, **params)}
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        traceback.print_exc()
        return {"ok": False, "error": f"the add-on hit an unexpected problem ({type(e).__name__}: {e}); "
                                      "see the Blender system console"}


PUMP_EVERY = 0.1
_queue = queue.Queue()


def _submit(req, reply):
    # socket thread: no bpy call here; _pump runs the command on the main thread
    _queue.put((req, reply))


def _pump():
    """Main-thread timer (registered by start): runs the queued commands, each replied to exactly once."""
    while True:
        try:
            req, reply = _queue.get_nowait()
        except queue.Empty:
            return PUMP_EVERY
        try:
            reply(dispatch(req))
        except Exception as e:
            reply({"ok": False, "error": str(e)})


def start(port=PORT):
    global _server
    if bpy.app.background:
        raise RuntimeError("the listener needs Blender with a window (not blender -b): commands run on its timers")
    stop()
    srv = listener_net.Server(port, _submit)
    srv.start()
    _server = srv
    bpy.app.timers.register(_pump, first_interval=PUMP_EVERY, persistent=True)


def stop():
    global _server
    if bpy.app.timers.is_registered(_pump):
        bpy.app.timers.unregister(_pump)
    if _server is not None:
        _server.stop()
        _server = None
    while True:                          # nobody runs these now: answer them so no connection waits for ever
        try:
            _req, reply = _queue.get_nowait()
        except queue.Empty:
            break
        reply({"ok": False, "error": "the listener was stopped"})


def running():
    return _server is not None and _server.running


def from_editor(argv=None):
    """Blender started by the Mod Editor's "Open in Blender" (blend_index.from_argv): show its project and asset.
    A problem goes to the system console only; Blender itself starts normally."""
    import sys
    proj, asset = blend_index.from_argv(sys.argv if argv is None else argv)
    if not proj:
        return None
    try:
        return focus(bpy.context, proj, asset or "")
    except (ValueError, RuntimeError) as e:
        print(f"CoH2 Tools: Open in Blender: {e}")
        return None


def autostart():
    """Timer at add-on start: the checkbox is saved with the preferences, so a ticked listener comes back.
    my_defaults first: a personal blender_prefs.ini fills empty fields and may tick it (user 2026-10-09)."""
    try:
        p = prefs.get()
        my_defaults.apply(p)
        from_editor()
        if p.listener and not running() and not bpy.app.background:      # test Blenders never take the port
            start(p.listener_port)
            p.listener_error = ""
    except (OSError, RuntimeError, KeyError) as e:
        try:
            prefs.get().listener_error = f"could not start: {e}"
        except KeyError:
            pass
    return None
