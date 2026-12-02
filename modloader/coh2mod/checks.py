"""Problems in a modder's glTF, in plain words, each with "where" (object, bone or texture name).
Shared by the check and import-art commands (spec section 3). Hard errors block export; warnings
inform. The full conversion runs here, so every conversion error shows at check time."""
import hashlib
import os
import re
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from . import _deps  # noqa: F401
from . import anim_gltf, model_gltf
import relic_chunky as rc
from gltf_load import Gltf
from rgm_to_gltf import skeleton_world

MOVE_TOL = 1e-3        # m; Blender keeps bones within 1e-6 m (measured 2026-10-04)
MAX_TEX = 2048
FAR = 0.25             # m: a gun marker further than this outside the mesh box gets a warning (v4)
MAX_VERTS = 65535
OUTLINE = 1.0          # m: a building's ground outline may grow or shrink this much per side (buildings spec 6.5)
_NAMED = re.compile(r"(?:part|mesh|bone|object|marker) '([^']+)'")


@dataclass
class Issue:
    level: str          # "error" | "warning"
    msg: str
    where: str = None


@dataclass
class Report:
    issues: list = field(default_factory=list)
    extras: dict = None
    built: object = None
    changed_textures: list = field(default_factory=list)

    @property
    def errors(self):
        return [i for i in self.issues if i.level == "error"]

    def add(self, level, msg, where=None):
        self.issues.append(Issue(level, msg, where))


def sha1(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def _where(msg):
    m = _NAMED.search(msg)
    return m.group(1) if m else None


def check(fs, gltf_path, textures_dir=None):
    rep = Report()
    try:
        extras, by = model_gltf.read_gltf(gltf_path)
    except (ValueError, KeyError, OSError) as e:
        rep.add("error", str(e), _where(str(e)))
        return rep
    rep.extras = extras
    try:
        stock_cf = rc.ChunkyFile.parse(fs.read_group("art_high", extras["model"]))
    except KeyError:
        rep.add("error", f"stock model {extras['model']} is not in this game's archives")
        return rep
    _bones(rep, gltf_path, stock_cf, extras)
    notes = []
    try:
        rep.built = model_gltf.to_rgm(stock_cf, gltf_path, notes)
    except (ValueError, AssertionError) as e:
        rep.add("error", str(e), _where(str(e)))
    for n in notes:
        rep.add("warning", n, _where(n))
    if rep.built is not None and extras.get("anims"):
        try:                                                  # what the build's art part would refuse
            anim_gltf.from_gltf(rep.built, gltf_path)
        except ValueError as e:
            rep.add("error", str(e), _where(str(e)))
    _parts(rep, by, stock_cf, extras)
    if extras.get("kind") == "gun":
        _gun(rep, gltf_path, by, extras, stock_cf)
    if extras.get("kind") == "building":
        _building(rep, by, stock_cf)
    if textures_dir:
        _textures(rep, textures_dir, extras)
    return rep


def _gun(rep, path, by, extras, stock_cf):
    """v4 gun rules: weights stay on the bones the stock gun weights; vertex limits; markers left far outside."""
    allowed = set(extras.get("weighted", []))
    verts, lo, hi = 0, np.full(3, np.inf), np.full(3, -np.inf)
    for parts in by.values():
        for p in parts:
            verts += len(p["positions"])
            lo, hi = np.minimum(lo, p["positions"].min(0)), np.maximum(hi, p["positions"].max(0))
            if p["joints"] is not None:
                used = {str(b) for b in p["joints"][p["weights"] > 0].ravel()}
                for b in sorted(used - allowed):
                    rep.add("error", f"part '{p['name']}' is weighted to bone '{b}'; the gun must stay on "
                                     f"{', '.join(sorted(allowed))}", b)
    if verts > MAX_VERTS:
        rep.add("error", f"the gun has {verts} vertices; the game takes {MAX_VERTS} at most")
    elif verts > 2 * extras.get("stock_verts", verts):
        rep.add("warning", f"the gun has {verts} vertices, over twice the stock {extras['stock_verts']}")
    # markers already outside the stock gun stay quiet (stock Mosin: weightnode_donotdelete at the origin)
    pos = np.concatenate([mm.positions() for _, _, mm in model_gltf.merged_meshes(stock_cf)]).astype(float)
    slo, shi = pos.min(0) - FAR, pos.max(0) + FAR
    stock_out = {n for n, _, M in model_gltf.gun_markers(stock_cf)
                 if (M[:3, 3] < slo).any() or (M[:3, 3] > shi).any()}
    for name, v in sorted(model_gltf.read_markers(path).items()):
        t = v["M"][:3, 3]
        if name not in stock_out and ((t < lo - FAR).any() or (t > hi + FAR).any()):
            rep.add("warning", f"marker '{name}' is outside the gun (more than {FAR} m); did you forget to move it?",
                    name)


def _building(rep, by, stock_cf):
    """Map building rules (buildings spec 6.5): every stock piece stays (each breaks off on its own when hit; a missing
    piece is the likeliest collapse crash), and the outline stays within OUTLINE of the stock one (units path around the
    stock footprint files)."""
    have = {p["name"] for parts in by.values() for p in parts}
    stock, pos = [], []
    for _, _, mm in model_gltf.merged_meshes(stock_cf):
        stock += [name for name, _, _, _ in mm.parts]
        pos.append(mm.positions().astype(float))
    gone = [n for n in dict.fromkeys(stock) if n not in have]
    if gone:   # the conversion's own "placeholder" warning for these says less: the error replaces it
        rep.issues = [i for i in rep.issues if not (i.level == "warning" and i.where in gone)]
    for name in gone:
        rep.add("error", f"part '{name}' was deleted; this piece breaks off when the building is hit - reshape it, "
                         "don't delete it", name)
    if not have:
        return
    new = np.concatenate([p["positions"] for parts in by.values() for p in parts])
    old = np.concatenate(pos)
    lo, hi = new.min(0) - old.min(0), new.max(0) - old.max(0)
    worst = max(abs(lo[0]), abs(lo[2]), abs(hi[0]), abs(hi[2]))       # x / z: the ground outline
    if worst > OUTLINE:
        rep.add("warning", f"the building's outline changed {worst:.1f} m on one side; units still walk around the "
                           "stock shape (keep the outline within 1 m)")


def _bones(rep, path, stock_cf, extras):
    if extras.get("bones", "none") == "none":
        return
    gl = Gltf(path)
    stock = {name: np.asarray(wp, float) for name, _, wp in skeleton_world(stock_cf)}
    skel = set(stock)                                         # only these can be "deleted"
    for _, _, mm in model_gltf.merged_meshes(stock_cf):      # skin-only names (slot 0 "identity")
        for b in mm.skin_bones():
            stock.setdefault(b[0], np.zeros(3))
    joints = sorted({j for sk in gl.g.get("skins", []) for j in sk["joints"]})
    locked = extras["bones"] == "locked"
    seen = set()
    for j in joints:
        node = gl.g["nodes"][j]
        shown = node.get("name", str(j))
        name = node.get("extras", {}).get("coh2", {}).get("bone")
        if name is None or name not in stock:
            rep.add("error", f"bone '{shown}' is new; the game skeleton cannot take new bones yet", shown)
            continue
        seen.add(name)
        if locked and shown != name:
            rep.add("error", f"bone '{name}' was renamed to '{shown}'; soldier bones must keep their names", shown)
        moved = float(np.abs(gl.world[j][:3, 3] * model_gltf.FLIP - stock[name]).max())
        if moved > MOVE_TOL:
            rep.add("warning", f"bone '{name}' moved {moved * 100:.1f} cm; the game keeps the stock bone "
                               "position (moving bones is not written yet)", shown)
    for name in sorted(skel - seen):
        rep.add("error", f"bone '{name}' was deleted; the game skeleton needs it", name)


def _same_shape(a, b):
    return {tuple(x) for x in np.round(np.asarray(a, float), 4)} == {tuple(x) for x in np.round(np.asarray(b, float), 4)}


def _parts(rep, by, stock_cf, extras):
    stock = {}
    for _, _, mm in model_gltf.merged_meshes(stock_cf):
        pos = mm.positions()
        packed = next((t for u, _, t in mm.decl if u == 8), None) == 2      # 13-bit packed uvs
        for name, idx, _, _ in mm.parts:
            stock[name] = (pos[np.unique(idx)], packed)
    groups = extras.get("mrgms", [])
    edited = {}
    for k, parts in by.items():
        group_names = set(groups[k]["parts"]) if k < len(groups) else set()
        for p in parts:
            ref = stock.get(p["name"])
            if ref is None or p["name"] not in group_names:
                rep.add("warning", f"part '{p['name']}' is not in the stock model; it will not be in the game "
                                   "(rename it to a stock part name)", p["name"])
                continue
            n0, n1 = len(ref[0]), len(p["positions"])
            if n1 > 2 * n0:
                rep.add("warning", f"part '{p['name']}' has {n1} vertices, over twice the stock {n0}", p["name"])
            uv = np.asarray(p["uv"], float)
            if ref[1] and ((uv < 0) | (uv > 1)).any():
                rep.add("warning", f"part '{p['name']}' has texture coordinates outside 0..1; the game "
                                   "stores them clamped to 0..1", p["name"])
            edited[p["name"]] = not _same_shape(ref[0], p["positions"])
    for name, changed in edited.items():
        if not changed or "_LOD" in name:
            continue
        far = [f"{name}_LOD{k}" for k in (1, 2) if edited.get(f"{name}_LOD{k}") is False]
        if far:
            rep.add("warning", f"part '{name}' changed but {', '.join(far)} did not: far away, and on low "
                               "graphics settings (LOD2 only), the unit shows the stock shape", name)


def _textures(rep, d, extras):
    for stem, digest in sorted(extras.get("textures", {}).items()):
        path = os.path.join(d, stem + ".png")
        if not os.path.isfile(path):
            rep.add("warning", f"texture {stem}.png is missing; the stock texture stays", stem)
            continue
        if sha1(path) == digest:
            continue
        try:
            with Image.open(path) as im:
                im.load()
                w, h = im.size
        except OSError as e:
            rep.add("error", f"texture {stem}.png cannot be read: {e}", stem)
            continue
        if w & (w - 1) or h & (h - 1):
            rep.add("error", f"texture {stem}.png is {w}x{h}; the game needs power-of-two sizes "
                             "(256, 512, 1024, 2048)", stem)
            continue
        if max(w, h) > MAX_TEX:
            rep.add("warning", f"texture {stem}.png is {w}x{h}; over 2048 px uses a lot of video memory", stem)
        rep.changed_textures.append(stem)
