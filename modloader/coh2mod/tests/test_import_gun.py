"""v4 spec 3 Export / spec 4 recipe. Projects in tmp_path only."""
import tomllib

import pytest
from PIL import Image

from coh2mod import importart
from coh2mod.errors import CheckFailed
from gunmesh_helpers import MUZZLE, delete_marker, move_marker, open_gun


def _proj(make_project):
    return make_project("")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_import_gun_writes_gunmesh(fs, game, tmp_path, make_project):
    proj = _proj(make_project)
    work = tmp_path / "work"
    path = open_gun(fs, game, work)
    move_marker(path, MUZZLE, dx=0.3)
    res = importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    t = tomllib.loads(_read(res["recipe"]))["gunmesh"]["long_mosin"]
    assert t["copy"] == "rifle_mosin_nagant" and t["mesh"] == "art/guns/long_mosin/long_mosin.gltf"
    assert set(t["textures"]) >= {"rifle_mosin_nagant_dif"}
    assert res["recipe"].replace("\\", "/").endswith("guns/long_mosin.toml")
    assert (tmp_path / "proj" / "art" / "guns" / "long_mosin" / "long_mosin.gltf").is_file()
    assert (tmp_path / "proj" / "art" / "guns" / "long_mosin" / "long_mosin.bin").is_file()


def test_import_gun_keeps_hand_lines(fs, game, tmp_path, make_project):
    proj = _proj(make_project)
    work = tmp_path / "work"
    path = open_gun(fs, game, work)
    res = importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    with open(res["recipe"], "a", encoding="utf-8") as f:
        f.write("# my note\n")
    res = importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    assert "# my note" in _read(res["recipe"])


def test_import_gun_refuses_check_error(fs, game, tmp_path, make_project):
    proj = _proj(make_project)
    path = open_gun(fs, game, tmp_path / "work")
    delete_marker(path, MUZZLE)
    with pytest.raises(CheckFailed):
        importart.import_art(proj, path, fs, "long_mosin", None, str(tmp_path / "work"))
    assert not (tmp_path / "proj" / "guns").exists()


def test_changed_diffuse_copied(fs, game, tmp_path, make_project):
    proj = _proj(make_project)
    work = tmp_path / "work"
    path = open_gun(fs, game, work)
    im = Image.open(work / "rifle_mosin_nagant_dif.png").convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, 8, 8))
    im.save(work / "rifle_mosin_nagant_dif.png")
    importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    assert (tmp_path / "proj" / "art" / "guns" / "long_mosin" / "rifle_mosin_nagant_dif.png").is_file()


def test_changed_normal_map_warned_not_used(fs, game, tmp_path, make_project):     # Review Focus 5
    proj = _proj(make_project)
    work = tmp_path / "work"
    path = open_gun(fs, game, work)
    im = Image.open(work / "rifle_mosin_nagant_nrm.png").convert("RGBA")
    im.paste((0, 0, 255, 255), (0, 0, 8, 8))
    im.save(work / "rifle_mosin_nagant_nrm.png")
    res = importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    assert any("only the diffuse texture can change" in i.msg for i in res["issues"])
    assert not (tmp_path / "proj" / "art" / "guns" / "long_mosin" / "rifle_mosin_nagant_nrm.png").exists()


def test_name_of_other_gun_refused(fs, game, tmp_path, make_project):     # final review Important 1
    from coh2mod.errors import RecipeError
    proj = _proj(make_project)
    importart.import_art(proj, open_gun(fs, game, tmp_path / "w1"), fs, "long_mosin", None, str(tmp_path / "w1"))
    ppsh = open_gun(fs, game, tmp_path / "w2", "smg_ppsh41")
    with pytest.raises(RecipeError, match="long_mosin is already made from rifle_mosin_nagant"):
        importart.import_art(proj, ppsh, fs, "long_mosin", None, str(tmp_path / "w2"))
    t = tomllib.loads(_read(tmp_path / "proj" / "guns" / "long_mosin.toml"))["gunmesh"]["long_mosin"]
    assert t["copy"] == "rifle_mosin_nagant"
    with open(tmp_path / "proj" / "art" / "guns" / "long_mosin" / "long_mosin.gltf", encoding="utf-8") as f:
        assert "rifle_mosin_nagant.rgm" in f.read()


def test_reverted_diffuse_drops_old_copy(fs, game, tmp_path, make_project):     # final review Important 1
    proj = _proj(make_project)
    work = tmp_path / "work"
    path = open_gun(fs, game, work)
    png = work / "rifle_mosin_nagant_dif.png"
    stock = png.read_bytes()
    im = Image.open(png).convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, 8, 8))
    im.save(png)
    importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    own = tmp_path / "proj" / "art" / "guns" / "long_mosin" / "rifle_mosin_nagant_dif.png"
    assert own.is_file()
    png.write_bytes(stock)
    importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    assert not own.exists()


def test_bad_gun_name_refused(fs, game, tmp_path, make_project):
    from coh2mod.errors import RecipeError
    proj = _proj(make_project)
    path = open_gun(fs, game, tmp_path / "work")
    with pytest.raises(RecipeError, match="lower-case"):
        importart.import_art(proj, path, fs, "Long Mosin", None, str(tmp_path / "work"))
