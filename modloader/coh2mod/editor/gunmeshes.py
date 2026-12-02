"""The Model row of a new unit's weapon copy (v4 spec 5): which gunmeshes fit the gun the weapon shows."""
import json
import os

from .. import checks
from ..parts import guns


def _verts(gltf):
    with open(gltf, encoding="utf-8") as f:
        g = json.load(f)
    return sum(g["accessors"][p["attributes"]["POSITION"]]["count"]
               for m in g.get("meshes", []) for p in m["primitives"] if "POSITION" in p["attributes"])


def _edited(gm):
    d = os.path.dirname(gm.mesh)
    return any(os.path.isfile(p := os.path.join(d, stem + ".png")) and checks.sha1(p) != sha
               for stem, sha in gm.textures.items())


def stock_of(fs, gm):
    """The stock gun path (art\\...\\x\\x) a gunmesh copies, or None when its copy names no stock gun."""
    try:
        return guns.find_gun(fs, gm.copy)
    except LookupError:
        return None


def options(proj, fs, stock_gun):
    out = []
    for gm in sorted(proj.gunmeshes, key=lambda m: m.key):
        s = stock_of(fs, gm)
        if stock_gun and s and s.lower() == stock_gun.lower():
            out.append({"name": gm.key, "verts": _verts(gm.mesh), "edited_texture": _edited(gm)})
    return out
