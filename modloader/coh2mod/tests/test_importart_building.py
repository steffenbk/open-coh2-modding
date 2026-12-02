"""import-art for a map building (buildings spec 3 step 4): units\\<asset>.toml with [building.<key>] and its model
table; repainted shared textures listed by stem; hand edits kept; the recipe builds."""
import json
import tomllib

import pytest
from PIL import Image

from coh2mod import importart, open_cmd, project
from coh2mod.errors import CheckFailed
from coh2mod.parts import art, stats, text

MODEL = "environment/buildings/ardenes_rural/buildings/multisub_3x3x2_01/multisub_3x3x2_01/multisub_3x3x2_01"


@pytest.fixture
def opened_house(fs, game, catalog_dir, tmp_path):
    out = tmp_path / "work" / "my_house.gltf"
    open_cmd.open_stock(fs, game, "multisub_3x3x2_01", str(out), cache_dir=catalog_dir)
    return out


def red(png):
    with Image.open(png) as im:
        im = im.convert("RGBA")
    Image.new("RGBA", im.size, (200, 20, 20, 255)).save(png)


def test_building_recipe_written_and_builds(make_project, make_ctx, fs, opened_house):
    root = make_project("")
    red(opened_house.parent / "substance_ardenes_rural_dif.png")
    res = importart.import_art(root, str(opened_house), fs, "my_house", {"key": "my_house", "name": "Old Mill"},
                               textures_dir=str(opened_house.parent))
    with open(res["recipe"], "rb") as f:
        data = tomllib.load(f)
    b = data["building"]["my_house"]
    assert b["copy"] == "multisub_3x3x2_01" and "name" not in b      # map buildings have no screen_name
    assert b["model"] == {"copy": MODEL, "name": "my_house", "mesh": "art/my_house/my_house.gltf",
                          "textures": {"substance_ardenes_rural_dif": "art/my_house/substance_ardenes_rural_dif.png"}}
    assert "unit" not in data
    proj, ctx = make_ctx(root)
    for r in proj.recipes:
        stats.apply(r, ctx)
        text.apply(r, ctx)
        art.apply(r, ctx)
    assert not ctx.errors, ctx.errors
    assert any("own copy" in line and "substance_ardenes_rural_dif" in line for line in ctx.report)


def test_reexport_keeps_hand_edits_and_renames(make_project, fs, opened_house):
    root = make_project("")
    res = importart.import_art(root, str(opened_house), fs, "my_house", {"key": "my_house", "name": "A"})
    with open(res["recipe"], "a", encoding="utf-8") as f:
        f.write('\n# my note\n[building.my_house.set]\n"health_ext.hitpoints" = 3000.0\n')
    importart.import_art(root, str(opened_house), fs, "my_house", {"key": "mill", "name": "B"})
    text = open(res["recipe"], encoding="utf-8").read()
    data = tomllib.loads(text)
    assert "# my note" in text and list(data["building"]) == ["mill"]
    assert data["building"]["mill"]["set"] == {"health_ext.hitpoints": 3000.0}
    assert "name" not in data["building"]["mill"]
    assert project.load(root).recipes[0].category == "building"


def test_building_opened_by_path_is_refused(make_project, fs, game, tmp_path):
    out = tmp_path / "w" / "h.gltf"
    open_cmd.open_stock(fs, game, "art/" + MODEL + ".rgm", str(out))
    with pytest.raises(CheckFailed) as e:
        importart.import_art(make_project(""), str(out), fs, "h", {"key": "h"})
    assert any("building list" in i.msg for i in e.value.issues)
