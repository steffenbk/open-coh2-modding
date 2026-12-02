"""v4 spec 3/4: markers as glTF nodes; MRKS rewritten only for moved markers. Real game files."""
import numpy as np
import pytest

from coh2mod import _deps, model_gltf, mrks  # noqa: F401
from coh2mod.roundtrip import compare
import relic_chunky as rc
from gunmesh_helpers import GUNS, MUZZLE, delete_marker, move_marker, open_gun


def _stock(fs, stem="rifle_mosin_nagant"):
    return rc.ChunkyFile.parse(fs.read_group("art_high", GUNS[stem]))


def test_open_writes_marker_nodes(fs, game, tmp_path):
    path = open_gun(fs, game, tmp_path)
    m = model_gltf.read_markers(path)
    assert set(m) == {"weightnode_donotdelete", MUZZLE, "marker_mosin_nagant_sniper_shell_eject"}
    assert m[MUZZLE]["parent"] == "mosin_nagant_bone"
    stock = {n: M for n, _, M in model_gltf.gun_markers(_stock(fs))}
    for name, v in m.items():
        assert np.abs(v["M"] - stock[name]).max() < 1e-5, name


@pytest.mark.parametrize("stem", ["rifle_mosin_nagant", "smg_ppsh41"])
def test_round_trip_unedited_same_data(fs, game, tmp_path, stem):
    path = open_gun(fs, game, tmp_path, stem)
    built = model_gltf.to_rgm(_stock(fs, stem), path)
    assert compare(_stock(fs, stem), built)[0] in ("identical", "same-data")
    assert mrks.chunk(built).data == mrks.chunk(_stock(fs, stem)).data       # MRKS byte-equal when nothing moved


def test_moved_muzzle_only_that_marker_changes(fs, game, tmp_path):
    path = open_gun(fs, game, tmp_path)
    move_marker(path, MUZZLE, dx=0.65)                      # glTF +x = game -x = forward
    built = model_gltf.to_rgm(_stock(fs), path)
    old = mrks.parse(mrks.chunk(_stock(fs)).data)
    new = mrks.parse(mrks.chunk(built).data)
    for a, b in zip(old, new):
        assert (a.raw == b.raw) == (a.name != MUZZLE), a.name
    got = {n: M for n, _, M in model_gltf.gun_markers(built)}[MUZZLE]
    was = {n: M for n, _, M in model_gltf.gun_markers(_stock(fs))}[MUZZLE]
    assert got[0, 3] == pytest.approx(was[0, 3] - 0.65, abs=1e-5)


def test_deleted_marker_refused(fs, game, tmp_path):
    path = open_gun(fs, game, tmp_path)
    delete_marker(path, MUZZLE)
    with pytest.raises(ValueError, match=f"marker '{MUZZLE}' was deleted or renamed"):
        model_gltf.to_rgm(_stock(fs), path)


def test_renamed_marker_refused(fs, game, tmp_path):
    path = open_gun(fs, game, tmp_path)
    move_marker(path, MUZZLE, rename="my_muzzle")
    with pytest.raises(ValueError, match="marker 'my_muzzle' is not in the stock gun"):
        model_gltf.to_rgm(_stock(fs), path)


def test_scaled_marker_refused(fs, game, tmp_path):          # Review Focus 2
    path = open_gun(fs, game, tmp_path)
    move_marker(path, MUZZLE, scale=2.0)
    with pytest.raises(ValueError, match=f"marker '{MUZZLE}' is scaled; set its scale back to 1"):
        model_gltf.to_rgm(_stock(fs), path)


def test_reparented_marker_refused(fs, game, tmp_path):      # Review Focus 3
    path = open_gun(fs, game, tmp_path)
    move_marker(path, MUZZLE, parent="")
    with pytest.raises(ValueError, match=f"marker '{MUZZLE}' is on '' now; it must stay on 'mosin_nagant_bone'"):
        model_gltf.to_rgm(_stock(fs), path)


def _json(path):
    import json
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def test_open_gun_info(fs, game, tmp_path):
    path = open_gun(fs, game, tmp_path)
    info = _json(path)["scenes"][0]["extras"]["coh2"]
    assert info["kind"] == "gun" and info["copy"] == "rifle_mosin_nagant"
    assert info["weighted"] == ["mosin_nagant_bone"] and info["stock_verts"] == 513   # probe_gunmesh B row
    assert (tmp_path / "rifle_mosin_nagant_dif.png").is_file()


@pytest.mark.parametrize("stem,dif", [("mg42_light", "tex_ax_mg42_dif"),                  # final review Important 2
                                      ("rifle_lee_enfield", "rifle_grenade_launcher_dif")])
def test_open_gun_writes_material_diffuse(fs, game, tmp_path, stem, dif):
    """The material's diffuse opens even when it lives in another folder or is not named after the gun."""
    path = open_gun(fs, game, tmp_path, stem)
    info = _json(path)["scenes"][0]["extras"]["coh2"]
    assert (tmp_path / f"{dif}.png").is_file() and dif in info["textures"]
    assert f"{dif}.png" in {i["uri"] for i in _json(path).get("images", [])}


def test_squad_model_under_weapons_stays_prop(fs, game, tmp_path, catalog_dir):
    # a squad's own model (team weapon hmg_maxim) is out of v4 scope: it opens as in v3, a prop without markers
    from coh2mod import open_cmd
    out = tmp_path / "hmg.gltf"
    open_cmd.open_stock(fs, game, "m1919a4_hmg_squad_mp", str(out), cache_dir=catalog_dir)
    info = _json(out)["scenes"][0]["extras"]["coh2"]
    assert info["kind"] == "prop" and "markers" not in info and "weighted" not in info


def test_check_clean_gun_has_no_errors(fs, game, tmp_path):
    from coh2mod import checks
    rep = checks.check(fs, open_gun(fs, game, tmp_path), str(tmp_path))
    assert not rep.errors, rep.issues


def test_check_marker_error_names_marker(fs, game, tmp_path):
    from coh2mod import checks
    path = open_gun(fs, game, tmp_path)
    delete_marker(path, MUZZLE)
    rep = checks.check(fs, path, str(tmp_path))
    assert [i.where for i in rep.errors] == [MUZZLE]


def test_check_far_marker_warns(fs, game, tmp_path):
    from coh2mod import checks
    path = open_gun(fs, game, tmp_path)
    move_marker(path, MUZZLE, dx=2.0)                     # 2 m in front of the barrel
    rep = checks.check(fs, path, str(tmp_path))
    assert not rep.errors, rep.issues
    assert any(i.where == MUZZLE and "outside the gun" in i.msg for i in rep.issues)


def test_check_weight_on_other_bone_refused(fs, game, tmp_path):
    """The only other bone in the Mosin skin is 'identity' (slot 0, no weights in stock); weights moved there pass
    the older soldier/vehicle rules, so only the gun rule catches them (a bone outside the skin is caught already)."""
    from coh2mod import checks
    from gunmesh_helpers import weight_to
    path = open_gun(fs, game, tmp_path)
    weight_to(path, "identity")
    rep = checks.check(fs, path, str(tmp_path))
    assert rep.errors and all(i.where == "identity" and "mosin_nagant_bone" in i.msg for i in rep.errors),         rep.issues                                         # one error per part (the Mosin has 2)


@pytest.mark.parametrize("stem", ["rifle_mosin_nagant", "smg_ppsh41"])
def test_check_stock_gun_has_no_warnings(fs, game, tmp_path, stem):
    """weightnode_donotdelete sits at the origin in the stock Mosin, far below the gun: not the modder's doing."""
    from coh2mod import checks
    rep = checks.check(fs, open_gun(fs, game, tmp_path, stem), str(tmp_path))
    assert rep.issues == []
