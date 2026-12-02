"""[ability.*] cell = row*10 + col: where the button sits on the unit's ability card (proven in game 2026-11-18,
gate_pack step 4: cell 31 = row 3 column 1, cell 24 = row 2 column 4)."""
import pytest

from coh2mod import paths, project
from coh2mod.errors import BuildFailed
from coh2mod.parts import stats

AB = '''
    [ability.my_molotov]
    copy = "conscript_molotov_cocktail_mp"
'''


def errors_of(make_project, text_):
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(text_))
    return "\n".join(str(x) for x in e.value.errors)


def test_cell_becomes_the_card_field(make_project, make_ctx):
    proj, ctx = make_ctx(make_project(AB + "cell = 31\n"))
    r = proj.recipes[0]
    assert r.set == {project.ABILITY_CELL: 31}
    stats.apply(r, ctx)
    assert paths.resolve(ctx.attrib[ctx.made["my_molotov"]].root, project.ABILITY_CELL).value == 31


@pytest.mark.parametrize("bad", ["0", "15", "41", "10", '"31"', "true", "31.0"])
def test_cell_must_be_on_the_card(make_project, bad):
    msg = errors_of(make_project, AB + f"cell = {bad}\n")
    assert "cell is where the button sits on the unit's ability card" in msg


def test_cell_only_on_abilities(make_project):
    msg = errors_of(make_project, '''
        [unit.my_cons]
        copy = "conscript_squad_mp"
        cell = 31
    ''')
    assert "cell belongs to an [ability.*]" in msg
