"""Minimal glTF 2.0 (.gltf + .bin) loader: meshes in world space (rest pose), skin weights,
node hierarchy. Enough to bring a rigged character into rgm_mesh. numpy only."""
import base64
import json
import os

import numpy as np

COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _quat_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def node_local(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    m[:3, :3] = _quat_mat(n.get("rotation", [0, 0, 0, 1])) * np.array(n.get("scale", [1, 1, 1]))
    m[:3, 3] = n.get("translation", [0, 0, 0])
    return m


class Gltf:
    def __init__(self, path):
        self.dir = os.path.dirname(os.path.abspath(path))
        self.g = json.load(open(path, encoding="utf-8"))
        self.buffers = []
        for b in self.g["buffers"]:
            uri = b["uri"]
            if uri.startswith("data:"):
                self.buffers.append(base64.b64decode(uri.split(",", 1)[1]))
            else:
                self.buffers.append(open(os.path.join(self.dir, uri), "rb").read())
        nodes = self.g["nodes"]
        self.parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        self.world = [None] * len(nodes)
        for i in range(len(nodes)):
            self._world(i)

    def _world(self, i):
        if self.world[i] is None:
            loc = node_local(self.g["nodes"][i])
            p = self.parent.get(i)
            self.world[i] = loc if p is None else self._world(p) @ loc
        return self.world[i]

    def accessor(self, i):
        a = self.g["accessors"][i]
        bv = self.g["bufferViews"][a["bufferView"]]
        dt = np.dtype(COMP[a["componentType"]])
        n = NCOMP[a["type"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0) or dt.itemsize * n
        buf = self.buffers[bv["buffer"]]
        raw = np.frombuffer(buf, np.uint8, stride * (a["count"] - 1) + dt.itemsize * n, off)
        arr = np.lib.stride_tricks.as_strided(raw, (a["count"], dt.itemsize * n), (stride, 1)).copy()
        out = arr.view(dt).reshape(a["count"], n)
        if a.get("normalized"):
            out = out.astype(np.float32) / np.iinfo(dt).max
        return out

    def image_path(self, tex_index):
        img = self.g["images"][self.g["textures"][tex_index]["source"]]
        return os.path.join(self.dir, img["uri"])

    def primitives(self):
        """Yield dicts: node name, positions (world, rest), normals, uv, indices (n,3), material
        texture path, joints (n,4) as NODE indices, weights (n,4) - rigid parts get their
        parent node with weight 1."""
        g = self.g
        skins = g.get("skins", [])
        for ni, node in enumerate(g["nodes"]):
            if "mesh" not in node:
                continue
            for pr in g["meshes"][node["mesh"]]["primitives"]:
                at = pr["attributes"]
                pos = self.accessor(at["POSITION"]).astype(float)
                nrm = self.accessor(at["NORMAL"]).astype(float) if "NORMAL" in at else np.zeros_like(pos)
                uv = self.accessor(at["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in at else np.zeros((len(pos), 2))
                idx = self.accessor(pr["indices"]).reshape(-1, 3).astype(int)
                if "skin" in node and "JOINTS_0" in at:
                    sk = skins[node["skin"]]
                    jl = np.array(sk["joints"])
                    joints = jl[self.accessor(at["JOINTS_0"]).astype(int)]
                    weights = self.accessor(at["WEIGHTS_0"]).astype(float)
                    # rest pose: skinning with joint world x inverse bind
                    ib = self.accessor(sk["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
                    mats = np.array([self.world[j] for j in jl]) @ ib
                    local = joints * 0
                    for k, j in enumerate(jl):
                        local[joints == j] = k
                    ph = np.c_[pos, np.ones(len(pos))]
                    wp = np.zeros_like(pos)
                    wn = np.zeros_like(pos)
                    for c in range(4):
                        M = mats[local[:, c]]
                        wp += weights[:, c:c + 1] * np.einsum("nij,nj->ni", M, ph)[:, :3]
                        wn += weights[:, c:c + 1] * np.einsum("nij,nj->ni", M[:, :3, :3], nrm)
                    pos, nrm = wp, wn
                else:
                    W = self.world[ni]
                    pos = (np.c_[pos, np.ones(len(pos))] @ W.T)[:, :3]
                    nrm = nrm @ W[:3, :3].T
                    par = self.parent.get(ni, ni)
                    joints = np.full((len(pos), 4), par)
                    weights = np.zeros((len(pos), 4))
                    weights[:, 0] = 1
                nl = np.linalg.norm(nrm, axis=1, keepdims=True)
                nrm = np.divide(nrm, nl, out=np.zeros_like(nrm), where=nl > 0)
                mat = g["materials"][pr["material"]] if "material" in pr else {}
                tex = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture", {}).get("index")
                yield dict(name=node.get("name", f"node{ni}"), node=ni, positions=pos, normals=nrm, uv=uv,
                           indices=idx, texture=self.image_path(tex) if tex is not None else None,
                           joints=joints, weights=weights)
