"""The ability page's card spot (cell = row*10 + col, proven in game 2026-11-18): saving writes cell on the recipe, the
game spot drops it, and the page lists the spots the other buttons on the same units use."""
import pytest

from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_abilities import ed, graph_dir, _toml   # noqa: F401  (fixtures)


def test_cell_save_and_taken(ed):
    a = ed.new_ability("conscript_molotov_cocktail_mp", "my_molotov", "Editor Molotov")
    assert a["cell"] is None and a["cells"] == [11, 12, 13, 14, 21, 22, 23, 24, 31, 32, 33, 34]
    assert a["cells_taken"] == {}                                     # given to no unit yet
    a = ed.save_ability("my_molotov", {"give_to": ["my_cons"], "cell": 13}, a["etag"])
    assert _toml(a["file"])["ability"]["my_molotov"]["cell"] == 13 and a["cell"] == 13
    taken = a["cells_taken"]
    assert taken and all(c in a["cells"] and names for c, names in taken.items())
    assert "Editor Molotov" not in [n for names in taken.values() for n in names]     # not itself
    rows = ed.unit_abilities("my_cons")["squad"]
    assert next(r for r in rows if r["name"] == "my_molotov")["cell"] == 13          # the build wrote it
    # the game spot again drops the line
    a = ed.save_ability("my_molotov", {"cell": a["cell_stock"]}, a["etag"])
    assert "cell" not in _toml(a["file"])["ability"]["my_molotov"] and a["cell"] is None
    a = ed.save_ability("my_molotov", {"cell": 31}, a["etag"])
    a = ed.save_ability("my_molotov", {"cell": None}, a["etag"])
    assert "cell" not in _toml(a["file"])["ability"]["my_molotov"]


def test_hand_set_line_is_shown_and_replaced(ed):
    a = ed.new_ability("conscript_molotov_cocktail_mp", "my_molotov", "")
    with open(a["file"], "a", encoding="utf-8", newline="") as f:
        f.write('\n[ability.my_molotov.set]\n"ability_bag.0xB72D3D3B" = 24\n')
    a = ed.ability("my_molotov")
    assert a["cell"] == 24                                            # what the build uses, not the game spot
    a = ed.save_ability("my_molotov", {"cell": 12}, a["etag"])
    raw = _toml(a["file"])["ability"]["my_molotov"]
    assert raw["cell"] == 12 and not raw.get("set") and a["cell"] == 12


def test_removing_an_added_game_ability_leaves_no_table_and_undo_brings_it_back(ed):
    import os
    from coh2mod.editor import server
    from coh2mod.tests.test_editor_abilities import _unit_etag
    name = "satchel_charge_throw_ability_mp"
    path = os.path.join(ed.project_dir, "units", name + ".toml")
    server.POST["give_ability"](ed, {"unit": "my_cons", "ability": name, "on": "squad", "etag": _unit_etag(ed)})
    assert os.path.exists(path)
    server.POST["drop_ability"](ed, {"unit": "my_cons", "ability": name, "etag": _unit_etag(ed)})
    assert not os.path.exists(path) and not any(r.key == name for r in ed._proj().recipes)
    ed.history_undo()
    assert _toml(path)["ability"][name]["give_to"] == ["my_cons"]
    # still given to one unit: it stays
    ed.save_ability(name, {"give_to": ["my_cons", "conscript_squad_mp"]}, ed.ability(name)["etag"])
    a = ed.save_ability(name, {"give_to": ["my_cons"]}, ed.ability(name)["etag"])
    assert os.path.exists(path) and a["give_to"] == ["my_cons"]


@pytest.mark.parametrize("bad", [0, 15, 41, "31", True])
def test_cell_refused_off_the_card(ed, bad):
    a = ed.new_ability("conscript_molotov_cocktail_mp", "my_molotov", "")
    with pytest.raises(RecipeError, match="row\\*10 \\+ column"):
        ed.save_ability("my_molotov", {"cell": bad}, a["etag"])


def test_cell_refused_on_a_game_ability(ed):
    a = ed.ability("conscript_molotov_cocktail_mp")
    with pytest.raises(RecipeError, match="make a new one from it"):
        ed.save_ability("conscript_molotov_cocktail_mp", {"cell": 31}, a["etag"])
