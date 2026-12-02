"""History view of the Mod Editor (editor expansion spec 14): undo, redo, a list of steps, named snapshots. A mixin of
api.Editor: the work is in coh2mod.history. server.py calls _history_before / _history_after around every route that writes
recipes. A failure of the history itself never stops the save it records."""
from .. import history as engine
from . import routes


class History:
    def _hist(self):
        return engine.History(self.project_dir)

    def _history_before(self):
        try:
            self._hist().before()
        except OSError:
            pass

    def _history_after(self, label):
        try:
            self._hist().record(label)
        except OSError:
            pass

    @routes.get("history")
    def history(self):
        return self._hist().listing()

    @routes.get("history_state")
    def history_state(self):
        out = self._hist().listing()
        return {"undo": out["undo"], "redo": out["redo"], "outside": out["outside"]}

    @routes.get("history_diff", ("step", None), ("snapshot", None))
    def history_diff(self, step=None, snapshot=None):
        h = self._hist()
        return {"files": h.step_diff(int(step)) if step not in (None, "") else h.snapshot_diff(snapshot)}

    @routes.post("history_undo", record=False)
    def history_undo(self):
        return self._hist().undo()

    @routes.post("history_redo", record=False)
    def history_redo(self):
        return self._hist().redo()

    @routes.post("history_restore", "step", record=False)
    def history_restore(self, step):
        return self._hist().restore(int(step))

    @routes.post("history_snapshot", ("name", ""), record=False)
    def history_snapshot(self, name):
        return self._hist().take_snapshot(name)

    @routes.post("history_snapshot_restore", "name", record=False)
    def history_snapshot_restore(self, name):
        return self._hist().restore_snapshot(name)

    @routes.post("history_snapshot_delete", "name", record=False)
    def history_snapshot_delete(self, name):
        return self._hist().delete_snapshot(name)
