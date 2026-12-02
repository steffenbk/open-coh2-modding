import os

import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty

from .msgs import say

ADDON = __package__


def default_engine():
    env = os.environ.get("COH2MOD_ENGINE")
    if env:
        return env
    return '"' + os.path.join(os.path.dirname(__file__), "engine", "coh2mod.exe") + '"'   # zip, plan A3


def _listener_toggle(self, context):
    from . import listener
    if self.listener:
        try:
            listener.start(self.listener_port)
            self.listener_error = ""
        except (OSError, RuntimeError) as e:
            self.listener_error = f"could not start: {e}"
    else:
        listener.stop()
        self.listener_error = ""


class Coh2Prefs(bpy.types.AddonPreferences):
    bl_idname = ADDON
    game_dir: StringProperty(name="Company of Heroes 2 folder", subtype="DIR_PATH")
    projects_dir: StringProperty(name="Mod projects folder", subtype="DIR_PATH")
    server_dir: StringProperty(name="Private server folder", subtype="DIR_PATH",
                               description="ageLANServer folder (has server.exe). Empty: the folder the engine stored last")
    battleserver_dir: StringProperty(name="BattleServer folder", subtype="DIR_PATH",
                                     description="Folder with BattleServer.exe. Empty: the folder the engine stored last")
    engine: StringProperty(name="Engine command", default="",
                           description="Leave empty to use the engine that ships with the add-on")
    # on by default (UX audit #13): the Mod Editor's "Open in Blender" needs it, else it starts a second Blender
    listener: BoolProperty(name="Link with Mod Editor", default=True, update=_listener_toggle,
                           description="Lets the Mod Editor show your project here (Open in Blender) and lets Claude's "
                                       "coh2-blender tools press this panel's buttons. This computer only (127.0.0.1)")
    listener_port: IntProperty(name="Port", default=9877, min=1024, max=65535)
    listener_error: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    show_advanced: BoolProperty(name="Advanced", default=False, options={"SKIP_SAVE"})

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "game_dir")
        col.prop(self, "projects_dir")
        col.prop(self, "server_dir")
        col.prop(self, "battleserver_dir")
        col.prop(self, "listener")
        # engine command + port: only for development setups (UX audit #27)
        col.prop(self, "show_advanced", icon="TRIA_DOWN" if self.show_advanced else "TRIA_RIGHT", emboss=False)
        if self.show_advanced:
            box = col.box()
            box.prop(self, "engine")
            box.prop(self, "listener_port")
        from . import listener
        if self.listener_error:
            col.label(text=f"Listener {self.listener_error}", icon="ERROR")
        elif listener.running():
            col.label(text=f"Listener running on 127.0.0.1:{self.listener_port}", icon="LINKED")


def get(context=None):
    return (context or bpy.context).preferences.addons[ADDON].preferences


def engine_cmd(p):
    return p.engine.strip() or default_engine()


def game_missing(op, p):
    """True (and an error report) when the game folder is not set: said before the engine runs."""
    if p.game_dir.strip():
        return False
    say(op, "ERROR", "Set the Company of Heroes 2 folder in the add-on preferences")
    return True


def game_args(p):
    return ["--game", bpy.path.abspath(p.game_dir).rstrip("\\/")] if p.game_dir else []


def _folder(v):
    return bpy.path.abspath(v).rstrip("\\/")


def play_args(op, p):
    """--server/--battleserver for the folders set here. An empty one is left out: the engine then uses the
    folder it stored in coh2mod.ini [play] (from an earlier Play or coh2mod play), or says it is not set."""
    out = []
    if p.server_dir.strip():
        out += ["--server", _folder(p.server_dir)]
    if p.battleserver_dir.strip():
        out += ["--battleserver", _folder(p.battleserver_dir)]
    return out
