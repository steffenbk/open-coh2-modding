"""Buildings plan task 8: [building.*] recipes in the Mod Editor - listed under "In your mod" as kind building, main
stats hitpoints / squads held / soldiers held (paths from the multisub_3x3x2_01 ebps, 2026-10-22), saved into the
building table. No soldier/vehicle part, no weapons."""
import tomllib

import pytest

from coh2mod.editor import api

RECIPE = """
[building.my_house]
copy = "multisub_3x3x2_01"
"""


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    return api.Editor(game, make_project(RECIPE, recipe_file="units/my_house.toml"), tools_dir="",
                      cache_dir=catalog_dir)


def test_building_listed_as_mine(ed):
    mine = ed.units()["mine"]
    row = next(x for x in mine if x["squad"] == "my_house")
    assert row["kind"] == "building" and row["mode"] == "new"


def test_building_main_stats(ed):
    u = ed.unit("my_house")
    assert u["kind"] == "building" and u["entity"] is None and u["build_at"] is None and not u["can_name"]
    assert u["squad"]["table"] == "building.my_house"
    assert u["squad"]["rel"].lower().endswith(r"\multisub_3x3x2_01\multisub_3x3x2_01.rgd")
    common = [(f["path"], f["common"], f["stock"]) for f in u["squad"]["fields"] if f["common"]]
    assert common == [("health_ext.hitpoints", "Hitpoints", 1000.0),
                      ("hold_ext.num_squad_slots", "Squads held", 2.0),
                      ("hold_ext.num_slots", "Soldiers held", 12.0)]


def test_building_save_writes_the_building_table(ed):
    u = ed.unit("my_house")
    f = u["squad"]["file"]
    fresh = ed.save("my_house", "squad", {"health_ext.hitpoints": "2500"}, u["etags"][f])
    with open(f, "rb") as fh:
        data = tomllib.load(fh)
    assert data["building"]["my_house"]["set"]["health_ext.hitpoints"] == 2500.0
    assert "unit" not in data
    hp = next(x for x in fresh["squad"]["fields"] if x["path"] == "health_ext.hitpoints")
    assert hp["own"] == 2500.0


def test_building_has_no_weapons(ed):
    with pytest.raises(Exception, match="building"):
        ed.weapons("my_house")
