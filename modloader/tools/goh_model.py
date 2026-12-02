"""Gates of Hell (Men of War engine) model reader: .mdl skeleton (text) + EPLY .ply meshes.

EPLY layout (measured 2026-10-03 on t3476_42\\body.ply):
  "EPLY", "BNDS" 6 x f32 (min xyz, max xyz),
  per mesh section: "MESH" u32 fvf (0x112), u32 first triangle, u32 triangle count, u32 ?, u32 colour,
      u8 len + material file name (e.g. "base.mtl"),
  "VERT" u32 count, u16 stride (48), u16 flags, vertices: pos 3f, normal 3f, uv 2f, tangent 3f + sign f,
  "INDX" u32 index count, u16 indices.
  Variants: the u32 colour after the MESH header is optional (detected by the .mtl name); fvf 0x1118 (tracks) is skinned: "SKIN"
  (u32 count + u8-length bone names) before MESH, u8 count + bone numbers after the material, 56-byte vertices
  (pos, f32 weight, 4 x u8 bones, normal, uv, tangent). Tracks are read rigid at rest pose.
Units: 20 per metre (t3476_42 hull bounds 108 x 59 units = 5.4 x 3.0 m). Z up.
.mdl: nested {bone "name" {Position x y z} | {matrix34 3 rows + position} | {orientation 3 rows}
      {LODView {VolumeView "x.ply"} ...}} ; child transforms are relative to the parent.
"""
import os
import re
import struct

import numpy as np

UNITS_PER_M = 20.0


def read_ply(path):
    d = open(path, "rb").read()
    if d[:4] != b"EPLY":
        raise ValueError(f"{path}: not an EPLY file")
    p = 4
    sections, verts, idx, stride = [], None, None, 0
    while p < len(d):
        tag = d[p:p + 4]
        p += 4
        if tag == b"BNDS":
            p += 24
        elif tag == b"MESH":
            fvf, first, count, unk = struct.unpack_from("<4I", d, p)
            p += 16
            # optional u32 colour: no flag predicts it reliably (survey of 3,108 ussr tank sections,
            # 2026-10-03), so detect it: a material name ("x.mtl", u8 length) either starts here or not
            n = d[p]
            if not (1 <= n < 64 and d[p + 1:p + 1 + n].lower().endswith(b".mtl")):
                p += 4
            n = d[p]
            sections.append({"first": first, "count": count, "material": d[p + 1:p + 1 + n].decode("latin-1"),
                             "fvf": fvf})
            p += 1 + n
            if fvf & 0x1000:                # skinned: u8 count + bone numbers (into the ASKI names)
                p += 1 + d[p]
        elif tag == b"VERT":
            nv, stride, flags = struct.unpack_from("<IHH", d, p)
            p += 8
            verts = np.frombuffer(d, np.float32, nv * stride // 4, p).reshape(nv, stride // 4)
            if stride == 56:                # skinned: pos, f32 weight, 4 x u8 bones, normal, uv, tangent
                verts = np.c_[verts[:, 0:3], verts[:, 5:]]
            p += nv * stride
        elif tag == b"INDX":
            ni = struct.unpack_from("<I", d, p)[0]
            p += 4
            idx = np.frombuffer(d, "<u2", ni, p).reshape(-1, 3).astype(np.int64)
            p += 2 * ni
        elif tag == b"SKIN":                # u32 count + u8-length bone names; tracks read rigid for now
            n = struct.unpack_from("<I", d, p)[0]
            p += 4
            for _ in range(n):
                p += 1 + d[p]
        else:
            break
    if verts is None or idx is None:
        raise ValueError(f"{path}: no VERT/INDX")
    return {"positions": verts[:, 0:3].astype(float), "normals": verts[:, 3:6].astype(float),
            "uv": verts[:, 6:8].astype(float), "indices": idx, "sections": sections, "stride": stride}


def _tokens(text):
    toks = re.findall(r'"[^"]*"|;[^\n]*|[{}]|[^\s{}";]+', text)
    return [t for t in toks if not t.startswith(";")]       # ';' comments, but not inside "id=body;"


def _parse(tokens, i):
    """{name args... children...} -> (node, next index). node = [name, [args], [children]]"""
    assert tokens[i] == "{"
    name, args, kids = tokens[i + 1], [], []
    i += 2
    while tokens[i] != "}":
        if tokens[i] == "{":
            kid, i = _parse(tokens, i)
            kids.append(kid)
        else:
            args.append(tokens[i].strip('"'))
            i += 1
    return [name, args, kids], i + 1


def read_mdl(path):
    """Return [{name, parent, local 4x4 (column vectors), world 4x4, meshes: [ply paths]}]."""
    toks = _tokens(open(path, encoding="latin-1").read())
    root, _ = _parse(toks, 0)
    folder = os.path.dirname(path)
    bones = []

    def walk(node, parent, pworld):
        name = node[1][-1] if node[1] else node[0]     # {bone revolute "turret"}: last arg is the name
        local = np.eye(4)
        meshes = []
        for k in node[2]:
            key = k[0].lower()
            vals = [float(x) for x in k[1]] if key in ("position", "matrix34", "orientation") else None
            if key == "position":
                local[:3, 3] = vals
            elif key == "orientation":
                local[:3, :3] = np.array(vals).reshape(3, 3).T
            elif key == "matrix34":
                local[:3, :3] = np.array(vals[:9]).reshape(3, 3).T
                local[:3, 3] = vals[9:12]
            elif key == "lodview":
                views = [v for v in k[2] if v[0].lower() == "volumeview"]
                if views:                      # first VolumeView = highest detail
                    meshes.append(os.path.join(folder, views[0][1][0]))
            elif key == "volumeview":
                meshes.append(os.path.join(folder, k[1][0]))
        world = pworld @ local
        me = len(bones)
        bones.append({"name": name, "parent": parent, "local": local, "world": world, "meshes": meshes})
        for k in node[2]:
            if k[0].lower() == "bone":
                walk(k, me, world)

    for k in root[2]:
        if k[0].lower() == "bone":
            walk(k, -1, np.eye(4))
    return bones


def load(mdl_path):
    """Bones + their meshes in world space, metres, still GoH axes (Z up)."""
    bones = read_mdl(mdl_path)
    parts = []
    for bi, b in enumerate(bones):
        for mp in b["meshes"]:
            if not os.path.exists(mp):
                continue
            m = read_ply(mp)
            W = b["world"]
            pos = (np.c_[m["positions"], np.ones(len(m["positions"]))] @ W.T)[:, :3] / UNITS_PER_M
            nrm = m["normals"] @ W[:3, :3].T
            parts.append({"bone": bi, "name": b["name"], "file": os.path.basename(mp), "positions": pos,
                          "normals": nrm, "uv": m["uv"], "indices": m["indices"], "sections": m["sections"]})
    return bones, parts
