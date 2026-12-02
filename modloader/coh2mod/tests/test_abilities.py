"""Unit ability lists: [ability.*] give_to / on, [unit.*] drop_abilities, name / icon on [ability.*] (spec 16.2).
List layouts measured on conscript_squad_mp / conscript_soldier_mp (parts\\abilities.py)."""
import pytest

from coh2mod import paths, project
from coh2mod.errors import BuildFailed
from coh2mod.parts import stats, text, icons, abilities
from coh2mod.tests.conftest import png_bytes

GIVE = '''
    [unit.my_cons]
    copy = "conscript_squad_mp"
    [unit.my_cons.soldier]
    key = "my_cons_soldier"
    copy = "conscript_soldier_mp"

    [ability.my_molotov]
    copy = "conscript_molotov_cocktail_mp"
    name = "Editor Molotov"
    description = "Throws it."
    cost = { munition = 5 }
    give_to = "my_cons"
'''


def errors_of(make_project, text_):
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(text_))
    return "\n".join(str(x) for x in e.value.errors)


def run(make_project, make_ctx, recipes, files=None):
    proj, ctx = make_ctx(make_project(recipes, files=files))
    for r in proj.recipes:
        stats.apply(r, ctx)
        text.apply(r, ctx)
        icons.apply(r, ctx)
    abilities.apply_all(proj.recipes, ctx)
    return proj, ctx


def names(ctx, key, path):
    return [c.value for c in paths.resolve(ctx.attrib[ctx.made[key]].root, path).value]


def stock_names(bps, name, kind, path):
    rel = [h for h in bps.by_name[name] if h.split("\\")[1] == kind][0]
    return [c.value for c in paths.resolve(bps.load(rel).root, path).value]


SQUAD, SOLDIER = "squad_ability_ext.abilities", "ability_ext.abilities"


def test_parse(make_project):
    proj = project.load(make_project(GIVE + '''
        [ability.b]
        copy = "conscript_molotov_cocktail_mp"
        give_to = ["my_cons", "conscript_squad_mp"]
        on = "soldier"
        [unit.c]
        copy = "conscript_squad_mp"
        drop_abilities = "conscript_oorah_mp"
    '''))
    by = {r.key: r for r in proj.recipes}
    assert by["my_molotov"].give_to == ["my_cons"] and by["my_molotov"].on == "squad"
    assert by["b"].give_to == ["my_cons", "conscript_squad_mp"] and by["b"].on == "soldier"
    assert by["c"].drop_abilities == ["conscript_oorah_mp"]
    assert by["my_cons"].give_to is None and by["my_cons"].drop_abilities is None


def test_field_errors(make_project):
    msg = errors_of(make_project, '''
        [unit.a]
        copy = "conscript_squad_mp"
        give_to = "x"
        [unit.a.soldier]
        key = "a_soldier"
        drop_abilities = ["x"]
        [ability.b]
        copy = "conscript_molotov_cocktail_mp"
        drop_abilities = ["x"]
        on = "squad"
        [ability.c]
        copy = "conscript_molotov_cocktail_mp"
        give_to = []
        on = "tank"
        [unit.d]
        copy = "conscript_squad_mp"
        drop_abilities = [1]
        [upgrade.e]
        copy = "mobilize_reserves_mp"
        on = "squad"
    ''')
    assert "give_to belongs to an [ability.*]" in msg
    assert "drop_abilities belongs on the squad ([unit.*])" in msg
    assert "drop_abilities belongs to a [unit.*]" in msg
    assert "on says which list give_to fills: add give_to" in msg
    assert "give_to must name a unit or a list of them" in msg
    assert 'on must be "squad"' in msg
    assert "drop_abilities must name abilities" in msg
    assert "on belongs to an [ability.*]" in msg


def test_give_to_own_squad(make_project, make_ctx, bps):
    proj, ctx = run(make_project, make_ctx, GIVE)
    assert not ctx.errors, ctx.errors
    stock = stock_names(bps, "conscript_squad_mp", "sbps", SQUAD)
    assert names(ctx, "my_cons", SQUAD) == stock + ["my_molotov"]           # appended, stock order kept
    entry = paths.resolve(ctx.attrib[ctx.made["my_cons"]].root, SQUAD).value[-1]
    first = paths.resolve(ctx.attrib[ctx.made["my_cons"]].root, SQUAD).value[0]
    assert (entry.hash, entry.name, entry.type) == (first.hash, first.name, first.type)   # same layout as stock
    assert names(ctx, "my_cons_soldier", SOLDIER) == stock_names(bps, "conscript_soldier_mp", "ebps", SOLDIER)
    assert not ctx.warnings
    assert any("my_cons: squad ability my_molotov" in x for x in ctx.report)


def test_give_to_twice_is_once(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, GIVE.replace('give_to = "my_cons"', 'give_to = ["my_cons", "my_cons"]'))
    assert names(ctx, "my_cons", SQUAD).count("my_molotov") == 1


def test_give_to_soldier(make_project, make_ctx, bps):
    proj, ctx = run(make_project, make_ctx, GIVE + '    on = "soldier"\n')
    assert not ctx.errors, ctx.errors
    assert names(ctx, "my_cons_soldier", SOLDIER) == stock_names(bps, "conscript_soldier_mp", "ebps", SOLDIER) + \
        ["my_molotov"]
    assert "my_molotov" not in names(ctx, "my_cons", SQUAD)


def test_give_to_stock_squad_warns(make_project, make_ctx, bps):
    proj, ctx = run(make_project, make_ctx, '''
        [ability.my_molotov]
        copy = "conscript_molotov_cocktail_mp"
        give_to = "conscript_squad_mp"
    ''')
    assert not ctx.errors, ctx.errors
    rel = ctx.find("conscript_squad_mp")
    assert [c.value for c in paths.resolve(ctx.attrib[rel].root, SQUAD).value][-1] == "my_molotov"
    assert any("every conscript_squad_mp in this mod gets my_molotov" in m for _, m in ctx.warnings)


def test_give_to_stock_ability(make_project, make_ctx, bps):
    """A stock ability: a recipe without copy names it; the unit's list gets the stock name."""
    proj, ctx = run(make_project, make_ctx, '''
        [unit.my_cons]
        copy = "conscript_squad_mp"
        [ability.satchel_charge_throw_ability_mp]
        give_to = "my_cons"
    ''')
    assert not ctx.errors, ctx.errors
    assert names(ctx, "my_cons", SQUAD)[-1] == "satchel_charge_throw_ability_mp"


def test_give_to_errors(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.my_cons]
        copy = "conscript_squad_mp"
        [ability.a]
        copy = "conscript_molotov_cocktail_mp"
        give_to = ["no_such_squad", "conscript_soldier_mp"]
        [ability.b]
        copy = "conscript_molotov_cocktail_mp"
        give_to = ["my_cons", "conscript_squad_mp"]
        on = "soldier"
    ''')
    msg = "\n".join(str(e) for e in ctx.errors)
    assert "give_to no_such_squad:" in msg
    assert "give_to conscript_soldier_mp: that is a ebps blueprint, not a squad" in msg
    assert "give_to my_cons: on = \"soldier\" needs [unit.my_cons.soldier]" in msg
    assert "give_to conscript_squad_mp: on = \"soldier\" needs a unit of this mod" in msg


def test_give_to_squad_without_list(make_project, make_ctx, bps):
    """97 of 474 stock squads have no squad_ability_ext (survey_ability_faction.txt): error, not a new table."""
    no_list = next(n for n, rels in sorted(bps.by_name.items()) for rel in rels if rel.split("\\")[1] == "sbps"
                   and "_mp" in n and len(rels) == 1 and bps.load(rel).root.get("squad_ability_ext") is None)
    proj, ctx = run(make_project, make_ctx, f'''
        [unit.my_sq]
        copy = "{no_list}"
        [ability.a]
        copy = "conscript_molotov_cocktail_mp"
        give_to = "my_sq"
    ''')
    msg = "\n".join(str(e) for e in ctx.errors)
    assert "give_to my_sq: that squad has no ability list (squad_ability_ext.abilities)" in msg


def test_drop_abilities(make_project, make_ctx, bps):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.my_cons]
        copy = "conscript_squad_mp"
        drop_abilities = ["conscript_oorah_mp", "conscript_molotov_cocktail_mp"]
        [unit.my_cons.soldier]
        key = "my_cons_soldier"
        copy = "conscript_soldier_mp"
    ''')
    assert not ctx.errors, ctx.errors
    squad = stock_names(bps, "conscript_squad_mp", "sbps", SQUAD)
    soldier = stock_names(bps, "conscript_soldier_mp", "ebps", SOLDIER)
    assert "conscript_oorah_mp" in squad and "conscript_molotov_cocktail_mp" in soldier     # control: stock has them
    assert names(ctx, "my_cons", SQUAD) == [x for x in squad if x != "conscript_oorah_mp"]
    assert names(ctx, "my_cons_soldier", SOLDIER) == [x for x in soldier if x != "conscript_molotov_cocktail_mp"]
    assert stock_names(bps, "conscript_squad_mp", "sbps", SQUAD) == squad                   # stock untouched


def test_drop_abilities_errors(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.my_cons]
        copy = "conscript_squad_mp"
        drop_abilities = ["conscript_molotov_cocktail_mp", "no_such"]
        [unit.conscript_squad_mp]
        drop_abilities = ["conscript_oorah_mp"]
    ''')
    msg = "\n".join(str(e) for e in ctx.errors)
    # the molotov sits on the stock soldier, which this unit shares: needs its own copy
    assert "drop_abilities conscript_molotov_cocktail_mp: not in the squad's ability list" in msg
    assert "add [unit.my_cons.soldier]" in msg
    assert "drop_abilities no_such: not in" in msg
    assert "drop_abilities works on a unit of this mod (with copy)" in msg


def test_drop_then_give_keeps_given(make_project, make_ctx):
    """Make own copy in one step: drop the stock one, give the copy."""
    proj, ctx = run(make_project, make_ctx, GIVE.replace('[unit.my_cons.soldier]',
                                                         'drop_abilities = ["conscript_oorah_mp"]\n[unit.my_cons.soldier]'))
    assert not ctx.errors, ctx.errors
    got = names(ctx, "my_cons", SQUAD)
    assert "conscript_oorah_mp" not in got and got[-1] == "my_molotov"


def test_name_and_description_reach_ui_info(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, GIVE)
    root = ctx.attrib[ctx.made["my_molotov"]].root
    sn = paths.resolve(root, "ability_bag.ui_info.screen_name").value
    ht = paths.resolve(root, "ability_bag.ui_info.help_text").value
    assert ctx.ucs[sn] == "Editor Molotov" and ctx.ucs[ht] == "Throws it."
    assert paths.resolve(root, "ability_bag.cost.munition").value == 5


def test_icon_reaches_ui_info(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, GIVE + '    icon = "icons/my_molotov.png"\n',
                    files={"icons/my_molotov.png": png_bytes()})
    assert not ctx.errors, ctx.errors
    root = ctx.attrib[ctx.made["my_molotov"]].root
    assert paths.resolve(root, "ability_bag.ui_info.icon_name").value == "ModIcons_testmod_my_molotov"


def test_graph_sees_given_ability(make_project, make_ctx):
    """Check mod and the tech tree read the dry build, so a give_to shows as a unit -> ability link."""
    from coh2mod import graph
    proj, ctx = run(make_project, make_ctx, GIVE)
    links = graph.links_of(ctx.attrib[ctx.made["my_cons"]].root, {"my_molotov"}, "my_cons")
    assert [(how, dst) for how, dst, _, _ in links] == [("uses", "my_molotov")]


def test_ability_must_name_an_ability(make_project, make_ctx):
    from coh2mod.errors import RecipeError
    with pytest.raises(RecipeError, match="penal_troop_satchel_charge_mp is a weapon blueprint, not an ability"):
        run(make_project, make_ctx, '''
            [ability.penal_troop_satchel_charge_mp]
            give_to = "conscript_squad_mp"
        ''')
