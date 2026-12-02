"""Round trip every stock model: .rgm -> glTF -> .rgm (no edits) -> compare with stock.
One TSV line per model (spec 2026-10-04-coh2-blender-addon-design.md, Testing item 1).

python -m coh2mod.roundtrip --out build\\roundtrip\\results.tsv [--group both] [--match x] [--limit N]
"""
import argparse
import collections
import os
import struct
import sys
import tempfile

import numpy as np

from . import _deps, config, model_gltf  # noqa: F401
import relic_chunky as rc
import rgm_mesh
from .stock import StockFS, GROUP_ARCHIVES

COLUMNS = ["path", "group", "kind", "mrgms", "verts", "result", "detail"]


CENTER_TOL = 1e-4      # part centers are recomputed from positions (rgm_build); metres


def _payloads(m, tag):
    """Data of every chunk with this tag under one MRGM, in file order."""
    out, todo = [], list(m.children)
    while todo:
        c = todo.pop(0)
        if c.tag == tag:
            out.append(c.data)
        todo[:0] = getattr(c, "children", None) or []
    return out


def _small(m):
    return min((c for c in m.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data)).data


def _small_sections(b, nparts, nskin):
    """Skinned small block -> (ranges, per-slot part lists, per-part used-slot lists); None if it
    does not parse that way (rigid: ranges + 4 zero bytes per part)."""
    try:
        o = 4 * nparts
        ranges = b[:o]
        slot_parts = []
        for _ in range(nskin):
            n = struct.unpack_from("<I", b, o)[0]
            slot_parts.append(b[o + 4:o + 4 + 4 * n])
            o += 4 + 4 * n
        used = []
        for _ in range(nparts):
            n = struct.unpack_from("<I", b, o)[0]
            used.append(b[o + 4:o + 4 + n])
            o += 4 + n
        return (ranges, slot_parts, used) if o == len(b) else None
    except struct.error:
        return None


def _small_diff(sa, sb, a):
    """Which section of two different small blocks differs (a: the stock MergedMesh)."""
    n, ns = len(a.parts), len(a.skin_bones())
    pa, pb = (_small_sections(sa, n, ns), _small_sections(sb, n, ns)) if ns else (None, None)
    if pa is None or pb is None:
        return f"small block differs ({len(sa)} -> {len(sb)} bytes)"
    if pa[0] != pb[0]:
        return "small block: vertex ranges differ"
    if pa[1] != pb[1]:
        return f"small block: slot part lists differ in {sum(x != y for x, y in zip(pa[1], pb[1]))}/{ns} slots"
    return f"small block: used lists differ in {sum(x != y for x, y in zip(pa[2], pb[2]))}/{n} parts"


def _cols(mesh, usage, width=None):
    """Stored bytes of one vertex element (width: first bytes only, e.g. 3 of a D3DCOLOR normal)."""
    try:
        o = mesh.offset(usage)
    except KeyError:
        return None
    size = rgm_mesh.SIZE[next(t for u, _, t in mesh.decl if u == usage)]   # tread uvs are 8 bytes
    return mesh.vertices[:, o:o + (width or size)]


def _corner_rows(mesh):
    """Per part: (n_corners, k) byte array of everything a corner carries except tangents."""
    pos, nrm, uv = _cols(mesh, 0), _cols(mesh, 3), _cols(mesh, 8)
    uv2 = _cols(mesh, 9)
    raw = {u: _cols(mesh, u) for u, _, _ in mesh.decl if u not in model_gltf.DERIVED}
    skinned = bool(mesh.skin_bones())
    if skinned:
        bi, bw = mesh.bones()
        wb = np.round(bw * 255).astype(np.int32)
        key = np.where(wb > 0, bi.astype(np.int32) * 256 + wb, -1)
        key = np.ascontiguousarray(np.sort(key, 1).astype("<i4")).view(np.uint8).reshape(len(key), 16)
    out = []
    for name, idx, _, _ in mesh.parts:
        v = idx.astype(int)
        cols = [("position", pos[v]), ("normal", nrm[v]), ("uv", uv[v])]
        if uv2 is not None:
            cols.append(("uv2", uv2[v]))
        if skinned:
            cols.append(("weights", key[v]))
        for u, col in raw.items():
            cols.append((f"usage {u}", col[v]))
        out.append((name, cols))
    return out


def _tangent_equal(a, b):
    ta, tb = _cols(a, 5, 3), _cols(b, 5, 3)
    if ta is None or len(ta) != len(tb):
        return "n/a"
    return f"{(ta == tb).all(1).mean():.3f}"


def compare(stock_cf, built_cf):
    if stock_cf.to_bytes() == built_cf.to_bytes():
        return "identical", "tangent_equal=1.000"
    a_all, b_all = model_gltf.merged_meshes(stock_cf), model_gltf.merged_meshes(built_cf)
    if len(a_all) != len(b_all):
        return "fail", f"merged meshes {len(a_all)} -> {len(b_all)}"
    tans, small_notes = [], []
    for i, ((ma, _, a), (mb, _, b)) in enumerate(zip(a_all, b_all)):
        ta, tb = [c.tag for c in ma.children], [c.tag for c in mb.children]
        if ta != tb:
            return "fail", f"mrgm {i}: chunk list {len(ta)} -> {len(tb)} (BVOL {ta.count(b'BVOL')} -> {tb.count(b'BVOL')})"
        ra, rb = _corner_rows(a), _corner_rows(b)
        if [r[0] for r in ra] != [r[0] for r in rb]:
            return "fail", f"mrgm {i}: part names differ"
        for (name, ca), (_, cb) in zip(ra, rb):
            for (what, x), (_, y) in zip(ca, cb):
                if x.shape != y.shape or not (x == y).all():
                    return "fail", f"mrgm {i} part {name}: {what} differs"
        for (name, _, ca, fa), (_, _, cb, fb) in zip(a.parts, b.parts):
            if fa != fb:
                return "fail", f"mrgm {i} part {name}: flag differs ({fa} -> {fb})"
            if not np.allclose(ca, cb, rtol=0, atol=CENTER_TOL):
                return "fail", f"mrgm {i} part {name}: center differs"
        # derived structures: one note each, so the table can count them apart from mesh data
        if _small(ma) != _small(mb):
            small_notes.append(f"mrgm {i}: {_small_diff(_small(ma), _small(mb), a)}")
        for what, xa, xb in (("boxes", _payloads(ma, b"BVOL"), _payloads(mb, b"BVOL")),
                             ("bone triangle lists", _payloads(ma, b"IDXL"), _payloads(mb, b"IDXL"))):
            if xa != xb:
                k = sum(x != y for x, y in zip(xa, xb)) + abs(len(xa) - len(xb))
                small_notes.append(f"mrgm {i}: {what} differ in {k}/{len(xa)}")
        tans.append(_tangent_equal(a, b))
    if small_notes:
        return "fail", "; ".join(small_notes)
    return "same-data", "tangent_equal=" + ",".join(tans)


def _unmatched(src, dst, keys, pos_tol, fkeys=(), f_tol=1e-6):
    """dst corners with no src corner of equal keys bytes, position within pos_tol, normal bytes within 1,
    and every float32 column in fkeys within f_tol."""
    groups = {}
    for j in range(len(src["position"])):
        groups.setdefault(b"".join(src[k][j].tobytes() for k in keys), []).append(j)
    ps = np.ascontiguousarray(src["position"]).view("<f4").reshape(-1, 3)
    pd = np.ascontiguousarray(dst["position"]).view("<f4").reshape(-1, 3)
    ns, nd = src["normal"][:, :3].astype(int), dst["normal"][:, :3].astype(int)
    fs_ = {k: np.ascontiguousarray(src[k]).view("<f4").reshape(len(src[k]), -1) for k in fkeys}
    fd_ = {k: np.ascontiguousarray(dst[k]).view("<f4").reshape(len(dst[k]), -1) for k in fkeys}
    bad = 0
    for j in range(len(pd)):
        c = groups.get(b"".join(dst[k][j].tobytes() for k in keys))
        if c is None:
            bad += 1
            continue
        c = np.array(c)
        ok = (np.abs(ps[c] - pd[j]).max(1) <= pos_tol) & (np.abs(ns[c] - nd[j]).max(1) <= 1)
        for k in fkeys:
            ok &= np.abs(fs_[k][c] - fd_[k][j]).max(1) <= f_tol
        if not ok.any():
            bad += 1
    return bad


def compare_loose(stock_cf, built_cf, pos_tol=1e-5):
    """Mesh data equal up to what Blender's glTF import/export changes (measured 2026-10-04, Blender
    4.2.23: corners split or merged, positions moved <= 1.5e-8 m, normal bytes by 1, and float32 uv V
    moved by a few ulps, ~6e-8, on the t34_76 tread parts). Per part: same triangle count, every built
    corner has a stock corner with equal weights / raw bytes (and equal packed uv / uv2 bytes), float32
    uv / uv2 (8-byte columns, tread meshes) within 1e-6, position within pos_tol and normal bytes
    within 1, and the other way round. [] = equal."""
    out = []
    A, B = model_gltf.merged_meshes(stock_cf), model_gltf.merged_meshes(built_cf)
    if len(A) != len(B):
        return [f"merged meshes {len(A)} -> {len(B)}"]
    for i, ((_, _, a), (_, _, b)) in enumerate(zip(A, B)):
        ra, rb = _corner_rows(a), _corner_rows(b)
        if [r[0] for r in ra] != [r[0] for r in rb]:
            out.append(f"mrgm {i}: part names or order differ")
            continue
        for (name, ca), (_, cb), pa, pb in zip(ra, rb, a.parts, b.parts):
            if len(pa[1]) != len(pb[1]):
                out.append(f"mrgm {i} part {name}: triangles {len(pa[1]) // 3} -> {len(pb[1]) // 3}")
                continue
            da, db = dict(ca), dict(cb)
            fkeys = [k for k in da if k in ("uv", "uv2") and da[k].shape[1] == 8]
            keys = [k for k in da if k not in ("position", "normal", *fkeys)]
            n1 = _unmatched(da, db, keys, pos_tol, fkeys)
            n2 = _unmatched(db, da, keys, pos_tol, fkeys)
            if n1 or n2:
                out.append(f"mrgm {i} part {name}: {n1}/{len(db['position'])} built and "
                           f"{n2}/{len(da['position'])} stock corners have no match")
    return out


def check_one(fs, archive, rel, tmpdir):
    row = {"path": rel, "group": archive, "kind": "", "mrgms": "", "verts": "", "result": "", "detail": ""}
    try:
        data = fs.read(archive, rel)
        cf = rc.ChunkyFile.parse(data)
        kind, _ = model_gltf.model_kind(rel, cf)
        row["kind"] = kind
        if kind == "empty":
            row.update(result="skip", detail="no merged mesh")
            return row
        path = os.path.join(tmpdir, "m.gltf")
        info = model_gltf.open_model(cf, rel, path)
        row.update(mrgms=info["mrgms"], verts=info["verts"])
        built = model_gltf.to_rgm(rc.ChunkyFile.parse(data), path)
        row["result"], row["detail"] = compare(rc.ChunkyFile.parse(data), built)
    except Exception as e:          # one bad model is a table line, never a stopped run
        row.update(result="fail", detail=f"{type(e).__name__}: {e}".replace("\n", " ").replace("\t", " ")[:300])
    return row


def models(fs, groups, match=None):
    for g in groups:
        seen = {}
        for archive in GROUP_ARCHIVES[g]:
            for low, (rel, _) in fs.index(archive).items():
                if low.endswith(".rgm") and (not match or match.lower() in low):
                    seen[low] = (archive, rel)          # later archive wins, as the game
        for low in sorted(seen):
            yield seen[low]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="coh2mod.roundtrip")
    ap.add_argument("--out", required=True)
    ap.add_argument("--group", choices=["art_high", "art_low", "both"], default="both")
    ap.add_argument("--match")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--game")
    a = ap.parse_args(argv)
    fs = StockFS(config.game_dir(a.game))
    groups = ["art_high", "art_low"] if a.group == "both" else [a.group]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as f, tempfile.TemporaryDirectory() as tmp:
        f.write("\t".join(COLUMNS) + "\n")
        for n, (archive, rel) in enumerate(models(fs, groups, a.match)):
            if a.limit and n >= a.limit:
                break
            row = check_one(fs, archive, rel, tmp)
            f.write("\t".join(str(row[c]).replace("\t", " ") for c in COLUMNS) + "\n")
            f.flush()
            if n % 100 == 0:
                print(f"{n} {rel} {row['result']}", flush=True)
    # checksum from the written file, not from memory: rows counted vs buckets summed
    with open(a.out, encoding="utf-8") as f:
        results = [line.rstrip("\n").split("\t")[COLUMNS.index("result")] for line in list(f)[1:]]
    buckets = collections.Counter(results)
    print("total", len(results), " ".join(f"{k} {v}" for k, v in sorted(buckets.items())),
          "sum", sum(buckets.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
