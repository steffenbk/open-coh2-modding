"""The engine buttons' shared run logic (M7).
execute(): runs the engine and waits - scripts, background tests and the MCP listener use it.
invoke() (a click in the panel): runs the engine in a thread; Blender keeps drawing and the status bar
shows the engine's last line; the button ends when the engine ends. One engine run at a time."""
import bpy

from . import engine, prefs
from .msgs import LAST, say

BUSY = []          # bl_idname of the engine button that is running; empty when idle


def _outcome(op, ret):
    """The panel's "last result" line for a button that ended without a word of its own."""
    if LAST.get("op") != id(op):
        ok = "FINISHED" in ret
        LAST.clear()
        LAST.update({"button": op.bl_label, "level": "info" if ok else "warning",
                     "msg": f"{op.bl_label}: done" if ok else f"{op.bl_label}: stopped", "op": id(op)})
    return ret


class EngineOp:
    _job = None
    _timer = None
    _tmp = None

    def prepare(self, context):          # -> argv list for the engine, or None after say()ing why not
        raise NotImplementedError

    def finish(self, context, result):   # -> {"FINISHED"} or {"CANCELLED"}
        raise NotImplementedError

    def _cleanup(self):
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def _busy(self):
        if BUSY:
            say(self, "ERROR", "The engine is still working on the last button; wait until it is done")
            return True
        return False

    def execute(self, context):
        if self._busy():
            return {"CANCELLED"}
        try:
            args = self.prepare(context)
            if args is None:
                return {"CANCELLED"}
            BUSY.append(self.bl_idname)
            try:
                r = engine.run(prefs.engine_cmd(prefs.get(context)), args)
            finally:
                BUSY.clear()
            return _outcome(self, self.finish(context, r))
        finally:
            self._cleanup()

    def invoke(self, context, event):
        if self._busy():
            return {"CANCELLED"}
        args = self.prepare(context)
        if args is None:
            self._cleanup()
            return {"CANCELLED"}
        BUSY.append(self.bl_idname)
        LAST.clear()
        LAST.update({"button": self.bl_label, "level": "busy", "msg": f"{self.bl_label}: working...", "op": None})
        self._job = engine.Job(prefs.engine_cmd(prefs.get(context)), args)
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.25, window=context.window)
        wm.modal_handler_add(self)
        context.workspace.status_text_set(f"CoH2 {self.bl_label}: working...")
        _redraw(context)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        try:
            for line in self._job.poll():
                if line.get("msg"):
                    context.workspace.status_text_set(f"CoH2 {self.bl_label}: {line['msg'][:120]}")
            if not self._job.done:
                return {"PASS_THROUGH"}
        except Exception:
            self.cancel(context)
            raise
        self._stop_timer(context)
        BUSY.clear()
        try:
            return _outcome(self, self.finish(context, self._job.result))
        finally:
            self._cleanup()
            _redraw(context)

    def cancel(self, context):
        """Blender drops a running button (File > Open, Revert, add-on disabled): free the engine lock."""
        self._stop_timer(context)
        BUSY.clear()
        self._cleanup()

    def _stop_timer(self, context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        if context.workspace is not None:
            context.workspace.status_text_set(None)


@bpy.app.handlers.persistent
def free_on_load(*_):
    # a file load drops every running modal button; none of them can clear BUSY any more
    BUSY.clear()


def _redraw(context):
    for area in (context.screen.areas if context.screen else []):
        area.tag_redraw()
