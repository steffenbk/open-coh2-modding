"""A2: what Blender does to our glTF (plan 2026-10-04-blender-addon-a2, measured facts)."""
import json

import numpy as np
import pytest

from coh2mod import _deps  # noqa: F401
from coh2mod import model_gltf, roundtrip
import relic_chunky as rc

CONSCRIPT = r"art\armies\soviet\soldiers\conscript\conscript.rgm"
T34 = r"art\armies\soviet\vehicles\t34_76\t34_76.rgm"
PAK40 = r"art\armies\german\vehicles\pak_40\pak_40\pak_40.rgm"
SIGN = r"art\environment\buildings\ardenes_urban\accessories\sign_shop_06\sign_shop_06\sign_shop_06.rgm"


def stock(fs, rel, group="art_high"):
    return rc.ChunkyFile.parse(fs.read_group(group, rel))


def opened(fs, tmp_path, rel, name="m"):
    path = tmp_path / f"{name}.gltf"
    model_gltf.open_model(stock(fs, rel), rel, str(path))
    return path


def edit(path, fn):
    g = json.loads(path.read_text(encoding="utf-8"))
    fn(g)
    path.write_text(json.dumps(g), encoding="utf-8")


def part_names(cf, which=0):
    return [p[0] for p in model_gltf.merged_meshes(cf)[which][2].parts]


def attrs_of(g, node):
    return g["meshes"][node["mesh"]]["primitives"][0]["attributes"]


def drop_attrs(g, prefix, mrgm=None, part=None):
    for n in g["nodes"]:
        info = n.get("extras", {}).get("coh2", {})
        if "mesh" not in n or (part and info.get("part") != part) or (mrgm is not None and info.get("mrgm") != mrgm):
            continue
        at = attrs_of(g, n)
        for k in [k for k in at if k.startswith(prefix)]:
            del at[k]


def test_pack_u16_round_trip():
    raw = np.array([[0, 0, 0, 0], [255, 255, 255, 255], [39, 96, 179, 62]], np.uint8)
    np.testing.assert_array_equal(model_gltf.unpack_u16(model_gltf.pack_u16(raw), "x"), raw)
    with pytest.raises(ValueError, match="_COH2_U14.*whole numbers"):
        model_gltf.unpack_u16(np.array([[0.5, 0.0]]), "_COH2_U14")


def test_raw_elements_are_float_pairs(fs, tmp_path):
    # Blender 4.2 clamps u8 VEC4 custom attributes to 1.0; float VEC2 survives (measured 2026-10-04)
    g = json.loads(opened(fs, tmp_path, PAK40).read_text())
    accs = [g["accessors"][a] for m in g["meshes"] for k, a in m["primitives"][0]["attributes"].items()
            if k.startswith("_COH2")]
    assert accs and all(a["componentType"] == 5126 and a["type"] == "VEC2" for a in accs)


def test_parts_come_back_in_stock_order(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)

    def swap(g):
        i, j = [k for k, n in enumerate(g["nodes"]) if "mesh" in n][:2]
        g["nodes"][i], g["nodes"][j] = g["nodes"][j], g["nodes"][i]
    edit(path, swap)
    cf = model_gltf.to_rgm(stock(fs, CONSCRIPT), str(path))
    assert part_names(cf) == part_names(stock(fs, CONSCRIPT))


def test_deleted_part_gets_placeholder_and_note(fs, tmp_path):
    # Review Focus 1
    path = opened(fs, tmp_path, CONSCRIPT)
    edit(path, lambda g: next(n for n in g["nodes"] if n.get("name") == "Hat").pop("mesh"))
    notes = []
    cf = model_gltf.to_rgm(stock(fs, CONSCRIPT), str(path), notes)
    names = part_names(cf)
    assert names == part_names(stock(fs, CONSCRIPT))
    hat = model_gltf.merged_meshes(cf)[0][2].parts[names.index("Hat")]
    assert len(np.unique(hat[1])) == 3
    assert any("'Hat'" in n and "placeholder" in n for n in notes)


def test_match_group():
    stock_parts = [["a", "b"], ["c"], ["a", "b", "a_LOD2"]]
    assert model_gltf.match_group(["c"], stock_parts) == 1
    assert model_gltf.match_group(["b", "a"], stock_parts) == 0
    assert model_gltf.match_group(["a_LOD2"], stock_parts) == 2
    with pytest.raises(ValueError, match="zzz"):
        model_gltf.match_group(["zzz"], stock_parts)


def test_artlow_soldier_takes_its_parts_from_the_arthigh_gltf(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)
    low = stock(fs, CONSCRIPT, "art_low")
    cf = model_gltf.to_rgm(low, str(path))
    assert part_names(cf) == part_names(low)
    got = model_gltf.merged_meshes(cf)[0][2]
    high = model_gltf.merged_meshes(stock(fs, CONSCRIPT))[0][2]

    def shape(mesh, name):
        idx = next(p[1] for p in mesh.parts if p[0] == name)
        return np.unique(mesh.positions()[np.unique(idx)], axis=0)
    np.testing.assert_array_equal(shape(got, "conscript_LOD2"), shape(high, "conscript_LOD2"))


def test_artlow_vehicle_groups_match_by_part_names(fs, tmp_path):
    path = opened(fs, tmp_path, T34)
    low = stock(fs, T34, "art_low")
    cf = model_gltf.to_rgm(low, str(path))
    assert [[p[0] for p in m.parts] for _, _, m in model_gltf.merged_meshes(cf)] == \
           [[p[0] for p in m.parts] for _, _, m in model_gltf.merged_meshes(low)]


def test_template_is_not_changed_even_on_error(fs, tmp_path):
    # deferred minor M4
    bad = opened(fs, tmp_path, CONSCRIPT, "bad")
    edit(bad, lambda g: next(n for n in g["nodes"] if n.get("extras", {}).get("coh2", {}).get("bone")
                             == "metarig_pelvis")["extras"]["coh2"].update(bone="metarig_tail"))
    tmpl = stock(fs, CONSCRIPT)
    before = tmpl.to_bytes()
    with pytest.raises(ValueError, match="metarig_tail"):
        model_gltf.to_rgm(tmpl, str(bad))
    assert tmpl.to_bytes() == before
    model_gltf.to_rgm(tmpl, str(opened(fs, tmp_path, CONSCRIPT, "ok")))
    assert tmpl.to_bytes() == before


def test_raw_data_lost_on_every_part_names_them(fs, tmp_path):
    # deferred minor M1: was "cannot write vertex element usage 14" with no part named
    path = opened(fs, tmp_path, PAK40)
    edit(path, lambda g: drop_attrs(g, "_COH2_U14", mrgm=0))
    with pytest.raises(ValueError, match=r"part\(s\) .* lost vertex data _COH2_U14"):
        model_gltf.to_rgm(stock(fs, PAK40), str(path))


def test_raw_data_of_wrong_width_names_the_part(fs, tmp_path):
    # deferred minor M2: usage 14 is 16 bytes on pak_40 (4 chunks); losing chunk 3 leaves 12
    path = opened(fs, tmp_path, PAK40)
    g = json.loads(path.read_text())
    node = next(n for n in g["nodes"] if "mesh" in n and "_COH2_U14_3" in attrs_of(g, n))
    part = node["extras"]["coh2"]["part"]
    edit(path, lambda g: drop_attrs(g, "_COH2_U14_3", part=part))
    with pytest.raises(ValueError, match=f"part '{part}'.*12 bytes.*16"):
        model_gltf.to_rgm(stock(fs, PAK40), str(path))


def test_unknown_raw_attribute_is_ignored(fs, tmp_path):
    # deferred minor M3: a part gaining _COH2_U<n> the mesh does not have broke the other parts
    path = opened(fs, tmp_path, PAK40)

    def add(g):
        n = next(n for n in g["nodes"] if "mesh" in n and "_COH2_U14" in attrs_of(g, n))
        attrs_of(g, n)["_COH2_U99"] = attrs_of(g, n)["_COH2_U14"]
    edit(path, add)
    model_gltf.to_rgm(stock(fs, PAK40), str(path))


def test_fail_detail_has_no_line_breaks(fs, tmp_path, monkeypatch):
    # deferred minor M5: a newline in an exception message split a table row
    monkeypatch.setattr(roundtrip.model_gltf, "to_rgm",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("a\nb\tc")))
    row = roundtrip.check_one(fs, "ArtHigh", SIGN, str(tmp_path))
    assert row["result"] == "fail" and "\n" not in row["detail"] and "\t" not in row["detail"]
