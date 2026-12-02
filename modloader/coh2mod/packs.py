"""Content packs (editor expansion spec 5.4, 13): a .coh2pack is a zip laid out like a project (recipe .toml files and
their source files at their project paths) + manifest.json. Export = whole project or picked objects with what they
need. Import = a preview that lists every clash, then a copy where each clash has an explicit choice. Dependency = a pack
named in mod.toml that every load reads from its unpacked copy in .packs\\ (the loader runs one mod per launch, so it can
only be a build-time merge); those objects stay read-only."""
import hashlib
import json
import ntpath
import os
import posixpath
import re
import shutil
import tomllib
import zipfile
from dataclasses import dataclass, field

from . import VERSION
from . import project as projectmod
from .editor import recipe_stats
from .errors import RecipeError
from .recipe_edit import _TABLE, _key, value

FORMAT = 1                     # bump when an old engine cannot read the pack
EXT = ".coh2pack"
MANIFEST = "manifest.json"
UNPACKED = ".packs"            # dot folder: the recipe walk and the editor's file state skip it
MAX_BYTES = 8 << 30            # unpacked size limit (art sources run to a few hundred MB)
SWAP_KINDS = tuple(projectmod.SWAPS)
NO_BLUEPRINT = ("gun", "gunmesh", "effect") + SWAP_KINDS     # own name spaces, nothing the game loads by this name
NOT_NAMES = ("name", "description", "text")                  # free text fields never name an object
PACK_ID = re.compile(r"[A-Za-z0-9_-]+")
VERSION_TEXT = re.compile(r"[A-Za-z0-9_.-]+")
LEFT_OUT = (".blend", ".blend1", ".toml")                    # beside a glTF: the Blender file is the modder's own


@dataclass
class Obj:
    id: str                    # "<kind>.<key>", the table in the recipe file
    kind: str
    key: str
    file: str                  # recipe file, relative with forward slashes
    body: object = field(repr=False)
    title: str = ""
    names: list = field(default_factory=list)      # blueprint names it makes, lower-case (own key, nested keys)
    models: list = field(default_factory=list)     # own model names (art\...\<name>, shared by the whole mod)
    override: str = ""         # the stock blueprint it changes in place, lower-case ("" = makes its own)
    files: list = field(default_factory=list)      # source files, relative with forward slashes
    needs: list = field(default_factory=list)      # ids of other objects of the same set
    pack: str = ""             # id of the dependency pack it comes from


def _rel(path, root):
    return os.path.relpath(path, root).replace("\\", "/")


def _bare(v):
    b = ntpath.basename(str(v).replace("/", "\\")).lower()
    return b[:-4] if b.endswith((".rgd", ".lua")) else b


def _strings(v, skip_text=True):
    """Every text value below a table or list, without the free text fields."""
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x, skip_text)
    elif isinstance(v, dict):
        for k, x in v.items():
            if not (skip_text and k in NOT_NAMES):
                yield from _strings(x, skip_text)


def _inside(root, v):
    """The project-relative path of a text value that names a file below root, else ""."""
    if not v or v.lower().startswith(projectmod.STOCK) or "\n" in v or ":" in v:
        return ""
    full = os.path.normpath(os.path.join(root, v))
    if os.path.isfile(full) and os.path.normcase(full).startswith(os.path.normcase(os.path.normpath(root)) + os.sep):
        return _rel(full, root)
    return ""


def _outside(root, v):
    """A text value that names a file outside root (a recipe a pack could not carry), else False."""
    if not v or v.lower().startswith(projectmod.STOCK) or "\n" in v:
        return False
    full = os.path.normpath(os.path.join(root, v))
    return os.path.isfile(full) and not os.path.normcase(full).startswith(os.path.normcase(os.path.normpath(root)) + os.sep)


def _with_sidecars(root, rel):
    """A glTF brings its folder: .bin, PNGs and the _stock glTF (checks and gun textures look beside it, parts\\guns.py)."""
    if not rel.lower().endswith(".gltf"):
        return [rel]
    folder = posixpath.dirname(rel)
    if not folder:
        return [rel]
    out = []
    for f in sorted(os.listdir(os.path.join(root, folder))):
        if os.path.isfile(os.path.join(root, folder, f)) and not f.lower().endswith(LEFT_OUT):
            out.append(f"{folder}/{f}")
    return out


def _nested(body):
    return [body[n] for n in projectmod.NESTED if isinstance(body, dict) and isinstance(body.get(n), dict)]


def _object(kind, key, body, rel, root):
    o = Obj(f"{kind}.{key}", kind, key, rel, body)
    if kind in SWAP_KINDS:
        o.title = key
    else:
        if isinstance(body, dict) and isinstance(body.get("name"), str):
            o.title = body["name"]
        o.title = o.title or key
        if kind not in NO_BLUEPRINT:
            o.names.append(key.lower())
        for n in _nested(body):
            if isinstance(n.get("key"), str):
                o.names.append(n["key"].lower())
        for t in [body] + _nested(body) if isinstance(body, dict) else []:
            m = t.get("model")
            if isinstance(m, dict) and isinstance(m.get("name"), str):
                o.models.append(m["name"].lower())
        if isinstance(body, dict) and kind not in NO_BLUEPRINT and not body.get("copy"):
            o.override = _bare(body.get("stock") or key)
    bad = sorted({v for v in _strings(body, False) if _outside(root, v)})
    if bad:
        raise RecipeError(f"[{kind}.{key}] points at a file outside the project ({bad[0]}): put it in the project first",
                          os.path.join(root, rel))
    refs = {f for v in _strings(body, False) for f in [_inside(root, v)] if f}
    o.files = sorted({x for f in refs for x in _with_sidecars(root, f)})
    return o


def read_objects(root):
    """Every object of the recipe files below root, with its files and what it needs."""
    objs = []
    for path in projectmod._recipe_files(root):
        errors = []
        data = projectmod._toml(path, errors)
        if data is None:
            raise RecipeError(str(errors[0]), path)
        rel = _rel(path, root)
        for kind, table in data.items():
            if not isinstance(table, dict):
                continue
            for key, body in table.items():
                objs.append(_object(kind, key, body, rel, root))
    link(objs)
    return objs


def link(objs):
    """Fill needs: an object needs each other object its text values name (bare or path form)."""
    by_name = {}
    for o in objs:
        if o.kind in SWAP_KINDS:
            continue
        for n in {o.key.lower(), *o.names}:
            by_name.setdefault(n, []).append(o.id)     # a gun and a unit may share a key
    for o in objs:
        found = set()
        for v in _strings(o.body):
            found.update(by_name.get(v.lower(), ()), by_name.get(_bare(v), ()))
        found.discard(o.id)
        o.needs = sorted(found)


def closure(objs, picked):
    """picked ids + everything they need; a unit also brings the guns that belong to it ([gun.*] unit = ...)."""
    by_id = {o.id: o for o in objs}
    for p in picked:
        if p not in by_id:
            raise LookupError(f"no '{p}' in this project")
    guns = {}
    for o in objs:
        if o.kind == "gun" and isinstance(o.body, dict) and isinstance(o.body.get("unit"), str):
            guns.setdefault(f"unit.{o.body['unit']}".lower(), []).append(o.id)
    seen, todo = set(), list(picked)
    while todo:
        cur = todo.pop()
        if cur in seen:
            continue
        seen.add(cur)
        todo += by_id[cur].needs + guns.get(cur.lower(), [])
    return [o for o in objs if o.id in seen]


# recipe text -------------------------------------------------------------------------------------------------------
def _table_lines(lines, table):
    """The lines of [table] and its sub-tables, each with the comment run right above its header."""
    out, keep, run = [], False, []
    for line in lines:
        m = _TABLE.match(line)
        if m:
            t = m.group(1).strip()
            keep = t == table or t.startswith(table + ".")
            if keep:
                if out and out[-1].strip():
                    out.append("")
                out += run
            run = []
        s = line.strip()
        if keep:
            out.append(line)
        elif not s or s.startswith("#"):
            run.append(line) if s else run.clear()
        else:
            run = []
    while out and not out[-1].strip():
        out.pop()
    return out


def _toml_value(v):
    if isinstance(v, bool) or isinstance(v, str):
        return value(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_toml_value(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"no TOML form for {type(v).__name__}")


def _render(table, body):
    plain = [(k, v) for k, v in body.items() if not isinstance(v, dict)]
    subs = [(k, v) for k, v in body.items() if isinstance(v, dict)]
    out = [f"[{table}]"] + [f"{_key(k)} = {_toml_value(v)}" for k, v in plain]
    for k, v in subs:
        out += ["", *_render(f"{table}.{_key(k)}", v)]
    return out


def object_text(o, lines):
    """The object's table as text: its own lines with comments when they read back the same, else written anew."""
    want = {o.kind: {o.key: o.body}}
    if o.kind not in SWAP_KINDS:
        text = "\n".join(_table_lines(lines, o.id))
        try:
            if tomllib.loads(text) == want:
                return text
        except tomllib.TOMLDecodeError:
            pass
        text = "\n".join(_render(o.id, o.body))
    else:
        text = f"[{o.kind}]\n{_key(o.key)} = {value(o.body)}"
    if tomllib.loads(text) != want:
        raise RecipeError(f"[{o.id}] could not be written back the same; simplify it by hand", o.file)
    return text


# export ------------------------------------------------------------------------------------------------------------
def _hash(data):
    return hashlib.sha256(data).hexdigest()


def default_name(mod_id, version):
    return f"{mod_id}-{version}{EXT}"


def export(project_dir, out_path, build_id, picked=None, pack_id=None, version=None, overwrite=False):
    """Write a pack; returns its manifest. picked: object ids (None = every object); what they need comes along."""
    project_dir = os.path.abspath(project_dir)
    proj = projectmod.load(project_dir)        # a project that does not load must not be shared
    pack_id = pack_id or proj.id
    version = version or proj.version
    if not PACK_ID.fullmatch(pack_id):
        raise RecipeError(f"pack id '{pack_id}': use letters, digits, _ and - only")
    if not VERSION_TEXT.fullmatch(version):
        raise RecipeError(f"pack version '{version}': use letters, digits, '.', '_' and '-' only")
    if not out_path.lower().endswith(EXT):
        raise RecipeError(f"a pack file ends in {EXT}")
    if os.path.exists(out_path) and not overwrite:
        raise RecipeError(f"{out_path} already exists")
    objs = read_objects(project_dir)
    chosen = closure(objs, list(picked)) if picked is not None else objs
    if not chosen:
        raise RecipeError("nothing to pack: this project has no recipes yet")
    texts, recipes = {}, {}
    for rel in sorted({o.file for o in chosen}):
        with open(os.path.join(project_dir, rel), encoding="utf-8-sig") as f:
            texts[rel] = f.read().splitlines()
    for o in chosen:
        recipes.setdefault(o.file, []).append(object_text(o, texts[o.file]))
    blobs = {rel: "\n\n".join(parts) + "\n" for rel, parts in recipes.items()}
    files = sorted({f for o in chosen for f in o.files})
    deps = _needed_packs(proj, chosen)
    hashes = {rel: _hash(t.encode("utf-8")) for rel, t in blobs.items()}
    for rel in files:
        with open(os.path.join(project_dir, rel), "rb") as f:
            hashes[rel] = _hash(f.read())
    manifest = {"format": FORMAT, "id": pack_id, "version": version, "engine": VERSION, "game_build": build_id,
                "mod": {"id": proj.id, "name": proj.name, "version": proj.version, "author": proj.author},
                "objects": [{"id": o.id, "kind": o.kind, "key": o.key, "title": o.title, "file": o.file,
                             "names": o.names, "models": o.models, "override": o.override, "files": o.files,
                             "needs": o.needs} for o in chosen],
                "recipes": sorted(blobs), "files": hashes, "depends": deps}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(manifest, indent=1))
            for rel, t in blobs.items():
                z.writestr(rel, t.encode("utf-8"))
            for rel in files:
                z.write(os.path.join(project_dir, rel), rel)
        os.replace(tmp, out_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return manifest


def _needed_packs(proj, chosen):
    """The dependency packs whose objects these objects name."""
    out = []
    for d in getattr(proj, "depends", []):
        names = {n for m in d.manifest["objects"] for n in m["names"]}
        if any(v.lower() in names or _bare(v) in names for o in chosen for v in _strings(o.body)):
            out.append({"id": d.id, "version": d.version})
    return out


# read a pack -------------------------------------------------------------------------------------------------------
def _safe_member(name):
    return bool(name) and "\\" not in name and ":" not in name and not name.startswith("/") \
        and ".." not in name.split("/") and not any(p.startswith(".") for p in name.split("/"))


def read_manifest(path):
    """The checked manifest of a pack file; RecipeError when it is not a readable pack of a known format."""
    name = os.path.basename(path)
    try:
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read(MANIFEST).decode("utf-8"))
            members = {i.filename: i.file_size for i in z.infolist()}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise RecipeError(f"{name} is not a readable pack ({e})", path) from None
    if not isinstance(m, dict) or not isinstance(m.get("format"), int):
        raise RecipeError(f"{name}: the manifest has no pack format", path)
    if m["format"] > FORMAT:
        raise RecipeError(f"{name} is pack format {m['format']}; this engine reads up to {FORMAT}: update the add-on", path)
    for k, kind in (("id", str), ("version", str), ("game_build", str), ("objects", list), ("recipes", list),
                    ("files", dict), ("depends", list)):
        if not isinstance(m.get(k), kind):
            raise RecipeError(f"{name}: the manifest has no valid {k}", path)
    if not PACK_ID.fullmatch(m["id"]) or not VERSION_TEXT.fullmatch(m["version"]):
        raise RecipeError(f"{name}: the manifest's id or version is not valid", path)
    if sum(members.values()) > MAX_BYTES:
        raise RecipeError(f"{name} unpacks to over {MAX_BYTES >> 30} GB; refused", path)
    wanted = set(m["files"]) | {MANIFEST}
    for rel in members:
        if rel.endswith("/"):
            continue
        if not _safe_member(rel) or rel not in wanted:
            raise RecipeError(f"{name} holds a file it should not: {rel}", path)
    for rel in m["files"]:
        if rel not in members:
            raise RecipeError(f"{name} misses {rel}", path)
        if rel.lower().endswith(".toml") != (rel in m["recipes"]) or rel.lower() == "mod.toml":
            raise RecipeError(f"{name}: {rel} is in the wrong list of the manifest", path)
    return m


def unpack(path, target):
    """Unpack to target after checking every file against the manifest. target is replaced as a whole."""
    m = read_manifest(path)
    tmp = target + ".tmp"
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    try:
        with zipfile.ZipFile(path) as z:
            for rel, sha in m["files"].items():
                data = z.read(rel)
                if _hash(data) != sha:
                    raise RecipeError(f"{os.path.basename(path)}: {rel} does not match its manifest (damaged file?)", path)
                full = os.path.join(tmp, *rel.split("/"))
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "wb") as f:
                    f.write(data)
        with open(os.path.join(tmp, MANIFEST), "w", encoding="utf-8") as f:
            json.dump(m, f)
        if os.path.exists(target):
            shutil.rmtree(target)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            shutil.rmtree(tmp)
    return m


# import preview ----------------------------------------------------------------------------------------------------
def refusal(m, build_id):
    if m["game_build"] != build_id:
        return f"made for game build {m['game_build']}, this game is {build_id}"
    return ""


def _existing(project_dir, ignore_dep=None):
    """Objects of the project and its dependency packs (without ignore_dep: the one about to be copied in)."""
    project_dir = os.path.abspath(project_dir)
    out = read_objects(project_dir)
    for d in projectmod.load(project_dir).depends:
        if d.id == ignore_dep:
            continue
        for o in read_objects(d.dir):
            o.pack = d.id
            out.append(o)
    return out


def _where(o):
    return f"pack {o.pack}" if o.pack else o.file


def clashes(pack_objs, have):
    """[{type, name, object, with, can_rename, can_replace}]: type key | model | override | swap."""
    names, models, overrides, swaps = {}, {}, {}, {}
    for o in have:
        for n in o.names or ([o.key.lower()] if o.kind in NO_BLUEPRINT else []):
            names.setdefault((o.kind if o.kind in NO_BLUEPRINT else "", n), o)
        for n in o.models:
            models.setdefault(n, o)
        if o.override:
            overrides.setdefault(o.override, o)
        if o.kind in SWAP_KINDS:
            swaps.setdefault((o.kind, o.key.lower()), o)
    out = []

    def add(kind, name, o, other, rename):
        out.append({"type": kind, "name": name, "object": o.id, "with": _where(other), "with_id": other.id,
                    "can_rename": rename, "can_replace": not other.pack})
    for o in pack_objs:
        if o.kind in SWAP_KINDS:
            other = swaps.get((o.kind, o.key.lower()))
            if other:
                add("swap", o.key, o, other, False)
            continue
        if o.override and o.override in overrides:
            add("override", o.override, o, overrides[o.override], False)
            continue
        scope = o.kind if o.kind in NO_BLUEPRINT else ""
        for n in o.names or ([o.key.lower()] if o.kind in NO_BLUEPRINT else []):
            other = names.get((scope, n))
            if other:
                add("key", n, o, other, not o.override)
        for n in o.models:
            other = models.get(n)
            if other:
                add("model", n, o, other, True)
    return out


def _pack_objects(root, m):
    objs = read_objects(root)
    listed = {x["id"] for x in m["objects"]}
    return [o for o in objs if o.id in listed]


def _file_state(project_dir, m, wanted=None):
    new, same, clash = [], [], []
    for rel, sha in m["files"].items():
        if rel in m["recipes"] or (wanted is not None and rel not in wanted):
            continue
        full = os.path.join(project_dir, *rel.split("/"))
        if not os.path.exists(full):
            new.append(rel)
        else:
            with open(full, "rb") as f:
                (same if _hash(f.read()) == sha else clash).append(rel)
    return new, same, clash


def preview(project_dir, pack_path, build_id, ignore_dep=None):
    """What an import would do; writes nothing outside the project's dot folder. ignore_dep: what merging that dependency
    would do (its own objects are no clash)."""
    project_dir = os.path.abspath(project_dir)
    m = read_manifest(pack_path)
    work = os.path.join(project_dir, UNPACKED, ".preview")
    try:
        unpack(pack_path, work)
        objs = _pack_objects(work, m)
    finally:
        if os.path.exists(work):
            shutil.rmtree(work)
    have = _existing(project_dir, ignore_dep)
    new, same, clash = _file_state(project_dir, m)
    dep_ids = {o.pack for o in have if o.pack}
    missing = [f"{d['id']} {d['version']}" for d in m["depends"] if d["id"] not in dep_ids]
    return {"id": m["id"], "version": m["version"], "mod": m.get("mod", {}), "engine": m.get("engine", ""),
            "refuse": refusal(m, build_id),
            "objects": [{"id": o.id, "kind": o.kind, "key": o.key, "title": o.title, "override": o.override,
                         "needs": o.needs} for o in objs],
            "clashes": clashes(objs, have), "files": {"new": new, "same": same, "clash": clash},
            "needs_packs": missing}


# import ------------------------------------------------------------------------------------------------------------
class _Undo:
    """Keep the old bytes of every written file; put them back when the result does not load."""

    def __init__(self):
        self.saved = {}

    def keep(self, path):
        if path not in self.saved:
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    self.saved[path] = f.read()
            else:
                self.saved[path] = None

    def restore(self):
        for path, data in self.saved.items():
            if data is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                with open(path, "wb") as f:
                    f.write(data)


def _rename_refs(v, renames, files):
    """A body with objects renamed and moved files followed. Free text stays. Only a whole value is a name: recipes name
    own blueprints bare, a path form is a stock path (armies/x, ebps/races/...) even when its last part looks the same."""
    if isinstance(v, str):
        slashed = v.replace("\\", "/")
        if slashed in files:
            return files[slashed]
        return renames.get(v.lower(), v)
    if isinstance(v, list):
        return [_rename_refs(x, renames, files) for x in v]
    if isinstance(v, dict):
        out = {k: (x if k in NOT_NAMES else _rename_refs(x, renames, files)) for k, x in v.items()}
        m = out.get("model")
        if isinstance(m, dict) and isinstance(m.get("name"), str):      # the one name kept in a "name" field
            m["name"] = renames.get(m["name"].lower(), m["name"])
        return out
    return v


def _check_renames(renames, objs, have, stock_names):
    taken = {n for o in have + objs for n in [o.key.lower()] + o.names + o.models}
    out = {}
    for old, new in renames.items():
        new = str(new).strip()
        if not projectmod.EFFECT_KEY.fullmatch(new):
            raise RecipeError(f"new name '{new}': lower-case letters, digits and _ only")
        if new in taken or (stock_names is not None and new in stock_names):
            raise RecipeError(f"new name '{new}' is already used")
        taken.add(new)
        out[old.lower()] = new
    return out


def _free_file(project_dir, rel, pack_id):
    """The recipe's own path when free (the add-on finds units\\<asset>.toml there), else one beside it."""
    if not os.path.exists(os.path.join(project_dir, *rel.split("/"))):
        return rel
    stem, ext = posixpath.splitext(rel)
    n, cand = 1, f"{stem}_{pack_id}{ext}"
    while os.path.exists(os.path.join(project_dir, *cand.split("/"))):
        n += 1
        cand = f"{stem}_{pack_id}_{n}{ext}"
    return cand


def _move_rel(rel, pack_id):
    """art/x/a.gltf -> art/<pack>/x/a.gltf: every file of the pack moves the same way, so glTF sidecars still line up."""
    first, _, rest = rel.partition("/")
    return f"{first}/{pack_id}/{rest}" if rest else f"{pack_id}/{first}"


def import_pack(project_dir, pack_path, build_id, skip=(), replace=(), renames=None, files_choice=None, stock_names=None):
    """Copy a pack's objects into the project. Every clash needs an explicit answer: skip / replace (object ids), renames
    {old name: new name}, files_choice "subfolder" | "replace" | "keep" when files differ. Refuses before writing if one
    is open; puts everything back if the result does not load. Returns a report."""
    project_dir = os.path.abspath(project_dir)
    m = read_manifest(pack_path)
    why = refusal(m, build_id)
    if why:
        raise RecipeError(f"{os.path.basename(pack_path)} cannot be used here: {why}", pack_path)
    work = os.path.join(project_dir, UNPACKED, ".import")
    try:
        unpack(pack_path, work)
        return _do_import(project_dir, work, m, set(skip), set(replace), dict(renames or {}), files_choice, stock_names)
    finally:
        if os.path.exists(work):
            shutil.rmtree(work)


def _do_import(project_dir, work, m, skip, replace, renames, files_choice, stock_names):
    objs = _pack_objects(work, m)
    have = _existing(project_dir)
    by_id = {o.id: o for o in objs}
    unknown = sorted(skip - set(by_id))
    if unknown:
        raise RecipeError(f"skip: no '{unknown[0]}' in this pack")
    kept = [o for o in objs if o.id not in skip]
    if not kept:
        raise RecipeError("every object is skipped: nothing to import")
    renames = _check_renames(renames, objs, have, stock_names)
    found = clashes(kept, have)
    open_ = []
    drop = []
    for c in found:
        if c["object"] in replace:
            if not c["can_replace"]:
                raise RecipeError(f"[{c['object']}] cannot replace what comes from {c['with']}: rename or skip it")
            drop.append(c)
        elif c["name"].lower() in renames and c["can_rename"]:
            continue
        else:
            open_.append(c)
    if open_:
        raise RecipeError("open clashes, nothing written: " + "; ".join(
            f"{c['object']}: {c['type']} '{c['name']}' is also in {c['with']}" for c in open_))
    wanted = {f for o in kept for f in o.files}
    new, same, clash = _file_state(project_dir, m, wanted)
    if clash and files_choice not in ("subfolder", "replace", "keep"):
        raise RecipeError(f"{len(clash)} file(s) differ from yours ({clash[0]}...): choose subfolder, replace or keep")
    moved = {}
    copy_files = list(new)
    if clash and files_choice == "subfolder":
        moved = {rel: _move_rel(rel, m["id"]) for rel in sorted(wanted)}
        copy_files = sorted(wanted)
        for rel, to in moved.items():
            if os.path.exists(os.path.join(project_dir, *to.split("/"))):
                raise RecipeError(f"{to} already exists: move it or choose replace or keep")
    elif clash and files_choice == "replace":
        copy_files = new + clash
    undo = _Undo()
    written = []
    try:
        for with_id in sorted({c["with_id"] for c in drop}):
            other = next(o for o in have if o.id == with_id and not o.pack)
            path = os.path.join(project_dir, *other.file.split("/"))
            undo.keep(path)
            if other.kind in SWAP_KINDS:
                _drop_swap(path, other)
            else:
                recipe_stats.drop_table(path, other.id)
        by_file = {}
        with_refs = lambda b: _rename_refs(b, renames, moved)      # noqa: E731
        for o in kept:
            with open(os.path.join(work, *o.file.split("/")), encoding="utf-8") as f:
                lines = f.read().splitlines()
            new_key = renames.get(o.key.lower(), o.key)
            changed = new_key != o.key or with_refs(o.body) != o.body
            if changed:
                body = with_refs(o.body)
                text = "\n".join(_render(f"{o.kind}.{new_key}", body)) if o.kind not in SWAP_KINDS \
                    else f"[{o.kind}]\n{_key(o.key)} = {value(body)}"
            else:
                text = object_text(o, lines)
            by_file.setdefault(o.file, []).append(text)
        for rel, parts in by_file.items():
            target = _free_file(project_dir, rel, m["id"])
            path = os.path.join(project_dir, *target.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            undo.keep(path)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(f"# From pack {m['id']} {m['version']}.\n\n" + "\n\n".join(parts) + "\n")
            written.append(target)
        for rel in copy_files:
            to = moved.get(rel, rel)
            path = os.path.join(project_dir, *to.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            undo.keep(path)
            shutil.copyfile(os.path.join(work, *rel.split("/")), path)
            written.append(to)
        projectmod.load(project_dir)
    except Exception:
        undo.restore()
        raise
    return {"objects": [o.id for o in kept], "skipped": sorted(skip), "replaced": sorted({c["with_id"] for c in drop}),
            "renamed": renames, "written": written, "same_files": same,
            "kept_files": clash if files_choice == "keep" else [],
            "dangling": sorted({n for o in kept for n in o.needs if n in skip})}


def _drop_swap(path, other):
    """One line out of a [sounds] / [fx] table."""
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    sec = recipe_stats._section(lines, other.kind)
    pat = re.compile(r"^\s*" + re.escape(_key(other.key)) + r"\s*=")
    for i in range(sec[0] + 1, sec[1]) if sec else ():
        if pat.match(lines[i]):
            del lines[i]
            break
    else:
        raise RecipeError(f"could not remove {other.key} from {os.path.basename(path)} safely; edit it by hand", path)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


# dependencies ------------------------------------------------------------------------------------------------------
_DEP_HEAD = re.compile(r"^\s*\[\[\s*depends\s*\]\]")
_ANY_HEAD = re.compile(r"^\s*\[")
STAMP = ".stamp.json"


def _stamp_of(path):
    st = os.stat(path)
    return {"size": st.st_size, "mtime": st.st_mtime_ns, "engine_format": FORMAT}


def ensure_unpacked(project_dir, pack_path, pack_id):
    """The folder of a dependency's files, unpacked again only when the pack file changed: (manifest, folder)."""
    target = os.path.join(project_dir, UNPACKED, pack_id)
    stamp = os.path.join(target, STAMP)
    want = _stamp_of(pack_path)
    try:
        with open(stamp, encoding="utf-8") as f:
            ok = json.load(f) == want
        with open(os.path.join(target, MANIFEST), encoding="utf-8") as f:
            m = json.load(f)
        if ok:
            return m, target
    except (OSError, ValueError):
        pass
    m = unpack(pack_path, target)
    read_objects(target)                       # refuses a recipe that points outside the pack
    with open(stamp, "w", encoding="utf-8") as f:
        json.dump(want, f)
    return m, target


def _depends_lines(entries):
    out = []
    for e in entries:
        out += ["", "[[depends]]", f"id = {value(e['id'])}", f"version = {value(e['version'])}",
                f"pack = {value(e['pack'])}"]
    return out


def write_depends(project_dir, entries):
    """mod.toml with exactly these [[depends]] entries: other lines stay. format = 2 so an old engine refuses it instead
    of building without the pack."""
    path = os.path.join(project_dir, "mod.toml")
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    out, skip = [], False
    for line in lines:
        if _ANY_HEAD.match(line):
            skip = bool(_DEP_HEAD.match(line))
        if not skip:
            out.append(line)
    while out and not out[-1].strip():
        out.pop()
    data = tomllib.loads("\n".join(out) + "\n")
    if "format" not in data.get("mod", {}):
        at = next(i for i, x in enumerate(out) if re.match(r"^\s*\[\s*mod\s*\]", x))
        out.insert(at + 1, "format = 2")
    text = "\n".join(out + _depends_lines(entries)) + "\n"
    got = tomllib.loads(text)
    if got.get("depends", []) != entries or {k: v for k, v in got["mod"].items() if k != "format"} != \
            {k: v for k, v in data["mod"].items() if k != "format"}:
        raise RecipeError("could not update mod.toml safely; edit it by hand", path)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _entries(project_dir):
    with open(os.path.join(project_dir, "mod.toml"), "rb") as f:
        return list(tomllib.loads(f.read().decode("utf-8-sig")).get("depends", []))


def add_dependency(project_dir, pack_path, build_id):
    """Name a pack in mod.toml, with a copy in the project's packs folder so the project stays whole. Refuses (nothing
    changed) when it clashes with what the project has."""
    project_dir = os.path.abspath(project_dir)
    m = read_manifest(pack_path)
    why = refusal(m, build_id)
    if why:
        raise RecipeError(f"{os.path.basename(pack_path)} cannot be used here: {why}", pack_path)
    entries = _entries(project_dir)
    if any(e.get("id") == m["id"] for e in entries):
        raise RecipeError(f"pack {m['id']} is already a dependency of this project: remove it first")
    rel = f"packs/{os.path.basename(pack_path)}"
    copy = os.path.join(project_dir, *rel.split("/"))
    undo = _Undo()
    undo.keep(os.path.join(project_dir, "mod.toml"))
    same = os.path.exists(copy) and os.path.normcase(os.path.abspath(copy)) == os.path.normcase(os.path.abspath(pack_path))
    if os.path.exists(copy) and not same:
        with open(copy, "rb") as a, open(pack_path, "rb") as b:
            if a.read() != b.read():
                raise RecipeError(f"{rel} already exists and is a different file")
    try:
        if not same:
            undo.keep(copy)
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            shutil.copyfile(pack_path, copy)
        write_depends(project_dir, entries + [{"id": m["id"], "version": m["version"], "pack": rel}])
        projectmod.load(project_dir)           # BuildFailed: key clash, stock override clash, a pack it needs
    except Exception:
        undo.restore()
        shutil.rmtree(os.path.join(project_dir, UNPACKED, m["id"]), ignore_errors=True)
        raise
    return m


def remove_dependency(project_dir, pack_id):
    """Take a pack out of mod.toml; its file stays in the packs folder. Other objects may still name its objects: the
    build says so."""
    project_dir = os.path.abspath(project_dir)
    entries = _entries(project_dir)
    left = [e for e in entries if e.get("id") != pack_id]
    if len(left) == len(entries):
        raise RecipeError(f"pack {pack_id} is not a dependency of this project")
    write_depends(project_dir, left)
    shutil.rmtree(os.path.join(project_dir, UNPACKED, pack_id), ignore_errors=True)


def merge_dependency(project_dir, pack_id, build_id, **choices):
    """One-time copy: the pack's objects become the project's own and the dependency goes away."""
    project_dir = os.path.abspath(project_dir)
    entries = _entries(project_dir)
    entry = next((e for e in entries if e.get("id") == pack_id), None)
    if entry is None:
        raise RecipeError(f"pack {pack_id} is not a dependency of this project")
    path = os.path.join(project_dir, *entry["pack"].replace("\\", "/").split("/"))
    undo = _Undo()
    undo.keep(os.path.join(project_dir, "mod.toml"))
    write_depends(project_dir, [e for e in entries if e is not entry])
    try:
        report = import_pack(project_dir, path, build_id, **choices)
    except Exception:
        undo.restore()
        raise
    shutil.rmtree(os.path.join(project_dir, UNPACKED, pack_id), ignore_errors=True)
    return report
