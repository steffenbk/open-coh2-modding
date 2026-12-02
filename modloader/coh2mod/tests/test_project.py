import os

import pytest

from coh2mod import project
from coh2mod.errors import BuildFailed
from conftest import png_bytes


def errors_of(d):
    with pytest.raises(BuildFailed) as e:
        project.load(d)
    return [str(x) for x in e.value.errors]


def test_loads_recipe_with_shortcuts(make_project):
    d = make_project('''
        [unit.my_squad_mp]
        copy = "conscript_squad_mp"
        name = "My Squad"
        description = "Tough."
        icon = "art/my icon.png"
        build_at = { building = "hq_mp", slot = 10 }
        cost = { manpower = 300 }

        [unit.my_squad_mp.set]
        "squad_loadout_ext.unit_list[0].num" = 5

        [unit.my_squad_mp.text]
        extra_text = "More."

        [unit.my_squad_mp.soldier]
        key = "my_soldier_mp"
        set = { "health_ext.hitpoints" = 160 }
    ''', files={"art/my icon.png": png_bytes()})
    p = project.load(d)
    assert p.id == "testmod"
    squad, soldier = p.recipes
    assert squad.key == "my_squad_mp" and squad.copy == "conscript_squad_mp"
    assert squad.text == {"screen_name": "My Squad", "help_text": "Tough.", "extra_text": "More."}
    assert squad.set == {"squad_loadout_ext.unit_list[0].num": 5, "cost_ext.time_cost.cost.manpower": 300}
    assert squad.icons["icon"] == os.path.join(d, "art", "my icon.png")   # Review Focus 5
    assert squad.build_at == {"building": "hq_mp", "slot": 10}
    assert soldier.parent is squad and soldier.key == "my_soldier_mp" and soldier.entry == 0
    assert soldier.line > squad.line


def test_model_normalised(make_project):
    d = make_project('''
        [unit.t_34_76_mp.model]
        copy = "armies/soviet/vehicles/t34_76/t34_76"
        name = "my_t34"
        [unit.t_34_76_mp.model.textures]
        "My_T34_Dif" = { color = [78, 86, 52], noise = 6, seed = 1 }
        "skins/winter/my_t34_nrm" = "stock_median"
    ''')
    m = project.load(d).recipes[0].model
    assert m["copy"] == "armies/soviet/vehicles/t34_76/t34_76" and m["name"] == "my_t34"
    assert m["textures"] == {"my_t34_dif": {"color": [78, 86, 52], "noise": 6, "seed": 1, "size": 512},
                             "skins\\winter\\my_t34_nrm": "stock_median"}
    assert m["motion_tree"] == "my_t34_newmotiontree" and m["character"] is None


def test_unknown_field_suggests_with_line(make_project):
    d = make_project('''
        [unit.my_squad_mp]
        copy = "conscript_squad_mp"
        descripton = "x"
    ''')
    (err,) = errors_of(d)
    assert "units.toml:4:" in err and "did you mean description" in err


def test_all_errors_listed(make_project):
    d = make_project('''
        [unit.a_mp]
        copy = "x"
        icon = "art/missing.png"
        build_at = { building = "hq_mp" }
        [unit.a_mp.soldier]
        set = { "x" = 1 }
        [unit."Bad Key"]
        copy = "x"
    ''')
    errs = errors_of(d)
    assert any("file not found" in e and "missing.png" in e for e in errs)
    assert any("build_at needs building and slot" in e for e in errs)
    assert any('needs key = "' in e for e in errs)
    assert any("'Bad Key'" in e for e in errs)
    assert len(errs) == 4


def test_duplicate_keys_across_files(make_project, tmp_path):
    d = make_project('[unit.a_mp]\ncopy = "x"\n')
    with open(os.path.join(d, "units", "b.toml"), "w") as f:
        f.write('[unit.a_mp]\ncopy = "y"\n')
    (err,) = errors_of(d)
    assert "'a_mp' is made twice" in err


def test_toml_syntax_error_has_line(make_project):
    d = make_project('[unit.a_mp]\ncopy = \n')
    (err,) = errors_of(d)
    assert "units.toml" in err


def test_text_rejects_tabs_and_newlines(make_project):
    d = make_project('[unit.a_mp]\ncopy = "x"\nname = "a\\tb"\n')
    (err,) = errors_of(d)
    assert "tab or line break" in err


def test_recipe_files_in_path_order(make_project):
    d = make_project('[unit.b_mp]\ncopy = "x"\n', recipe_file="units/2.toml")
    with open(os.path.join(d, "units", "1.toml"), "w") as f:
        f.write('[unit.a_mp]\ncopy = "x"\n')
    assert [r.key for r in project.load(d).recipes] == ["a_mp", "b_mp"]


def test_utf8_bom_is_accepted(make_project):
    # PowerShell 5 (Set-Content -Encoding utf8) and some editors write a BOM; tomllib rejects it
    d = make_project('')
    for rel in ("mod.toml", os.path.join("units", "units.toml")):
        p = os.path.join(d, rel)
        data = open(p, "rb").read() if rel == "mod.toml" else b'[unit.a_mp]\ncopy = "x"\n'
        open(p, "wb").write(b"\xef\xbb\xbf" + data)
    p = project.load(d)
    assert p.id == "testmod" and [r.key for r in p.recipes] == ["a_mp"]


def test_bad_mod_id(make_project):
    d = make_project('', mod_id="my mod")
    (err,) = errors_of(d)
    assert "mod id" in err


SWAPS = '''
    [sounds]
    "weapons/m9130/fire/m9130_rifle_01" = "audio/shot.wav"
    "sound/wav/weapons/m9130/fire/m9130_rifle_04.smf" = "stock:weapons/katyusha/v1/katyusha_1_m"

    [fx]
    "fx_weapons/muzzles/rifle_mosin_nagant_muzzle" = "stock:fx_explosion/75mm_dirt_explosion_combo_00"
'''


def test_sounds_and_fx_tables(make_project):
    d = make_project(SWAPS, files={"audio/shot.wav": b"RIFF"})
    p = project.load(d)
    assert p.recipes == []
    s1, s2 = p.sounds
    assert (s1.target, s1.source) == (r"weapons\m9130\fire\m9130_rifle_01", os.path.join(d, "audio", "shot.wav"))
    assert (s2.target, s2.source) == (r"weapons\m9130\fire\m9130_rifle_04", r"stock:weapons\katyusha\v1\katyusha_1_m")
    assert s1.line == 3 and s2.line == 4
    (f,) = p.fx
    assert f.target == r"fx_weapons\muzzles\rifle_mosin_nagant_muzzle"
    assert f.source == r"stock:fx_explosion\75mm_dirt_explosion_combo_00" and f.line == 7


def test_sounds_and_fx_errors(make_project):
    d = make_project('''
        [sounds]
        "a/b" = "audio/missing.wav"
        "a/c" = 5
        [fx]
        "x/y" = "stock:"
    ''')
    errs = errors_of(d)
    assert any("file not found: audio/missing.wav" in e and ":3:" in e for e in errs)
    assert any("a/c" in e and "text value" in e for e in errs)
    assert any("x/y" in e and "stock:" in e for e in errs)


def test_sound_target_twice(make_project):
    d = make_project('''
        [sounds]
        "weapons/a" = "stock:x"
        "sound/wav/weapons/A.smf" = "stock:y"
    ''')
    assert any(r"weapons\a" in e.lower() and "twice" in e for e in errors_of(d))
