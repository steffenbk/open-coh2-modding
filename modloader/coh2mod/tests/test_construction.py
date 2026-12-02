"""Unit-built buildings (unit-built buildings spec 4, 5): [building.*] copies a faction building and build_by puts it
into a builder squad's construction menu (squad_engineer_ext)."""
import pytest

from coh2mod import project
from coh2mod.errors import BuildFailed, RecipeError
from coh2mod.parts import stats, build_menu, construction


def errors_of(make_project, text):
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(text))
    return "\n".join(str(x) for x in e.value.errors)


def run(make_project, make_ctx, recipes):
    proj, ctx = make_ctx(make_project(recipes))
    for r in proj.recipes:
        stats.apply(r, ctx)
    build_menu.apply_all(proj.recipes, ctx)
    construction.apply_all(proj.recipes, ctx)
    return proj, ctx


def menu_of(ctx, squad, name):
    rgd = ctx.attrib.get(ctx.find(squad)) or ctx.load(ctx.find(squad))
    return dict(construction.menus(rgd))[name]


def test_build_by_parses_and_allows_cost(make_project):
    (r,) = project.load(make_project('''
        [building.heavy_bunker]
        copy = "bunker_mp"
        cost = { manpower = 200 }
        build_by = { unit = "pioneer_squad_mp", menu = "basic", cell = 34 }
        ''')).recipes
    assert r.build_by == {"unit": "pioneer_squad_mp", "menu": "basic", "cell": 34}
    assert r.set == {"cost_ext.time_cost.cost.manpower": 200}


@pytest.mark.parametrize("value, words", [
    ('{ unit = "pioneer_squad_mp" }', "build_by needs unit and cell"),
    ('{ unit = "pioneer_squad_mp", cell = "34" }', "build_by needs unit and cell"),
    ('{ unit = "pioneer_squad_mp", cell = 34, menu = 2 }', "menu must be a menu name"),
    ('{ unit = "pioneer_squad_mp", cell = 34, row = 1 }', "unknown build_by field 'row'"),
])
def test_build_by_shape(make_project, value, words):
    assert words in errors_of(make_project, f'''
        [building.heavy_bunker]
        copy = "bunker_mp"
        build_by = {value}
        ''')


def test_unit_refuses_build_by(make_project):
    assert "build_by belongs to a [building.*]" in errors_of(make_project, '''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        build_by = { unit = "pioneer_squad_mp", cell = 34 }
        ''')


def test_faction_building_copy_lands_beside_the_stock_one(make_project, make_ctx):
    proj, ctx = make_ctx(make_project('''
        [building.heavy_bunker]
        copy = "bunker_mp"
        '''))
    stats.apply(proj.recipes[0], ctx)
    assert ctx.made["heavy_bunker"].lower() == \
        r"attrib\ebps\races\german\buildings\defensive_structure\heavy_bunker\heavy_bunker.rgd"


def test_map_building_refuses_build_by(make_project, make_ctx):
    proj, ctx = make_ctx(make_project('''
        [building.my_house]
        copy = "multisub_3x3x2_01"
        build_by = { unit = "pioneer_squad_mp", cell = 34 }
        '''))
    with pytest.raises(RecipeError) as e:
        stats.apply(proj.recipes[0], ctx)
    assert "not built by a unit" in e.value.msg and e.value.line == 4


def test_adds_entry_to_the_named_menu(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [building.heavy_bunker]
        copy = "bunker_mp"
        build_by = { unit = "pioneer_squad_mp", menu = "advanced", cell = 34 }
        ''')
    assert not ctx.errors
    adv = menu_of(ctx, "pioneer_squad_mp", "advanced")
    assert adv[-1] == ("heavy_bunker", 34) and len(adv) == 8
    assert len(menu_of(ctx, "pioneer_squad_mp", "basic")) == 12
    assert "pioneer_squad_mp: construction menu advanced cell 34 -> heavy_bunker" in "\n".join(ctx.report)


def test_one_menu_squad_needs_no_menu_name(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [building.my_bunker]
        copy = "bunker_mp"
        build_by = { unit = "riflemen_squad_mp", cell = 12 }
        ''')
    assert not ctx.errors
    assert menu_of(ctx, "riflemen_squad_mp", "basic_infantry")[-1] == ("my_bunker", 12)


def test_own_unit_as_builder(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.my_pioneers]
        copy = "pioneer_squad_mp"
        [building.my_bunker]
        copy = "bunker_mp"
        build_by = { unit = "my_pioneers", menu = "basic", cell = 34 }
        ''')
    assert not ctx.errors
    assert menu_of(ctx, "my_pioneers", "basic")[-1] == ("my_bunker", 34)
    assert ctx.bps.find("pioneer_squad_mp") not in ctx.attrib


@pytest.mark.parametrize("build_by, words", [
    ('{ unit = "pioneer_squad_mp", cell = 34 }', "pioneer_squad_mp has 2 construction menus; pick one with menu = "
                                                 "\"...\": basic, advanced"),
    ('{ unit = "pioneer_squad_mp", menu = "elite", cell = 34 }', "no construction menu 'elite'; its menus: basic, "
                                                                 "advanced"),
    ('{ unit = "pioneer_squad_mp", menu = "basic", cell = 11 }', "cell 11 of pioneer_squad_mp menu basic is taken "
                                                                 "by bunker_mp; free: [34]"),
    ('{ unit = "pioneer_squad_mp", menu = "basic", cell = 15 }', "cell 15 is not on the grid"),
    ('{ unit = "t_34_76_squad_mp", cell = 11 }', "t_34_76_squad_mp has no construction menu"),
    ('{ unit = "hq_mp", cell = 11 }', "hq_mp is not a squad"),
    ('{ unit = "no_such_squad_xyz", cell = 11 }', "no_such_squad_xyz"),
])
def test_refusals(make_project, make_ctx, build_by, words):
    proj, ctx = run(make_project, make_ctx, f'''
        [building.my_bunker]
        copy = "bunker_mp"
        build_by = {build_by}
        ''')
    (err,) = ctx.errors
    assert words in str(err) and err.line == 4


def test_warns_about_requirements_naming_the_stock_building(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [building.my_hq]
        copy = "bereich_festung_mp"
        build_by = { unit = "pioneer_squad_mp", menu = "advanced", cell = 34 }
        ''')
    assert not ctx.errors
    warns = [x for x in ctx.report if x.startswith("warning: my_hq:")]
    assert warns and all("needs bereich_festung_mp" in w and "this mod's my_hq does not count" in w for w in warns)
