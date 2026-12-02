import json

import numpy as np
import pytest

from coh2mod import _deps  # noqa: F401
import relic_chunky as rc
import rgm_build
import rgm_mesh

SIGN = r"art\environment\buildings\ardenes_urban\accessories\sign_shop_06\sign_shop_06\sign_shop_06.rgm"
CONSCRIPT = r"art\armies\soviet\soldiers\conscript\conscript.rgm"
T34 = r"art\armies\soviet\vehicles\t34_76\t34_76.rgm"


def stock(fs, rel, group="art_high"):
    return rc.ChunkyFile.parse(fs.read_group(group, rel))


def mrgm_children(cf, which=0):
    m = [c for c in cf.walk() if c.tag == b"MRGM"][which]
    return m, [c.tag for c in m.children]


def small_block(m):
    return min((c for c in m.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data)).data


def parts_from_mesh(mesh):
    """Stock merged mesh -> rgm_build part dicts (same vertices, same triangles)."""
    pos, nrm, uv = mesh.positions().astype(float), mesh.normals().astype(float), mesh.uvs()
    skinned = bool(mesh.skin_bones())
    if skinned:
        bi, bw = mesh.bones()
    out = []
    for name, idx, _, _ in mesh.parts:
        v = np.unique(idx)
        remap = np.full(len(pos), -1)
        remap[v] = np.arange(len(v))
        n = len(v)
        out.append({"name": name, "positions": pos[v], "normals": nrm[v], "uv": uv[v],
                    "bones": bi[v] if skinned else np.zeros((n, 4), np.uint8),
                    "weights": np.round(bw[v] * 255).astype(np.uint8) if skinned
                    else np.tile(np.array([255, 0, 0, 0], np.uint8), (n, 1)),
                    "indices": remap[idx.reshape(-1, 3).astype(int)]})
    return out


def test_rebuild_rigid_matches_stock_layout(fs):
    cf = stock(fs, SIGN)
    m, tags = mrgm_children(cf)
    want_small = small_block(m)
    mesh = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
    assert not mesh.skin_bones()
    rgm_build.build(cf, parts_from_mesh(mesh))
    m2, tags2 = mrgm_children(cf)
    assert tags2 == tags                       # DATA BVOL MRFM DATA BVOL BVOL BIMP
    assert small_block(m2) == want_small       # ranges + 4 zero bytes per part
    assert not [c for c in m2.children if c.tag == b"BIMP"][0].children


def test_unused_bone_columns_kept_as_given(fs):
    # stock never stores slot 0 in a zero-weight column (conscript: all slot 1; t34 hull: mixed,
    # measured 2026-10-04), so the builder keeps what it is given
    cf = stock(fs, CONSCRIPT)
    mesh = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
    want_bi, want_bw = mesh.bones()
    rgm_build.build(cf, parts_from_mesh(mesh))
    bi, bw = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data).bones()
    np.testing.assert_array_equal(bi[bw == 0], want_bi[want_bw == 0])


@pytest.mark.parametrize("rel, which", [(CONSCRIPT, 0), (T34, 1)])
def test_rebuild_skinned_matches_stock_small_block(fs, rel, which):
    # small block = ranges, part list per skin slot FROM SLOT 0 (t34 mrgm 1: "identity" weights part 40),
    # used-slot list per part from influence columns 2-4 only (475/480 parts of 28 models, 2026-10-04)
    cf = stock(fs, rel)
    m, tags = mrgm_children(cf, which)
    want = small_block(m)
    big = max((k for k in m.children if k.tag == b"DATA"), key=lambda k: len(k.data))
    rgm_build.build(cf, parts_from_mesh(rgm_mesh.MergedMesh(big.data)), which, stock_lists=True)
    m2, tags2 = mrgm_children(cf, which)
    assert tags2 == tags
    assert small_block(m2) == want


@pytest.mark.parametrize("rel, which", [(CONSCRIPT, 0), (T34, 1)])
def test_rebuild_skinned_matches_stock_boxes(fs, rel, which):
    # slot boxes = every vertex of triangles touching the slot with weight > 0 (final review I1,
    # probes\probe_bone_boxes.py 2026-10-04); the owner rule rebuilt 155/199 conscript boxes differently
    import struct
    cf = stock(fs, rel)
    m, _ = mrgm_children(cf, which)
    want = [c.data for c in m.children if c.tag == b"BVOL"]
    big = max((k for k in m.children if k.tag == b"DATA"), key=lambda k: len(k.data))
    rgm_build.build(cf, parts_from_mesh(rgm_mesh.MergedMesh(big.data)), which, stock_lists=True)
    m2, _ = mrgm_children(cf, which)
    got = [c.data for c in m2.children if c.tag == b"BVOL"]
    assert len(got) == len(want)
    bad = [k for k, (a, b) in enumerate(zip(want, got))
           if a[0] != b[0] or not np.allclose(struct.unpack("<15f", a[1:]), struct.unpack("<15f", b[1:]), atol=1e-5)]
    assert not bad, f"{len(bad)}/{len(want)} boxes differ, first {bad[:5]}"


def _edited_gltf(fs, tmp_path, edit):
    cf = stock(fs, CONSCRIPT)
    path = str(tmp_path / "m.gltf")
    model_gltf.open_model(cf, CONSCRIPT, path)
    g = json.load(open(path, encoding="utf-8"))
    edit(g)
    json.dump(g, open(path, "w", encoding="utf-8"))
    return path


def test_duplicated_part_is_an_error_naming_it(fs, tmp_path):
    # final review I2: a duplicated Blender object keeps its custom props -> two parts, same name
    def dup(g):
        n = next(n for n in g["nodes"] if "mesh" in n)
        g["nodes"].append(dict(n))
        g["scenes"][0]["nodes"].append(len(g["nodes"]) - 1)
    path = _edited_gltf(fs, tmp_path, dup)
    name = next(n for n in json.load(open(path))["nodes"] if "mesh" in n)["extras"]["coh2"]["part"]
    with pytest.raises(ValueError, match=f"part '{name}'.*twice"):
        model_gltf.to_rgm(stock(fs, CONSCRIPT), path)


def test_mesh_with_two_primitives_is_an_error_naming_it(fs, tmp_path):
    # final review I2: Blender splits a mesh per material, so a second material slot makes 2 primitives
    def split(g):
        mesh = g["meshes"][next(n for n in g["nodes"] if "mesh" in n)["mesh"]]
        mesh["primitives"].append(dict(mesh["primitives"][0]))
    path = _edited_gltf(fs, tmp_path, split)
    with pytest.raises(ValueError, match="material"):
        model_gltf.to_rgm(stock(fs, CONSCRIPT), path)


def test_second_uv_set_is_written(fs):
    cf = stock(fs, T34)
    which = next(i for i, m in enumerate(c for c in cf.walk() if c.tag == b"MRGM")
                 if any(u == 9 for u, _, _ in rgm_mesh.MergedMesh(
                     max((k for k in m.children if k.tag == b"DATA"), key=lambda k: len(k.data)).data).decl))
    m = [c for c in cf.walk() if c.tag == b"MRGM"][which]
    big = max((k for k in m.children if k.tag == b"DATA"), key=lambda k: len(k.data))
    mesh = rgm_mesh.MergedMesh(big.data)
    parts = parts_from_mesh(mesh)
    for p in parts:
        p["uv2"] = np.full((len(p["positions"]), 2), 0.5)
    rgm_build.build(cf, parts, which)
    big = max((k for k in m.children if k.tag == b"DATA"), key=lambda k: len(k.data))
    back = rgm_mesh.MergedMesh(big.data)
    o = back.offset(9)
    typ = next(t for u, _, t in back.decl if u == 9)
    want = (np.full((1, 2), 0.5, "<f4").view(np.uint8) if typ == 3
            else rgm_build._uv_bytes(np.full((1, 2), 0.5)))
    got = back.vertices[:, o:o + want.shape[1]]
    assert (got == want).all()           # 0.5 everywhere, not the zero-uv default


from coh2mod import model_gltf  # noqa: E402


def test_model_kind(fs):
    assert model_gltf.model_kind(CONSCRIPT, stock(fs, CONSCRIPT)) == ("soldier", "locked")
    assert model_gltf.model_kind(T34, stock(fs, T34)) == ("vehicle", "movable")
    assert model_gltf.model_kind(SIGN, stock(fs, SIGN)) == ("prop", "none")


def test_open_conscript(fs, tmp_path):
    cf = stock(fs, CONSCRIPT)
    out = tmp_path / "conscript.gltf"
    info = model_gltf.open_model(cf, CONSCRIPT, str(out))
    g = json.loads(out.read_text())
    assert (tmp_path / "conscript.bin").exists()
    x = g["scenes"][0]["extras"]["coh2"]
    assert x["schema"] == 1 and x["kind"] == "soldier" and x["bones"] == "locked"
    assert x["model"] == CONSCRIPT and len(x["mrgms"]) == 1
    meshes = [n for n in g["nodes"] if "mesh" in n]
    mesh = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
    assert [n["extras"]["coh2"]["part"] for n in meshes] == [p[0] for p in mesh.parts]   # all LODs too
    bones = [n for n in g["nodes"] if "bone" in n.get("extras", {}).get("coh2", {})]
    # + skin slot 0 "identity", which is not in FOLD SKEL: an extra joint at the origin
    assert len(bones) == info["joints"] == len(rgm_mesh.skeleton(cf)) + 1
    ident = [n for n in bones if n["extras"]["coh2"]["bone"] == "identity"]
    assert len(ident) == 1 and ident[0].get("translation", [0, 0, 0]) == [0, 0, 0]
    assert all("skin" in n for n in meshes)
    # left-handed -> right-handed: first vertex X mirrored
    acc = g["accessors"][g["meshes"][meshes[0]["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    assert acc["max"][0] == pytest.approx(-mesh.positions()[np.unique(mesh.parts[0][1])][:, 0].min(), abs=1e-5)


def test_open_vehicle_has_all_merged_meshes(fs, tmp_path):
    cf = stock(fs, T34)
    info = model_gltf.open_model(cf, T34, str(tmp_path / "t34.gltf"))
    assert info["mrgms"] == len(model_gltf.merged_meshes(cf)) == 5
    g = json.loads((tmp_path / "t34.gltf").read_text())
    assert {n["extras"]["coh2"]["mrgm"] for n in g["nodes"] if "mesh" in n} == {0, 1, 2, 3, 4}


def test_open_rigid_prop_has_no_skin(fs, tmp_path):
    info = model_gltf.open_model(stock(fs, SIGN), SIGN, str(tmp_path / "sign.gltf"))
    g = json.loads((tmp_path / "sign.gltf").read_text())
    assert info["joints"] == 0 and "skins" not in g
    assert [n["extras"]["coh2"]["part"] for n in g["nodes"] if "mesh" in n] == \
        ["Sign_Shop_02", "Sign_Shop_02_DamageState_01"]


def test_open_empty_model_refused(fs, tmp_path):
    rel = r"art\armies\common\vehicles\abandon_sync\abandon_sync.rgm"
    with pytest.raises(ValueError, match="no merged mesh"):
        model_gltf.open_model(stock(fs, rel), rel, str(tmp_path / "x.gltf"))


def _open(fs, tmp_path, rel, name):
    cf = stock(fs, rel)
    path = tmp_path / f"{name}.gltf"
    model_gltf.open_model(cf, rel, str(path))
    return path


def _edit(path, fn):
    g = json.loads(path.read_text())
    fn(g)
    path.write_text(json.dumps(g))


def test_weights_u8():
    w = np.array([[0.5, 0.5, 0, 0], [1 / 3, 1 / 3, 1 / 3, 0], [0.2, 0.2, 0.2, 0.2]])
    out = model_gltf.weights_u8(w)
    assert out.dtype == np.uint8 and (out.astype(int).sum(1) == 255).all()
    assert out[0, 0] + out[0, 1] == 255
    with pytest.raises(ValueError, match="no bone weight"):
        model_gltf.weights_u8(np.zeros((1, 4)))


def test_back_conscript_same_vertices(fs, tmp_path):
    path = _open(fs, tmp_path, CONSCRIPT, "c")
    want = rgm_mesh.MergedMesh(rgm_mesh.find(stock(fs, CONSCRIPT)).data)
    cf = model_gltf.to_rgm(stock(fs, CONSCRIPT), str(path))
    got = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
    assert [p[0] for p in got.parts] == [p[0] for p in want.parts]
    np.testing.assert_array_equal(got.positions(), want.positions())
    np.testing.assert_array_equal(got.uvs(), want.uvs())
    np.testing.assert_allclose(got.normals(), want.normals(), atol=1e-6)


def test_back_keeps_signed_zero_positions(fs, tmp_path):
    # x = +0.0 came back as -0.0 through the identity node matrix (14 values, round-trip table 2026-10-04)
    rel = r"art\armies\aef\projectiles\aef_grenade_rpg43\aef_grenade_rpg43.rgm"
    path = _open(fs, tmp_path, rel, "g")
    want = rgm_mesh.MergedMesh(rgm_mesh.find(stock(fs, rel)).data).positions()
    got = rgm_mesh.MergedMesh(rgm_mesh.find(model_gltf.to_rgm(stock(fs, rel), str(path))).data).positions()
    np.testing.assert_array_equal(got.view(np.uint32), want.view(np.uint32))


def test_back_rigid_prop(fs, tmp_path):
    path = _open(fs, tmp_path, SIGN, "s")
    cf = model_gltf.to_rgm(stock(fs, SIGN), str(path))
    m, tags = mrgm_children(cf)
    assert tags == mrgm_children(stock(fs, SIGN))[1]


def test_unweighted_vertex_names_the_part(fs, tmp_path):
    path = _open(fs, tmp_path, CONSCRIPT, "c")
    g = json.loads(path.read_text())
    node = next(n for n in g["nodes"] if "mesh" in n)
    acc = g["accessors"][g["meshes"][node["mesh"]]["primitives"][0]["attributes"]["WEIGHTS_0"]]
    view = g["bufferViews"][acc["bufferView"]]
    binp = tmp_path / "c.bin"
    data = bytearray(binp.read_bytes())
    data[view["byteOffset"]:view["byteOffset"] + 16] = bytes(16)        # vertex 0: all weights 0
    binp.write_bytes(data)
    with pytest.raises(ValueError, match=f"part '{node['name']}'.*no bone weight"):
        model_gltf.to_rgm(stock(fs, CONSCRIPT), str(path))


def test_node_without_coh2_extras_refused(fs, tmp_path):
    path = _open(fs, tmp_path, SIGN, "s")

    def strip(g):
        n = next(n for n in g["nodes"] if "mesh" in n)
        n["name"] = "my_new_box"
        del n["extras"]
    _edit(path, strip)
    with pytest.raises(ValueError, match="my_new_box.*not from 'Start from stock'"):
        model_gltf.to_rgm(stock(fs, SIGN), str(path))


def test_renamed_bone_maps_by_extras(fs, tmp_path):
    path = _open(fs, tmp_path, CONSCRIPT, "c")
    _edit(path, lambda g: next(n for n in g["nodes"] if n.get("extras", {}).get("coh2", {}).get("bone")
                                == "metarig_pelvis").update(name="pelvis_renamed_in_blender"))
    model_gltf.to_rgm(stock(fs, CONSCRIPT), str(path))         # no error


def test_unknown_bone_refused(fs, tmp_path):
    path = _open(fs, tmp_path, CONSCRIPT, "c")
    _edit(path, lambda g: next(n for n in g["nodes"] if n.get("extras", {}).get("coh2", {}).get("bone")
                                == "metarig_pelvis")["extras"]["coh2"].update(bone="metarig_tail"))
    with pytest.raises(ValueError, match="metarig_tail"):
        model_gltf.to_rgm(stock(fs, CONSCRIPT), str(path))


def test_too_many_vertices_reaches_caller(fs, tmp_path, monkeypatch):
    path = _open(fs, tmp_path, SIGN, "s")
    real = model_gltf.read_gltf

    def big(p):
        x, by = real(p)
        part = by[0][0]
        n = 70000
        part.update(positions=np.zeros((n, 3)), normals=np.tile([0.0, 1, 0], (n, 1)), uv=np.zeros((n, 2)),
                    uv2=None, indices=np.zeros((1, 3), int))
        return x, by
    monkeypatch.setattr(model_gltf, "read_gltf", big)
    with pytest.raises(ValueError, match="65,535"):
        model_gltf.to_rgm(stock(fs, SIGN), str(path))
