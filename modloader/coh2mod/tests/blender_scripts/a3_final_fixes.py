"""Inside background Blender: A3 final review fixes.
I1: a clicked engine button that Blender drops mid-run (File > Open, add-on disabled, an error in modal)
must not leave runner.BUSY set. I3: listener commands are queued by the socket thread and run by one
main-thread timer; the socket thread makes no bpy calls."""
import os
import sys
import tempfile
from types import SimpleNamespace

import addon_utils
import bpy

addons, game, projects = sys.argv[sys.argv.index("--") + 1:][:3]
sys.path.insert(0, addons)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
from coh2_tools import listener, runner  # noqa: E402


class Op(runner.EngineOp):
    bl_idname, bl_label = "coh2.fake", "Fake"


removed = []
ctx = SimpleNamespace(window_manager=SimpleNamespace(event_timer_remove=removed.append),
                      workspace=SimpleNamespace(status_text_set=lambda s: None), screen=None)

# I1 a: Blender calls cancel() when it drops a running modal button
op = Op()
op._timer, op._tmp = "T", tempfile.TemporaryDirectory()
tmp = op._tmp.name
runner.BUSY.append(Op.bl_idname)
op.cancel(ctx)
assert not runner.BUSY and removed == ["T"] and not os.path.isdir(tmp) and op._timer is None

# I1 b: an error inside modal() still clears BUSY


class BadJob:
    def poll(self):
        raise ValueError("boom")


op = Op()
op._timer, op._job = "T2", BadJob()
runner.BUSY.append(Op.bl_idname)
try:
    op.modal(ctx, SimpleNamespace(type="TIMER"))
    raise AssertionError("the error must reach Blender")
except ValueError:
    pass
assert not runner.BUSY and removed[-1] == "T2"

# I3: the socket thread only queues; the main-thread pump runs the command and replies once
replies = []
listener._submit({"cmd": "status", "params": {}}, replies.append)
assert replies == []
assert listener._pump() == listener.PUMP_EVERY and len(replies) == 1 and replies[0]["ok"] is True
assert listener._pump() == listener.PUMP_EVERY and len(replies) == 1

# I3: stop() answers commands still waiting, so no socket thread waits for ever
listener._submit({"cmd": "status", "params": {}}, replies.append)
listener.stop()
assert len(replies) == 2 and replies[1]["ok"] is False and "stopped" in replies[1]["error"]

# I1 c: disabling the add-on clears BUSY
runner.BUSY.append(Op.bl_idname)
addon_utils.disable("coh2_tools", default_set=True)
assert not runner.BUSY
addon_utils.enable("coh2_tools", default_set=True, handle_error=lambda e: (_ for _ in ()).throw(e))
runner = sys.modules["coh2_tools.runner"]           # enable may have loaded the add-on again

# I1 d: opening a file clears BUSY
runner.BUSY.append(Op.bl_idname)
bpy.ops.wm.read_homefile(use_empty=True)
assert not runner.BUSY, runner.BUSY
print("COH2-DONE")
