"""Ability page + the unit page's Abilities block (editor expansion spec 16.3). The build side is test_abilities.py; these
check the editor writes what the build reads, and reads the lists as the dry build makes them."""
import os
import shutil
import tomllib

import pytest

from coh2mod import graph
from coh2mod.errors import RecipeError

UNIT = '''
[unit.my_cons]
copy = "conscript_squad_mp"
name = "My Conscripts"
[unit.my_cons.soldier]
key = "my_cons_soldier"
copy = "conscript_soldier_mp"

[unit.bare_cons]
copy = "conscript_squad_mp"
'''


@pytest.fixture(scope="session")
def graph_dir(game, catalog_dir):
    want = os.path.basename(graph.cache_path(game, catalog_dir))
    have = os.path.join(os.environ.get("APPDATA", ""), "coh2mod", want)
    if os.path.isfile(have) and not os.path.isfile(os.path.join(catalog_dir, want)):
        shutil.copy(have, os.path.join(catalog_dir, want))
    graph.load_stock(game, catalog_dir)
    return catalog_dir


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, graph_dir):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    return api.Editor(game, make_project(UNIT), tools_dir="", cache_dir=graph_dir)


def _toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def _unit_etag(ed):
    from coh2mod.editor import recipe_stats
    return recipe_stats.etag(os.path.join(ed.project_dir, "units", "units.toml"))


def _names(rows):
    return [x["name"] for x in rows]


def test_ability_page_of_a_game_ability(ed):
    a = ed.ability("conscript_molotov_cocktail_mp")          # also an ai_ability of that name: the ability is picked
    assert a["mode"] is None and not a["can_edit"] and a["rel"].startswith("attrib\\abilities\\")
    assert a["activation"] == "targeted" and a["cost_stock"]["munition"] > 0 and a["stats_stock"]["recharge"] > 0
    assert a["name"] and a["icon_stock"].startswith("Icons_")
    assert "conscript_soldier_mp" in [u["name"] for u in a["users"]]
    assert "soviet" in a["factions"]
    with pytest.raises(RecipeError, match="make a new one from it"):
        ed.save_ability("conscript_molotov_cocktail_mp", {"cost": {"munition": 5}}, a["etag"])


def test_new_ability_and_save(ed):
    a = ed.new_ability("conscript_molotov_cocktail_mp", "my_molotov", "Editor Molotov")
    assert a["mode"] == "new" and a["can_edit"] and a["name"] == "Editor Molotov"
    raw = _toml(a["file"])["ability"]["my_molotov"]
    assert raw["copy"].startswith("abilities/") and raw["name"] == "Editor Molotov"     # path form: name is ambiguous
    a = ed.save_ability("my_molotov", {"cost": {"munition": 5, "fuel": 0}, "stats": {"recharge": 5, "range": None},
                                       "description": "Throws it."}, a["etag"])
    raw = _toml(a["file"])["ability"]["my_molotov"]
    assert raw["cost"] == {"munition": 5} and raw["description"] == "Throws it."
    assert raw["set"] == {"ability_bag.recharge_time": 5.0}
    assert a["cost"]["munition"] == 5 and a["stats"]["recharge"] == 5.0 and a["description"] == "Throws it."
    # the stock value again drops the line
    a = ed.save_ability("my_molotov", {"stats": {"recharge": a["stats_stock"]["recharge"]}}, a["etag"])
    assert "set" not in _toml(a["file"])["ability"]["my_molotov"] or not _toml(a["file"])["ability"]["my_molotov"]["set"]
    with pytest.raises(RecipeError, match="already used"):
        ed.new_ability("conscript_molotov_cocktail_mp", "my_molotov", "")
    assert ed.requires("my_molotov")["kind"] == "abilities"
    assert "my_molotov" in [x["key"] for x in ed.abilities()["own"]]


def test_unit_lists_as_the_dry_build_makes_them(ed, bps):
    u = ed.unit_abilities("my_cons")
    assert u["own"] and u["soldier_own"]
    assert "conscript_oorah_mp" in _names(u["squad"]) and "conscript_molotov_cocktail_mp" in _names(u["soldier"])
    row = next(x for x in u["soldier"] if x["name"] == "conscript_molotov_cocktail_mp")
    assert row["activation"] == "targeted" and row["cost"].get("munition") and not row["own"] and not row["added"]
    game = ed.unit_abilities("conscript_squad_mp")
    assert not game["own"] and _names(game["squad"]) == _names(u["squad"])


def test_give_and_drop(ed):
    u = ed.give_ability("my_cons", "satchel_charge_throw_ability_mp", "squad", _unit_etag(ed))
    row = next(x for x in u["squad"] if x["name"] == "satchel_charge_throw_ability_mp")
    assert row["added"] and u["squad_given"] == ["satchel_charge_throw_ability_mp"]
    path = os.path.join(ed.project_dir, "units", "satchel_charge_throw_ability_mp.toml")
    assert _toml(path)["ability"]["satchel_charge_throw_ability_mp"]["give_to"] == ["my_cons"]
    # removing an added one takes it out of give_to, not drop_abilities
    u = ed.drop_ability("my_cons", "satchel_charge_throw_ability_mp", _unit_etag(ed))
    assert "satchel_charge_throw_ability_mp" not in _names(u["squad"]) and not u["drops"]
    assert not os.path.exists(path)          # the empty [ability.<game name>] (and its file) is gone (user yes 2026-11-18)
    # a game one: drop_abilities; giving it back undoes the drop
    u = ed.drop_ability("my_cons", "conscript_oorah_mp", _unit_etag(ed))
    assert "conscript_oorah_mp" not in _names(u["squad"]) and u["drops"] == ["conscript_oorah_mp"]
    assert "conscript_oorah_mp" in _names(ed.unit_abilities("conscript_squad_mp")["squad"])      # game unit keeps it
    u = ed.give_ability("my_cons", "conscript_oorah_mp", "squad", _unit_etag(ed))
    assert "conscript_oorah_mp" in _names(u["squad"]) and not u["drops"]
    assert "drop_abilities" not in _toml(os.path.join(ed.project_dir, "units", "units.toml"))["unit"]["my_cons"]


def test_soldier_list_needs_own_soldier(ed):
    with pytest.raises(RecipeError, match="own soldier copy"):
        ed.drop_ability("bare_cons", "conscript_molotov_cocktail_mp", _unit_etag(ed))
    u = ed.drop_ability("my_cons", "conscript_molotov_cocktail_mp", _unit_etag(ed))
    assert "conscript_molotov_cocktail_mp" not in _names(u["soldier"])
    with pytest.raises(RecipeError, match="game unit"):
        ed.drop_ability("conscript_squad_mp", "conscript_oorah_mp", "")


def test_own_copy_for_a_unit(ed):
    u = ed.own_unit_ability("my_cons", "conscript_molotov_cocktail_mp", "my_cons_molotov", "Editor Molotov",
                            _unit_etag(ed))
    assert "conscript_molotov_cocktail_mp" not in _names(u["soldier"])
    row = next(x for x in u["soldier"] if x["name"] == "my_cons_molotov")
    assert row["own"] and row["added"] and row["title"] == "Editor Molotov"
    raw = _toml(os.path.join(ed.project_dir, "units", "my_cons_molotov.toml"))["ability"]["my_cons_molotov"]
    assert raw["give_to"] == ["my_cons"] and raw["on"] == "soldier"
    # a failed step leaves nothing behind
    with pytest.raises(RecipeError):
        ed.own_unit_ability("bare_cons", "conscript_molotov_cocktail_mp", "bare_molotov", "", _unit_etag(ed))
    assert not os.path.exists(os.path.join(ed.project_dir, "units", "bare_molotov.toml"))


def test_routes_are_recorded():
    from coh2mod.editor import server
    for route in ("new_ability", "save_ability", "give_ability", "drop_ability", "own_unit_ability"):
        assert route in server.POST and route in server.RECORDED
    for route in ("abilities", "ability", "unit_abilities"):
        assert route in server.GET


def test_unit_page_has_the_abilities_block():
    """Step C (spec 16.5): the unit page block calls every unit route with the names the server takes."""
    from coh2mod.editor import server
    from coh2mod.tests import v3js
    js = v3js.script_text()
    assert '["abilities", "Abilities", "i-spark"]' in js
    for needle in ('api("unit_abilities", { key })', 'uabPost("give_ability", { ability: n, on: S.u.ab.on }',
                   'uabPost("drop_ability", { ability:', 'uabPost("own_unit_ability", { ability: n, key: uabOwnKey(n)',
                   "etag: S.etags[S.u.data.squad.file]", "S.u.ab = null;"):
        assert needle in js, needle