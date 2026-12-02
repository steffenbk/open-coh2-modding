"""Project history (editor expansion spec 14): undo / redo and named snapshots of a project's recipe text. A step is the
text of mod.toml + every recipe .toml at one moment, kept by content in .coh2editor\\history (a dot folder: the recipe walk,
the editor's file state and packs skip it). mod.lock stays out on purpose: an object that comes back keeps its old ids, and
ids of objects that are gone do no harm. Models, textures and sounds stay out too: they are big and Blender keeps its own."""
import difflib
import hashlib
import json
import os
import time

from . import project as projectmod
from .errors import RecipeError

FOLDER = os.path.join(".coh2editor", "history")
INDEX = "index.json"
KEEP = 200                     # steps kept; snapshots are never dropped
FIRST = "Project as it was"
OUTSIDE = "Changes outside the editor"
MAX_NAME = 60


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _scan(root):
    """{relative path with forward slashes: bytes} of what history keeps."""
    paths = [os.path.join(root, "mod.toml")] + projectmod._recipe_files(root)
    out = {}
    for p in paths:
        with open(p, "rb") as f:
            out[os.path.relpath(p, root).replace("\\", "/")] = f.read()
    return out


class History:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.dir = os.path.join(self.root, FOLDER)
        self.data = self._load()

    def _load(self):
        try:
            with open(os.path.join(self.dir, INDEX), encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d["steps"], list) and isinstance(d["at"], int) and isinstance(d["snapshots"], list) \
                    and isinstance(d["next"], int) and (not d["steps"] or 0 <= d["at"] < len(d["steps"])):
                return d
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return {"steps": [], "at": -1, "next": 1, "snapshots": []}     # none yet, or damaged: start again

    def _save(self):
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, INDEX)
        with open(path + ".tmp", "w", encoding="utf-8", newline="") as f:
            json.dump(self.data, f, indent=0)
        os.replace(path + ".tmp", path)

    def _object(self, sha):
        return os.path.join(self.dir, "objects", sha)

    def _store(self, state):
        """{path: bytes} -> {path: sha}, each content written once."""
        out = {}
        os.makedirs(os.path.join(self.dir, "objects"), exist_ok=True)
        for rel, data in state.items():
            sha = _sha(data)
            path = self._object(sha)
            if not os.path.exists(path):
                with open(path + ".tmp", "wb") as f:
                    f.write(data)
                os.replace(path + ".tmp", path)
            out[rel] = sha
        return out

    def _text(self, sha):
        if sha is None:
            return b""
        with open(self._object(sha), "rb") as f:
            return f.read()

    def _sweep(self):
        """Delete the contents no step or snapshot names any more."""
        used = {s for t in self.data["steps"] + self.data["snapshots"] for s in t["files"].values()}
        folder = os.path.join(self.dir, "objects")
        for name in os.listdir(folder) if os.path.isdir(folder) else ():
            if name not in used:
                os.remove(os.path.join(folder, name))

    def _here(self):
        return self.data["steps"][self.data["at"]] if self.data["steps"] else None

    def _now_shas(self):
        return {rel: _sha(data) for rel, data in _scan(self.root).items()}

    def record(self, label):
        """A new step when the files differ from the current step (redo steps go away then). True when one was added."""
        state = _scan(self.root)
        here = self._here()
        if here is not None and here["files"] == {rel: _sha(d) for rel, d in state.items()}:
            return False
        d = self.data
        cut = len(d["steps"]) - d["at"] - 1
        del d["steps"][d["at"] + 1:]
        d["steps"].append({"id": d["next"], "time": time.strftime("%Y-%m-%d %H:%M:%S"), "label": str(label),
                           "files": self._store(state)})
        d["next"] += 1
        over = len(d["steps"]) - KEEP
        if over > 0:
            del d["steps"][:over]
        d["at"] = len(d["steps"]) - 1
        self._save()
        if cut > 0 or over > 0:
            self._sweep()
        return True

    def before(self):
        """Call before a change: keeps what is on disk now, so hand edits and Blender exports can be gone back to."""
        return self.record(FIRST if not self.data["steps"] else OUTSIDE)

    def _apply(self, files):
        """Make the kept files equal to a step's. A state that does not load any more (an art file it names is gone) is
        refused and everything is put back, so undo cannot leave the editor unable to open the project."""
        old = _scan(self.root)
        new = {rel: self._text(sha) for rel, sha in files.items()}

        def put(state, drop):
            for rel in drop:
                os.remove(os.path.join(self.root, *rel.split("/")))
            for rel, data in state.items():
                path = os.path.join(self.root, *rel.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(data)
        put({r: x for r, x in new.items() if old.get(r) != x}, [r for r in old if r not in new])
        try:
            projectmod.load(self.root)
        except Exception:
            put({r: x for r, x in old.items() if new.get(r) != x}, [r for r in new if r not in old])
            raise

    def _go(self, index):
        self._apply(self.data["steps"][index]["files"])
        self.data["at"] = index
        self._save()
        return self.data["steps"][index]

    def undo(self):
        self.before()
        if self.data["at"] <= 0:
            raise RecipeError("nothing to undo")
        gone = self._here()["label"]
        self._go(self.data["at"] - 1)
        return {"undone": gone}

    def redo(self):
        self.before()
        if self.data["at"] >= len(self.data["steps"]) - 1:
            raise RecipeError("nothing to redo")
        return {"redone": self._go(self.data["at"] + 1)["label"]}

    def _step(self, step_id):
        for s in self.data["steps"]:
            if s["id"] == step_id:
                return s
        raise RecipeError("that step is no longer in the history")

    def _snapshot(self, name):
        for s in self.data["snapshots"]:
            if s["name"] == name:
                return s
        raise RecipeError(f"no snapshot '{name}'")

    def restore(self, step_id):
        """Back to an older step as a new step: nothing between is lost, one undo returns."""
        self.before()
        s = self._step(step_id)
        self._apply(s["files"])
        self.record(f"Back to: {s['label']}")
        return {"restored": s["label"]}

    def take_snapshot(self, name):
        name = str(name or "").strip()
        if not name or len(name) > MAX_NAME:
            raise RecipeError(f"give the snapshot a name of 1 to {MAX_NAME} letters")
        if any(s["name"] == name for s in self.data["snapshots"]):
            raise RecipeError(f"there is already a snapshot '{name}'")
        self.before()
        self.data["snapshots"].append({"name": name, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                                       "files": dict(self._here()["files"])})
        self._save()
        return {"name": name}

    def restore_snapshot(self, name):
        s = self._snapshot(name)
        self.before()
        self._apply(s["files"])
        self.record(f"Back to snapshot: {name}")
        return {"restored": name}

    def delete_snapshot(self, name):
        self.data["snapshots"].remove(self._snapshot(name))
        self._save()
        self._sweep()
        return {"name": name}

    def listing(self):
        d = self.data
        steps = d["steps"]
        rows = []
        for i, s in enumerate(steps):
            prev = steps[i - 1]["files"] if i else {}
            rows.append({"id": s["id"], "time": s["time"], "label": s["label"], "here": i == d["at"],
                         "files": sorted(self._changed(prev, s["files"])) if i else []})
        here = self._here()
        now = self._now_shas()
        return {"steps": rows[::-1],
                "snapshots": [{"name": s["name"], "time": s["time"],
                               "same": s["files"] == now} for s in d["snapshots"][::-1]],
                "undo": steps[d["at"]]["label"] if d["at"] > 0 else "",
                "redo": steps[d["at"] + 1]["label"] if 0 <= d["at"] < len(steps) - 1 else "",
                "outside": bool(here and here["files"] != now), "keep": KEEP}

    @staticmethod
    def _changed(a, b):
        return {r for r in set(a) | set(b) if a.get(r) != b.get(r)}

    def _diff(self, a, b):
        out = []
        for rel in sorted(self._changed(a, b)):
            old, new = [self._text(x.get(rel)).decode("utf-8", "replace").splitlines() for x in (a, b)]
            state = "added" if rel not in a else "removed" if rel not in b else "changed"
            out.append({"file": rel, "state": state, "lines": list(difflib.unified_diff(old, new, lineterm="", n=2))[2:]})
        return out

    def step_diff(self, step_id):
        """What that step changed, from the step before it."""
        steps = self.data["steps"]
        s = self._step(step_id)
        i = steps.index(s)
        return self._diff(steps[i - 1]["files"] if i else s["files"], s["files"])

    def snapshot_diff(self, name):
        """What would change going from this moment back to the snapshot."""
        self.before()
        return self._diff(self._here()["files"], self._snapshot(name)["files"])
