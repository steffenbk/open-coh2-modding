from coh2mod.parts import stats, build_menu


def run(make_project, make_ctx, recipes):
    proj, ctx = make_ctx(make_project(recipes))
    for r in proj.recipes:
        stats.apply(r, ctx)
    build_menu.apply_all(proj.recipes, ctx)
    return proj, ctx


def hq(ctx):
    return ctx.attrib[ctx.find("hq_mp")]


def test_adds_entry_in_order(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 10 }
        [unit.b_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 9 }
    ''')
    assert not ctx.errors
    assert build_menu.menu(hq(ctx)) == [(11, "combat_engineer_squad_mp"), (12, "conscript_squad_mp"),
                                        (0, "us6_truck_squad"), (10, "a_squad_mp"), (9, "b_squad_mp")]


def test_taken_and_outside_slots(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.a_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 11 }
        [unit.b_squad_mp]
        copy = "conscript_squad_mp"
        build_at = { building = "hq_mp", slot = 99 }
    ''')
    a, b = (str(e) for e in ctx.errors)
    assert "taken by combat_engineer_squad_mp" in a and "free: [13, 14, 21, 22, 23, 24, 31, 32, 33, 34]" in a
    assert "not a build-menu cell" in b


def test_only_squads(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.conscript_soldier_mp]
        build_at = { building = "hq_mp", slot = 10 }
    ''')
    (err,) = ctx.errors
    assert "squads (sbps) only" in str(err)
