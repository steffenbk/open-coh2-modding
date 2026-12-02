"""Requirement trees + upgrade research (editor expansion spec 11, 3b + 3c). Layouts: survey_requires.txt."""
import pytest

from coh2mod import graph, paths, project
from coh2mod.errors import BuildFailed
from coh2mod.parts import stats, text, build_menu, construction, requires

TECH = '''
    [building.tech_depot]
    copy = "motorpool_mp"
    name = "Tech Depot"
    build_by = { unit = "combat_engineer_squad_mp", menu = "advanced", cell = 33 }

    [upgrade.tech_one]
    copy = "mobilize_reserves_mp"
    name = "Tech One"
    cost = { manpower = 120, fuel = 30 }
    time = 25
    research_at = "tech_depot"

    [unit.tech_tank]
    copy = "t_34_76_squad_mp"
    build_at = { building = "tank_depot_mp", slot = 14 }
    [unit.tech_tank.requires]
    show = "hidden"
    all = [{ upgrade = "tech_one" }, { building = "tech_depot" }]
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
    requires.apply_all(proj.recipes, ctx)
    return proj, ctx


def layout(e):
    """(hash, name, type, value | [kids]) all the way down: what the game reads."""
    v = [layout(c) for c in e.value] if isinstance(e.value, list) else e.value
    return e.hash, (e.name or "").lower(), e.type, v


def gate(ctx, key, path):
    return paths.resolve(ctx.attrib[ctx.made[key]].root, path).value


def test_requires_parses(make_project):
    (r,) = project.load(make_project('''
        [unit.a]
        copy = "conscript_squad_mp"
        [unit.a.requires]
        any = [{ upgrade = "x" }, { not = { building = "y", count = 2 } }, { veterancy = 2 }]
    ''')).recipes
    assert r.requires == {"tree": ("any", [("upgrade", "x", 1), ("not", ("building", "y", 2)), ("veterancy", 2, 1)]),
                          "reason": "usage", "keep_stock": True}


def test_requires_field_errors(make_project):
    msg = errors_of(make_project, '''
        [unit.a]
        copy = "conscript_squad_mp"
        requires = { upgrade = "x", building = "y" }
        [unit.b]
        copy = "conscript_squad_mp"
        requires = { show = "faded", upgrade = "x" }
        [unit.c]
        copy = "conscript_squad_mp"
        requires = { upgrade = "x", count = 2 }
        [unit.d]
        copy = "conscript_squad_mp"
        requires = { race = "japan" }
        [unit.e]
        copy = "conscript_squad_mp"
        research_at = "barracks_mp"
        [unit.f]
        copy = "conscript_squad_mp"
        requires = { upgarde = "x" }
    ''')
    assert "one key per node, got building, upgrade" in msg
    assert "show must be greyed or hidden" in msg
    assert "count goes with building only" in msg
    assert "race must be one of soviet" in msg
    assert "research_at belongs to an [upgrade.*]" in msg
    assert "unknown key 'upgarde'" in msg and "upgrade" in msg.split("unknown key 'upgarde'")[1]


def test_nodes_equal_stock_layout(bps):
    """Control: compiled nodes are byte-for-byte the stock tables they copy (fields, hashes, types, order)."""
    t34 = paths.resolve(bps.load(bps.find("t_34_85_squad_mp")).root, "squad_requirement_ext.requirement_table")
    assert layout(requires.node(("upgrade", "t34_85_unlock", 1), "usage_and_display")) == layout(t34.value[0])
    bp3 = paths.resolve(bps.load(bps.find("battle_phase_3_mp")).root, "upgrade_bag.requirements")
    tree = ("all", [("upgrade", "battle_phase_2_mp", 1)])
    assert layout(requires.node(tree, "usage")) == layout(bp3.value[0])
    cons = paths.resolve(bps.load(bps.find("conscript_squad_mp")).root, "squad_requirement_ext.requirement_table")
    assert layout(requires.node(("all", [("race", "soviet", 1)]), "usage_and_display")) == layout(cons.value[0])
    assert layout(requires.node(("building", "hq_mp", 1), "usage")) == layout(cons.value[1])


def test_tech_chain_builds(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, TECH)
    assert not ctx.errors, ctx.errors
    lst = gate(ctx, "tech_tank", "squad_requirement_ext.requirement_table")
    stock = gate(ctx, "t_34_76_squad_mp", "squad_requirement_ext.requirement_table") \
        if "t_34_76_squad_mp" in ctx.made else None
    assert stock is None                                   # the stock tank is untouched
    tail = [layout(x) for x in lst[-2:]]
    assert tail == [layout(requires.node(("upgrade", "tech_one", 1), "usage_and_display")),
                    layout(requires.node(("building", "tech_depot", 1), "usage_and_display"))]
    assert len(lst) > 2                                    # stock requirements kept
    root = ctx.attrib[ctx.made["tech_one"]].root
    assert paths.resolve(root, "upgrade_bag.time_cost.cost.manpower").value == 120.0
    assert paths.resolve(root, "upgrade_bag.time_cost.time_seconds").value == 25.0
    research = gate(ctx, "tech_depot", "upgrade_ext.standard_upgrades")
    assert [x.value for x in research] == ["mobilize_reserves_mp", "tech_one"]
    assert any("tech_depot: research tech_one" in x for x in ctx.report)
    # the content graph reads the written tree: tank requires the upgrade and the building
    names = {"tech_one", "tech_depot", "t_34_76_squad_mp"}
    links = {(how, dst) for how, dst, neg, _ in graph.links_of(ctx.attrib[ctx.made["tech_tank"]].root, names)}
    assert {("requires", "tech_one"), ("requires", "tech_depot")} <= links


def test_build_prepare_runs_requires(make_project, game, bps):
    from coh2mod import build as buildmod
    proj, ctx = buildmod.prepare(make_project(TECH), game, bps=bps)
    assert not ctx.errors, ctx.errors
    assert any(x.startswith("tech_tank: requires (upgrade tech_one and building tech_depot) (hidden until met")
               for x in ctx.report)


def test_keep_stock_false_and_not(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.bare]
        copy = "t_34_76_squad_mp"
        requires = { keep_stock = false, not = { upgrade = "theatre_of_war_1941" } }
    ''')
    assert not ctx.errors, ctx.errors
    (only,) = gate(ctx, "bare", "squad_requirement_ext.requirement_table")
    assert layout(only) == layout(requires.node(("not", ("upgrade", "theatre_of_war_1941", 1)), "usage"))
    assert any("stock requirements dropped" in x for x in ctx.report)


def test_new_requirement_ext_on_building_without(make_project, make_ctx, bps):
    assert bps.load(bps.find("flare_fire_mp")).root.get("requirement_ext") is None    # control: stock has none
    proj, ctx = run(make_project, make_ctx, '''
        [building.my_flare]
        copy = "flare_fire_mp"
        requires = { upgrade = "mobilize_reserves_mp" }
    ''')
    assert not ctx.errors, ctx.errors
    ext = paths.resolve(ctx.attrib[ctx.made["my_flare"]].root, "requirement_ext")
    assert [c.name for c in ext.value] == ["$REF", "requirement_table"]
    assert ext.value[0].value == "ebpextensions\\requirement_ext.lua" and len(ext.value[1].value) == 1
    assert any("new requirement_ext" in x for x in ctx.report)


def test_name_errors_and_owner_warning(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.a]
        copy = "conscript_squad_mp"
        requires = { all = [{ upgrade = "no_such_upgrade" }, { building = "conscript_squad_mp" }] }
        [unit.b]
        copy = "conscript_squad_mp"
        requires = { upgrade = "t34_85_unlock" }
        [unit.c]
        copy = "conscript_squad_mp"
        requires = { upgrade = "conscript_ptrs_package" }
        [upgrade.d]
        copy = "conscript_ptrs_package"
        research_at = ["conscript_squad_mp", "barracks_mp"]
    ''')
    msg = "\n".join(str(e) for e in ctx.errors)
    assert "requires upgrade no_such_upgrade: no stock blueprint" in msg
    assert "requires building conscript_squad_mp: that is a sbps blueprint, not a building" in msg
    assert "t34_85_unlock" not in msg                       # upgrade + commander_ability: kind picks the upgrade
    assert "research_at conscript_squad_mp: that is a sbps blueprint" in msg
    warns = [m for r, m in ctx.warnings]
    assert any("conscript_ptrs_package: that upgrade belongs to a unit (owner self)" in m
               and 'squad_upgrade = "conscript_ptrs_package"' in m for m in warns)
    assert any("research_at barracks_mp: d belongs to a unit" in m for m in warns)
