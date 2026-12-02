"""Build check (editor v2 spec 6): a recipe's weapon link must name a stock weapon or a [weapon.*] key."""
from coh2mod.parts import stats

LINK = '"combat_ext.hardpoints[0].weapon_table[0].weapon"'


def run(make_project, make_ctx, text):
    proj, ctx = make_ctx(make_project(text))
    for r in proj.recipes:
        stats.apply(r, ctx)
    return ctx


def test_unknown_weapon_link_is_an_error(make_project, make_ctx):
    ctx = run(make_project, make_ctx,
              f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "mosin_nagant_rifle_conscript_mpp" }}\n')
    (err,) = ctx.errors
    assert "no weapon 'mosin_nagant_rifle_conscript_mpp'" in str(err)
    assert "did you mean mosin_nagant_rifle_conscript_mp" in str(err)


def test_stock_weapon_link_ok(make_project, make_ctx):
    # t34_76mm_mp: hardpoints[0] of t_34_76_mp (dump 2026-10-06)
    ctx = run(make_project, make_ctx, f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "t34_76mm_mp" }}\n')
    assert not ctx.errors


def test_project_weapon_key_link_ok(make_project, make_ctx):
    ctx = run(make_project, make_ctx,
              '[weapon.my_rifle_mp]\ncopy = "mosin_nagant_rifle_conscript_mp"\n\n'
              f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "my_rifle_mp" }}\n')
    assert not ctx.errors


def test_link_before_weapon_table_ok(make_project, make_ctx):
    # Review Focus 4: the check reads project keys, not what was built so far
    ctx = run(make_project, make_ctx,
              f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "my_rifle_mp" }}\n\n'
              '[weapon.my_rifle_mp]\ncopy = "mosin_nagant_rifle_conscript_mp"\n')
    assert not ctx.errors


def test_link_to_a_unit_key_is_an_error(make_project, make_ctx):
    # spec 6: only a stock weapon or a [weapon.*] key; a squad copy's key in a weapon slot fails in game
    ctx = run(make_project, make_ctx,
              '[unit.my_squad_mp]\ncopy = "conscript_squad_mp"\n\n'
              f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "my_squad_mp" }}\n')
    (err,) = ctx.errors
    assert "no weapon 'my_squad_mp'" in str(err)


def test_copy_of_a_project_weapon_ok(make_project, make_ctx):
    # a [weapon] copy of another project weapon is still a weapon (the build copies from keys it made)
    ctx = run(make_project, make_ctx,
              '[weapon.my_rifle_mp]\ncopy = "mosin_nagant_rifle_conscript_mp"\n\n'
              '[weapon.my_rifle2_mp]\ncopy = "my_rifle_mp"\n\n'
              f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "my_rifle2_mp" }}\n')
    assert not ctx.errors


def test_path_form_stock_weapon_link_ok(make_project, make_ctx, bps):
    # final review #4: a hand-written path-form link built before this check; keep accepting it
    from coh2mod.stock import kind_of
    (rel,) = [h for h in bps.by_name["mosin_nagant_rifle_conscript_mp"] if kind_of(h) == "weapon"]
    form = rel[len("attrib\\"):-4].replace("\\", "/")
    ctx = run(make_project, make_ctx, f'[unit.conscript_soldier_mp]\nset = {{ {LINK} = "{form}" }}\n')
    assert not ctx.errors
