"""Phase 3e editor (editor expansion spec 11.2): requirement trees on units / buildings / upgrades and the Upgrades
view. Gate G-B passed in game 2026-10-27, so these only check the editor writes what the build already reads."""
import os
import shutil

import pytest

from coh2mod import graph, project, recipe_edit
from coh2mod.errors import RecipeError


@pytest.fixture(scope="session")
def graph_dir(game, catalog_dir):
    """The stock graph cache (copy of the user's one when it is for this game build; reading the game takes minutes)."""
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
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=graph_dir)


def _text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_value_writes_a_requires_tree_on_one_line():
    v = {"all": [{"upgrade": "a"}, {"not": {"building": "b", "count": 2}}], "show": "hidden"}
    assert recipe_edit.value(v) == '{ all = [{ upgrade = "a" }, { not = { building = "b", count = 2 } }], show = "hidden" }'


def test_stock_requirements_read_as_words(ed):
    # stock dump 2026-10-27 (build\editor_expand\squad_up_candidates.txt): the PTRS package needs commander unlock
    # conscript_ptrs (hidden) and NOT squad upgrade mobilize_reserves_conscript
    r = ed.requires("conscript_ptrs_package")
    assert r["own"] is None and r["kind"] == "upgrade"
    rows = {x["text"]: x for x in r["stock"]}
    assert rows["player upgrade conscript_ptrs"]["hidden"] is True
    assert rows["player upgrade conscript_ptrs"]["names"] == ["conscript_ptrs"]
    assert "not squad upgrade mobilize_reserves_conscript" in rows
    assert "in territory" in rows
    # an all-list group reads as one line
    m = ed.requires("engineer_minesweeper_mp")["stock"]
    assert any(x["text"].startswith("(not slot item") or " and " in x["text"] for x in m)
    # a group of one reads without brackets (live check 2026-10-27: Conscripts showed "(faction soviet)")
    assert "faction soviet" in {x["text"] for x in ed.requires("conscript_squad_mp")["stock"]}


def test_save_requires_on_a_game_unit_then_remove(ed):
    r = ed.requires("conscript_squad_mp")
    assert r["own"] is None and r["kind"] == "sbps" and r["stock"]
    r = ed.save_requires("conscript_squad_mp", {"show": "hidden", "keep_stock": True,
                                                "all": [{"upgrade": "mobilize_reserves_mp"}, {"building": "barracks_mp"}]},
                         r["etag"])
    assert r["own"] == {"all": [{"upgrade": "mobilize_reserves_mp"}, {"building": "barracks_mp"}], "show": "hidden"}
    assert 'requires = { all = [{ upgrade = "mobilize_reserves_mp" }, { building = "barracks_mp" }], show = "hidden" }' \
        in _text(r["file"])
    (rec,) = project.load(ed.project_dir).recipes
    assert rec.requires == {"tree": ("all", [("upgrade", "mobilize_reserves_mp", 1), ("building", "barracks_mp", 1)]),
                            "reason": "usage_and_display", "keep_stock": True}
    r = ed.save_requires("conscript_squad_mp", None, r["etag"])
    assert r["own"] is None and "requires" not in _text(r["file"])


def test_hand_written_sub_table_is_replaced_comments_kept(ed):
    path = os.path.join(ed.project_dir, "units", "conscript_squad_mp.toml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write('# my notes\n[unit.conscript_squad_mp]\n\n[unit.conscript_squad_mp.requires]\n'
                'all = [{ upgrade = "mobilize_reserves_mp" }]\n')
    r = ed.requires("conscript_squad_mp")
    assert r["own"] == {"all": [{"upgrade": "mobilize_reserves_mp"}]}
    r = ed.save_requires("conscript_squad_mp", {"upgrade": "battle_phase_2_mp"}, r["etag"])
    t = _text(path)
    assert "[unit.conscript_squad_mp.requires]" not in t and "# my notes" in t
    assert r["own"] == {"upgrade": "battle_phase_2_mp"}


def test_bad_requires_refused_nothing_written(ed):
    r = ed.save_requires("conscript_squad_mp", {"upgrade": "mobilize_reserves_mp"}, ed.requires("conscript_squad_mp")["etag"])
    before = _text(r["file"])
    for bad, msg in (({"upgrade": ""}, "must be a name"), ({"race": "martians"}, "race must be one of"),
                     ({"show": "maybe", "upgrade": "a"}, "show must be greyed or hidden"),
                     ({"all": []}, "must be a list of nodes")):
        with pytest.raises(RecipeError, match=msg):
            ed.save_requires("conscript_squad_mp", bad, r["etag"])
    assert _text(r["file"]) == before
    with pytest.raises(RecipeError, match="changed on disk"):
        ed.save_requires("conscript_squad_mp", {"upgrade": "battle_phase_2_mp"}, "stale")


def test_new_upgrade_cost_time_research_at(ed):
    u = ed.new_upgrade("mobilize_reserves_mp", "my_research", "My Research")
    assert u["mode"] == "new" and u["owner"] == "player" and u["can_name"] and u["name"] == "My Research"
    assert u["copy"] == "mobilize_reserves_mp" and u["research_at"] == []
    with pytest.raises(RecipeError, match="already used"):
        ed.new_upgrade("mobilize_reserves_mp", "my_research", "")
    stock_mp = u["cost_stock"]["manpower"]
    u = ed.save_upgrade("my_research", {"cost": {"manpower": 25, "fuel": u["cost_stock"]["fuel"]}, "time": 10,
                                        "research_at": ["barracks_mp"]}, u["etag"])
    assert u["cost"]["manpower"] == 25 and u["cost"]["fuel"] is None          # same as the game: not written
    assert u["time"] == 10 and u["research_at"] == ["barracks_mp"]
    assert "barracks_mp" in [x["name"] for x in u["researched_at"]]
    (rec,) = project.load(ed.project_dir).recipes
    assert rec.research_at == ["barracks_mp"]
    assert rec.set["upgrade_bag.time_cost.cost.manpower"] == 25 and stock_mp != 25
    with pytest.raises(LookupError):
        ed.save_upgrade("my_research", {"research_at": ["no_such_building_x"]}, u["etag"])
    assert [x["key"] for x in ed.upgrades()["own"]] == ["my_research"]


def test_stock_upgrade_cannot_be_renamed(ed):
    u = ed.upgrade("mobilize_reserves_mp")
    assert u["mode"] is None and not u["can_name"]
    with pytest.raises(RecipeError, match="only your own upgrades"):
        ed.save_upgrade("mobilize_reserves_mp", {"name": "X"}, u["etag"])


def test_tech_names_lists_upgrades_and_research_buildings(ed):
    n = ed.tech_names()
    ups = {x["name"] for x in n["upgrades"]}
    assert {"mobilize_reserves_mp", "conscript_ptrs"} <= ups
    assert "barracks_mp" in {x["name"] for x in n["buildings"]}


def test_tech_items_and_a_stock_unlock_path(ed):
    kinds = {x["name"]: x["kind"] for x in ed.tech_items()}
    assert kinds["conscript_squad_mp"] == "squad" and kinds["tank_depot_mp"] == "building"
    assert kinds["mobilize_reserves_mp"] == "upgrade" and "weapon" not in set(kinds.values())
    # probe 2026-10-31: Soviet T3 needs T2 (motorpool), which needs T1 (barracks) or the support center; each is
    # built by combat engineers; the depot produces the T-34
    t = ed.tech_tree("tank_depot_mp")
    assert [x["name"] for x in t["get"]["built by"]] == ["combat_engineer_squad_mp"]
    (mp,) = [r for r in t["needs"] if r["node"]["name"] == "motorpool_mp"]
    assert mp["how"] == "requires_any" and {r["node"]["name"] for r in mp["needs"]} >= {"barracks_mp",
                                                                                       "weapon_support_center_mp"}
    assert "t_34_76_squad_mp" in [x["name"] for x in t["opens"]["produces"]]
    # a squad upgrade is bought on the squad; slot item checks are leaves, not paths
    f = ed.tech_tree("engineer_flamethrower_mp")
    assert [x["name"] for x in f["get"]["bought on"]] == ["combat_engineer_squad_mp"]
    slots = [r for r in f["needs"] if r["node"]["kind"] == "slot_item"]
    assert slots and all("needs" not in r for r in slots)
    with pytest.raises(RecipeError, match="no unit, building or upgrade"):
        ed.tech_tree("no_such_thing_x")


def test_tech_tree_marks_loops_and_own_items(ed):
    p = os.path.join(ed.project_dir, "units", "loops.toml")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write('[upgrade.loop_a]\ncopy = "mobilize_reserves_mp"\nrequires = { upgrade = "loop_b", keep_stock = false }\n'
                '[upgrade.loop_b]\ncopy = "mobilize_reserves_mp"\nrequires = { upgrade = "loop_a", keep_stock = false }\n')
    t = ed.tech_tree("loop_a")
    assert t["node"]["owner"] == "new" and t["flags"] == ["not given"]
    (b,) = t["needs"]
    assert b["node"]["name"] == "loop_b" and [r["cut"] for r in b["needs"]] == ["loop"]
    assert {"loop_a", "loop_b"} <= {x["name"] for x in ed.tech_items() if x["owner"] == "new"}


def test_upgrade_owners_for_the_picker_warning(ed):
    # build warning seen 2026-10-31: engineer_flamethrower_mp is owner self, so "upgrade =" never sees it
    ed.new_upgrade("mobilize_reserves_mp", "my_research", "")
    o = ed.upgrade_owners(["mobilize_reserves_mp", "Engineer_Flamethrower_MP", "my_research", "no_such_upgrade_x", ""])
    assert o == {"mobilize_reserves_mp": "player", "engineer_flamethrower_mp": "self", "my_research": "player",
                 "no_such_upgrade_x": ""}
