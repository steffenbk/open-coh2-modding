"""Mod Editor: unit-built buildings (unit-built buildings spec 6): lists, the cell grid, a new building, main stats."""
import pytest

from coh2mod import project
from coh2mod.editor import api
from coh2mod.errors import RecipeError


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def test_lists(ed):
    names = {b["building"]: b for b in ed.built_buildings("german")}
    assert names["bunker_mp"]["name"] == "Bunker" and names["bunker_mp"]["hitpoints"] == 480.0
    assert all(b["faction"] == "german" for b in names.values())
    pio = next(b for b in ed.builders("german") if b["squad"] == "pioneer_squad_mp")
    assert pio["menus"] == ["basic", "advanced"] and pio["name"] == "Pioneer Squad"


def test_cells(ed):
    basic = {c["cell"]: c for c in ed.cells("pioneer_squad_mp", "basic")}
    assert len(basic) == 12 and basic[11]["stock"] == "bunker_mp" and basic[34]["stock"] is None
    with pytest.raises(RecipeError, match="pick one"):
        ed.cells("pioneer_squad_mp", "")
    assert [c["cell"] for c in ed.cells("riflemen_squad_mp") if c["stock"] is None] == [12, 21, 22, 24, 31, 32, 33, 34]


def test_new_building_writes_a_recipe_the_build_reads(ed):
    u = ed.new_building("bunker_mp", "heavy_bunker", "Heavy Bunker", "pioneer_squad_mp", "basic", 34)
    assert u["kind"] == "building" and u["name"] == "Heavy Bunker" and u["faction"] == "german"
    assert u["build_by"] == {"unit": "pioneer_squad_mp", "menu": "basic", "cell": 34}
    labels = [f["common"] for f in u["squad"]["fields"] if f["common"]]
    assert labels[:5] == ["Hitpoints", "Manpower", "Munition", "Fuel", "Build time, seconds"]
    (r,) = project.load(ed.project_dir).recipes
    assert (r.category, r.copy, r.text) == ("building", "bunker_mp", {"screen_name": "Heavy Bunker"})
    assert next(c for c in ed.cells("pioneer_squad_mp", "basic") if c["cell"] == 34)["mine"] == "heavy_bunker"
    row = next(x for x in ed.units()["mine"] if x["squad"] == "heavy_bunker")
    assert row["name"] == "Heavy Bunker" and row["build_by"]["cell"] == 34


def test_new_building_one_menu_squad_writes_no_menu(ed):
    ed.new_building("bunker_mp", "my_bunker", "", "riflemen_squad_mp", "", 12)
    (r,) = project.load(ed.project_dir).recipes
    assert r.build_by == {"unit": "riflemen_squad_mp", "menu": None, "cell": 12}


def test_new_building_refuses_a_taken_cell(ed):
    with pytest.raises(RecipeError, match="taken"):
        ed.new_building("bunker_mp", "heavy_bunker", "", "pioneer_squad_mp", "basic", 11)


def test_cost_saves_and_reads_back(ed):
    u = ed.new_building("bunker_mp", "heavy_bunker", "", "pioneer_squad_mp", "basic", 34)
    file = u["squad"]["file"]
    u = ed.save("heavy_bunker", "squad", {"cost_ext.time_cost.cost.manpower": "50", "health_ext.hitpoints": "960"},
                u["etags"][file])
    own = {f["path"]: f.get("own") for f in u["squad"]["fields"]
           if f["path"] in ("cost_ext.time_cost.cost.manpower", "health_ext.hitpoints")}
    assert own == {"cost_ext.time_cost.cost.manpower": 50.0, "health_ext.hitpoints": 960.0}
    (r,) = project.load(ed.project_dir).recipes
    assert r.set == {"cost_ext.time_cost.cost.manpower": 50.0, "health_ext.hitpoints": 960.0}
