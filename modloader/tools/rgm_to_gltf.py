"""Export a CoH2 soldier .rgm (merged mesh + skeleton) to glTF 2.0 for Blender.

The armature uses the game's bone names (metarig_*) at the bind pose, so a model weighted to it in
Blender goes back through char_import without a bone map. Coordinates: CoH2 is left-handed
(conscript: front +Z, left arm at -X), glTF right-handed -> X is mirrored and triangle winding
reversed on the way out (char_import mirrors back).

Usage: python rgm_to_gltf.py <in.rgm> <out.gltf> [texture.png] [--all-lods]
"""
import base64
import json
import os
import struct
import sys

import numpy as np

import relic_chunky as rc
import rgm_mesh

FLIP = np.array([-1.0, 1.0, 1.0])


def skeleton_world(cf):
    """[(name, parent index, world position)] from FOLD SKEL (local rotation rows + position,
    world = local x parent with row vectors)."""
    out, world = [], []
    for name, parent, f in rgm_mesh.skeleton(cf):
        loc = np.eye(4)
        loc[:3, :3] = np.array(f[0:9]).reshape(3, 3)
        loc[3, :3] = f[9:12]
        w = loc if parent < 0 else loc @ world[parent]
        world.append(w)
        out.append((name, parent, w[3, :3].copy()))
    return out


def export(rgm_path, out_path, texture=None, all_lods=False):
    cf = rc.load(rgm_path)
    mesh = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
    skin = [b[0] for b in mesh.skin_bones()]
    skel = skeleton_world(cf)
    names = [s[0] for s in skel]
    pos, nrm, uv = mesh.positions().astype(float), mesh.normals().astype(float), mesh.uvs()
    bi, bw = mesh.bones()
    joint_of_slot = np.array([names.index(n) if n in names else 0 for n in skin])

    buf, views, accessors = bytearray(), [], []

    def add(arr, comp, typ, target=None, minmax=False):
        data = np.ascontiguousarray(arr).tobytes()
        while len(buf) % 4:
            buf.append(0)
        views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(data),
                      **({"target": target} if target else {})})
        buf.extend(data)
        acc = {"bufferView": len(views) - 1, "componentType": comp, "count": len(arr), "type": typ}
        if minmax:
            acc["min"] = arr.min(0).tolist()
            acc["max"] = arr.max(0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    nodes = [{"name": "coh2_armature", "children": []}]
    for k, (name, parent, w) in enumerate(skel):
        local = (w - skel[parent][2]) if parent >= 0 else w
        nodes.append({"name": name, "translation": (local * FLIP).tolist(), "children": []})
    for k, (name, parent, w) in enumerate(skel):
        (nodes[parent + 1] if parent >= 0 else nodes[0])["children"].append(k + 1)
    joints = list(range(1, len(skel) + 1))
    ibm = np.zeros((len(skel), 4, 4), np.float32)
    for k, (_, _, w) in enumerate(skel):
        m = np.eye(4)
        m[:3, 3] = -(w * FLIP)
        ibm[k] = m.T            # glTF matrices are column-major
    ibm_acc = add(ibm.reshape(-1, 16), 5126, "MAT4")

    meshes, mesh_nodes = [], []
    for name, idx, _, _ in mesh.parts:
        if not all_lods and "lod" in name.lower():
            continue
        v = np.unique(idx)
        remap = np.full(len(pos), -1)
        remap[v] = np.arange(len(v))
        tri = remap[idx.reshape(-1, 3).astype(int)][:, ::-1]          # winding reversed with the mirror
        j = joint_of_slot[bi[v]]                                       # skin slot -> joint index
        prim = {"attributes": {
            "POSITION": add((pos[v] * FLIP).astype(np.float32), 5126, "VEC3", 34962, True),
            "NORMAL": add((nrm[v] * FLIP).astype(np.float32), 5126, "VEC3", 34962),
            "TEXCOORD_0": add(uv[v].astype(np.float32), 5126, "VEC2", 34962),
            "JOINTS_0": add(j.astype(np.uint16), 5123, "VEC4", 34962),
            "WEIGHTS_0": add(bw[v].astype(np.float32), 5126, "VEC4", 34962)},
            "indices": add(tri.astype(np.uint32).ravel(), 5125, "SCALAR", 34963)}
        if texture:
            prim["material"] = 0
        meshes.append({"name": name, "primitives": [prim]})
        mesh_nodes.append(len(nodes))
        nodes.append({"name": name, "mesh": len(meshes) - 1, "skin": 0})

    g = {"asset": {"version": "2.0", "generator": "coh2 modloader rgm_to_gltf"},
         "scene": 0, "scenes": [{"nodes": [0] + mesh_nodes}], "nodes": nodes, "meshes": meshes,
         "skins": [{"joints": joints, "inverseBindMatrices": ibm_acc, "skeleton": 1}],
         "accessors": accessors, "bufferViews": views}
    if texture:
        g["images"] = [{"uri": os.path.basename(texture)}]
        g["textures"] = [{"source": 0}]
        g["materials"] = [{"name": "coh2", "pbrMetallicRoughness": {
            "baseColorTexture": {"index": 0}, "metallicFactor": 0, "roughnessFactor": 1}}]
    binname = os.path.splitext(os.path.basename(out_path))[0] + ".bin"
    with open(os.path.join(os.path.dirname(os.path.abspath(out_path)), binname), "wb") as f:
        f.write(buf)
    g["buffers"] = [{"uri": binname, "byteLength": len(buf)}]
    with open(out_path, "w") as f:
        json.dump(g, f)
    return len(meshes), len(skel)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n, b = export(args[0], args[1], args[2] if len(args) > 2 else None, "--all-lods" in sys.argv)
    print(f"wrote {args[1]}: {n} parts, {b} bones")
