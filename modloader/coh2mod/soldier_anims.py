"""Soldier animations: the shared motion .rga files a soldier reaches, the union bone rig they are edited on, and the
per-channel merge back into a stock anim (spec docs\\superpowers\\specs\\2026-10-21-coh2-soldier-animations-design.md,
Design > Engine).

A motion file is named by its stock rel without extension, as abp.resolve gives it (the archive spells some folders
"Common"): compare rels case-insensitively. A rig is a bones list in anim_gltf.bind() shape
[(name, parent index, local rotation (column form 3x3), local position)]."""
import collections
import hashlib
import json
import ntpath
import os

import numpy as np

from . import _deps  # noqa: F401
from . import abp, anim_gltf, model_gltf, rga
from .errors import RecipeError
import relic_chunky as rc

MAX_NAME = 63        # Blender action names are limited to 63 characters
DEPTH = 4            # sub-lists followed, as abp.guns_in
RIG_TOL = 1e-5       # rig check: rotation entries and positions this close count as the same bind


def motion_files(read_abp, animator_rel, has_rga, depth=0, _seen=None):
    """Every model with an .rga reached from the soldier's animator .abp, sub-lists DEPTH deep, first-reached order,
    no repeats (any case). read_abp(rel) -> bytes or None; has_rga(model rel) -> True when its art_high .rga
    exists. The motion tree's files come first (it is the first line of a soldier .abp), then gear models with an
    .rga and the soldier's own main mesh when it has one."""
    seen = [] if _seen is None else _seen
    text = read_abp(animator_rel)
    if text is None:
        raise KeyError(animator_rel)
    for e in abp.entries(text):
        p = abp.resolve(animator_rel, e)
        if p.lower().endswith(".abp"):
            if depth < DEPTH and read_abp(p) is not None:
                motion_files(read_abp, p, has_rga, depth + 1, seen)
        elif p.lower() not in {s.lower() for s in seen} and has_rga(p):
            seen.append(p)
    return seen


def rig(models):
    """Union skeleton of ChunkyFiles (.rgm) in order: each model's bones not seen before (any case), with the first
    owner's bind; parent index into the union. ValueError when a bone's parent is not in the union or comes after
    the bone."""
    names, raw = [], []
    for cf in models:
        b = anim_gltf.bind(cf)
        for n, parent, R, p in b:
            if n.lower() in {x.lower() for x in names}:
                continue
            pname = None
            if parent >= 0:
                if parent >= len(b):
                    raise ValueError(f"bone '{n}': its parent (index {parent}) is not a bone of its model")
                pname = b[parent][0]
            names.append(n)
            raw.append((n, pname, R, p))
    index = {n.lower(): k for k, n in enumerate(names)}
    out = []
    for k, (n, pname, R, p) in enumerate(raw):
        pk = -1
        if pname is not None:
            if pname.lower() not in index:
                raise ValueError(f"bone '{n}': its parent '{pname}' is not in the animation rig")
            pk = index[pname.lower()]
            if pk >= k:
                raise ValueError(f"bone '{n}': its parent '{pname}' comes after it in the animation rig")
        out.append((n, pk, R, p))
    return out


def rig_sources(fs, read_abp, soldier, animator_rel, files):
    """ChunkyFiles for rig(): the soldier model (a ChunkyFile, or its stock .rgm rel with or without '.rgm'), then
    each motion file's art_high .rgm, then the gear guns abp.guns_in finds from animator_rel. Rels are read once
    (any case); a gun without an art_high .rgm is skipped."""
    if isinstance(soldier, str):
        rel = soldier if soldier.lower().endswith(".rgm") else soldier + ".rgm"
        soldier = rc.ChunkyFile.parse(fs.read_group("art_high", rel))
    out, seen = [soldier], set()
    guns = abp.guns_in(read_abp, animator_rel, lambda p: fs.has("art_high", p + ".rgo"))
    for i, m in enumerate(list(files) + guns):
        if m.lower() in seen:
            continue
        seen.add(m.lower())
        if i >= len(files) and not fs.has("art_high", m + ".rgm"):
            continue
        out.append(rc.ChunkyFile.parse(fs.read_group("art_high", m + ".rgm")))
    return out


def rig_extras(bones):
    """JSON-able rig bind for extras.coh2.rig: per bone {name, parent (name or None), rotation (the column-form 3x3
    local rotation as 9 floats, row by row), position (3 floats, local)}."""
    return [{"name": n, "parent": bones[p][0] if p >= 0 else None,
             "rotation": [float(x) for x in np.asarray(R, float).reshape(9)],
             "position": [float(x) for x in np.asarray(pos, float).reshape(3)]} for n, p, R, pos in bones]


def rig_matches(bones, extras):
    """True when extras (rig_extras output, maybe through JSON) describes the same rig: same bones in the same order
    and parents (names, any case), rotation entries and positions within RIG_TOL."""
    if not isinstance(extras, list) or len(extras) != len(bones):
        return False
    for e, ex in zip(rig_extras(bones), extras):
        try:
            if e["name"].lower() != str(ex["name"]).lower():
                return False
            if (e["parent"] or "").lower() != (ex["parent"] or "").lower():
                return False
            if np.max(np.abs(np.array(e["rotation"]) - np.array(ex["rotation"], float))) > RIG_TOL:
                return False
            if np.max(np.abs(np.array(e["position"]) - np.array(ex["position"], float))) > RIG_TOL:
                return False
        except (KeyError, TypeError, ValueError):
            return False
    return True


def merge_channels(bones, stock, new):
    """One anim, merged per channel. stock None -> new as is. Otherwise the result has stock's name, info and
    channel order: a new channel anim_gltf.channel_unchanged() judges equal keeps the stock Channel object (bytes),
    a changed one replaces it (stock name spelling), a new channel for a bone stock does not key is appended, and
    every stock channel without a new counterpart (any case) stays the same object. Nothing changed -> stock itself.
    Length: an edit never shortens - the stock length stays unless new is longer than it by more than KEEP_LENGTH
    (replaced / appended key times rescaled by new / stock length, so they keep their seconds), else the new length
    (kept stock channels keep their 0..1 times)."""
    if stock is None:
        return new
    by = {}
    for c in new.channels:
        by.setdefault(c.name.lower(), c)
    stock_names = {c.name.lower() for c in stock.channels}
    changed, added = {}, []
    for c in stock.channels:
        n = by.get(c.name.lower())
        if n is not None and not anim_gltf.channel_unchanged(bones, c, n, stock.length, new.length):
            changed[c.name.lower()] = n
    for key, n in by.items():
        if key not in stock_names:
            added.append(n)
    if not changed and not added:
        return stock
    if new.length > stock.length + anim_gltf.KEEP_LENGTH:
        length, scale = new.length, 1.0
    else:           # keys may end early (the import knows no stock length): never shorten, keep the seconds
        length = stock.length
        scale = new.length / stock.length
        last = max((t for c in list(changed.values()) + added for t in c.times), default=0.0) * scale
        if last > 1.0:
            scale /= last

    def fit(c, name):
        if scale == 1.0 and name == c.name:
            return c
        return rga.Channel(name, c.type, c.weight, tuple(min(1.0, t * scale) for t in c.times), c.data)

    chans = [fit(changed[c.name.lower()], c.name) if c.name.lower() in changed else c for c in stock.channels]
    chans += [fit(c, c.name) for c in added]
    return rga.Anim(stock.name, length, chans, stock.info, stock.info_version)


# ---- CLI: soldier-anims list | import ---------------------------------------------------------------------------
def _read_abp(fs):
    return lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None


def unit_sources(project_dir, source, fs, game):
    """{"key", "rgm", "animator"} for a unit key of the project or a stock squad (or stock model path): the STOCK
    chain of the unit's soldier (own .abp copies exist only inside a build). A unit key follows copy = through the
    project's units to the stock squad; a soldier recipe with model = {copy = ...} on the way gives that stock
    model instead of the squad's."""
    from . import open_cmd, project
    ref = stock_ref(project.load(project_dir), source)
    rel, model, _, _ = open_cmd.resolve(ref, fs, game)
    if model is None:
        raise RecipeError(f"'{ref}' is not a soldier: name a stock squad, a unit key or a model path")
    return {"key": source, "rgm": rel, "animator": "art\\" + model.replace("/", "\\") + ".abp"}


def stock_ref(proj, source):
    """The stock source of a unit's soldier look: the model = {copy = ...} path of a soldier recipe met on the copy
    chain from source through the project's units, else the stock squad the chain ends at (source itself when it
    is not a unit of the project)."""
    tops = {r.key.lower(): r for r in proj.recipes if r.parent is None and not r.commander}
    r, seen, model_copy, stock = tops.get(source.lower()), set(), None, source
    while r is not None:
        if r.key.lower() in seen:
            raise RecipeError(f"unit '{r.key}' copies itself", r.file, r.line)
        seen.add(r.key.lower())
        sold = next((x for x in proj.recipes if x.parent is r), None)
        if model_copy is None and sold is not None and sold.model:
            model_copy = sold.model["copy"]
        if r.stock and not r.copy:
            stock = r.stock
            break
        if not r.copy:
            raise RecipeError(f"unit '{r.key}' has neither copy nor stock", r.file, r.line)
        stock = r.copy
        r = tops.get(stock.lower())
    return model_copy or stock


def unit_files(fs, animator):
    """The motion files (stock rels) the soldier's animator reaches."""
    return motion_files(_read_abp(fs), animator, lambda p: fs.has("art_high", p + ".rga"))


def file_anims(fs, file):
    return rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", file + ".rga")))


def list_anims(fs, game, project_dir, source):
    """(rows, files): one row per anim of every motion file, {file, name, length, keys (all channels' keys added),
    also_in (the other files holding the same name, tree order)}."""
    u = unit_sources(project_dir, source, fs, game)
    files = unit_files(fs, u["animator"])
    per = [(f, file_anims(fs, f)) for f in files]
    holders = collections.defaultdict(list)
    for f, anims in per:
        for n in {a.name for a in anims}:
            holders[n].append(f)
    order = {f: i for i, f in enumerate(files)}
    rows = [{"file": f, "name": a.name, "length": a.length, "keys": sum(len(c.times) for c in a.channels),
             "also_in": sorted((x for x in holders[a.name] if x != f), key=order.get)}
            for f, anims in per for a in anims]
    return rows, files


def gltf_names(picks):
    """glTF animation names for picks [(file, anim name)]: the stock name; '<file stem>:<name>' for a name picked from
    several files; a name over MAX_NAME becomes <first 8 hex of sha1(name)>~<last 54 characters> (63 in all, unique
    because the hash covers the whole name). RecipeError when two picks still end up with one name."""
    count = collections.Counter(n for _, n in picks)
    out = []
    for f, n in picks:
        full = ntpath.basename(f) + ":" + n if count[n] > 1 else n
        if len(full) > MAX_NAME:
            full = hashlib.sha1(full.encode("utf-8")).hexdigest()[:8] + "~" + full[-(MAX_NAME - 9):]
        out.append(full)
    if len(set(out)) != len(out):
        dup = next(n for n in out if out.count(n) > 1)
        raise RecipeError(f"two picked animations would both be named '{dup}' in Blender")
    return out


def _world(bones):
    """World position per rig bone (row-vector chain as rgm_to_gltf.skeleton_world; bones hold column-form R)."""
    rot, pos = [], []
    for _, parent, R, p in bones:
        loc, p = np.asarray(R, float).T, np.asarray(p, float)
        if parent < 0:
            rot.append(loc)
            pos.append(p)
        else:
            rot.append(loc @ rot[parent])
            pos.append(p @ rot[parent] + pos[parent])
    return pos


def main_gun(fs, animator):
    """(gun rel, ChunkyFile) of the soldier's own first gear gun that has a mesh: the guns the soldier .abp lists
    itself, not the ones its shared motion tree lists for every faction. None when there is none."""
    read = _read_abp(fs)

    def own(rel):
        shared = "motiontree" in ntpath.basename(rel).lower() and rel.lower() != animator.lower()
        return None if shared else read(rel)

    for g in abp.guns_in(own, animator, lambda p: fs.has("art_high", p + ".rgo")):
        if fs.has("art_high", g + ".rgm"):
            cf = rc.ChunkyFile.parse(fs.read_group("art_high", g + ".rgm"))
            if model_gltf.merged_meshes(cf):
                return g, cf
    return None


def _preview_meshes(w, cf, joint_of, nodes, meshes, scene_nodes):
    """Add cf's meshes (positions, normals, uv, skin to the rig by bone name) as preview-only nodes."""
    flip = model_gltf.FLIP
    for _, _, mesh in model_gltf.merged_meshes(cf):
        skin = [b[0].lower() for b in mesh.skin_bones()]
        pos, nrm, uv = mesh.positions().astype(float), mesh.normals().astype(float), mesh.uvs()
        if skin:
            bi, bw = mesh.bones()
            slot = np.array([joint_of.get(n, 0) for n in skin])
        for name, idx, _, _ in mesh.parts:
            v = np.unique(idx)
            remap = np.full(len(pos), -1)
            remap[v] = np.arange(len(v))
            tri = remap[idx.reshape(-1, 3).astype(int)][:, ::-1]          # winding reversed with the mirror
            attrs = {"POSITION": w.add((pos[v] * flip).astype(np.float32), model_gltf.FLOAT, "VEC3", 34962, True),
                     "NORMAL": w.add((nrm[v] * flip).astype(np.float32), model_gltf.FLOAT, "VEC3", 34962),
                     "TEXCOORD_0": w.add(uv[v].astype(np.float32), model_gltf.FLOAT, "VEC2", 34962)}
            node = {"name": name, "extras": {"coh2": {"preview": True, "part": name}}}
            if skin:
                attrs["JOINTS_0"] = w.add(slot[bi[v]].astype(np.uint16), model_gltf.U16, "VEC4", 34962)
                attrs["WEIGHTS_0"] = w.add(bw[v].astype(np.float32), model_gltf.FLOAT, "VEC4", 34962)
                node["skin"] = 0
            meshes.append({"name": name, "primitives": [
                {"attributes": attrs, "indices": w.add(tri.astype(np.uint32).ravel(), model_gltf.U32, "SCALAR",
                                                       34963)}]})
            node["mesh"] = len(meshes) - 1
            scene_nodes.append(len(nodes))
            nodes.append(node)


def write_import(fs, game, project_dir, source, picks, out_path):
    """glTF on the union rig: bone nodes + skin, the soldier mesh and the main gun mesh (extras.coh2.preview), one
    animation per pick, scene extras coh2 {soldier_anims, rig, rig_files, asset}. Nothing is written when a pick is
    wrong. -> {"anims", "skipped_channels", "out", "dropped": [glTF names of picks with no rig channel]}."""
    if (not isinstance(picks, list) or not picks
            or not all(isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(x, str) for x in p)
                       for p in picks)):
        raise RecipeError("the pick file must hold a list of [file, animation name] pairs")
    u = unit_sources(project_dir, source, fs, game)
    canon = {f.lower(): f for f in unit_files(fs, u["animator"])}
    chosen, loaded, seen = [], {}, set()
    for f, n in picks:
        c = canon.get(f.replace("/", "\\").lower())
        if c is None:
            raise RecipeError(f"{f}: this soldier does not reach that animation file")
        if c not in loaded:
            loaded[c] = {}
            for a in file_anims(fs, c):
                loaded[c].setdefault(a.name, a)
        if n not in loaded[c]:
            raise RecipeError(f"{c} has no animation '{n}'")
        if (c, n) in seen:
            raise RecipeError(f"'{n}' from {c} is picked twice")
        seen.add((c, n))
        chosen.append((c, n))
    names = gltf_names(chosen)
    rig_files = list(dict.fromkeys(c for c, _ in chosen))
    srcs = rig_sources(fs, _read_abp(fs), u["rgm"], u["animator"], rig_files)
    try:
        bones = rig(srcs)
    except ValueError as e:
        raise RecipeError(f"{source}: {e}") from None
    flip, wpos = model_gltf.FLIP, _world(bones)
    w = model_gltf._Writer()
    nodes = [{"name": "coh2_armature", "children": []}]
    for (name, parent, _, _), wp in zip(bones, wpos):
        local = (wp - wpos[parent]) if parent >= 0 else wp
        nodes.append({"name": name, "translation": (local * flip).tolist(), "children": [],
                      "extras": {"coh2": {"bone": name}}})
    for k, (_, parent, _, _) in enumerate(bones):
        (nodes[parent + 1] if parent >= 0 else nodes[0])["children"].append(k + 1)
    ibm = np.zeros((len(bones), 4, 4), np.float32)
    for k, wp in enumerate(wpos):
        m = np.eye(4)
        m[:3, 3] = -(wp * flip)
        ibm[k] = m.T
    skin = {"joints": list(range(1, len(bones) + 1)), "skeleton": 1,
            "inverseBindMatrices": w.add(ibm.reshape(-1, 16), model_gltf.FLOAT, "MAT4")}
    joint_of = {b[0].lower(): k for k, b in enumerate(bones)}
    meshes, scene_nodes = [], [0]
    _preview_meshes(w, srcs[0], joint_of, nodes, meshes, scene_nodes)
    gun = main_gun(fs, u["animator"])
    if gun is not None:
        _preview_meshes(w, gun[1], joint_of, nodes, meshes, scene_nodes)
    node_of = {b[0]: k + 1 for k, b in enumerate(bones)}
    animations, mapping, skipped, dropped = [], {}, 0, []
    for (c, n), gname in zip(chosen, names):
        a = loaded[c][n]
        tr = anim_gltf.tracks_b(bones, a)
        skipped += len(a.channels) - len(tr)
        samplers, channels = [], []
        for bname, (secs, quats, trans) in tr.items():
            t = w.add(np.array(secs, np.float32).reshape(-1, 1), model_gltf.FLOAT, "SCALAR", minmax=True)
            for path, vals, typ in (("rotation", quats, "VEC4"), ("translation", trans, "VEC3")):
                samplers.append({"input": t, "output": w.add(np.array(vals, np.float32), model_gltf.FLOAT, typ),
                                 "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": node_of[bname], "path": path}})
        if channels:
            animations.append({"name": gname, "samplers": samplers, "channels": channels})
            mapping[gname] = {"file": c, "anim": n}
        else:
            dropped.append(gname)
    if not animations:                                         # a glTF with no animations is not a valid file
        raise RecipeError("none of the picked animations moves a bone of this soldier: nothing to import")
    # rig_files: the files the rig was built from, in order - a dropped pick can take a file out of the map
    extras = {"coh2": {"schema": model_gltf.SCHEMA, "asset": source, "rig": rig_extras(bones),
                       "rig_files": rig_files, "soldier_anims": mapping}}
    g = {"asset": {"version": "2.0", "generator": "coh2mod soldier_anims"}, "scene": 0,
         "scenes": [{"nodes": scene_nodes, "extras": extras}], "nodes": nodes, "skins": [skin], "meshes": meshes,
         "animations": animations, "accessors": w.accessors, "bufferViews": w.views}
    binname = os.path.splitext(os.path.basename(out_path))[0] + ".bin"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(os.path.join(os.path.dirname(os.path.abspath(out_path)), binname), "wb") as f:
        f.write(w.buf)
    g["buffers"] = [{"uri": binname, "byteLength": len(w.buf)}]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(g, f)
    return {"anims": len(animations), "skipped_channels": skipped, "out": out_path, "dropped": dropped}
