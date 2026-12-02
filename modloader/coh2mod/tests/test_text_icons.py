from coh2mod import paths
from coh2mod.parts import stats, text, icons, ui
from rgd_parser import RgdEntry, DT_TABLE, DT_INTEGER, DT_STRING
from conftest import png_bytes


def build(proj, ctx):
    for r in proj.recipes:
        stats.apply(r, ctx)
        text.apply(r, ctx)
        icons.apply(r, ctx)


def test_name_replaces_every_copy_of_the_stock_text(make_project, make_ctx):
    # t-70m_mp repeats its texts in 6 ui entries (measured 2026-10-04)
    d = make_project('[unit.my_tank_squad_mp]\ncopy = "t-70m_mp"\nname = "Tank X"\n')
    proj, ctx = make_ctx(d)
    build(proj, ctx)
    root = ctx.rgd(proj.recipes[0]).root
    # squad_veterancy_ext also has 3 screen_name fields (rank names); those must stay stock
    names = [e.value for p, e in paths.leaves(root)
             if p.startswith("squad_ui_ext.") and p.endswith(".screen_name")]
    assert len(names) == 6 and len(set(names)) == 1
    assert ctx.ucs[names[0]] == "Tank X" and names[0] >= 20_000_001
    assert not ctx.errors


def test_unknown_text_field(make_project, make_ctx):
    d = make_project('[unit.my_squad_mp]\ncopy = "conscript_squad_mp"\ntext = { screen_nam = "x" }\n')
    proj, ctx = make_ctx(d)
    build(proj, ctx)
    (err,) = ctx.errors
    assert "did you mean screen_name" in str(err)


def test_empty_stock_value_changes_only_that_field():
    # Review Focus 3
    a = RgdEntry(1, DT_INTEGER, 0, "a")
    b = RgdEntry(2, DT_INTEGER, 0, "b")
    s1 = RgdEntry(3, DT_STRING, "", "s1")
    s2 = RgdEntry(4, DT_STRING, "", "s2")
    table = RgdEntry(0, DT_TABLE, [a, b, s1, s2], "ui")
    assert ui.retarget(table, a, DT_INTEGER, 20_000_001) == 1 and b.value == 0
    assert ui.retarget(table, s1, DT_STRING, "ModIcons_x_y") == 1 and s2.value == ""


def test_icons_squad_and_soldier(make_project, make_ctx):
    d = make_project('''
        [unit.my_squad_mp]
        copy = "conscript_squad_mp"
        icon = "art/my_icon.png"
        portrait_w = "art/pw.png"
        symbol = "art/sym.png"
        [unit.my_squad_mp.soldier]
        key = "my_soldier_mp"
        icon = "art/my_icon.png"
    ''', mod_id="my_mod-1", files={"art/my_icon.png": png_bytes(), "art/pw.png": png_bytes((152, 190)),
                                   "art/sym.png": png_bytes((36, 36))})
    proj, ctx = make_ctx(d)
    build(proj, ctx)
    assert not ctx.errors
    squad = ctx.rgd(proj.recipes[0]).root
    assert paths.resolve(squad, "squad_ui_ext.0xDC7AA21E[0].0x3B625A4C.icon_name").value == "ModIcons_mymod1_my_icon"
    assert paths.resolve(squad, "squad_ui_ext.0xDC7AA21E[0].0x3B625A4C.0x229E5005").value == "ModIcons_mymod1_pw"
    soldier = ctx.rgd(proj.recipes[1]).root
    assert paths.resolve(soldier, "ui_ext.icon_name").value == "ModIcons_mymod1_my_icon"
    assert list(ctx.icons) == ["ModIcons_mymod1_my_icon", "ModIcons_mymod1_pw", "ModIcons_mymod1_sym"]


def test_icon_name_must_be_plain(make_project, make_ctx):
    d = make_project('[unit.my_squad_mp]\ncopy = "conscript_squad_mp"\nicon = "art/my icon.png"\n',
                     files={"art/my icon.png": png_bytes()})
    proj, ctx = make_ctx(d)
    build(proj, ctx)
    (err,) = ctx.errors
    assert "letters, digits and _" in str(err)


def test_name_on_squad_without_name_field(make_project, make_ctx):
    # commissar_squad_tow has no screen_name in squad_ui_ext (probes/probe_nameless_squads.py, 2026-10-06)
    d = make_project('[unit.my_comm_mp]\ncopy = "sbps/races/soviet/soldiers/soviet_officer_squad/commissar_squad_tow"\nname = "X"\n')
    proj, ctx = make_ctx(d)
    build(proj, ctx)
    (err,) = ctx.errors
    assert "has no in-game name field" in str(err) and "leave out name" in str(err)
