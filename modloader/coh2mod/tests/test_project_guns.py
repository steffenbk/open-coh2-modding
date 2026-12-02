import os

import pytest

from coh2mod import project
from coh2mod.errors import BuildFailed


def errors_of(d):
    with pytest.raises(BuildFailed) as e:
        project.load(d)
    return " | ".join(str(x) for x in e.value.errors)


GUN = '''
[gun.my_cons_rifle_mosin_nagant]
copy = "rifle_mosin_nagant"
unit = "my_cons"
sounds = { "aud_act_mosin_nagant_rifle_fire[0]" = "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire", "aud_act_mosin_nagant_rifle_fire[1]" = "sounds/my_shot.wav" }
fx = { "fx_rifle_mosin_nagant_fire[0]" = "fx_weapons/muzzles/ptrs41_muzzle_all" }
'''


def test_gun_table_read(make_project):
    d = make_project(GUN, files={"sounds/my_shot.wav": b"RIFF"})
    (g,) = project.load(d).guns
    assert (g.key, g.copy, g.unit) == ("my_cons_rifle_mosin_nagant", "rifle_mosin_nagant", "my_cons")
    assert g.sounds == {
        "aud_act_mosin_nagant_rifle_fire[0]": r"weapons\vehicle_weapons\katyusha\katyusha_rocket_fire",
        "aud_act_mosin_nagant_rifle_fire[1]": os.path.join(d, "sounds", "my_shot.wav")}
    assert g.fx == {"fx_rifle_mosin_nagant_fire[0]": r"fx_weapons\muzzles\ptrs41_muzzle_all"}
    assert g.line_of("fx =") > g.line


def test_gun_not_a_recipe(make_project):
    assert project.load(make_project(GUN, files={"sounds/my_shot.wav": b"RIFF"})).recipes == []


def test_missing_wav_is_an_error(make_project):
    assert "file not found: sounds/my_shot.wav" in errors_of(make_project(GUN))


def test_unknown_gun_field(make_project):
    assert "unknown field 'sound'" in errors_of(make_project('[gun.g]\ncopy = "rifle_mosin_nagant"\nunit = "u"\nsound = {}\n'))


def test_gun_needs_copy_and_unit(make_project):
    assert 'needs copy = "<stock gun model>" and unit = "<new unit key>"' in errors_of(make_project('[gun.g]\ncopy = "rifle_mosin_nagant"\n'))


def test_fx_value_must_not_be_a_file(make_project):
    assert "fx takes a stock effect path" in errors_of(make_project('[gun.g]\ncopy = "x"\nunit = "u"\nfx = { "a[0]" = "my.bfx" }\n'))


def test_look_read(make_project):
    d = make_project('[weapon.w]\ncopy = "mosin_nagant_rifle_conscript_mp"\nlook = "conscript_ppsh-41_sub_machine_gun_mp"\n')
    (r,) = project.load(d).recipes
    assert r.look == "conscript_ppsh-41_sub_machine_gun_mp"


def test_two_guns_same_key(make_project):
    t = '[gun.g]\ncopy = "a"\nunit = "u"\n'
    assert "made twice" in errors_of(make_project(t, files={"units/b.toml": t.encode()}))


def test_wav_outside_sounds_folder_is_an_error(make_project):
    # v3 final minor: the editor confines WAVs to the project's sounds folder; a hand-written recipe too
    t = GUN.replace("sounds/my_shot.wav", "other/my_shot.wav")
    assert "put the WAV in the project's sounds folder" in errors_of(make_project(t, files={"other/my_shot.wav": b"RIFF"}))
