import json
import os

import numpy as np
import pytest

from coh2mod import _deps  # noqa: F401
from coh2mod import model_gltf, roundtrip
from coh2mod.tests.test_model_gltf_a2 import CONSCRIPT, PAK40, T34, stock

SCRIPT = os.path.join(os.path.dirname(__file__), "blender_scripts", "import_export.py")


def test_compare_loose_equal_and_moved(fs):
    assert roundtrip.compare_loose(stock(fs, CONSCRIPT), stock(fs, CONSCRIPT)) == []
    import rgm_mesh
    cf = stock(fs, CONSCRIPT)
    big = rgm_mesh.find(cf)
    mesh = rgm_mesh.MergedMesh(big.data)
    p = mesh.positions()
    p[0, 1] += 0.01
    mesh.set_positions(p)
    big.data = mesh.to_bytes()
    diffs = roundtrip.compare_loose(stock(fs, CONSCRIPT), cf)
    assert diffs and all("no match" in d for d in diffs)


@pytest.mark.parametrize("rel", [CONSCRIPT, T34, PAK40])
def test_blender_import_export_keeps_the_mesh(fs, run_blender, tmp_path, rel):
    a, b = tmp_path / "open.gltf", tmp_path / "blender.gltf"
    model_gltf.open_model(stock(fs, rel), rel, str(a))
    run_blender(SCRIPT, [a, b], tmp_path)
    g0, g1 = json.loads(a.read_text()), json.loads(b.read_text())
    assert g1["scenes"][0]["extras"]["coh2"] == g0["scenes"][0]["extras"]["coh2"]

    def bones(g):
        return sorted(n["extras"]["coh2"]["bone"] for n in g["nodes"] if "bone" in n.get("extras", {}).get("coh2", {}))
    assert bones(g1) == bones(g0)
    built = model_gltf.to_rgm(stock(fs, rel), str(b))
    assert roundtrip.compare_loose(stock(fs, rel), built) == []


def _nudged_uv(fs, delta):
    """T34 mrgm 0 (tread meshes store uv as 2 x float32) with every V moved by delta."""
    cf = stock(fs, T34)
    _, big, mm = model_gltf.merged_meshes(cf)[0]
    o = mm.offset(8)
    assert next(t for u, _, t in mm.decl if u == 8) == 3
    uv = mm.vertices[:, o:o + 8].copy().view("<f4").reshape(-1, 2)
    uv[:, 1] += np.float32(delta)
    mm.vertices[:, o:o + 8] = np.ascontiguousarray(uv).view(np.uint8).reshape(-1, 8)
    big.data = mm.to_bytes()
    return cf


def test_compare_loose_uv_float_tolerance(fs):
    assert roundtrip.compare_loose(stock(fs, T34), _nudged_uv(fs, 1e-7)) == []
    diffs = roundtrip.compare_loose(stock(fs, T34), _nudged_uv(fs, 1e-3))
    assert diffs and all("no match" in d for d in diffs)
