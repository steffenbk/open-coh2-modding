"""[commander_ability.*] (editor expansion spec 12). Stock values: build\\editor_expand\\survey_commander_slots.txt."""
import pytest

from coh2mod import build, paths
from coh2mod.errors import BuildFailed
from coh2mod.parts import commanders, requires
from coh2mod.stock import Blueprints, StockFS

ARTY = '''
[commander_ability.my_arty]
copy = "shock_152mm_artillery"
name = "My Arty"
description = "Own barrage."
upgrade = "my_arty_up"
ability = "my_arty_ab"
command_points = 3

[upgrade.my_arty_up]
copy = "shock_152mm_artillery_mp"

[ability.my_arty_ab]
copy = "shock_152_artillery_offmap_mp"
cost = { munition = 60 }
'''


def _ctx(make_project, game, recipe):
    return build.prepare(make_project(recipe), game)[1]


def _rgd(ctx, key):
    return ctx.attrib[ctx.made[key]]


def _errs(ctx):
    return "\n".join(str(e) for e in ctx.errors)


def _warns(ctx):
    return "\n".join(m for _, m in ctx.warnings)


def _layout(e):
    v = [_layout(c) for c in e.value] if isinstance(e.value, list) else e.value
    return e.hash, e.type, v


def test_own_ability_chain(make_project, game):
    ctx = _ctx(make_project, game, ARTY)
    assert not ctx.errors, _errs(ctx)
    rel = ctx.made["my_arty"]
    assert rel == "attrib\\commander_ability\\soviet\\commander\\ability\\my_arty.rgd"
    root = _rgd(ctx, "my_arty").root
    assert paths.resolve(root, "0xA8D17EF3.upgrade").value == "my_arty_up"
    assert paths.resolve(root, "0xA8D17EF3.ability").value == "my_arty_ab"
    assert paths.resolve(root, commanders.ABILITY_SERVER_ID_PATH).value >= 990001
    assert ctx.server_items == []                     # abilities stay out of the server list until G-D says otherwise
    assert commanders.command_points(_rgd(ctx, "my_arty_up"), "upgrade") == 3.0
    ab = _rgd(ctx, "my_arty_ab")
    assert commanders.command_points(ab, "abilities") == 3.0
    assert paths.resolve(ab.root, "ability_bag.cost.munition").value == 60.0
    # the own ability checks the own upgrade, no longer the stock one
    lst = requires.holder(ab, "abilities", add=False)
    named = [x.value for e in lst.value for x in commanders._names_upgrade(e, "my_arty_up")]
    assert named == ["my_arty_up"]
    assert not [x for e in lst.value for x in commanders._names_upgrade(e, "shock_152mm_artillery_mp")]


def test_visible_cp_text_follows(make_project, game):
    # conscript_assault_package: requirement ui_name 11171643 (stock dump 2026-11-01)
    ctx = _ctx(make_project, game, '''
[commander_ability.my_pack]
copy = "conscript_assault_package"
upgrade = "my_pack_up"
command_points = 1

[upgrade.my_pack_up]
copy = "upgrade/soviet/commander/passive/conscript_assault_package"
''')
    assert not ctx.errors, _errs(ctx)
    e = commanders._command_entries(_rgd(ctx, "my_pack_up"), "upgrade")[0]
    tid = requires._kid(e, name="ui_name").value
    assert tid >= 20_000_001 and ctx.ucs[tid] == "1 Command Point"


def test_no_step_gets_the_stock_layout(make_project, game):
    # kv1_unlock has no resource requirement; rapid_conscription's is the layout to match (no ui_name)
    ctx = _ctx(make_project, game, '''
[commander_ability.my_kv]
copy = "kv1_unlock"
upgrade = "my_kv_up"
command_points = 5

[upgrade.my_kv_up]
copy = "upgrade/soviet/commander/passive/kv1_unlock"

[unit.my_kv_tank]
copy = "sbps/races/soviet/vehicles/kv-1/kv-1_mp"
requires = { upgrade = "my_kv_up" }
''')
    assert not ctx.errors, _errs(ctx)
    bps = Blueprints(StockFS(game))
    stock = bps.load(bps.find("upgrade/soviet/commander/passive/rapid_conscription"))
    want = commanders._command_entries(stock, "upgrade")[0]
    got = commanders._command_entries(_rgd(ctx, "my_kv_up"), "upgrade")[0]
    assert _layout(got) == _layout(want)
    assert "nothing checks" not in _warns(ctx)


def test_game_upgrade_changes_with_a_report_line(make_project, game):
    ctx = _ctx(make_project, game, '''
[commander_ability.my_il2]
copy = "il-2_bomb_strike"
name = "My Bomb"
command_points = 2
''')
    assert not ctx.errors, _errs(ctx)
    rel = ctx.bps.find("upgrade/soviet/commander/ability/il-2_bomb_strike")
    assert commanders.command_points(ctx.attrib[rel], "upgrade") == 2.0
    assert any("every commander" in x for x in ctx.report)


def test_warnings(make_project, game):
    ctx = _ctx(make_project, game, '''
[commander_ability.my_passive]
copy = "kv1_unlock"
upgrade = "lonely_up"

[upgrade.lonely_up]
copy = "upgrade/soviet/commander/passive/kv1_unlock"

[commander_ability.half_arty]
copy = "shock_152mm_artillery"
upgrade = "half_up"

[upgrade.half_up]
copy = "shock_152mm_artillery_mp"

[commander.mixed]
copy = "conscripts_support_tactics"
slots = ["my_passive", "pm_airborne_unlock"]
''')
    w = _warns(ctx)
    assert "nothing checks upgrade lonely_up" in w
    assert "game ability shock_152_artillery_offmap_mp still checks upgrade shock_152mm_artillery_mp" in w
    assert "pm_airborne_unlock is a aef ability on a soviet commander" in w


def test_commander_takes_own_ability(make_project, game):
    ctx = _ctx(make_project, game, ARTY + '''
[commander.my_cmdr]
copy = "conscripts_support_tactics"
slots = ["my_arty", "kv1_unlock"]
''')
    assert not ctx.errors, _errs(ctx)
    assert [x.value for x in paths.resolve(_rgd(ctx, "my_cmdr").root, commanders.SLOTS_PATH).value] == ["my_arty", "kv1_unlock"]
    assert _warns(ctx) == ""


@pytest.mark.parametrize("extra,msg", [
    ('copy = "conscript_squad_mp"\n', "is not a stock commander ability"),
    ('copy = "kv1_unlock"\nupgrade = "no_such_up"\n', "upgrade no_such_up"),
    ('copy = "kv1_unlock"\nupgrade = "barracks_mp"\n', "not an upgrade"),
    ('copy = "kv1_unlock"\nability = "kv1_unlock"\n', "not an ability"),
])
def test_bad_names(make_project, game, extra, msg):
    ctx = _ctx(make_project, game, "[commander_ability.x_a]\n" + extra)
    assert msg in _errs(ctx)


@pytest.mark.parametrize("extra,msg", [
    ('copy = "kv1_unlock"\ncommand_points = 2.5\n', "whole number"),
    ('copy = "kv1_unlock"\ncommand_points = 100\n', "whole number"),
    ('copy = "kv1_unlock"\nicon = "x.png"\n', "unknown field 'icon'"),
    ('name = "x"\n', "needs copy"),
])
def test_bad_recipe(make_project, game, extra, msg):
    with pytest.raises(BuildFailed) as e:
        build.prepare(make_project("[commander_ability.x_a]\n" + extra), game)
    assert msg in "\n".join(str(x) for x in e.value.errors)


def test_command_points_need_an_upgrade(make_project, game):
    # an ability-only stock slot: name one from the survey table
    bps = Blueprints(StockFS(game))
    name = next(n for n, rels in sorted(bps.by_name.items()) for r in rels if r.split("\\")[1].lower() == "commander_ability"
                and not paths.resolve(bps.load(r).root, "0xA8D17EF3.upgrade").value)
    ctx = _ctx(make_project, game, f'[commander_ability.x_a]\ncopy = "{name}"\ncommand_points = 2\n')
    assert "command_points needs an upgrade" in _errs(ctx)
