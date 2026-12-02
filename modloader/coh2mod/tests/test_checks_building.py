"""Check rules for a map building (buildings spec 6.5): a deleted wall piece is an error, an outline that grows or
shrinks over 1 m is a warning, an unedited house is clean."""
import json

import numpy as np
import pytest

from coh2mod import checks
from coh2mod.tests.test_model_gltf_a2 import edit, opened

HOUSE = r"art\environment\buildings\ardenes_rural\buildings\multisub_3x3x2_01\multisub_3x3x2_01\multisub_3x3x2_01.rgm"


def msgs(rep, level):
    return [(i.msg, i.where) for i in rep.issues if i.level == level]


@pytest.fixture(scope="module")
def house(fs, tmp_path_factory):
    return opened(fs, tmp_path_factory.mktemp("house"), HOUSE, "house")


def copy_of(house, tmp_path):
    g = json.loads(house.read_text(encoding="utf-8"))
    dst = tmp_path / "h.gltf"
    (tmp_path / g["buffers"][0]["uri"]).write_bytes((house.parent / g["buffers"][0]["uri"]).read_bytes())
    dst.write_text(json.dumps(g), encoding="utf-8")
    return dst


def push(path, metres):
    """Every vertex past the middle of the house (glTF x) moved `metres` further out."""
    g = json.loads(path.read_text(encoding="utf-8"))
    binp = path.parent / g["buffers"][0]["uri"]
    buf = bytearray(binp.read_bytes())
    accs = [g["accessors"][p["attributes"]["POSITION"]] for m in g["meshes"] for p in m["primitives"]]

    def at(a):
        v = g["bufferViews"][a["bufferView"]]
        return v.get("byteOffset", 0) + a.get("byteOffset", 0)
    allx = np.concatenate([np.frombuffer(bytes(buf[at(a):at(a) + a["count"] * 12]), "<f4").reshape(-1, 3)[:, 0]
                           for a in accs])
    mid = (allx.min() + allx.max()) / 2
    for a in accs:
        p = np.frombuffer(bytes(buf[at(a):at(a) + a["count"] * 12]), "<f4").reshape(-1, 3).copy()
        p[p[:, 0] > mid, 0] += metres
        buf[at(a):at(a) + len(p) * 12] = p.tobytes()
        a["min"], a["max"] = p.min(0).tolist(), p.max(0).tolist()
    binp.write_bytes(bytes(buf))
    path.write_text(json.dumps(g), encoding="utf-8")


def part_node(g):
    return next(n for n in g["nodes"] if "mesh" in n and "plank" not in n.get("name", "").lower())


def test_unedited_house_is_clean(fs, house):
    rep = checks.check(fs, str(house))
    assert rep.extras["kind"] == "building"
    assert rep.issues == []


def test_deleted_piece_is_an_error(fs, house, tmp_path):
    path = copy_of(house, tmp_path)
    gone = {}
    edit(path, lambda g: gone.update(name=part_node(g)["extras"]["coh2"]["part"]) or part_node(g).pop("mesh"))
    errs = msgs(checks.check(fs, str(path)), "error")
    assert any("breaks off when the building is hit" in m and w == gone["name"] for m, w in errs)


def test_outline_grown_over_a_metre_warns(fs, house, tmp_path):
    path = copy_of(house, tmp_path)
    push(path, 1.5)
    rep = checks.check(fs, str(path))
    assert rep.errors == []
    assert any("units still walk around the stock shape" in m for m, _ in msgs(rep, "warning"))


def test_outline_within_a_metre_is_quiet(fs, house, tmp_path):
    path = copy_of(house, tmp_path)
    push(path, 0.5)
    rep = checks.check(fs, str(path))
    assert not any("stock shape" in m for m, _ in msgs(rep, "warning"))
