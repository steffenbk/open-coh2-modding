import pytest

from coh2mod import paths
from coh2mod.errors import RecipeError
from coh2mod.parts import stats


def apply_all(proj, ctx):
    for r in proj.recipes:
        stats.apply(r, ctx)


def test_copy_new_pbgid_actions_path(make_project, make_ctx):
    d = make_project('''
        [unit.my_squad_mp]
        copy = "conscript_squad_mp"
        set = { "squad_loadout_ext.unit_list[0].num" = 5 }
    ''')
    proj, ctx = make_ctx(d)
    apply_all(proj, ctx)
    rel = ctx.made["my_squad_mp"]
    assert rel.lower() == r"attrib\sbps\races\soviet\soldiers\my_squad\my_squad_mp.rgd"
    root = ctx.attrib[rel].root
    assert paths.resolve(root, "0x913614F7").value == 20_000_001
    assert paths.resolve(root, "squad_loadout_ext.unit_list[0].num").value == 5.0
    ids = [e.value for _, e in paths.leaves(root) if e.hash == stats.ACTION_ID_HASH]
    assert ids and all(0x50000000 <= i < 0x50001000 for i in ids)
    assert not ctx.errors


def test_new_rel_flat_kind_stays_in_kind_folder():
    # stock pages sit straight in attrib\construction_menu\ (gate G-C 2026-10-26 landed in attrib\gate_page\)
    assert stats.new_rel(r"attrib\construction_menu\advanced.rgd", "gate_page") == \
        r"attrib\construction_menu\gate_page.rgd"
    assert stats.new_rel(r"attrib\sbps\races\soviet\soldiers\conscript_squad\conscript_squad_mp.rgd",
                         "my_squad_mp") == r"attrib\sbps\races\soviet\soldiers\my_squad\my_squad_mp.rgd"


def test_in_place_keeps_pbgid_and_path(make_project, make_ctx, bps):
    d = make_project('[unit.conscript_soldier_mp]\nset = { "health_ext.hitpoints" = 100 }\n')
    proj, ctx = make_ctx(d)
    apply_all(proj, ctx)
    rel = bps.find("conscript_soldier_mp")
    stock_pbgid = paths.resolve(bps.load(rel).root, "0x913614F7").value
    root = ctx.attrib[rel].root
    assert paths.resolve(root, "health_ext.hitpoints").value == 100
    assert paths.resolve(root, "0x913614F7").value == stock_pbgid


def test_nested_soldier_is_copied_and_linked(make_project, make_ctx):
    d = make_project('''
        [unit.my_squad_mp]
        copy = "conscript_squad_mp"
        [unit.my_squad_mp.soldier]
        key = "my_soldier_mp"
        set = { "health_ext.hitpoints" = 160 }
    ''')
    proj, ctx = make_ctx(d)
    apply_all(proj, ctx)
    squad = ctx.attrib[ctx.made["my_squad_mp"]].root
    assert paths.resolve(squad, "squad_loadout_ext.unit_list[0].type").value == "my_soldier_mp"
    srel = ctx.made["my_soldier_mp"]
    assert srel.lower() == r"attrib\ebps\races\soviet\soldiers\my_soldier\my_soldier_mp.rgd"
    soldier = ctx.attrib[srel].root
    assert paths.resolve(soldier, "health_ext.hitpoints").value == 160
    assert paths.resolve(soldier, "0x913614F7").value == 20_000_002
    ids = [e.value for _, e in paths.leaves(soldier) if e.hash == stats.ACTION_ID_HASH]
    assert all(0x50001000 <= i < 0x50002000 for i in ids)


def test_field_errors_collected_with_suggestion(make_project, make_ctx):
    d = make_project('''
        [unit.conscript_soldier_mp]
        set = { "health_ext.hitpoint" = 100, "health_ext.hitpoints" = "lots" }
    ''')
    proj, ctx = make_ctx(d)
    apply_all(proj, ctx)
    msgs = [str(e) for e in ctx.errors]
    assert len(msgs) == 2
    assert any("did you mean hitpoints" in m for m in msgs)
    assert any("stock value" in m for m in msgs)


def test_copy_needs_new_name(make_project, make_ctx):
    d = make_project('[unit.conscript_squad_mp]\ncopy = "conscript_squad_mp"\n')
    proj, ctx = make_ctx(d)
    with pytest.raises(RecipeError, match="already a stock sbps"):
        stats.apply(proj.recipes[0], ctx)


def test_copy_of_mod_blueprint(make_project, make_ctx):
    d = make_project('''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        set = { "squad_loadout_ext.unit_list[0].num" = 3 }
        [unit.b_squad_mp]
        copy = "a_squad_mp"
    ''')
    proj, ctx = make_ctx(d)
    apply_all(proj, ctx)
    b = ctx.attrib[ctx.made["b_squad_mp"]].root
    assert paths.resolve(b, "squad_loadout_ext.unit_list[0].num").value == 3
    a_ids = {e.value for _, e in paths.leaves(ctx.attrib[ctx.made["a_squad_mp"]].root) if e.hash == stats.ACTION_ID_HASH}
    b_ids = {e.value for _, e in paths.leaves(b) if e.hash == stats.ACTION_ID_HASH}
    assert a_ids and b_ids and not (a_ids & b_ids)
