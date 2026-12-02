"""Phase 2 Buildings view (editor expansion spec 10): a building's real production grid with variants and unlocks,
its research list, and own units in an own producing building."""
import os
import shutil

import pytest

from coh2mod import build as buildmod
from coh2mod import graph


@pytest.fixture(scope="session")
def graph_dir(game, catalog_dir):
    """The stock graph cache for the session: a copy of the user's one when it is for this game build (reading the
    game takes minutes), else read once."""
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


def _cell(p, c):
    return next(x["units"] for x in p["cells"] if x["cell"] == c)


def test_tank_depot_variants_and_unlocks(ed):
    p = ed.production("tank_depot_mp")
    at22 = {u["name"]: u for u in _cell(p, 22)}
    assert set(at22) == {"t_34_85_squad_mp", "soviet_76mm_sherman_mp", "kv-1_commander_mp", "kv-8_mp"}
    assert [u["name"] for u in at22["t_34_85_squad_mp"]["needs"]] == ["t34_85_unlock"]
    assert [u["name"] for u in at22["t_34_85_squad_mp"]["needs_not"]] == ["theatre_of_war_1941"]
    assert at22["kv-8_mp"]["title"] == "KV-8 Flamethrower Tank"
    assert [u["name"] for u in _cell(p, 12)] == ["t_34_76_squad_mp"] and _cell(p, 14) == []
    assert p["has_menu"] and p["building"]["owner"] == "stock" and not p["building"]["own"]


def test_hq_research_off_grid_and_builders(ed):
    p = ed.production("hq_mp")
    assert [u["name"] for u in p["research"]] == ["hq_healing_aura_mp", "hq_grenade_package_mp"]
    assert [(u["name"], u["cell"]) for u in p["off_grid"]] == [("us6_truck_squad", 0)]
    b = ed.production("barracks_mp")
    assert "combat_engineer_squad_mp" in [x["name"] for x in b["built_by"]]


def test_production_buildings_list(ed):
    rows = {r["name"]: r for r in ed.production_buildings()}
    assert rows["tank_depot_mp"]["units"] == 7 and rows["tank_depot_mp"]["faction"] == "soviet"
    assert rows["hq_mp"]["mp"] and rows["hq_mp"]["owner"] == "stock"


def test_own_unit_in_own_barracks(ed, game):
    menu = next(b for b in ed.builders("soviet") if b["squad"] == "combat_engineer_squad_mp")["menus"][0]
    free = next(c["cell"] for c in ed.cells("combat_engineer_squad_mp", menu) if not c["stock"] and not c["mine"])
    ed.new_building("barracks_mp", "my_barracks", "My Barracks", "combat_engineer_squad_mp", menu, free)
    assert ed.buildings("soviet")[0] == {"building": "my_barracks", "faction": "soviet", "units": 0, "own": True}
    cells = {c["slot"]: c for c in ed.slots("my_barracks")}
    assert cells[11]["stock"] == "penal_battalion_mp" and not cells[14]["stock"]       # the copy brings its menu
    u = ed.new_unit("conscript_squad_mp", "my_cons", "My Conscripts", "my_barracks", 14)
    assert u["build_at"] == {"building": "my_barracks", "slot": 14}
    assert next(c for c in ed.slots("my_barracks") if c["slot"] == 14)["mine"] == "my_cons"
    p = ed.production("my_barracks")
    assert p["building"]["own"] and p["building"]["key"] == "my_barracks"
    (mine,) = _cell(p, 14)
    assert mine["name"] == "my_cons" and mine["owner"] == "new"
    assert [x["name"] for x in _cell(p, 11)] == ["penal_battalion_mp"]
    assert any(r["name"] == "my_barracks" and r["owner"] == "new" for r in ed.production_buildings())
    proj, ctx = buildmod.prepare(ed.project_dir, game, bps=ed.bps)
    assert not ctx.errors
    # the stock barracks keeps its own menu
    assert all(x["name"] != "my_cons" for c in ed.production("barracks_mp")["cells"] for x in c["units"])


def test_own_page_building_built_by(ed):
    ed.new_page("special_page", "Special builds", "advanced", 23, "combat_engineer_squad_mp")
    ed.new_building("barracks_mp", "page_barracks", "Page Barracks", "combat_engineer_squad_mp", "special_page", 11)
    p = ed.production("page_barracks")
    assert p["building"]["own"] and p["has_menu"]
    assert [x["name"] for x in p["built_by"]] == ["combat_engineer_squad_mp"]
    assert any(r["name"] == "page_barracks" for r in ed.production_buildings())
