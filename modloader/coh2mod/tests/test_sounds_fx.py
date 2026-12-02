import os

import numpy as np

from coh2mod import build, audio_codec as ac
from coh2mod.errors import BuildFailed
from coh2mod.parts import sounds, fx
from test_audio_codec import wav_bytes, tone
from test_build import sga_files

RIFLE = r"sound\wav\weapons\m9130\fire\m9130_rifle_01.smf"
KATYUSHA = r"sound\wav\weapons\katyusha\v1\katyusha_1_m.smf"
MUZZLE = r"art\fx\fx_weapons\muzzles\rifle_mosin_nagant_muzzle.bfx"
BOOM = r"art\fx\fx_explosion\75mm_dirt_explosion_combo_00.bfx"
SWAPS = '''
    [sounds]
    "weapons/m9130/fire/m9130_rifle_01" = "audio/beep.wav"
    "weapons/m9130/fire/m9130_rifle_04" = "stock:weapons/katyusha/v1/katyusha_1_m"
    [fx]
    "fx_weapons/muzzles/rifle_mosin_nagant_muzzle" = "stock:fx_explosion/75mm_dirt_explosion_combo_00"
'''


def run(make_project, make_ctx, recipes, files=None):
    proj, ctx = make_ctx(make_project(recipes, files=files))
    sounds.apply_all(proj, ctx)
    fx.apply_all(proj, ctx)
    return proj, ctx


def test_swaps_fill_the_groups(make_project, make_ctx, fs):
    beep = wav_bytes(tone(0.4, freq=880))
    _, ctx = run(make_project, make_ctx, SWAPS, {"audio/beep.wav": beep})
    assert not ctx.errors
    high, low = ctx.data["sound_high"], ctx.data["sound_low"]
    assert high[RIFLE] == ac.smf_high(beep) and low[RIFLE] == ac.smf_low(beep)
    r4 = RIFLE.replace("_01", "_04")
    assert high[r4] == fs.read_group("sound_high", KATYUSHA) and low[r4] == fs.read_group("sound_low", KATYUSHA)
    assert ctx.data["common"] == {MUZZLE: fs.read_group("data", BOOM)}


def test_unknown_targets_and_sources(make_project, make_ctx):
    _, ctx = run(make_project, make_ctx, '''
        [sounds]
        "weapons/m9130/fire/m9130_rifle_1" = "stock:weapons/katyusha/v1/katyusha_1_m"
        "weapons/m9130/fire/m9130_rifle_06" = "stock:weapons/katyusha/v1/nope"
        "weapons/m9130/fire/m9130_rifle_07" = "audio/bad.wav"
        [fx]
        "fx_weapons/muzzles/rifle_mosin_nagant_muzle" = "stock:fx_explosion/75mm_dirt_explosion_combo_00"
    ''', {"audio/bad.wav": b"not a wav"})
    errs = [str(e) for e in ctx.errors]
    assert len(errs) == 4
    assert "m9130_rifle_1" in errs[0] and "m9130_rifle_01" in errs[0] and ":3:" in errs[0]
    assert "nope" in errs[1] and ":4:" in errs[1]
    assert "WAV" in errs[2] and ":5:" in errs[2]
    assert "rifle_mosin_nagant_muzzle" in errs[3] and ":7:" in errs[3]


def test_build_packs_sound_archives(make_project, game, tmp_path):
    d = make_project(SWAPS, files={"audio/beep.wav": wav_bytes(tone(0.4, freq=880))})
    res = build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    ini = open(os.path.join(res.mod_dir, "mod.ini")).read()
    assert "[data:sound_high:01]\narchive = Archives\\SoundHigh" in ini
    assert "[data:sound_low:01]\narchive = Archives\\SoundLow" in ini
    assert "[data:common:01]\narchive = Archives\\Data" in ini
    arch = os.path.join(res.mod_dir, "Archives")
    assert RIFLE.lower() in sga_files(os.path.join(arch, "SoundHigh.sga"))
    assert RIFLE.lower() in sga_files(os.path.join(arch, "SoundLow.sga"))
    assert sga_files(os.path.join(arch, "Data.sga")) == {MUZZLE.lower()}
    assert any("sounds: 2" in line for line in res.report) and any("fx: 1" in line for line in res.report)
    # a rebuild over it is allowed (the new archive names count as coh2mod's)
    build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)


def test_bad_swap_stops_build(make_project, game, tmp_path):
    d = make_project('[fx]\n"nope/nope" = "stock:fx_explosion/75mm_dirt_explosion_combo_00"\n')
    try:
        build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    except BuildFailed as e:
        assert "nope" in str(e.errors[0])
    else:
        raise AssertionError("build should fail")
    assert not os.path.exists(tmp_path / "mods" / "testmod")
