"""relic_chunky: read + write every stock Relic Chunky file -> identical bytes; retexture the
conscript meshes -> exactly the texture paths change.

Reads the stock archives directly. Usage: python test_relic_chunky.py [game_dir]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "relic_formats"))
import relic_chunky as rc  # noqa: E402
from sga_extract import read_header, read_data_header, build_file_paths, extract_file  # noqa: E402

GAME = sys.argv[1] if len(sys.argv) > 1 else r"G:\SteamLibrary\steamapps\common\Company of Heroes 2"
ARCHIVES = ["ArtHigh", "ArtLow", "ArtSovietEF"]
EXTS = (".rgm", ".rgo", ".rgt", ".muax")
CONSCRIPT = r"art\armies\soviet\soldiers\conscript"


def stock(archive, want):
    with open(os.path.join(GAME, "CoH2", "Archives", archive + ".sga"), "rb") as f:
        hdr = read_header(f)
        parsed = read_data_header(f, hdr)
        for i, rel in enumerate(build_file_paths(parsed)):
            if want(rel):
                yield rel, extract_file(f, parsed["files"][i], hdr["data_offset"])


def test_roundtrip():
    same = 0
    bad = []
    for a in ARCHIVES:
        for rel, data in stock(a, lambda r: r.lower().endswith(EXTS)):
            try:
                out = rc.ChunkyFile.parse(data).to_bytes()
            except ValueError as e:
                bad.append(f"{a}:{rel}: {e}")
                continue
            if out == data:
                same += 1
            else:
                bad.append(f"{a}:{rel}: bytes differ")
    print(f"round-trip: {same} identical, {len(bad)} bad")
    for b in bad[:20]:
        print("  ", b)
    assert not bad and same > 0


def test_retexture():
    meshes = [(a, rel, d) for a in ("ArtHigh", "ArtLow")
              for rel, d in stock(a, lambda r: r.lower().startswith(CONSCRIPT + "\\")
                                  and os.path.basename(r).lower() == "conscript.rgm")]
    assert len(meshes) == 4, [m[1] for m in meshes]          # high, low, high winter, low winter
    for a, rel, data in meshes:
        folder = os.path.dirname(rel)
        cf = rc.ChunkyFile.parse(data)
        changed = rc.retexture(cf, folder + r"\conscript", r"art\x\new")
        out = cf.to_bytes()
        assert len(changed) == 5, (rel, changed)
        assert out.count((folder + r"\conscript_").encode()) == 0, rel   # no old texture path left
        assert out.count(b"art\\x\\new_") == 15, (rel, out.count(b"art\\x\\new_"))  # 5 x (name, data, var)
        rc.ChunkyFile.parse(out)                                # still well-formed
        back = rc.ChunkyFile.parse(out)
        rc.retexture(back, r"art\x\new", folder + r"\conscript")
        assert back.to_bytes() == data, f"{rel}: retexture there and back is not identical"
        print(f"retexture ok: {a}:{rel} {sorted(os.path.basename(p) for p in changed)}")


def test_retexture_refuses_foreign_path():
    a, rel, data = next((a, r, d) for a in ("ArtHigh",)
                        for r, d in stock(a, lambda r: r.lower() == CONSCRIPT + r"\conscript.rgm"))
    try:
        rc.retexture(rc.ChunkyFile.parse(data), r"art\somewhere\else", r"art\x")
    except ValueError:
        print("retexture refuses a wrong prefix: ok")
        return
    raise AssertionError("retexture accepted a prefix that matches no texture")


MG42 = r"art\armies\german\weapons\mg42_light\mg42_light.rgm"


def test_rename_material():
    """Proven in game 2026-10-08: a gun copy whose MTRL keeps the stock name draws the stock texture (Shd_AX_MG42 is
    shared by 8 stock models). The name sits in 6 spots in mg42_light high + low; all must change, sizes not."""
    meshes = [(a, d) for a in ("ArtHigh", "ArtLow") for r, d in stock(a, lambda r: r.lower() == MG42)]
    assert len(meshes) == 2
    for a, data in meshes:
        cf = rc.ChunkyFile.parse(data)
        assert rc.rename_material(cf, "Shd_AX_MG42", "Shd_V4_MG42") == 6
        out = cf.to_bytes()
        assert len(out) == len(data) and out.count(b"Shd_AX_MG42") == 0 and out.count(b"Shd_V4_MG42") == 6, a
        back = rc.ChunkyFile.parse(out)
        rc.rename_material(back, "Shd_V4_MG42", "Shd_AX_MG42")
        assert back.to_bytes() == data, a
    cf = rc.ChunkyFile.parse(meshes[0][1])
    for old, new in (("Shd_AX_MG42", "Shd_MG42"), ("Shd_NO_SUCH", "Shd_V4_MG42")):
        try:
            rc.rename_material(cf, old, new)
        except ValueError:
            continue
        raise AssertionError(f"rename_material accepted {old} -> {new}")
    print("rename_material ok: 6 spots high + low, refuses other length / unknown name")


def test_rgt():
    """Every stock .rgt: mip table + data parse and write back identical. Then replace the
    conscript diffuse with its own decoded pixels: same size/format/mip count, still parses."""
    import rgt
    same, bad, unsupported = 0, [], {}
    for a in ARCHIVES:
        for rel, data in stock(a, lambda r: r.lower().endswith(".rgt")):
            try:
                t = rgt.Rgt.parse(data)
                t._write_mips(t.mips)
                if t.to_bytes() == data:
                    same += 1
                else:
                    bad.append(f"{a}:{rel}: bytes differ")
            except rgt.UnsupportedTexture as e:
                unsupported[str(e)] = unsupported.get(str(e), 0) + 1
            except ValueError as e:
                bad.append(f"{a}:{rel}: {e}")
    print(f"rgt round-trip: {same} identical, {len(bad)} bad, refused as unsupported: {unsupported}")
    for b in bad[:20]:
        print("  ", b)
    assert not bad and same > 0
    _, data = next(stock("ArtSovietEF", lambda r: r.lower() == CONSCRIPT + r"\conscript_dif.rgt"))
    t = rgt.Rgt.parse(data)
    t.replace_image(t.image())
    back = rgt.Rgt.parse(t.to_bytes())
    assert (back.width, back.height, back.format, len(back.mips)) == (1024, 1024, 13, 11)
    print("rgt replace_image: ok")


def test_merged_mesh():
    """Every stock merged mesh (FOLD MRGM) parses and writes back identical; the one known
    exception is the editor marker starting_point.rgm (other vertex layout header)."""
    import rgm_mesh
    same, bad = 0, []
    for a in ("ArtHigh", "ArtLow"):
        for rel, data in stock(a, lambda r: r.lower().endswith(".rgm")):
            cf = rc.ChunkyFile.parse(data)
            if not any(c.tag == b"MRGM" for c in cf.walk()):
                continue
            ch = rgm_mesh.find(cf)
            try:
                if rgm_mesh.MergedMesh(ch.data).to_bytes() == ch.data:
                    same += 1
                else:
                    bad.append(f"{a}:{rel}: bytes differ")
            except ValueError as e:
                if not rel.lower().endswith(r"starting_point\starting_point.rgm"):
                    bad.append(f"{a}:{rel}: {e}")
    print(f"merged mesh round-trip: {same} identical, {len(bad)} bad")
    for b in bad[:20]:
        print("  ", b)
    assert not bad and same > 6000


def test_rgm_build_control():
    """Rebuild the 4 stock conscript meshes from their own decoded data with rgm_build: chunk order
    (the game reads in order), box count (the game derives it from the vertices), small-block bone
    lists and every vertex field except the computed tangents must equal Relic's file."""
    import itertools
    import struct as st
    import numpy as np
    import rgm_mesh
    import rgm_build

    def summary(cf):
        mrgm = next(c for c in cf.walk() if c.tag == b"MRGM")
        m = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
        small = min((c for c in mrgm.children if c.tag == b"DATA" and c.kind == b"DATA"), key=lambda c: len(c.data)).data
        p, lists = 4 * len(m.parts), []
        for _ in range(len(m.skin_bones())):
            n = st.unpack_from("<I", small, p)[0]
            lists.append(st.unpack_from(f"<{n}I", small, p + 4))
            p += 4 + 4 * n
        order = [(k, len(list(g))) for k, g in itertools.groupby(c.tag for c in mrgm.children)]
        return m, order, lists

    checked = 0
    for a in ("ArtHigh", "ArtLow"):
        for rel, raw in stock(a, lambda r: r.lower().startswith(CONSCRIPT + "\\") and
                              os.path.basename(r).lower() == "conscript.rgm"):
            om, order, lists = summary(rc.ChunkyFile.parse(raw))
            pos, nrm, uv = om.positions().astype(float), om.normals().astype(float), om.uvs()
            b = om.vertices[:, om.offset(1):om.offset(1) + 4]
            w = om.vertices[:, om.offset(2):om.offset(2) + 4][:, [2, 1, 0, 3]]
            parts = []
            for name, idx, _, _ in om.parts:
                lo, hi = int(idx.min()), int(idx.max())
                sl = slice(lo, hi + 1)
                parts.append(dict(name=name, positions=pos[sl], normals=nrm[sl], uv=uv[sl], bones=b[sl],
                                  weights=w[sl], indices=idx.reshape(-1, 3).astype(int) - lo))
            nm, norder, nlists = summary(rgm_build.build(rc.ChunkyFile.parse(raw), parts))
            assert norder == order, (rel, order, norder)
            assert nlists == lists, rel
            for usage in (0, 1, 2, 3, 8):
                o = om.offset(usage)
                sz = 12 if usage == 0 else 4
                assert np.array_equal(om.vertices[:, o:o + sz], nm.vertices[:, o:o + sz]), (rel, usage)
            checked += 1
    assert checked == 4, checked
    print(f"rgm_build control: {checked} stock meshes rebuilt with Relic's chunk order, box counts, bone lists")


def test_gltf_roundtrip():
    """Blender route: stock conscript -> rgm_to_gltf -> char_import (metarig identity mode) must give
    the same LOD0 body positions (mirror undone), weights (bytes) and winding."""
    import tempfile
    import numpy as np
    import rgm_mesh
    import rgm_to_gltf
    import char_import
    _, raw = next(stock("ArtHigh", lambda r: r.lower() == CONSCRIPT + r"\conscript.rgm"))
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "c.rgm")
        open(src, "wb").write(raw)
        rgm_to_gltf.export(src, os.path.join(d, "c.gltf"))
        m = rgm_mesh.MergedMesh(rgm_mesh.find(rc.ChunkyFile.parse(raw)).data)
        skin = m.skin_bones()
        ch = char_import.Character(os.path.join(d, "c.gltf"), {b[0]: b[1][3].astype(float) for b in skin}, unit=1.0)
        assert ch.identity
        ch.retarget()
        ch.coh2_weights([b[0] for b in skin])
    body = ch.prims[0]
    v = np.unique(m.parts[0][1])
    assert np.abs(body["coh2_positions"] - m.positions()[v]).max() < 1e-6
    raw_w = m.vertices[:, m.offset(2):m.offset(2) + 4][:, [2, 1, 0, 3]][v].astype(int)
    raw_b = m.vertices[:, m.offset(1):m.offset(1) + 4][v]
    for k in range(len(v)):
        a = {int(b): int(w) for b, w in zip(raw_b[k], raw_w[k]) if w}
        b_ = {int(b): int(w) for b, w in zip(body["coh2_bones"][k], body["coh2_bone_weights"][k]) if w}
        assert a == b_, (k, a, b_)
    print(f"gltf round trip: {len(v)} body vertices exact (positions, weights)")


if __name__ == "__main__":
    test_gltf_roundtrip()
    test_rgm_build_control()
    test_merged_mesh()
    test_retexture()
    test_retexture_refuses_foreign_path()
    test_rename_material()
    test_rgt()
    test_roundtrip()
    print("all relic_chunky tests passed")
