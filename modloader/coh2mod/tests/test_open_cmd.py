import hashlib
import json
import os

import pytest
from PIL import Image

from coh2mod import _deps  # noqa: F401
from coh2mod import cli, model_gltf, open_cmd
from coh2mod.errors import RecipeError
from coh2mod.tests.test_model_gltf_a2 import CONSCRIPT, T34, stock


def test_mrgm_diffuse(fs):
    assert model_gltf.mrgm_diffuse(stock(fs, CONSCRIPT)) == [r"art\armies\soviet\soldiers\conscript\conscript_dif"]
    t34 = model_gltf.mrgm_diffuse(stock(fs, T34))
    assert len(t34) == 5 and r"art\armies\soviet\vehicles\t34_76\t34_76_dif" in t34


def test_open_squad_writes_gltf_textures_and_extras(fs, game, catalog_dir, tmp_path):
    out = tmp_path / "my_conscript" / "my_conscript_stock.gltf"
    info = open_cmd.open_stock(fs, game, "conscript_squad_mp", str(out), cache_dir=catalog_dir)
    assert info["kind"] == "soldier" and info["mesh"] == "conscript"
    assert info["copy"] == "armies/soviet/soldiers/conscript/conscript_newrifle"
    g = json.loads(out.read_text())
    ex = g["scenes"][0]["extras"]["coh2"]
    assert ex["copy"] == info["copy"] and ex["mesh"] == "conscript" and ex["unit"]["squad"] == "conscript_squad_mp"
    assert ex["model"] == CONSCRIPT                      # A1 meaning kept
    png = out.parent / "conscript_dif.png"
    assert ex["textures"]["conscript_dif"] == hashlib.sha1(png.read_bytes()).hexdigest()
    # the material also names _gls/_alp/_spc, but the game has no .rgt for them (measured 2026-10-04)
    assert {"conscript_dif", "conscript_nrm"} == set(ex["textures"])
    w, h = Image.open(png).size
    assert w & (w - 1) == 0 and h & (h - 1) == 0
    mat = g["materials"][g["meshes"][0]["primitives"][0]["material"]]
    tex = g["textures"][mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
    assert g["images"][tex["source"]]["uri"] == "conscript_dif.png"


def test_open_by_model_path_and_rgm(fs, game, tmp_path):
    info = open_cmd.open_stock(fs, game, "armies/soviet/vehicles/t34_76/t34_76", str(tmp_path / "a" / "t.gltf"))
    assert info["kind"] == "vehicle" and info["unit"] is None and "t34_76_dif" in info["textures"]
    info = open_cmd.open_stock(fs, game, T34, str(tmp_path / "b" / "t.gltf"))
    assert info["mrgms"] == 5


def test_open_unknown_squad_suggests(fs, game, catalog_dir, tmp_path):
    with pytest.raises(RecipeError, match="did you mean conscript_squad_mp"):
        open_cmd.open_stock(fs, game, "conscript_sqad_mp", str(tmp_path / "x.gltf"), cache_dir=catalog_dir)


def test_cli_open_json(game, catalog_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("coh2mod.config.HOME", catalog_dir)
    out = tmp_path / "c.gltf"
    assert cli.main(["open", "conscript_squad_mp", str(out), "--game", game, "--json"]) == 0
    last = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert last["type"] == "result" and last["gltf"] == str(out) and last["unit"]["squad"] == "conscript_squad_mp"
    assert os.path.isfile(out)


def test_open_reports_missing_textures(fs, game, catalog_dir, tmp_path):
    info = open_cmd.open_stock(fs, game, "conscript_squad_mp", str(tmp_path / "m.gltf"), cache_dir=catalog_dir)
    assert info["missing_textures"] == ["conscript_alp", "conscript_gls", "conscript_spc"]
    assert info["untextured"] == []


class _NoDiffuse:
    """The stock file system, except one texture file is not there."""
    def __init__(self, fs, stem):
        self.fs, self.stem = fs, stem

    def read_group(self, group, rel):
        if rel.lower().endswith(self.stem + ".rgt"):
            raise KeyError(rel)
        return self.fs.read_group(group, rel)


def test_open_missing_diffuse_is_reported(fs, game, tmp_path):
    info = open_cmd.open_stock(_NoDiffuse(fs, "conscript_dif"), game, "armies/soviet/soldiers/conscript/conscript",
                               str(tmp_path / "n.gltf"))
    assert info["untextured"] == ["conscript_dif"] and "conscript_dif" in info["missing_textures"]
    assert "materials" not in json.loads((tmp_path / "n.gltf").read_text())


def test_cli_open_warns_for_missing_diffuse(game, tmp_path, monkeypatch, capsys):
    from coh2mod.stock import StockFS
    monkeypatch.setattr(cli, "StockFS", lambda g: _NoDiffuse(StockFS(g), "conscript_dif"))
    code = cli.main(["open", "armies/soviet/soldiers/conscript/conscript", str(tmp_path / "w.gltf"),
                     "--game", game, "--json"])
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    warns = [x for x in lines if x["type"] == "warning"]
    assert code == 0 and len(warns) == 1 and warns[0]["where"] == "conscript_dif"
    assert "conscript_dif.rgt" in warns[0]["msg"] and "without a texture" in warns[0]["msg"]
    assert lines[-1]["type"] == "result"


def test_open_t34_material_per_mrgm(fs, game, tmp_path):
    out = tmp_path / "t34" / "t.gltf"
    open_cmd.open_stock(fs, game, "armies/soviet/vehicles/t34_76/t34_76", str(out))
    g = json.loads(out.read_text())

    def image(prim):
        t = g["textures"][g["materials"][prim["material"]]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
        return g["images"][t["source"]]["uri"]

    by = {}
    for n in g["nodes"]:
        if "mesh" in n:
            prims = g["meshes"][n["mesh"]]["primitives"]
            by.setdefault(n["extras"]["coh2"]["mrgm"], set()).add(image(prims[0]))
    assert by == {0: {"t34_76_treads_dif.png"}, 1: {"t34_76_dif.png"}, 2: {"t34_76_wrecked_dif.png"},
                  3: {"t34_76_treads_dif.png"}, 4: {"t34_76_treads_dif.png"}}
    assert len(g["materials"]) == 3          # the shared treads material is written once
