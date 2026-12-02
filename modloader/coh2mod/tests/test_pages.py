"""Own construction pages (editor expansion spec 10.2, gate G-C passed in game 2026-10-26): [page.*] copies a stock
construction_menu page; a [building.*] build_by naming it gives the builder a new group for that page."""
import pytest

from coh2mod import paths, project
from coh2mod.errors import BuildFailed
from coh2mod.parts import stats, text, build_menu, construction

ENGINEERS = "combat_engineer_squad_mp"       # stock menus: basic (page cell 22), advanced (21)
PAGE = '''
    [page.special_page]
    copy = "advanced"
    name = "Special builds"
    cell = 23
'''
BARRACKS = '''
    [building.page_barracks]
    copy = "barracks_mp"
    name = "Page Barracks"
    build_by = { unit = "combat_engineer_squad_mp", menu = "special_page", cell = 11 }
'''


def errors_of(make_project, text_):
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(text_))
    return "\n".join(str(x) for x in e.value.errors)


def run(make_project, make_ctx, recipes):
    proj, ctx = make_ctx(make_project(recipes))
    for r in proj.recipes:
        stats.apply(r, ctx)
        text.apply(r, ctx)
    build_menu.apply_all(proj.recipes, ctx)
    construction.apply_all(proj.recipes, ctx)
    return proj, ctx


def menus_of(ctx, squad):
    rel = ctx.find(squad)
    return dict(construction.menus(ctx.attrib.get(rel) or ctx.load(rel)))


def test_page_parses(make_project):
    (r,) = project.load(make_project(PAGE)).recipes
    assert r.category == "page"
    assert r.copy == "construction_menu/advanced"
    assert r.set == {construction.PAGE_CELL: 23}
    assert r.text == {"screen_name": "Special builds"}


def test_page_field_errors(make_project):
    msg = errors_of(make_project, '''
        [page.a_page]
        name = "A"
        cell = 23
        [page.b_page]
        copy = "advanced"
        cell = 15
        [page.c_page]
        copy = "back"
        cell = 23
        [page.d_page]
        copy = "advanced"
        cell = 23
        build_by = { unit = "x", cell = 11 }
    ''')
    assert 'a_page needs copy = "<stock page>"' in msg
    assert "cell 15 is not on the grid" in msg
    assert "back is the page's back button" in msg
    assert "unknown field 'build_by'" in msg


def test_page_copy_lands_flat_with_cell_and_name(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, PAGE)
    assert not ctx.errors
    rel = ctx.made["special_page"]
    assert rel.lower() == r"attrib\construction_menu\special_page.rgd"
    root = ctx.attrib[rel].root
    assert paths.resolve(root, construction.PAGE_CELL).value == 23
    assert paths.resolve(root, "0x951B6087.screen_name").value == ctx.lock.text_id("special_page:screen_name")


def test_build_by_own_page_adds_group_to_builder(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, PAGE + BARRACKS + '''
        [building.page_depot]
        copy = "barracks_mp"
        build_by = { unit = "combat_engineer_squad_mp", menu = "special_page", cell = 12 }
    ''')
    assert not ctx.errors, ctx.errors
    stock = dict(construction.menus(ctx.bps.load(ctx.bps.find(ENGINEERS))))
    got = menus_of(ctx, ENGINEERS)
    assert list(got) == list(stock) + ["special_page"]
    assert got["special_page"] == [("page_barracks", 11), ("page_depot", 12)]
    assert all(got[k] == stock[k] for k in stock)
    assert any("new page special_page" in x for x in ctx.report)


def test_own_page_cell_taken_by_builders_page(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, PAGE.replace("cell = 23", "cell = 21") + BARRACKS)
    msg = "\n".join(str(e) for e in ctx.errors)
    assert "page button cell 21 of special_page is taken by advanced" in msg
    assert "special_page" not in menus_of(ctx, ENGINEERS)


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def test_editor_new_page_then_building_on_it(ed, make_ctx):
    from coh2mod.errors import RecipeError
    p = ed.pages(ENGINEERS)
    assert p["own"] == [] and {(t["cell"], t["page"]) for t in p["taken"]} == {(21, "advanced"), (22, "basic")}
    with pytest.raises(RecipeError, match="taken by advanced"):
        ed.new_page("special_page", "Special builds", "advanced", 21, ENGINEERS)
    ed.new_page("special_page", "Special builds", "advanced", 23, ENGINEERS)
    p = ed.pages(ENGINEERS)
    assert p["own"] == [{"key": "special_page", "name": "Special builds", "copy": "advanced", "cell": 23,
                         "on": False}]
    assert all(c["stock"] is None and c["mine"] is None for c in ed.cells(ENGINEERS, "special_page"))
    u = ed.new_building("barracks_mp", "page_barracks", "Page Barracks", ENGINEERS, "special_page", 11)
    assert u["build_by"] == {"unit": ENGINEERS, "menu": "special_page", "cell": 11}
    assert next(c for c in ed.cells(ENGINEERS, "special_page") if c["cell"] == 11)["mine"] == "page_barracks"
    p = ed.pages(ENGINEERS)
    assert p["own"][0]["on"] and (23, "special_page") in {(t["cell"], t["page"]) for t in p["taken"]}
    proj, ctx = make_ctx(ed.project_dir)
    for r in proj.recipes:
        stats.apply(r, ctx)
    construction.apply_all(proj.recipes, ctx)
    assert not ctx.errors and menus_of(ctx, ENGINEERS)["special_page"] == [("page_barracks", 11)]


def test_unknown_menu_names_own_pages(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, PAGE + BARRACKS.replace('menu = "special_page"', 'menu = "nope"'))
    msg = "\n".join(str(e) for e in ctx.errors)
    assert "has no construction menu 'nope'" in msg and "own pages: special_page" in msg
