"""Bring a rigged glTF character onto the CoH2 soldier skeleton (metarig_*).

1. load all primitives in rest pose (gltf_load), metres
2. retarget: every source bone maps onto a CoH2 bone segment; each source bone gets a transform
   that moves its segment (joint -> child joint) onto the CoH2 segment (rotation + stretch along the
   bone), and vertices follow with the source skin weights (linear blend). This also puts the arms
   from T-pose into the CoH2 bind pose.
3. weights: source bone weights become CoH2 skin bone weights (arm bones split over the two CoH2
   halves by position along the bone).
The bone map (BONE_MAP) is per source rig; the one here is for the japan-soldier test model.
"""
import numpy as np

import gltf_load

# source joint -> (CoH2 segment start bone, CoH2 segment end bone or None, CoH2 weight bones)
# weight bones: one name, or two names = split along the segment (start half / end half)
BONE_MAP_JAPAN = {
    "Bone":     ("metarig_pelvis", "metarig_spine2", ["metarig_spine1"]),
    "Bone.001": ("metarig_spine2", "metarig_ribcage", ["metarig_spine2"]),
    "Bone.019": ("metarig_ribcage", "metarig_neck2", ["metarig_ribcage"]),
    "Bone.020": ("metarig_neck2", "metarig_head", ["metarig_neck2"]),
    "Bone.021": ("metarig_head", None, ["metarig_head"]),
    "Bone.005": ("metarig_larmcollarbone", "metarig_larmupper1", ["metarig_larmcollarbone"]),
    "Bone.006": ("metarig_larmupper1", "metarig_larmlower1", ["metarig_larmupper1", "metarig_larmupper2"]),
    "Bone.007": ("metarig_larmlower1", "metarig_larmpalm", ["metarig_larmlower1", "metarig_larmlower2"]),
    "Bone.047": ("metarig_larmpalm", None, ["metarig_larmpalm"]),
    "Bone.002": ("metarig_rarmcollarbone", "metarig_rarmupper1", ["metarig_rarmcollarbone"]),
    "Bone.003": ("metarig_rarmupper1", "metarig_rarmlower1", ["metarig_rarmupper1", "metarig_rarmupper2"]),
    "Bone.004": ("metarig_rarmlower1", "metarig_rarmpalm", ["metarig_rarmlower1", "metarig_rarmlower2"]),
    "Bone.031": ("metarig_rarmpalm", None, ["metarig_rarmpalm"]),
    "Bone.008": ("metarig_pelvis", None, ["metarig_pelvis"]),
    "Bone.014": ("metarig_lleg1", "metarig_lleg2", ["metarig_lleg1"]),
    "Bone.015": ("metarig_lleg2", "metarig_llegankle", ["metarig_lleg2"]),
    "Bone.016": ("metarig_llegankle", "metarig_llegtoe1", ["metarig_llegankle"]),
    "Bone.017": ("metarig_llegtoe1", None, ["metarig_llegtoe1"]),
    "Bone.009": ("metarig_rleg1", "metarig_rleg2", ["metarig_rleg1"]),
    "Bone.010": ("metarig_rleg2", "metarig_rlegankle", ["metarig_rleg2"]),
    "Bone.011": ("metarig_rlegankle", "metarig_rlegtoe1", ["metarig_rlegankle"]),
    "Bone.012": ("metarig_rlegtoe1", None, ["metarig_rlegtoe1"]),
}
# source child joint that marks the END of each mapped source bone (its segment end)
SEG_END_JAPAN = {"Bone": "Bone.001", "Bone.001": "Bone.019", "Bone.019": "Bone.020", "Bone.020": "Bone.021",
                 "Bone.005": "Bone.006", "Bone.006": "Bone.007", "Bone.007": "Bone.047",
                 "Bone.002": "Bone.003", "Bone.003": "Bone.004", "Bone.004": "Bone.031",
                 "Bone.014": "Bone.015", "Bone.015": "Bone.016", "Bone.016": "Bone.017",
                 "Bone.009": "Bone.010", "Bone.010": "Bone.011", "Bone.011": "Bone.012"}
# source bones that must move as part of another mapped bone. The japan rig hangs its face bones
# (jaw/mouth/cheeks, 800+ weighted vertices) off the NECK; mapped through the neck they were
# stretched with it and animated by neck2 -> smeared face in game (2026-10-03 19:35).
BONE_ALIAS_JAPAN = {b: "Bone.021" for b in ("Bone.022", "Bone.023", "Bone.024", "Bone.025",
                                            "Bone.028", "Bone.029", "Bone.030")}
IDENTITY_ALIAS = {"metarig_hat": "metarig_head"}   # in SKEL but not in the mesh's skin table
GIRTH = 1.12       # scale across bones (source is a slimmer, shorter soldier than CoH2's)


def _rot_between(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    if c < -0.999999:
        axis = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


class Character:
    def __init__(self, gltf_path, coh2_bones, bone_map=BONE_MAP_JAPAN, seg_end=SEG_END_JAPAN, unit=0.01,
                 alias=BONE_ALIAS_JAPAN):
        """coh2_bones: {name: world position} (from rgm_mesh skin_bones bind rows)."""
        self.g = gltf_load.Gltf(gltf_path)
        self.names = [n.get("name", "") for n in self.g.g["nodes"]]
        self.by_name = {n: i for i, n in enumerate(self.names)}
        self.coh2 = coh2_bones
        self.map = bone_map
        self.alias = alias
        self.seg_end = seg_end
        self.unit = unit
        # glTF is right-handed, CoH2 left-handed (conscript: front +Z, LEFT arm at -X; a glTF character
        # facing +Z has its left arm at +X). Mirror X, reverse triangle winding (2026-10-03).
        flip = np.array([-unit, unit, unit])
        self.prims = self._dedupe(list(self.g.primitives()))
        for p in self.prims:
            p["positions"] = p["positions"] * flip
            p["normals"] = p["normals"] * [-1, 1, 1]
            p["indices"] = p["indices"][:, ::-1].copy()
        self.jpos = {i: self.g.world[i][:3, 3] * flip for i in range(len(self.names))}
        # A model already rigged to the CoH2 skeleton (bones named metarig_*, e.g. weighted in Blender
        # to the armature from rgm_to_gltf.py) needs no bone map and no retarget: weights by name.
        skin_joints = [self.names[j] for sk in self.g.g.get("skins", []) for j in sk["joints"]]
        self.identity = bool(skin_joints) and all(n.startswith("metarig_") for n in skin_joints)
        if self.identity:
            self.alias = {}
            self.map = {n: (n, None, [IDENTITY_ALIAS.get(n, n)]) for n in skin_joints}
            self.seg_end = {}

    @staticmethod
    def _dedupe(prims):
        """Drop exact duplicate parts (the japan model has loose copies of attached parts)."""
        seen, out = {}, []
        for p in prims:
            key = (len(p["positions"]), tuple(np.round(p["positions"].mean(0), 3)), p["texture"])
            if key in seen:
                continue
            seen[key] = True
            out.append(p)
        return out

    def mapped(self, node):
        """Nearest mapped source bone at or above node."""
        i = node
        while i is not None:
            if self.names[i] in self.alias:
                return self.alias[self.names[i]]
            if self.names[i] in self.map:
                return self.names[i]
            i = self.g.parent.get(i)
        return "metarig_spine1" if self.identity else "Bone"   # unparented loose parts follow the spine

    def _rotation(self, src):
        start, end, _ = self.map[src]
        if end is None or src not in self.seg_end:
            par = self.g.parent.get(self.by_name[src])
            parent = self.mapped(par) if par is not None else src
            return self._rotation(parent) if parent != src else np.eye(3)
        h = self.jpos[self.by_name[src]]
        t = self.jpos[self.by_name[self.seg_end[src]]]
        return _rot_between(t - h, self.coh2[end] - self.coh2[start])

    def bone_transform(self, src):
        """(3x3 linear, source origin, target origin) moving source bone src onto its CoH2 segment.
        Bones without a segment (head, hands, toes) only take their parent's rotation, uniform scale
        GIRTH - a short source neck must not stretch the head."""
        if self.identity:
            return np.eye(3), np.zeros(3), np.zeros(3)
        start, end, _ = self.map[src]
        h = self.jpos[self.by_name[src]]
        H = self.coh2[start]
        R = self._rotation(src)
        if end is None or src not in self.seg_end:
            return R * GIRTH, h, H
        t = self.jpos[self.by_name[self.seg_end[src]]]
        d, D = t - h, self.coh2[end] - H
        u = d / np.linalg.norm(d)
        stretch = np.linalg.norm(D) / np.linalg.norm(d)
        S = GIRTH * (np.eye(3) - np.outer(u, u)) + stretch * np.outer(u, u)
        return R @ S, h, H

    def retarget(self):
        """Move all vertices onto the CoH2 skeleton. Sets p['coh2_positions'], p['src_bone']
        (n,4 source bone names via mapped()), keeps weights."""
        cache = {}
        for p in self.prims:
            n = len(p["positions"])
            out = np.zeros((n, 3))
            nout = np.zeros((n, 3))
            src = np.empty((n, 4), object)
            for c in range(4):
                for k in range(n):
                    src[k, c] = self.mapped(int(p["joints"][k, c]))
            for c in range(4):
                w = p["weights"][:, c:c + 1]
                for name in set(src[:, c]):
                    sel = src[:, c] == name
                    if name not in cache:
                        cache[name] = self.bone_transform(name)
                    L, h, H = cache[name]
                    out[sel] += w[sel] * ((p["positions"][sel] - h) @ L.T + H)
                    nout[sel] += w[sel] * (p["normals"][sel] @ np.linalg.inv(L))
            nl = np.linalg.norm(nout, axis=1, keepdims=True)
            p["coh2_positions"] = out
            p["coh2_normals"] = np.divide(nout, nl, out=np.zeros_like(nout), where=nl > 0)
            p["src_bone"] = src
        return self.prims

    def coh2_weights(self, skin_names):
        """Per primitive (n,4) skin slot indices + (n,4) uint8 weights summing to 255."""
        slot = {n: i for i, n in enumerate(skin_names)}
        for p in self.prims:
            n = len(p["positions"])
            acc = np.zeros((n, len(skin_names)))
            for c in range(4):
                for k in range(n):
                    w = p["weights"][k, c]
                    if w <= 0:
                        continue
                    name = p["src_bone"][k, c]
                    start, end, wb = self.map[name]
                    if len(wb) == 1:
                        acc[k, slot[wb[0]]] += w
                    else:   # split by position along the CoH2 segment
                        H, T = self.coh2[start], self.coh2[end]
                        t = np.clip(((p["coh2_positions"][k] - H) @ (T - H)) / ((T - H) @ (T - H)), 0, 1)
                        f = np.clip((t - 0.25) / 0.5, 0, 1)
                        acc[k, slot[wb[0]]] += w * (1 - f)
                        acc[k, slot[wb[1]]] += w * f
            lost = acc.sum(1) == 0          # source vertices without any weight -> spine1
            acc[lost, slot["metarig_spine1"]] = 1
            p["unweighted"] = int(lost.sum())
            top = np.argsort(-acc, 1)[:, :4]
            tw = np.take_along_axis(acc, top, 1)
            tw = tw / tw.sum(1, keepdims=True)
            q = np.round(tw * 255).astype(int)          # nearest: k/255 inputs come back exact
            q[:, 0] += 255 - q.sum(1)                   # rounding rest onto the main bone
            q[tw == 0] = 0
            top[tw == 0] = 1                            # unused slots: bone 1, weight 0 (like stock)
            p["coh2_bones"] = top.astype(np.uint8)
            p["coh2_bone_weights"] = q.astype(np.uint8)
        return self.prims

    def atlas(self, size=1024, cells=4, pad=8):
        """Pack every primitive's texture into one size x size sheet (cells x cells grid, each
        texture scaled into its cell with pad pixels of edge colour against mip bleeding).
        Sets p['atlas_uv']. Returns the RGBA Pillow image."""
        from PIL import Image
        texs = sorted({p["texture"] for p in self.prims if p["texture"]})
        if len(texs) == 1:      # one texture (e.g. painted in Blender): full size, uvs unchanged
            for p in self.prims:
                p["atlas_uv"] = np.clip(p["uv"], 0, 1)
            return Image.open(texs[0]).convert("RGBA").resize((size, size), Image.LANCZOS)
        if len(texs) > cells * cells:
            raise ValueError(f"{len(texs)} textures do not fit a {cells}x{cells} atlas")
        cell = size // cells
        inner = cell - 2 * pad
        sheet = Image.new("RGBA", (size, size), (0, 0, 0, 255))
        where = {}
        for k, path in enumerate(texs):
            cx, cy = k % cells, k // cells
            img = Image.open(path).convert("RGBA").resize((inner, inner), Image.LANCZOS)
            padded = Image.new("RGBA", (cell, cell))
            padded.paste(img.resize((cell, cell), Image.NEAREST), (0, 0))   # edge colours under the pad
            padded.paste(img, (pad, pad))
            sheet.paste(padded, (cx * cell, cy * cell))
            where[path] = (cx * cell + pad, cy * cell + pad)
        for p in self.prims:
            ox, oy = where.get(p["texture"], (pad, pad))
            uv = np.clip(p["uv"], 0, 1)
            p["atlas_uv"] = np.c_[(ox + uv[:, 0] * inner) / size, (oy + uv[:, 1] * inner) / size]
        return sheet

    def coh2_part(self, name):
        """All primitives merged into one rgm_build part (call retarget, coh2_weights, atlas first)."""
        pos, nrm, uv, bones, wts, idx, base = [], [], [], [], [], [], 0
        for p in self.prims:
            pos.append(p["coh2_positions"]); nrm.append(p["coh2_normals"]); uv.append(p["atlas_uv"])
            bones.append(p["coh2_bones"]); wts.append(p["coh2_bone_weights"])
            idx.append(p["indices"] + base)
            base += len(p["positions"])
        return dict(name=name, positions=np.concatenate(pos), normals=np.concatenate(nrm),
                    uv=np.concatenate(uv), bones=np.concatenate(bones), weights=np.concatenate(wts),
                    indices=np.concatenate(idx))


def placeholder_part(name, at, slot):
    """A part with one invisible triangle (3 identical vertices) - for stock part names the rgo
    expects (hat, accessories) that the new character does not have."""
    z = np.zeros((3, 3))
    return dict(name=name, positions=z + at, normals=z + [0, 1, 0], uv=np.zeros((3, 2)),
                bones=np.tile([slot, 1, 1, 1], (3, 1)).astype(np.uint8),
                weights=np.tile([255, 0, 0, 0], (3, 1)).astype(np.uint8), indices=np.array([[0, 1, 2]]))
