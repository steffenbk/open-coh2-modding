"""v3 build part (spec 5). Builds only into tmp_path."""
import pytest

from coh2mod import abp, build, gunmodel, soundevent
from coh2mod.errors import BuildFailed
from coh2mod.parts import guns
from test_audio_codec import wav_bytes, tone

UNIT = '''
[weapon.my_cons_rifle_mp]
copy = "mosin_nagant_rifle_conscript_mp"
{look}

[unit.my_cons]
copy = "conscript_squad_mp"

[unit.my_cons.soldier]
key = "my_cons_soldier_mp"
set = {{ "combat_ext.hardpoints[0].weapon_table[0].weapon" = "my_cons_rifle_mp" }}
'''
GUN = '''
[gun.my_gun]
copy = "rifle_mosin_nagant"
unit = "my_cons"
sounds = {{ {sounds} }}
fx = {{ {fx} }}
'''
NEAR = '"aud_act_mosin_nagant_rifle_fire[0]" = "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire"'
FLASH = '"fx_rifle_mosin_nagant_fire[0]" = "fx_explosion/75mm_dirt_explosion_combo_00"'
NEW_RGO = r"art\armies\soviet\weapons\my_gun\my_gun.rgo"


def ctx_of(make_project, make_ctx, text, files=None):
    from coh2mod.parts import stats, art
    proj, ctx = make_ctx(make_project(text, files=files))
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    guns.apply_all(proj, ctx)
    return ctx


def soldier(ctx):
    return ctx.rgd(next(r for r in ctx.project.recipes if r.key == "my_cons_soldier_mp")).root


def test_look_copies_fields(make_project, make_ctx):
    from coh2mod import paths
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look='look = "conscript_ppsh-41_sub_machine_gun_mp"'))
    assert not ctx.errors
    w = ctx.rgd(next(r for r in ctx.project.recipes if r.key == "my_cons_rifle_mp")).root
    assert paths.resolve(w, "weapon_bag.anim_table.visibility_name").value == "smg_ppsh41_visible"
    assert paths.resolve(w, "weapon_bag.fx_tracer_name").value == "smg_ppsh41_tracer"
    assert paths.resolve(w, "weapon_bag.damage.max").value == 12.0          # not a look field


def test_look_gun_not_in_gear_refused(make_project, make_ctx):
    # a German MP40 weapon: its gun is not in the conscript's gear (spec 5 check)
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look='look = "pioneer_mp40_smg_mp"'))
    (e,) = ctx.errors
    assert "not in the gear of my_cons_soldier_mp" in str(e) and "smg_ppsh41" in str(e)


def test_look_and_set_same_field_refused(make_project, make_ctx):
    # Review Focus 2
    t = UNIT.format(look='look = "conscript_ppsh-41_sub_machine_gun_mp"\nset = { "weapon_bag.fx_tracer_name" = "x" }')
    ctx = ctx_of(make_project, make_ctx, t)
    assert any("weapon_bag.fx_tracer_name" in str(e) and "look" in str(e) for e in ctx.errors)


def test_look_on_non_weapon_refused(make_project, make_ctx):
    ctx = ctx_of(make_project, make_ctx, '[unit.x]\ncopy = "conscript_squad_mp"\nlook = "conscript_ppsh-41_sub_machine_gun_mp"\n')
    assert any("look works on a weapon copy" in str(e) for e in ctx.errors)


def test_gun_copy_files(make_project, make_ctx, fs):
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=NEAR, fx=FLASH))
    assert not ctx.errors
    for g in ("art_high", "art_low"):
        s = {x.key: x.path for x in gunmodel.slots(ctx.data[g][NEW_RGO])}
        assert s["aud_act_mosin_nagant_rifle_fire[0]"] == r"weapons\vehicle_weapons\katyusha\katyusha_rocket_fire"
        assert s["fx_rifle_mosin_nagant_fire[0]"] == r"fx_explosion\75mm_dirt_explosion_combo_00"
    for ext in (".mua", ".muax", ".rpb", ".sua"):
        assert r"art\armies\soviet\weapons\my_gun\my_gun" + ext in ctx.data["common"]
    assert r"art\armies\soviet\weapons\my_gun\my_gun.rgm" in ctx.data["art_high"]


def test_gun_abp_chain(make_project, make_ctx):
    from coh2mod import paths
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=NEAR, fx=""))
    anim = paths.resolve(soldier(ctx), "entity_blueprint_ext.animator").value
    assert anim.lower() == r"armies\soviet\soldiers\conscript\my_gun_conscript_newrifle"
    top = ctx.data["common"][rf"art\{anim}.abp"]
    assert "..\\..\\my_gun_sovietcommongear.abp" in abp.entries(top)
    gear = abp.entries(ctx.data["common"][r"art\armies\soviet\my_gun_sovietcommongear.abp"])
    assert "weapons\\my_gun\\my_gun" in gear and "weapons\\rifle_mosin_nagant\\rifle_mosin_nagant" not in gear


def test_own_wav_event(make_project, make_ctx, fs):
    beep = wav_bytes(tone(0.4, freq=880))
    far = '"aud_act_mosin_nagant_rifle_fire[1]" = "sounds/far.wav"'
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=far, fx=""),
                 files={"sounds/far.wav": beep})
    assert not ctx.errors
    wave = r"mods\testmod\my_gun\aud_act_mosin_nagant_rifle_fire_1"
    assert rf"sound\wav\{wave}.smf" in ctx.data["sound_high"] and rf"sound\wav\{wave}.smf" in ctx.data["sound_low"]
    ev = ctx.data["common"][r"sound\mods\testmod\my_gun_aud_act_mosin_nagant_rifle_fire_1.bsc"]
    assert soundevent.waves(ev, lambda t: t == wave) == [wave] * len(
        soundevent.waves(fs.read_group("data", r"sound\weapons\mosin_nagant_9130\mosin_nagant_9130_fire_dist.bsc"),
                         lambda t: fs.has("sound_high", f"sound\\wav\\{t}.smf")))
    s = {x.key: x.path for x in gunmodel.slots(ctx.data["art_high"][NEW_RGO])}
    assert s["aud_act_mosin_nagant_rifle_fire[1]"] == r"mods\testmod\my_gun_aud_act_mosin_nagant_rifle_fire_1"


def test_bare_slot_with_two_entries_refused(make_project, make_ctx):
    # Review Focus 1
    bad = '"aud_act_mosin_nagant_rifle_fire" = "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire"'
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=bad, fx=""))
    assert any("aud_act_mosin_nagant_rifle_fire[0]" in str(e) and "[1]" in str(e) for e in ctx.errors)


@pytest.mark.parametrize("sounds,fx,msg", [
    ('"aud_act_mosin_nagant_rifle_fire[0]" = "weapons/nope/nope"', "", "no sound event"),
    ("", '"fx_rifle_mosin_nagant_fire[0]" = "fx_weapons/nope"', "no effect"),
    ('"shell_eject[0]" = "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire"', "", "is an effect slot"),
])
def test_bad_values_refused(make_project, make_ctx, sounds, fx, msg):
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=sounds, fx=fx))
    assert any(msg in str(e) for e in ctx.errors)


def test_unit_must_be_new(make_project, make_ctx):
    t = GUN.format(sounds=NEAR, fx="").replace('unit = "my_cons"', 'unit = "conscript_squad_mp"')
    ctx = ctx_of(make_project, make_ctx, t)
    assert any("not a new unit of this project" in str(e) for e in ctx.errors)


def test_unknown_gun_model(make_project, make_ctx):
    t = UNIT.format(look="") + GUN.format(sounds=NEAR, fx="").replace('"rifle_mosin_nagant"', '"rifle_mosin_nagan"')
    ctx = ctx_of(make_project, make_ctx, t)
    assert any("no stock gun model 'rifle_mosin_nagan'" in str(e) and "rifle_mosin_nagant" in str(e)
               for e in ctx.errors)


def test_two_guns_same_unit_and_model_refused(make_project, make_ctx):
    t = UNIT.format(look="") + GUN.format(sounds=NEAR, fx="") + GUN.format(sounds="", fx=FLASH).replace("my_gun", "my_gun2")
    ctx = ctx_of(make_project, make_ctx, t)
    assert any("two gun copies of rifle_mosin_nagant for my_cons" in str(e) for e in ctx.errors)


def test_gun_on_unit_with_own_art(make_project, make_ctx):
    # Review Focus 3: the gun line goes into the own-art .abp chain; one soldier .abp
    from coh2mod import paths
    t = UNIT.format(look="").replace('[unit.my_cons.soldier]\nkey = "my_cons_soldier_mp"',
        '[unit.my_cons.soldier]\nkey = "my_cons_soldier_mp"\n'
        'model = { copy = "armies/soviet/soldiers/conscript/conscript_newrifle", name = "my_cons_art" }')
    ctx = ctx_of(make_project, make_ctx, t + GUN.format(sounds=NEAR, fx=""))
    assert not ctx.errors, ctx.errors
    anim = paths.resolve(soldier(ctx), "entity_blueprint_ext.animator").value
    assert anim.lower().endswith(r"\my_cons_art\my_cons_art")
    abps = [k for k in ctx.data["common"] if k.lower().endswith("newrifle.abp") or k.lower().endswith("my_cons_art.abp")]
    assert abps == [rf"art\{anim}.abp"] or [a.lower() for a in abps] == [rf"art\{anim}.abp".lower()]


def test_full_build_to_temp(make_project, game, tmp_path):
    beep = wav_bytes(tone(0.4, freq=880))
    far = '"aud_act_mosin_nagant_rifle_fire[1]" = "sounds/far.wav"'
    d = make_project(UNIT.format(look='look = "conscript_ppsh-41_sub_machine_gun_mp"')
                     + GUN.format(sounds=NEAR + ", " + far, fx=FLASH), files={"sounds/far.wav": beep})
    res = build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert any("gun my_gun" in line for line in res.report)


def _roles(root):
    from coh2mod import paths
    return [e.value for p, e in paths.leaves(root)
            if p.startswith("action_apply_ext.actions") and p.endswith(".state_machine_name")]


def test_look_of_other_kind_drops_rifleman_role(make_project, make_ctx):
    # in-game gate round 2 (2026-10-07): a PPSh look on a conscript needs RoleVariation=Rifleman01 gone
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look='look = "conscript_ppsh-41_sub_machine_gun_mp"'))
    assert not ctx.errors
    assert "RoleVariation" not in _roles(soldier(ctx))
    assert any("my_cons_soldier_mp" in line and "RoleVariation" in line for line in ctx.report)


def test_no_look_keeps_rifleman_role(make_project, make_ctx):
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look=""))
    assert _roles(soldier(ctx)) == ["RoleVariation"]


def test_gear_list_that_cannot_be_rewritten_is_a_build_error(make_project, make_ctx, monkeypatch):
    # adversarial review 2026-10-07: abp.replace_entry raises ValueError (line twice); must not crash the build
    def twice(text, old, new):
        raise ValueError(f"{old} is in the model list 2 times")
    monkeypatch.setattr(guns.abp, "replace_entry", twice)
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=NEAR, fx=""))
    assert any("[gun.my_gun]" in str(e) and "model list 2 times" in str(e) for e in ctx.errors)


def test_look_without_gun_name_refused(make_project, make_ctx):
    # v3 final minor: 152mm_m-30_mp has an empty visibility_name (measured 2026-10-07, build 4.0.24336.0);
    # b"" is in every gun model, so the gear check passed it
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look='look = "152mm_m-30_mp"'))
    (e,) = ctx.errors
    assert "152mm_m-30_mp" in str(e) and "no gun model" in str(e)
