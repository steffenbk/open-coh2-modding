import hashlib
import json

import numpy as np
from PIL import Image

from coh2mod import _deps  # noqa: F401
from coh2mod import checks, model_gltf
from coh2mod.tests.test_model_gltf_a2 import CONSCRIPT, T34, edit, opened, stock


def msgs(rep, level):
    return [(i.msg, i.where) for i in rep.issues if i.level == level]


def node(g, name):
    return next(n for n in g["nodes"] if n.get("name") == name)


def bone(g, name):
    return next(n for n in g["nodes"] if n.get("extras", {}).get("coh2", {}).get("bone") == name)


def poke(path, part, attr, row, col, delta):
    """Add delta to one float of a part's accessor in the .bin."""
    g = json.loads(path.read_text())
    acc = g["accessors"][g["meshes"][node(g, part)["mesh"]]["primitives"][0]["attributes"][attr]]
    view = g["bufferViews"][acc["bufferView"]]
    width = {"VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    binp = path.with_suffix(".bin")
    data = np.frombuffer(binp.read_bytes(), np.uint8).copy()
    off = view["byteOffset"] + acc.get("byteOffset", 0) + 4 * (row * width + col)
    v = data[off:off + 4].view("<f4")
    v += delta
    binp.write_bytes(data.tobytes())


def test_unedited_model_has_no_issues(fs, tmp_path):
    assert checks.check(fs, str(opened(fs, tmp_path, CONSCRIPT))).issues == []
    assert checks.check(fs, str(opened(fs, tmp_path, T34, "t"))).issues == []


def test_not_from_stock_is_an_error(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)
    edit(path, lambda g: g["scenes"][0].pop("extras"))
    assert any("not a CoH2 model file" in m for m, _ in msgs(checks.check(fs, str(path)), "error"))


def test_new_object_names_it(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)

    def new(g):
        n = node(g, "Hat")
        n["name"] = "my_box"
        del n["extras"]
    edit(path, new)
    errs = msgs(checks.check(fs, str(path)), "error")
    assert any(w == "my_box" for _, w in errs)


def test_soldier_bone_renamed_is_an_error_vehicle_not(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)
    edit(path, lambda g: bone(g, "metarig_pelvis").update(name="hips"))
    assert any("renamed" in m and w == "hips" for m, w in msgs(checks.check(fs, str(path)), "error"))
    t = opened(fs, tmp_path, T34, "t")
    edit(t, lambda g: bone(g, "bone_chassis").update(name="body"))
    assert checks.check(fs, str(t)).errors == []


def test_new_bone_is_an_error(fs, tmp_path):
    path = opened(fs, tmp_path, T34)
    edit(path, lambda g: bone(g, "bone_chassis").update(name="extra_bone") or bone(g, "bone_chassis").pop("extras"))
    errs = msgs(checks.check(fs, str(path)), "error")
    assert any("is new" in m and w == "extra_bone" for m, w in errs)
    assert any("deleted" in m and w == "bone_chassis" for m, w in errs)


def test_moved_bone_is_a_warning(fs, tmp_path):
    path = opened(fs, tmp_path, T34)

    def move(g):
        b = bone(g, "bone_chassis")
        b["translation"] = [b["translation"][0], b["translation"][1] + 0.1, b["translation"][2]]
    edit(path, move)
    rep = checks.check(fs, str(path))
    assert rep.errors == []
    assert any("moved 10.0 cm" in m and w == "bone_chassis" for m, w in msgs(rep, "warning"))


def test_deleted_part_is_a_warning(fs, tmp_path):
    # Review Focus 1
    path = opened(fs, tmp_path, CONSCRIPT)
    edit(path, lambda g: node(g, "Hat").pop("mesh"))
    rep = checks.check(fs, str(path))
    assert rep.errors == [] and rep.built is not None
    assert any("placeholder" in m and w == "Hat" for m, w in msgs(rep, "warning"))


def test_part_not_in_stock_model_is_a_warning(fs, tmp_path):
    # controller ruling: to_rgm drops such a part silently, so check says so
    path = opened(fs, tmp_path, CONSCRIPT)
    edit(path, lambda g: node(g, "Hat").update(name="Hat.001"))
    # the object name changes, the part info (extras) still says "Hat": retarget the part name too
    def rename(g):
        n = node(g, "Hat.001")
        n["extras"]["coh2"]["part"] = "Hat.001"
    edit(path, rename)
    rep = checks.check(fs, str(path))
    assert rep.errors == []
    assert any("'Hat.001' is not in the stock model" in m and "will not be in the game" in m
               and w == "Hat.001" for m, w in msgs(rep, "warning"))


def test_unweighted_vertex_is_an_error_naming_the_part(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)
    g = json.loads(path.read_text())
    acc = g["accessors"][g["meshes"][node(g, "Hat")["mesh"]]["primitives"][0]["attributes"]["WEIGHTS_0"]]
    view = g["bufferViews"][acc["bufferView"]]
    binp = path.with_suffix(".bin")
    data = bytearray(binp.read_bytes())
    data[view["byteOffset"]:view["byteOffset"] + 16] = bytes(16)
    binp.write_bytes(data)
    assert any("no bone weight" in m and w == "Hat" for m, w in msgs(checks.check(fs, str(path)), "error"))


def test_edited_part_with_unchanged_lods_warns(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)
    poke(path, "conscript", "POSITION", 0, 0, 0.05)
    warns = msgs(checks.check(fs, str(path)), "warning")
    assert any("conscript_LOD1" in m and "conscript_LOD2" in m and w == "conscript" for m, w in warns)


def test_uv_outside_0_1_on_packed_uvs_warns(fs, tmp_path):
    path = opened(fs, tmp_path, CONSCRIPT)
    poke(path, "Hat", "TEXCOORD_0", 0, 0, 5.0)
    assert any("outside 0..1" in m and w == "Hat" for m, w in msgs(checks.check(fs, str(path)), "warning"))


def test_vertex_count_over_twice_stock_warns(fs, tmp_path, monkeypatch):
    path = opened(fs, tmp_path, CONSCRIPT)
    real = model_gltf.read_gltf

    def doubled(p):
        x, by = real(p)
        part = next(q for q in by[0] if q["name"] == "Hat")
        for k in ("positions", "normals", "uv"):
            part[k] = np.concatenate([part[k]] * 3)
        for k in ("joints", "weights"):
            part[k] = np.concatenate([part[k]] * 3)
        return x, by
    monkeypatch.setattr(model_gltf, "read_gltf", doubled)
    assert any("over twice" in m and w == "Hat" for m, w in msgs(checks.check(fs, str(path)), "warning"))


def test_textures(fs, tmp_path):
    # Review Focus 5
    tex = tmp_path / "tex"
    tex.mkdir()
    same = tex / "conscript_dif.png"
    Image.new("RGBA", (64, 64), (1, 2, 3, 255)).save(same)
    digests = {"conscript_dif": hashlib.sha1(same.read_bytes()).hexdigest(), "conscript_nrm": "0" * 40,
               "conscript_spc": "0" * 40, "conscript_gls": "0" * 40, "conscript_alp": "0" * 40}
    Image.new("RGBA", (1000, 1000)).save(tex / "conscript_nrm.png")      # not a power of two
    Image.new("RGBA", (4096, 4096)).save(tex / "conscript_spc.png")      # big
    (tex / "conscript_gls.png").write_bytes(b"not a png")                # unreadable
    path = tmp_path / "m.gltf"                                           # conscript_alp.png missing
    model_gltf.open_model(stock(fs, CONSCRIPT), CONSCRIPT, str(path), extra={"textures": digests})
    rep = checks.check(fs, str(path), str(tex))
    errs, warns = msgs(rep, "error"), msgs(rep, "warning")
    assert any("1000x1000" in m and w == "conscript_nrm" for m, w in errs)
    assert any("cannot be read" in m and w == "conscript_gls" for m, w in errs)
    assert any("4096x4096" in m and w == "conscript_spc" for m, w in warns)
    assert any("missing" in m and w == "conscript_alp" for m, w in warns)
    assert rep.changed_textures == ["conscript_spc"]                    # unchanged dif is not listed
