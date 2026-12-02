"""Edit an opened gun glTF without Blender (JSON + .bin), for the v4 tests."""
import json
import os

import numpy as np

from coh2mod import open_cmd

GUNS = {"rifle_mosin_nagant": r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant.rgm",
        "smg_ppsh41": r"art\armies\soviet\weapons\smg_ppsh41\smg_ppsh41.rgm",
        # diffuse outside the gun's own folder / a second diffuse not named after the gun (final review Important 2)
        "mg42_light": r"art\armies\german\weapons\mg42_light\mg42_light.rgm",
        "rifle_lee_enfield": r"art\armies\british\weapons\rifle_lee_enfield\rifle_lee_enfield.rgm"}
MUZZLE = "marker_mosin_nagant_sniper_muzzle"


def open_gun(fs, game, out_dir, stem="rifle_mosin_nagant"):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{stem}_stock.gltf")
    open_cmd.open_stock(fs, game, GUNS[stem], path)
    return path


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save(path, g):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(g, f)


def _marker_node(g, name):
    return next(k for k, n in enumerate(g["nodes"]) if n.get("extras", {}).get("coh2", {}).get("marker") == name)


def move_marker(path, name, dx=0.0, scale=None, parent=None, rename=None):
    """dx in glTF x (= -game x). parent: new parent node name ('' = scene root)."""
    g = _load(path)
    i = _marker_node(g, name)
    M = np.array(g["nodes"][i]["matrix"], float).reshape(4, 4).T
    M[0, 3] += dx
    if scale:
        M[:3, :3] *= scale
    g["nodes"][i]["matrix"] = M.T.ravel().tolist()
    if rename:
        g["nodes"][i]["name"] = rename
        g["nodes"][i]["extras"]["coh2"]["marker"] = rename
    if parent is not None:
        for n in g["nodes"]:
            if i in n.get("children", []):
                n["children"].remove(i)
        target = 0 if parent == "" else next(k for k, n in enumerate(g["nodes"]) if n.get("name") == parent)
        g["nodes"][target].setdefault("children", []).append(i)
    _save(path, g)


def delete_marker(path, name):
    g = _load(path)
    i = _marker_node(g, name)
    for n in g["nodes"]:
        if i in n.get("children", []):
            n["children"].remove(i)
    g["nodes"][i] = {"name": "unused"}          # keep indices stable
    _save(path, g)


def stretch_positions(path, x0, factor):
    """Every POSITION with glTF x > x0 (game x < -x0) moves to x0 + factor (x - x0). The Mosin barrel points along
    game -x = glTF +x."""
    g = _load(path)
    binp = os.path.join(os.path.dirname(path), g["buffers"][0]["uri"])
    with open(binp, "rb") as f:
        buf = bytearray(f.read())
    for m in g["meshes"]:
        acc = g["accessors"][m["primitives"][0]["attributes"]["POSITION"]]
        view = g["bufferViews"][acc["bufferView"]]
        off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        a = np.frombuffer(buf, np.float32, acc["count"] * 3, off).reshape(-1, 3).copy()
        front = a[:, 0] > x0
        a[front, 0] = x0 + factor * (a[front, 0] - x0)
        buf[off:off + a.nbytes] = a.tobytes()
        acc["min"], acc["max"] = a.min(0).tolist(), a.max(0).tolist()
    with open(binp, "wb") as f:
        f.write(bytes(buf))
    _save(path, g)


def weight_to(path, bone):
    """Every vertex of every skinned mesh weighted to bone (a joint of the skin): JOINTS_0 rewritten in the .bin."""
    g = _load(path)
    joints = g["skins"][0]["joints"]
    k = next(n for n, j in enumerate(joints) if g["nodes"][j].get("name") == bone)
    binp = os.path.join(os.path.dirname(path), g["buffers"][0]["uri"])
    with open(binp, "rb") as f:
        buf = bytearray(f.read())
    for m in g["meshes"]:
        at = m["primitives"][0]["attributes"]
        if "JOINTS_0" not in at:
            continue
        acc = g["accessors"][at["JOINTS_0"]]
        assert acc["componentType"] == 5123, acc           # u16, as open_model writes
        off = g["bufferViews"][acc["bufferView"]].get("byteOffset", 0) + acc.get("byteOffset", 0)
        a = np.frombuffer(buf, np.uint16, acc["count"] * 4, off).reshape(-1, 4).copy()
        a[:] = k
        buf[off:off + a.nbytes] = a.tobytes()
    with open(binp, "wb") as f:
        f.write(bytes(buf))
