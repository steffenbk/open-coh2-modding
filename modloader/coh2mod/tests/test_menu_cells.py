"""Gate G-A (in game 2026-10-25): build-menu values are cells row*10+column on a 3 x 4 grid; 13 works."""
import pytest

from coh2mod import catalog
from coh2mod.editor import api
from coh2mod.parts import stats, build_menu


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def run(make_project, make_ctx, recipes):
    proj, ctx = make_ctx(make_project(recipes))
    for r in proj.recipes:
        stats.apply(r, ctx)
    build_menu.apply_all(proj.recipes, ctx)
    return ctx


def test_cells_are_the_3_by_4_grid():
    assert build_menu.CELLS == (11, 12, 13, 14, 21, 22, 23, 24, 31, 32, 33, 34)


def test_cell_13_builds_without_warning(make_project, make_ctx):
    ctx = run(make_project, make_ctx, '''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 13 }
    ''')
    assert not ctx.errors and not ctx.warnings
    assert (13, "a_squad_mp") in build_menu.menu(ctx.attrib[ctx.find("hq_mp")])


def test_old_slot_builds_with_a_warning(make_project, make_ctx):
    ctx = run(make_project, make_ctx, '''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 5 }
    ''')
    assert not ctx.errors
    ((_, msg),) = ctx.warnings
    assert "old value" in msg and "free on hq_mp: [13, 14, 21" in msg


def test_cell_34_warns_about_the_flag(make_project, make_ctx):
    ctx = run(make_project, make_ctx, '''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 34 }
    ''')
    assert not ctx.errors
    ((_, msg),) = ctx.warnings
    assert "rally flag" in msg


def test_catalog_free_slots_are_cells(catalog_rows):
    r = catalog.by_squad(catalog_rows)["conscript_squad_mp"]
    assert r["free_slots"][0] == 13 and set(r["free_slots"]) <= set(build_menu.CELLS)


def test_editor_slots_are_cells(ed):
    cells = ed.slots("hq_mp")
    assert [c["slot"] for c in cells] == list(build_menu.CELLS)
    assert next(c for c in cells if c["slot"] == 11)["stock"] == "combat_engineer_squad_mp"
