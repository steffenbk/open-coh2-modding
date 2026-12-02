"""[building.*] recipes (buildings spec 6.1): what a map building refuses, and that its copy must be a map building."""
import pytest

from coh2mod import project
from coh2mod.errors import BuildFailed, RecipeError
from coh2mod.parts import stats


def errors_of(make_project, text):
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(text))
    return "\n".join(str(x) for x in e.value.errors)


def test_building_recipe_keeps_its_category(make_project):
    proj = project.load(make_project('''
        [building.my_house]
        copy = "multisub_3x3x2_01"
        name = "Old Mill House"
        set = { "health_ext.hitpoints" = 2500.0 }

        [unit.my_squad]
        copy = "conscript_squad_mp"
        '''))
    cats = {r.key: r.category for r in proj.recipes}
    assert cats == {"my_house": "building", "my_squad": "unit"}


@pytest.mark.parametrize("field, value, words", [
    ("build_at", '{ building = "hq_mp", slot = 1 }', "a map building has no build menu slot"),
    ("cost", "{ manpower = 300 }", "a map building has no cost"),
    ("look", '"conscript_ppsh-41_sub_machine_gun_mp"', "a map building has no gun look"),
])
def test_building_refuses_unit_fields(make_project, field, value, words):
    text = f'''
        [building.my_house]
        copy = "multisub_3x3x2_01"
        {field} = {value}
        '''
    assert words in errors_of(make_project, text)


def test_building_refuses_nested_soldier(make_project):
    text = '''
        [building.my_house]
        copy = "multisub_3x3x2_01"

        [building.my_house.soldier]
        key = "x_soldier"
        '''
    assert "a map building holds no soldier of its own" in errors_of(make_project, text)


def test_building_model_refuses_character(make_project):
    text = '''
        [building.my_house]
        copy = "multisub_3x3x2_01"

        [building.my_house.model]
        copy = "environment/buildings/ardenes_rural/buildings/multisub_3x3x2_01/multisub_3x3x2_01/multisub_3x3x2_01"
        name = "my_house"
        mesh_hook = "x"
        '''
    assert "a building model takes mesh only" in errors_of(make_project, text)


def test_building_copy_must_be_a_map_building(make_project, make_ctx):
    proj, ctx = make_ctx(make_project('''
        [building.my_house]
        copy = "conscript_squad_mp"
        '''))
    with pytest.raises(RecipeError) as e:
        stats.apply(proj.recipes[0], ctx)
    assert "not a map building" in e.value.msg and e.value.line == 3


def test_building_copy_lands_beside_the_stock_one(make_project, make_ctx):
    proj, ctx = make_ctx(make_project('''
        [building.my_house]
        copy = "multisub_3x3x2_01"
        '''))
    stats.apply(proj.recipes[0], ctx)
    assert ctx.made["my_house"].lower() == \
        r"attrib\ebps\environment\art_ambient\buildings\ardenes_rural\buildings\my_house\my_house.rgd"
