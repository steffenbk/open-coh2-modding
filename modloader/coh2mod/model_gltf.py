"""Stock model (.rgm) <-> glTF 2.0 for the Blender add-on (spec 2026-10-04-coh2-blender-addon-design.md).

open_model: every merged mesh (FOLD MRGM) becomes glTF mesh nodes, one per part (LODs included), the
skeleton (FOLD SKEL) becomes joint nodes. CoH2 is left-handed (front +Z, left -X): X is mirrored and
triangle winding reversed on the way out, undone on the way back. Our info rides in extras.coh2:
scene {schema, game_build, model, kind, bones, mrgms}, mesh node {mrgm, part}, bone node {bone}.
read_gltf / to_rgm go back by rebuilding each merged mesh with rgm_build on the stock file.
"""
import json
import os
import re
import struct

import numpy as np

from . import _deps  # noqa: F401
from . import mrks
import rgm_mesh
import relic_chunky as rc
from rgm_to_gltf import skeleton_world

SCHEMA = 1
FLIP = np.array([-1.0, 1.0, 1.0])
_S = np.diag([-1.0, 1.0, 1.0, 1.0])        # FLIP as a 4x4: game space <-> glTF space (its own inverse)
MARKER_TOL = 1e-5                          # a marker closer than this to its stock matrix keeps its stock bytes
FLOAT, U8, U16, U32 = 5126, 5121, 5123, 5125
# vertex elements rebuilt from geometry; any other usage (6 RGBA-like, 10, 14 packed, seen in the
# 2026-10-04 table) rides through glTF as raw bytes in custom attribute _COH2_U<usage>
DERIVED = {0, 1, 2, 3, 4, 5, 8, 9}
RAW_PREFIX = "_COH2_U"


def pack_u16(raw):
    """(n, 4) u8 -> (n, 2) float32 holding two little-endian u16. Blender 4.2's glTF importer turns a
    u8 VEC4 custom attribute into a byte colour and exports it clamped to 1.0 (pak_40, 2026-10-04);
    a float VEC2 comes back exact (861/861 rows)."""
    r = np.asarray(raw, np.uint8).astype(np.float32)
    return np.stack([r[:, 0] + 256 * r[:, 1], r[:, 2] + 256 * r[:, 3]], 1).astype(np.float32)


def unpack_u16(pairs, what):
    """Inverse of pack_u16. what: the attribute name, for the error message."""
    p = np.asarray(pairs, float)
    if p.ndim != 2 or p.shape[1] != 2:
        raise ValueError(f"{what}: expected 2 numbers per vertex, got shape {p.shape}")
    q = np.round(p)
    if (np.abs(p - q) > 1e-3).any() or (q < 0).any() or (q > 65535).any():
        raise ValueError(f"{what}: values are not whole numbers 0..65535 (was the attribute edited?)")
    q = q.astype(np.uint16)
    return np.stack([q[:, 0] & 255, q[:, 0] >> 8, q[:, 1] & 255, q[:, 1] >> 8], 1).astype(np.uint8)


UV_TOP = "_COH2_TOPBITS"    # float VEC2 (top bits of packed uv byte 3, same for uv2); see rgm_build.encode_vertices


def _uv_top(mesh):
    """(n, 4) u8 [top bits uv, top bits uv2, 0, 0] when any packed uv is not the usual 0b111, else None."""
    out = np.zeros((len(mesh.vertices), 4), np.uint8)
    out[:, :2] = 7
    odd = False
    for k, u in enumerate((8, 9)):
        t = next((t for x, _, t in mesh.decl if x == u), None)
        if t == 2:
            out[:, k] = mesh.vertices[:, mesh.offset(u) + 3] >> 5
            odd |= bool((out[:, k] != 7).any())
    return out if odd else None


def _raw_elements(mesh):
    """{attribute name: (n, 4) u8} for the elements we cannot derive. Wider elements (usage 14 is 16
    bytes on fallshirmjager, pak_40) go in 4-byte chunks: _COH2_U14, _COH2_U14_1, _COH2_U14_2, ..."""
    out, off = {}, 0
    for u, _, t in mesh.decl:
        size = rgm_mesh.SIZE[t]
        if u not in DERIVED:
            if size % 4:
                raise ValueError(f"vertex element usage {u} is {size} bytes; raw elements ride through in 4-byte chunks")
            for k in range(size // 4):
                out[f"{RAW_PREFIX}{u}" + (f"_{k}" if k else "")] = mesh.vertices[:, off + 4 * k:off + 4 * k + 4]
        off += size
    return out


def _raw_from_attrs(at, read):
    """Inverse of _raw_elements: {usage: (n, size) u8} from the glTF attributes."""
    chunks = {}
    for name, a in at.items():
        if name.startswith(RAW_PREFIX):
            u, _, k = name[len(RAW_PREFIX):].partition("_")
            chunks.setdefault(int(u), {})[int(k or 0)] = unpack_u16(read(a), name)
    out = {}
    for u, c in chunks.items():
        if sorted(c) != list(range(len(c))):
            raise ValueError(f"raw vertex element usage {u}: chunks {sorted(c)} are not 0..{len(c) - 1}")
        out[u] = np.concatenate([c[k] for k in range(len(c))], axis=1)
    return out


def merged_meshes(cf):
    """[(MRGM chunk, big DATA chunk, MergedMesh)] in file order."""
    out = []
    for m in (c for c in cf.walk() if c.tag == b"MRGM"):
        big = max((c for c in m.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
        out.append((m, big, rgm_mesh.MergedMesh(big.data)))
    return out


_MAP_BUILDING = re.compile(r"(^|\\)art\\environment\\buildings\\[^\\]+\\buildings\\")


def kind_of_path(rel):
    low = rel.lower().replace("/", "\\")
    if _MAP_BUILDING.search(low):            # buildings spec: art\environment\buildings\<set>\buildings\<name>\...
        return "building"
    # \vehicles\ before \weapons\: vehicle guns stay "vehicle" (out of v4 scope)
    return ("soldier" if "\\soldiers\\" in low else "vehicle" if "\\vehicles\\" in low
            else "gun" if "\\weapons\\" in low else "prop")


def model_kind(rel, cf):
    mms = merged_meshes(cf)
    if not mms:
        return "empty", "none"
    kind = kind_of_path(rel)
    if not any(mm.skin_bones() for _, _, mm in mms):
        return kind, "none"
    return kind, "movable" if kind == "vehicle" else "locked"


class _Writer:
    def __init__(self):
        self.buf, self.views, self.accessors = bytearray(), [], []

    def add(self, arr, comp, typ, target=None, minmax=False):
        data = np.ascontiguousarray(arr).tobytes()
        while len(self.buf) % 4:
            self.buf.append(0)
        self.views.append({"buffer": 0, "byteOffset": len(self.buf), "byteLength": len(data),
                           **({"target": target} if target else {})})
        self.buf.extend(data)
        acc = {"bufferView": len(self.views) - 1, "componentType": comp, "count": len(arr), "type": typ}
        if minmax:
            acc["min"] = arr.min(0).tolist()
            acc["max"] = arr.max(0).tolist()
        self.accessors.append(acc)
        return len(self.accessors) - 1


_MERGED = re.compile(rb"\[(.*?),(.*?)\]")


def _var(data):
    """DATA \\0VAR payload -> (name, texture path or None). Layout (retexture docstring, 2026-10-03):
    u32 len, name, u32 type (9 = texture), u32 len, path + NUL."""
    n = struct.unpack_from("<I", data, 0)[0]
    name = data[4:4 + n].decode("ascii", "replace")
    if struct.unpack_from("<I", data, 4 + n)[0] != 9:
        return name, None
    m = struct.unpack_from("<I", data, 8 + n)[0]
    return name, data[12 + n:12 + n + m].rstrip(b"\0").decode("ascii", "replace")


def material_diffuse(cf):
    """{FOLD MTRL name: its diffusetex path or None}."""
    out = {}
    for mat in (c for c in cf.walk() if c.kind == b"FOLD" and c.tag == b"MTRL"):
        tex = None
        for c in mat.children:
            if c.kind == b"DATA" and c.tag == b"\0VAR":
                name, path = _var(c.data)
                if name == "diffusetex":
                    tex = path
        out[mat.name.rstrip(b"\0").decode("ascii", "replace")] = tex
    return out


def mrgm_diffuse(cf):
    """Per MRGM the material's diffusetex path. MRGM name 'merged material-[<mesh>,<MTRL name>]'
    names its FOLD MTRL (t34_76: 5 materials, conscript: 1; measured 2026-10-04)."""
    tex = material_diffuse(cf)
    out = []
    for m, _, _ in merged_meshes(cf):
        hit = _MERGED.search(m.name)
        out.append(tex.get(hit.group(2).decode("ascii", "replace")) if hit else None)
    return out


def model_skeleton(cf, mms=None):
    """[(name, parent, world position)] of the glTF joints: FOLD SKEL plus skin-only names as extra roots."""
    if not any(c.tag == b"SKEL" for c in cf.walk()):
        return []
    skel = skeleton_world(cf)
    # skin slot 0 is "identity" on every stock skinned mesh and is not in FOLD SKEL (conscript,
    # t34_76, 2026-10-04); weights on it are real, so it (and any other skin-only name) becomes an
    # extra root joint at the origin, else it would come back as another bone
    known = {s[0] for s in skel}
    for _, _, mm in (merged_meshes(cf) if mms is None else mms):
        for b in mm.skin_bones():
            if b[0] not in known:
                known.add(b[0])
                skel.append((b[0], -1, np.zeros(3)))
    return skel


def open_model(cf, rel, out_path, game_build="4.0.24336.0", extra=None, materials=None, markers=None, kind=None):
    """kind: overrides model_kind's kind (not its bone rule), e.g. a squad's own model under \\weapons\\ stays a
    prop (v4 spec 1: team weapons out of scope)."""
    found, bone_rule = model_kind(rel, cf)
    kind = kind or found
    if kind == "empty":
        raise ValueError(f"no merged mesh in {rel}")
    mms = merged_meshes(cf)
    skel = model_skeleton(cf, mms) if bone_rule != "none" else []
    names = [s[0] for s in skel]
    w = _Writer()

    nodes = [{"name": "coh2_armature" if skel else "coh2_model", "children": []}]
    for name, parent, wp in skel:
        local = (wp - skel[parent][2]) if parent >= 0 else wp
        nodes.append({"name": name, "translation": (local * FLIP).tolist(), "children": [],
                      "extras": {"coh2": {"bone": name}}})
    for k, (_, parent, _) in enumerate(skel):
        (nodes[parent + 1] if parent >= 0 else nodes[0])["children"].append(k + 1)
    # gun markers (v4): one node per MRKS marker, child of its bone node (bone nodes carry only a translation)
    bone_node = {name: k + 1 for k, (name, _, _) in enumerate(skel)}
    bone_world = {name: wp for name, _, wp in skel}
    for name, parent, M in (markers or []):
        local = _S @ M @ _S
        if parent in bone_node:
            local[:3, 3] -= bone_world[parent] * FLIP
        nodes.append({"name": name, "matrix": local.T.ravel().tolist(),
                      "extras": {"coh2": {"marker": name, "parent": parent}}})
        (nodes[bone_node[parent]] if parent in bone_node else nodes[0])["children"].append(len(nodes) - 1)
    skins = []
    if skel:
        ibm = np.zeros((len(skel), 4, 4), np.float32)
        for k, (_, _, wp) in enumerate(skel):
            m = np.eye(4)
            m[:3, 3] = -(wp * FLIP)
            ibm[k] = m.T            # glTF matrices are column-major
        skins = [{"joints": list(range(1, len(skel) + 1)),
                  "inverseBindMatrices": w.add(ibm.reshape(-1, 16), FLOAT, "MAT4"), "skeleton": 1}]

    images, gl_materials, mat_of = [], [], {}
    for f in (materials or []):
        if f and f not in mat_of:
            images.append({"uri": f})
            gl_materials.append({"name": os.path.splitext(f)[0], "pbrMetallicRoughness": {
                "baseColorTexture": {"index": len(images) - 1}, "metallicFactor": 0.0}})
            mat_of[f] = len(gl_materials) - 1

    meshes, mesh_nodes, verts, mrgm_info = [], [], 0, []
    for i, (_, _, mesh) in enumerate(mms):
        skin = [b[0] for b in mesh.skin_bones()]
        mrgm_info.append({"index": i, "parts": [p[0] for p in mesh.parts], "skinned": bool(skin)})
        pos, nrm, uv = mesh.positions().astype(float), mesh.normals().astype(float), mesh.uvs()
        has_uv2 = any(u == 9 for u, _, _ in mesh.decl)
        if skin:
            bi, bw = mesh.bones()
            joint_of_slot = np.array([names.index(n) if n in names else 0 for n in skin])
        for name, idx, _, _ in mesh.parts:
            v = np.unique(idx)
            remap = np.full(len(pos), -1)
            remap[v] = np.arange(len(v))
            tri = remap[idx.reshape(-1, 3).astype(int)][:, ::-1]          # winding reversed with the mirror
            attrs = {"POSITION": w.add((pos[v] * FLIP).astype(np.float32), FLOAT, "VEC3", 34962, True),
                     "NORMAL": w.add((nrm[v] * FLIP).astype(np.float32), FLOAT, "VEC3", 34962),
                     "TEXCOORD_0": w.add(uv[v].astype(np.float32), FLOAT, "VEC2", 34962)}
            if has_uv2:
                attrs["TEXCOORD_1"] = w.add(_uv2(mesh)[v].astype(np.float32), FLOAT, "VEC2", 34962)
            top = _uv_top(mesh)
            if top is not None:
                attrs[UV_TOP] = w.add(top[v][:, :2].astype(np.float32), FLOAT, "VEC2", 34962)
            for attr, raw in _raw_elements(mesh).items():
                attrs[attr] = w.add(pack_u16(raw[v]), FLOAT, "VEC2", 34962)
            node = {"name": name, "extras": {"coh2": {"mrgm": i, "part": name}}}
            if skin and skins:
                attrs["JOINTS_0"] = w.add(joint_of_slot[bi[v]].astype(np.uint16), U16, "VEC4", 34962)
                attrs["WEIGHTS_0"] = w.add(bw[v].astype(np.float32), FLOAT, "VEC4", 34962)
                node["skin"] = 0
            meshes.append({"name": name, "primitives": [
                {"attributes": attrs, "indices": w.add(tri.astype(np.uint32).ravel(), U32, "SCALAR", 34963)}]})
            if materials and materials[i] in mat_of:
                meshes[-1]["primitives"][0]["material"] = mat_of[materials[i]]
            node["mesh"] = len(meshes) - 1
            mesh_nodes.append(len(nodes))
            nodes.append(node)
            verts += len(v)

    extras = {"coh2": {"schema": SCHEMA, "game_build": game_build, "model": rel, "kind": kind,
                       "bones": bone_rule, "mrgms": mrgm_info, **(extra or {})}}
    if markers:
        extras["coh2"]["markers"] = [m[0] for m in markers]
    g = {"asset": {"version": "2.0", "generator": "coh2mod model_gltf"},
         "scene": 0, "scenes": [{"nodes": [0] + mesh_nodes, "extras": extras}], "nodes": nodes,
         "meshes": meshes, "accessors": w.accessors, "bufferViews": w.views}
    if images:
        g["images"] = images
        g["textures"] = [{"source": k} for k in range(len(images))]
        g["materials"] = gl_materials
    if skins:
        g["skins"] = skins
    binname = os.path.splitext(os.path.basename(out_path))[0] + ".bin"
    with open(os.path.join(os.path.dirname(os.path.abspath(out_path)), binname), "wb") as f:
        f.write(w.buf)
    g["buffers"] = [{"uri": binname, "byteLength": len(w.buf)}]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(g, f)
    return {"kind": kind, "bones": bone_rule, "mrgms": len(mms), "parts": len(mesh_nodes),
            "joints": len(skel), "verts": verts}


def _uv2(mesh):
    """Second texture coordinate (usage 9), decoded like rgm_mesh.MergedMesh.uvs."""
    o = mesh.offset(9)
    if next(t for u, _, t in mesh.decl if u == 9) == 3:
        return mesh.vertices[:, o:o + 8].copy().view("<f4").reshape(-1, 2).astype(float)
    b = mesh.vertices[:, o:o + 4].astype(np.int32)
    return np.stack([(b[:, 2] << 5 | b[:, 3] & 31) / 8191, (b[:, 1] << 5 | b[:, 0]) / 8191], 1)


from gltf_load import Gltf  # noqa: E402
import rgm_build  # noqa: E402


def weights_u8(w):
    """Float weights (n,4) -> u8 (n,4) summing to 255, largest remainder (stock weights come back exact)."""
    w = np.clip(np.asarray(w, float), 0, None)
    s = w.sum(1, keepdims=True)
    if (s[:, 0] <= 0).any():
        raise ValueError(f"{int((s[:, 0] <= 0).sum())} vertices have no bone weight")
    f = w / s * 255
    out = np.floor(f + 1e-9).astype(int)
    rest = 255 - out.sum(1)
    order = np.argsort(-(f - out), 1, kind="stable")
    rows = np.arange(len(w))
    for k in range(4):
        add = rest > k
        out[rows[add], order[add, k]] += 1
    return out.astype(np.uint8)


def _top_bits(a):
    t = np.round(np.asarray(a, float)).astype(np.uint8)
    return {8: t[:, 0], 9: t[:, 1]}


def read_gltf(path):
    gl = Gltf(path)
    g = gl.g
    scene = g["scenes"][g.get("scene", 0)]
    extras = scene.get("extras", {}).get("coh2")
    if not extras or extras.get("schema") != SCHEMA:
        raise ValueError(f"{os.path.basename(path)}: not a CoH2 model file (made by 'Start from stock')")
    bone_of_node = {i: n["extras"]["coh2"]["bone"] for i, n in enumerate(g["nodes"])
                    if "bone" in n.get("extras", {}).get("coh2", {})}
    by = {}
    for ni, node in enumerate(g["nodes"]):
        if "mesh" not in node:
            continue
        info = node.get("extras", {}).get("coh2")
        if not info or "mrgm" not in info:
            raise ValueError(f"object '{node.get('name', ni)}' is not a part of the stock model (not from "
                             f"'Start from stock'); join it into a stock part (select it, then the part, Ctrl+J)")
        W = gl.world[ni]
        prims = g["meshes"][node["mesh"]]["primitives"]
        if len(prims) != 1:     # Blender splits a mesh per material slot
            raise ValueError(f"mesh '{node.get('name', ni)}' has {len(prims)} materials; a game part takes one")
        if any(p["name"] == info["part"] for p in by.get(info["mrgm"], [])):
            raise ValueError(f"part '{info['part']}' is in the file twice (duplicated object "
                             f"'{node.get('name', ni)}'?); each game part can be used once")
        for pr in prims:
            at = pr["attributes"]
            pos = gl.accessor(at["POSITION"]).astype(float)
            nrm = gl.accessor(at["NORMAL"]).astype(float)
            if not np.array_equal(W, np.eye(4)):    # the multiply turns -0.0 into +0.0: skip when unmoved
                pos = (np.c_[pos, np.ones(len(pos))] @ W.T)[:, :3]
                nrm = nrm @ W[:3, :3].T
                # only a moved/scaled node needs normals made unit again. Stock byte normals are
                # 0.998..1.010 long (rescaling moves 36% one byte step, conscript) and some are ~0
                # (bren_carrier: 14 of length 0.007), so unmoved normals are kept exactly (2026-10-04)
                nl = np.linalg.norm(nrm, axis=1, keepdims=True)
                off = (np.abs(nl - 1) > 0.02) & (nl > 0.1)
                nrm = np.where(off, nrm / np.where(nl > 0, nl, 1), nrm)
            pos, nrm = pos * FLIP, nrm * FLIP
            part = {"name": info["part"], "positions": pos, "normals": nrm,
                    "uv": gl.accessor(at["TEXCOORD_0"]).astype(float),
                    "uv2": gl.accessor(at["TEXCOORD_1"]).astype(float) if "TEXCOORD_1" in at else None,
                    "indices": gl.accessor(pr["indices"]).reshape(-1, 3).astype(int)[:, ::-1],
                    "joints": None, "weights": None,
                    "extra": _raw_from_attrs(at, gl.accessor),
                    "uv_top": _top_bits(gl.accessor(at[UV_TOP])) if UV_TOP in at else None}
            if "JOINTS_0" in at and "skin" in node:
                jl = g["skins"][node["skin"]]["joints"]
                names = np.array([bone_of_node.get(j, g["nodes"][j].get("name", "")) for j in jl], dtype=object)
                part["joints"] = names[gl.accessor(at["JOINTS_0"]).astype(int)]
                part["weights"] = gl.accessor(at["WEIGHTS_0"]).astype(float)
            by.setdefault(info["mrgm"], []).append(part)
    return extras, by


def match_group(names, stock_parts):
    """Index of the glTF merged mesh whose stock part list holds every part of a template merged
    mesh: the same list first (ArtHigh), else the smallest list holding them all (ArtLow conscript =
    the LOD2 parts only; ArtLow t34_76 = the same 5 groups in another order, measured 2026-10-04)."""
    want = set(names)
    fits = [k for k, s in enumerate(stock_parts) if want <= set(s)]
    if not fits:
        shown = sorted(want)
        raise ValueError(f"no mesh group in the glTF holds the stock parts {', '.join(shown[:4])}"
                         + (" ..." if len(shown) > 4 else "") + " (made from another model?)")
    same = [k for k in fits if set(stock_parts[k]) == want]
    return same[0] if same else min(fits, key=lambda k: len(stock_parts[k]))


def _placeholder(name, at, nskin, raw_decl):
    """One invisible triangle (3 identical vertices) at the stock part centre: the game may look a
    part up by name (char_import.placeholder_part does the same for the character route)."""
    z = np.zeros((3, 3))
    filler = 1 if nskin > 1 else 0         # stock zero-weight bone columns hold slot 1 (2026-10-04)
    return {"name": name, "positions": z + np.asarray(at, float), "normals": z + [0, 1, 0],
            "uv": np.zeros((3, 2)), "uv2": None, "indices": np.array([[0, 1, 2]]),
            "bones": np.tile([0, filler, filler, filler], (3, 1)).astype(np.uint8),
            "weights": np.tile([255, 0, 0, 0], (3, 1)).astype(np.uint8),
            "extra": {u: np.zeros((3, size), np.uint8) for u, size in raw_decl}, "uv_top": None}


def _game_part(p, skin, slot, raw_decl):
    """glTF part dict -> rgm_build part dict for one merged mesh."""
    n = len(p["positions"])
    if skin:
        if p["weights"] is None:
            raise ValueError(f"part '{p['name']}' has no bone weights (the model needs them)")
        used = p["weights"] > 0          # zero-weight columns may point anywhere
        bad = sorted({str(b) for b in p["joints"][used].ravel()} - set(slot))
        if bad:
            raise ValueError(f"part '{p['name']}' uses bones the game model does not have: {', '.join(bad)}")
        try:
            wts = weights_u8(p["weights"])
        except ValueError as e:
            raise ValueError(f"part '{p['name']}': {e}") from None
        bones = np.vectorize(lambda b: slot.get(str(b), 0), otypes=[np.uint8])(p["joints"])
    else:
        bones = np.zeros((n, 4), np.uint8)
        wts = np.tile(np.array([255, 0, 0, 0], np.uint8), (n, 1))
    have = p.get("extra") or {}
    raw = {}
    for u, size in raw_decl:              # attributes the mesh does not have are ignored (M3)
        if u not in have:
            continue                      # reported for all parts at once by to_rgm (M1)
        if have[u].shape[1] != size:      # M2
            raise ValueError(f"part '{p['name']}': vertex data {RAW_PREFIX}{u} has {have[u].shape[1]} bytes, "
                             f"the game mesh needs {size} (a {RAW_PREFIX}{u}_<k> attribute is missing)")
        raw[u] = have[u]
    return {"name": p["name"], "positions": p["positions"], "normals": p["normals"], "uv": p["uv"],
            "uv2": p["uv2"], "bones": bones, "weights": wts, "indices": p["indices"], "extra": raw,
            "uv_top": p.get("uv_top")}


def to_rgm(template_cf, path, notes=None):
    """Rebuild every merged mesh of a COPY of template_cf from the glTF and return the copy
    (template_cf is not changed, M4). Each template merged mesh takes the glTF parts of its group
    (match_group) in the template's part order (Blender writes objects in its own order). A stock
    part missing from the glTF becomes an invisible placeholder; notes gets one sentence per part."""
    extras, by = read_gltf(path)
    stock_parts = [m["parts"] for m in extras["mrgms"]]
    for k in by:
        if k >= len(stock_parts):
            raise ValueError(f"mesh group {k} does not exist in the stock model ({len(stock_parts)} groups)")
    cf = rc.ChunkyFile.parse(template_cf.to_bytes())
    for i, (_, _, mesh) in enumerate(merged_meshes(cf)):
        names = [q[0] for q in mesh.parts]
        got = {p["name"]: p for p in by.get(match_group(names, stock_parts), [])}
        skin = [b[0] for b in mesh.skin_bones()]
        slot = {n: k for k, n in enumerate(skin)}
        raw_decl = [(u, rgm_mesh.SIZE[t]) for u, _, t in mesh.decl if u not in DERIVED]
        parts = []
        for name, _, center, _ in mesh.parts:
            if name in got:
                parts.append(_game_part(got[name], skin, slot, raw_decl))
                continue
            parts.append(_placeholder(name, center, len(skin), raw_decl))
            if notes is not None:
                notes.append(f"part '{name}' was deleted: an invisible placeholder keeps its name "
                             "(the game may still look for it)")
        for u, _ in raw_decl:
            lost = [p["name"] for p in parts if u not in p["extra"]]
            if lost:
                raise ValueError(f"part(s) {', '.join(lost)} lost vertex data {RAW_PREFIX}{u} "
                                 "(keep that attribute when editing)")
        rgm_build.build(cf, parts, i, stock_lists=True)
    _markers_into(cf, path, extras)
    return cf


def gun_markers(cf):
    """[(name, parent bone, 4x4 game-space matrix)] from the .rgm MRKS chunk, file order; [] without one."""
    ch = mrks.chunk(cf)
    if ch is None:
        return []
    bones = mrks.bones(cf)
    return [(m.name, m.parent, mrks.to_matrix(m, bones)) for m in mrks.parse(ch.data)]


def read_markers(path):
    """name -> {"node", "parent", "M"} for every node whose extras name a marker. "parent" = the bone name of the
    node's parent node ('' when the parent is not a bone). M = world matrix in game space."""
    gl = Gltf(path)
    g = gl.g
    out = {}
    for i, n in enumerate(g["nodes"]):
        info = n.get("extras", {}).get("coh2", {})
        if "marker" not in info:
            continue
        p = gl.parent.get(i)
        bone = g["nodes"][p].get("extras", {}).get("coh2", {}).get("bone", "") if p is not None else ""
        out[info["marker"]] = {"node": n.get("name", info["marker"]), "parent": bone,
                               "M": _S @ np.asarray(gl.world[i], float) @ _S}
    return out


def _markers_into(cf, path, extras):
    """Rewrite MRKS of cf from the glTF marker nodes (v4 spec 4.2): moved markers only, unmoved keep their bytes."""
    if "markers" not in extras:
        return
    ch = mrks.chunk(cf)
    stock = mrks.parse(ch.data)
    got = read_markers(path)
    names = {m.name for m in stock}
    for name in got:
        if name not in names:
            raise ValueError(f"marker '{name}' is not in the stock gun (markers cannot be added or renamed)")
    bones = mrks.bones(cf)
    out = []
    for m in stock:
        if m.name not in got:
            raise ValueError(f"marker '{m.name}' was deleted or renamed; markers must keep their names")
        v = got[m.name]
        if v["node"] != m.name:
            raise ValueError(f"marker '{v['node']}' is not in the stock gun (markers cannot be added or renamed)")
        if v["parent"] != m.parent:
            raise ValueError(f"marker '{m.name}' is on '{v['parent']}' now; it must stay on '{m.parent}'")
        if np.abs(np.linalg.norm(v["M"][:3, :3], axis=0) - 1).max() > 1e-3:
            raise ValueError(f"marker '{m.name}' is scaled; set its scale back to 1")
        if np.abs(v["M"] - mrks.to_matrix(m, bones)).max() <= MARKER_TOL:
            out.append(m)
        else:
            out.append(mrks.with_matrix(m, v["M"], bones))
    ch.data = mrks.dump(out)
