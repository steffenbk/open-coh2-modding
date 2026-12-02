"""Packs view of the Mod Editor (editor expansion spec 13): export, import with a choice per clash, dependencies. A mixin
of api.Editor: the work is in coh2mod.packs, this adds the page's lists and the project's folders."""
import os
import re

from .. import packs as engine
from ..errors import RecipeError
from ..stock import game_build
from . import routes

EXPORTS = "exports"
PACKS = "packs"
SHOWN = 200                            # a Downloads folder can hold anything: read at most this many pack files


def _suggest(name, pack_id):
    """A free-looking new name for a clash; the import still checks it."""
    return f"{name}_" + re.sub(r"[^a-z0-9_]", "_", pack_id.lower())


class Packs:
    def _pack_path(self, path):
        """A pack file named by the page: a full path, only ever read."""
        if not isinstance(path, str) or not path.strip():
            raise RecipeError("give a pack file")
        path = path.strip().strip('"')
        if not os.path.isabs(path):
            raise RecipeError(f"{path}: give the full path of the pack file")
        if not path.lower().endswith(engine.EXT):
            raise RecipeError(f"{os.path.basename(path)} is not a pack: a pack file ends in {engine.EXT}")
        if not os.path.isfile(path):
            raise RecipeError(f"{path} is not there")
        return path

    def _pack_folders(self):
        """[(where it is, folder)]: the project's own, the exports of the projects beside it, Downloads."""
        own = self.project_dir
        out = [("This project", os.path.join(own, PACKS)), ("This project", os.path.join(own, EXPORTS))]
        parent = os.path.dirname(own)
        try:
            names = sorted(os.listdir(parent), key=str.lower)
        except OSError:
            names = []
        for name in names:
            d = os.path.join(parent, name)
            if os.path.normcase(d) != os.path.normcase(own) and os.path.isfile(os.path.join(d, "mod.toml")):
                out.append((name, os.path.join(d, EXPORTS)))
        out.append(("Downloads", os.path.join(os.path.expanduser("~"), "Downloads")))
        return out

    def _pack_files(self, deps, build):
        out, seen = [], set()
        for where, folder in self._pack_folders():
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                path = os.path.join(folder, name)
                if not name.lower().endswith(engine.EXT) or os.path.normcase(path) in seen or not os.path.isfile(path):
                    continue
                seen.add(os.path.normcase(path))
                st = os.stat(path)
                row = {"path": path, "file": name, "where": where, "size": st.st_size, "time": st.st_mtime}
                try:
                    m = engine.read_manifest(path)
                    row.update(id=m["id"], version=m["version"], objects=len(m["objects"]),
                               mod=m.get("mod", {}).get("name", ""), refuse=engine.refusal(m, build),
                               dependency=m["id"] in deps)
                except RecipeError as e:
                    row["error"] = str(e)
                out.append(row)
                if len(out) >= SHOWN:
                    break
        out.sort(key=lambda r: -r["time"])
        return out

    @routes.get("packs")
    def packs(self):
        proj = self._proj()
        build = game_build(self.game)
        objs = engine.read_objects(self.project_dir)
        rows = []
        for o in objs:
            brings = [x.id for x in engine.closure(objs, [o.id]) if x.id != o.id]
            rows.append({"id": o.id, "kind": o.kind, "key": o.key, "title": o.title, "file": o.file,
                         "override": o.override, "brings": brings})
        deps = [{"id": d.id, "version": d.version, "file": os.path.basename(d.pack),
                 "mod": d.manifest.get("mod", {}).get("name", ""),
                 "objects": [{"id": x["id"], "kind": x["kind"], "key": x["key"], "title": x.get("title", "")}
                             for x in d.manifest["objects"]]} for d in proj.depends]
        return {"objects": rows, "deps": deps, "files": self._pack_files({d.id for d in proj.depends}, build),
                "id": proj.id, "version": proj.version, "build": build, "exports": EXPORTS}

    @routes.get("pack_preview", ("path", ""), ("dep", ""))
    def pack_preview(self, path="", dep=""):
        """What an import of a pack file would do; dep = the same for copying a dependency into the project."""
        if dep:
            d = self._dep(dep)
            path, ignore = d.pack, d.id
        else:
            path, ignore = self._pack_path(path), None
        out = engine.preview(self.project_dir, path, game_build(self.game), ignore_dep=ignore)
        for c in out["clashes"]:
            if c["can_rename"]:
                c["suggest"] = _suggest(c["name"], out["id"])
        out["path"] = path
        return out

    def _dep(self, pack_id):
        for d in self._proj().depends:
            if d.id == pack_id:
                return d
        raise RecipeError(f"pack {pack_id} is not a dependency of this project")

    @routes.post("pack_export", ("picked", None), ("id", ""), ("version", ""), lambda b: bool(b.get("overwrite")),
                 record=False)
    def pack_export(self, picked=None, pack_id="", version="", overwrite=False):
        """picked None = the whole project. A file that is there already is an answer for the page to ask about, not an
        error."""
        proj = self._proj()
        pack_id, version = (pack_id or proj.id).strip(), (version or proj.version).strip()
        for what, v, pat in (("id", pack_id, engine.PACK_ID), ("version", version, engine.VERSION_TEXT)):
            if not pat.fullmatch(v):                       # before the name below is built from them
                raise RecipeError(f"pack {what} '{v}': use letters, digits, '.', _ and - only")
        out = os.path.join(self.project_dir, EXPORTS, engine.default_name(pack_id, version))
        if os.path.exists(out) and not overwrite:
            return {"exists": True, "path": out}
        m = engine.export(self.project_dir, out, game_build(self.game), picked=picked, pack_id=pack_id, version=version,
                          overwrite=overwrite)
        return {"path": out, "file": os.path.basename(out), "size": os.path.getsize(out), "id": m["id"],
                "version": m["version"], "objects": [o["id"] for o in m["objects"]], "depends": m["depends"]}

    @routes.post("pack_import", "path", ("skip", ()), ("replace", ()), ("renames", None), ("files", None),
                 record=lambda b: "Pack brought in: " + os.path.basename(b["path"]))
    def pack_import(self, path, skip=(), replace=(), renames=None, files=None):
        return engine.import_pack(self.project_dir, self._pack_path(path), game_build(self.game), skip=skip,
                                  replace=replace, renames=renames, files_choice=files, stock_names=self.bps.by_name)

    @routes.post("pack_add_dep", "path", record=lambda b: "Dependency added: " + os.path.basename(b["path"]))
    def pack_add_dep(self, path):
        m = engine.add_dependency(self.project_dir, self._pack_path(path), game_build(self.game))
        return {"id": m["id"], "version": m["version"], "objects": len(m["objects"])}

    @routes.post("pack_remove_dep", "id", record="Dependency removed: {id}")
    def pack_remove_dep(self, pack_id):
        engine.remove_dependency(self.project_dir, pack_id)
        return {"id": pack_id}

    @routes.post("pack_merge_dep", "id", ("skip", ()), ("replace", ()), ("renames", None), ("files", None),
                 record="Dependency copied into the project: {id}")
    def pack_merge_dep(self, pack_id, skip=(), replace=(), renames=None, files=None):
        return engine.merge_dependency(self.project_dir, pack_id, game_build(self.game), skip=skip, replace=replace,
                                       renames=renames, files_choice=files, stock_names=self.bps.by_name)
