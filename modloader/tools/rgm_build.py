"""Build a CoH2 skinned merged mesh (FOLD MRGM) from scratch, using a stock .rgm as template for
everything that does not depend on the geometry (skeleton, skin bone table, material, chunk
headers). Formats: see rgm_mesh.py and docs/superpowers/specs/2026-10-03-coh2-unit-art-design.md.

part dict: name, positions (n,3), normals (n,3), uv (n,2, v down), bones (n,4 skin slots, u8),
weights (n,4 u8 summing to 255, same column as bones), indices (m,3) into this part, optional uv2 (n,2)
(2nd texture coordinate, usage 9). Rigid merged meshes (no skin bone table) ignore bones/weights.
"""
import struct

import numpy as np

import relic_chunky as rc
import rgm_mesh

WEIGHT_BYTE = [2, 1, 0, 3]      # weight of bone column k is stored in byte WEIGHT_BYTE[k]
USED_COL1_BELOW = 153           # 0.6 * 255, see the per-part used-slot list in build()


def _unit(a):
    n = np.linalg.norm(a, axis=1, keepdims=True)
    return np.divide(a, n, out=np.zeros_like(a), where=n > 0)


def tangents(pos, nrm, uv, tri):
    """(dP/du, dP/dv) per vertex, dP/du made perpendicular to the normal."""
    T, B = np.zeros_like(pos), np.zeros_like(pos)
    p0, p1, p2 = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    w0, w1, w2 = uv[tri[:, 0]], uv[tri[:, 1]], uv[tri[:, 2]]
    e1, e2, d1, d2 = p1 - p0, p2 - p0, w1 - w0, w2 - w0
    r = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(r) < 1e-12, 1e-12, r)
    t = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / r[:, None]
    b = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / r[:, None]
    for k in range(3):
        np.add.at(T, tri[:, k], t)
        np.add.at(B, tri[:, k], b)
    T = _unit(T - nrm * np.einsum("ij,ij->i", T, nrm)[:, None])
    return T, _unit(B)


def _d3dcolor(v):
    """unit vectors -> 4 bytes B,G,R,A = z,y,x,0."""
    b = np.clip(np.round((v + 1) / 2 * 255), 0, 255).astype(np.uint8)
    return np.c_[b[:, 2], b[:, 1], b[:, 0], np.zeros(len(v), np.uint8)]


def _uv_bytes(uv):
    u = np.clip(np.round(uv[:, 0] * 8191), 0, 8191).astype(np.int32)
    v = np.clip(np.round(uv[:, 1] * 8191), 0, 8191).astype(np.int32)
    return np.c_[v & 31, v >> 5, u >> 5, 0xE0 | (u & 31)].astype(np.uint8)


def encode_vertices(decl, pos, nrm, uv, bones, weights, tri, uv2=None, extra=None, uv_top=None):
    """extra: {usage: (n, size) u8} raw bytes for elements we cannot derive (usage 6/10/14).
    uv_top: {8 or 9: (n,) u8} top 3 bits of packed uv byte 3 (0b111 almost always; 0b110 on 0.14% of
    stock vertices, meaning unknown, kept as given)."""
    T, B = tangents(pos, nrm, uv, tri) if any(u in (4, 5) for u, _, _ in decl) else (None, None)
    cols = []
    for usage, _, typ in decl:
        if usage == 0:
            cols.append(np.ascontiguousarray(pos, "<f4").view(np.uint8).reshape(-1, 12))
        elif usage == 1:
            cols.append(bones.astype(np.uint8))
        elif usage == 2:
            w = np.zeros_like(weights, np.uint8)
            for k in range(4):
                w[:, WEIGHT_BYTE[k]] = weights[:, k]
            cols.append(w)
        elif usage == 3:
            cols.append(_d3dcolor(nrm))
        elif usage == 4:
            cols.append(_d3dcolor(B))       # measured: slot 4 follows dP/dv (dot 0.90 on conscript)
        elif usage == 5:
            cols.append(_d3dcolor(T))       # slot 5 follows dP/du (dot 0.95)
        elif usage in (8, 9):               # 9 = 2nd texture coordinate (vehicle hulls: badge/decal)
            t = uv if usage == 8 else (uv2 if uv2 is not None else np.zeros_like(uv))
            if typ == 3:                    # 2 x f32 (vehicle tread meshes, layout (8, 3, 3))
                cols.append(np.ascontiguousarray(t, "<f4").view(np.uint8).reshape(-1, 8))
            else:
                b = _uv_bytes(t)
                if uv_top is not None and usage in uv_top:
                    b[:, 3] = (b[:, 3] & 31) | (np.asarray(uv_top[usage], np.uint8) << 5)
                cols.append(b)
        elif extra is not None and usage in extra:
            cols.append(np.asarray(extra[usage], np.uint8).reshape(len(pos), -1))
        else:
            raise ValueError(f"cannot write vertex element usage {usage}")
    return np.concatenate(cols, 1)


def _box(p):
    if len(p) == 0:
        return np.zeros(6)
    lo, hi = p.min(0), p.max(0)
    return np.r_[(lo + hi) / 2, (hi - lo) / 2]


def _bvol(box):
    return b"\x01" + struct.pack("<15f", *box, 1, 0, 0, 0, 1, 0, 0, 0, 1)


def build(template_cf, parts, which=0, stock_lists=False):
    """Replace merged mesh number `which` (FOLD MRGM order; vehicles have several) of template_cf
    in place with parts. Returns the chunky file.

    stock_lists=True writes the small-block slot/part lists exactly as stock does (measured
    2026-10-04: slot 0 "identity" gets its part list and boxes, per-part used list skips heavy
    column-1 slots). False keeps the older rules the in-game checked mods were built with."""
    mrgm = [c for c in template_cf.walk() if c.tag == b"MRGM"][which]
    big = max((c for c in mrgm.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
    tmpl = rgm_mesh.MergedMesh(big.data)
    nskin = len(tmpl.skin_bones())

    # 1. vertices + parts
    pos, nrm, uv, uv2, bones, wts, tris, ranges = [], [], [], [], [], [], [], []
    base = 0
    for p in parts:
        n = len(p["positions"])
        pos.append(p["positions"]); nrm.append(p["normals"]); uv.append(p["uv"])
        uv2.append(p["uv2"] if p.get("uv2") is not None else np.zeros((n, 2)))
        bones.append(p["bones"]); wts.append(p["weights"])
        tris.append(p["indices"] + base)
        ranges.append((base, base + n - 1))
        base += n
    if base > 65535:
        raise ValueError(f"{base} vertices; u16 indices allow 65,535")
    pos, nrm, uv, uv2 = np.concatenate(pos), np.concatenate(nrm), np.concatenate(uv), np.concatenate(uv2)
    extra = {}
    for usage in sorted({u for p in parts for u in (p.get("extra") or {})}):
        missing = [p["name"] for p in parts if usage not in (p.get("extra") or {})]
        if missing:
            raise ValueError(f"vertex element usage {usage} missing on part(s) {', '.join(missing)}")
        extra[usage] = np.concatenate([np.asarray(p["extra"][usage], np.uint8) for p in parts])
    uv_top = {}
    for usage in (8, 9):            # parts without the bits get 0b111 (the usual value)
        if any(usage in (p.get("uv_top") or {}) for p in parts):
            uv_top[usage] = np.concatenate([np.asarray((p.get("uv_top") or {}).get(usage, np.full(len(p["positions"]), 7)),
                                                       np.uint8) for p in parts])
    bones, wts = np.concatenate(bones).astype(np.uint8), np.concatenate(wts).astype(np.uint8)
    rigid = nskin == 0
    if not rigid:
        assert (wts.astype(int).sum(1) == 255).all(), "weights must sum to 255"
    alltri = np.concatenate(tris)
    mesh = tmpl
    mesh.parts = [[p["name"], t.ravel().astype(np.uint16), tuple(_box(pos[np.unique(t)])[:3]), 1]
                  for p, t in zip(parts, tris)]
    mesh.vertices = encode_vertices(mesh.decl, pos, nrm, uv, bones, wts, alltri, uv2, extra, uv_top)
    big.data = mesh.to_bytes()          # rest (skin bone table / material name) kept from the template

    if rigid:
        # Rigid merged mesh (no skin bone table), measured on 14 stock props 2026-10-04: small block =
        # per part (first, last) vertex as u16, then 4 zero bytes per part; one whole box, MRFM,
        # small block, one box per part, empty BIMP.
        small = (struct.pack(f"<{2 * len(ranges)}H", *[x for r in ranges for x in r]) +
                 b"\0\0\0\0" * len(ranges))
        boxes_head = [_box(pos)]
        boxes_tail = [_box(pos[np.unique(t)]) for t in tris]
        lists = []
    else:
        # 2. per-bone triangle lists: bone with the largest summed weight, ties -> higher bone
        W = np.zeros((len(pos), nskin))
        for k in range(4):
            np.add.at(W, (np.arange(len(pos)), bones[:, k].astype(int)), wts[:, k].astype(float))
        S = W[alltri].sum(1)
        owner = nskin - 1 - np.argmax(S[:, ::-1], 1)
        lists = [alltri[owner == s] for s in range(nskin)]

        # 3. small block
        small = [struct.pack(f"<{2 * len(ranges)}H", *[x for r in ranges for x in r])]
        # skin slot -> parts where the slot has weight > 0 on some vertex, for EVERY slot from 0
        # ("identity" is usually empty, t34_76 mrgm 1 has one part; 554/554 slots of 28 models,
        # 2026-10-04). The game derives the number of (slot, part) boxes from the vertices the same way
        # (a triangle-owner rule gave fewer boxes -> "Missing Chunk Type! (BVOL)", 2026-10-03 19:20)
        part_verts = [np.unique(t) for t in tris]
        weighted = [set(bones[v][wts[v] > 0].astype(int).tolist()) for v in part_verts]
        bone_parts = []
        for s in range(nskin):
            # old rule (stock_lists=False, the in-game checked eliteconscripts/gohtank mods): slot 0 empty
            bp = [k for k in range(len(tris)) if s in weighted[k]] if (s or stock_lists) else []
            bone_parts.append(bp)
            small.append(struct.pack(f"<I{len(bp)}I", len(bp), *bp))
        # per part: slots in influence columns 2-4, plus the column-1 slot of vertices where it has
        # under 60% weight (480/480 parts of 28 models, 2026-10-04: column-1-only slots listed up to
        # weight 133, left out from 153; the exact cut-off in 134..153 is inferred as 0.6 * 255).
        # Old rule: every column.
        for v in part_verts:
            b = bones[v]
            if stock_lists:
                used = sorted(set(b[:, 1:].ravel().tolist()) | set(b[wts[v][:, 0] < USED_COL1_BELOW, 0].tolist()))
            else:
                used = sorted(set(b.ravel().tolist()))
            small.append(struct.pack("<I", len(used)) + bytes(used))
        small = b"".join(small)

        # 4. boxes: whole + per bone (before MRFM), per part + per (bone, part) (after the small block)
        if stock_lists:
            # stock: a slot's box holds every vertex of every triangle that has a vertex weighted to
            # the slot (7251/7305 slot boxes, 11878/11932 (slot, part) boxes of 300 models,
            # probes\probe_bone_boxes.py, 2026-10-04); the owner/vertex rules below fit 34-44%
            def slot_box(t, s):
                w = ((bones == s) & (wts > 0)).any(1)
                return _box(pos[np.unique(t[w[t].any(1)])])
            boxes_head = [_box(pos)] + [slot_box(alltri, s) for s in range(nskin)]
            boxes_tail = [_box(pos[np.unique(t)]) for t in tris]
            for s, bp in enumerate(bone_parts):
                boxes_tail += [slot_box(tris[k], s) for k in bp]
        else:
            boxes_head = [_box(pos)] + [_box(pos[np.unique(l)]) for l in lists]
            boxes_tail = [_box(pos[np.unique(t)]) for t in tris]
            for s, bp in enumerate(bone_parts):
                for k in bp:
                    v = part_verts[k]
                    boxes_tail.append(_box(pos[v[((bones[v] == s) & (wts[v] > 0)).any(1)]]))

    # 5. rebuild MRGM children, chunk headers copied from the template
    def tmpl_chunk(tag, which=0):
        return [c for c in mrgm.children if c.tag == tag][which]
    small_t = min((c for c in mrgm.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))
    bvol_t, bimp_t = tmpl_chunk(b"BVOL"), tmpl_chunk(b"BIMP")
    idxl_t = bimp_t.children[0] if lists else None      # stock rigid meshes: BIMP has no children
    new_bimp = rc.Chunk(bimp_t.kind, bimp_t.tag, bimp_t.version, bimp_t.name, bimp_t.unk_a, bimp_t.unk_b,
                        children=[rc.Chunk(idxl_t.kind, idxl_t.tag, idxl_t.version, idxl_t.name, idxl_t.unk_a,
                                           idxl_t.unk_b, data=struct.pack("<I", l.size) + l.astype("<u2").tobytes())
                                  for l in lists])
    small_new = rc.Chunk(small_t.kind, small_t.tag, small_t.version, small_t.name, small_t.unk_a, small_t.unk_b,
                         data=small)
    def bv(b):
        return rc.Chunk(bvol_t.kind, bvol_t.tag, bvol_t.version, bvol_t.name, bvol_t.unk_a, bvol_t.unk_b,
                        data=_bvol(b))
    # The game reads the children IN ORDER: whole + per-bone boxes, MRFM,
    # small block, then per-part and (bone, part) boxes, then BIMP. Stock conscript: DATA, 30 BVOL,
    # MRFM, DATA, 169 BVOL, BIMP. All boxes before MRFM -> "Missing Chunk Type! (BVOL)".
    assert len(boxes_head) == 1 + nskin
    mrgm.children = ([big] + [bv(b) for b in boxes_head] + [tmpl_chunk(b"MRFM"), small_new] +
                     [bv(b) for b in boxes_tail] + [new_bimp])
    return template_cf
