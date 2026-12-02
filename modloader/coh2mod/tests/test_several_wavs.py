"""Step 7 (2026-10-23): several own WAVs for one gun sound slot. A stock shot event is layers (Normal) of random
picks (Random / RandomPlaylist / PersistentRandomPlaylist); the Mosin fire event = a 5-wave bolt layer + a 7-wave shot
layer (probe_gun_sound_events.py). The WAVs fill each random layer in turn; one WAV stays byte-identical to v3."""
import pytest

from coh2mod import gunmodel, project, recipe_edit, soundevent
from coh2mod.errors import BuildFailed
from test_audio_codec import wav_bytes, tone
from test_guns import UNIT, GUN, NEW_RGO, ctx_of

FIRE = r"sound\weapons\mosin_nagant_9130\mosin_nagant_9130_fire.bsc"
BOYS = r"sound\weapons\british\uk_boys_at_rifle\boys_at_fire.bsc"


@pytest.fixture(scope="module")
def is_wave(fs):
    return lambda s: fs.has("sound_high", f"sound\\wav\\{s}.smf")


def test_layers_of_mosin_fire(fs, is_wave):
    got = [(t, len(w)) for t, w in soundevent.layers(fs.read_group("data", FIRE), is_wave)]
    assert got == [("Random", 5), ("Random", 7)]


def test_layers_of_boys_fire(fs, is_wave):
    # a one-wave Normal leaf (the bolt) between random layers
    got = [(t, len(w)) for t, w in soundevent.layers(fs.read_group("data", BOYS), is_wave)]
    assert got == [("PersistentRandomPlaylist", 4), ("PersistentRandomPlaylist", 4), ("Normal", 1),
                   ("PersistentRandomPlaylist", 10)]


def test_one_name_same_as_before(fs, is_wave):
    bsc = fs.read_group("data", FIRE)
    assert soundevent.replace_waves(bsc, is_wave, ["mods\\x\\a"]) == soundevent.replace_waves(bsc, is_wave, "mods\\x\\a")


def test_names_fill_each_random_layer(fs, is_wave):
    names = ["mods\\x\\a", "mods\\x\\b", "mods\\x\\c"]
    new = soundevent.replace_waves(fs.read_group("data", FIRE), is_wave, names)
    assert soundevent.waves(new, lambda t: t in names) == ["mods\\x\\a", "mods\\x\\b", "mods\\x\\c", "mods\\x\\a",
                                                           "mods\\x\\b",
                                                           "mods\\x\\a", "mods\\x\\b", "mods\\x\\c", "mods\\x\\a",
                                                           "mods\\x\\b", "mods\\x\\c", "mods\\x\\a"]
    keep = [t for _, t in soundevent.strings(fs.read_group("data", FIRE)) if not is_wave(t)]
    assert [t for _, t in soundevent.strings(new) if t not in names] == keep


def test_non_random_layer_gets_first_name(fs, is_wave):
    names = ["mods\\x\\a", "mods\\x\\b"]
    new = soundevent.replace_waves(fs.read_group("data", BOYS), is_wave, names)
    got = [w for _, w in soundevent.layers(new, lambda t: t in names)]
    assert got[2] == ["mods\\x\\a"]
    assert got[3] == ["mods\\x\\a", "mods\\x\\b"] * 5


def test_recipe_list_of_wavs(make_project):
    files = {f"sounds/s{n}.wav": wav_bytes(tone(0.2, freq=300 + 200 * n)) for n in range(3)}
    near = '"aud_act_mosin_nagant_rifle_fire[0]" = ["sounds/s0.wav", "sounds/s1.wav", "sounds/s2.wav"]'
    d = make_project(UNIT.format(look="") + GUN.format(sounds=near, fx=""), files=files)
    g = project.load(d).guns[0]
    v = g.sounds["aud_act_mosin_nagant_rifle_fire[0]"]
    assert isinstance(v, list) and [p.replace("\\", "/").rsplit("/", 1)[1] for p in v] == ["s0.wav", "s1.wav", "s2.wav"]


@pytest.mark.parametrize("value, msg", [
    ("[]", "at least one WAV"),
    ('["sounds/s0.wav", "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire"]', "a list holds WAVs only"),
    ('["sounds/nope.wav"]', "file not found"),
])
def test_recipe_bad_lists(make_project, value, msg):
    files = {"sounds/s0.wav": wav_bytes(tone(0.2))}
    near = f'"aud_act_mosin_nagant_rifle_fire[0]" = {value}'
    d = make_project(UNIT.format(look="") + GUN.format(sounds=near, fx=""), files=files)
    with pytest.raises(BuildFailed) as e:
        project.load(d)
    assert msg in " | ".join(str(x) for x in e.value.errors)


def test_build_several_wavs(make_project, make_ctx, fs):
    files = {f"sounds/s{n}.wav": wav_bytes(tone(0.2, freq=300 + 200 * n)) for n in range(3)}
    near = '"aud_act_mosin_nagant_rifle_fire[0]" = ["sounds/s0.wav", "sounds/s1.wav", "sounds/s2.wav"]'
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=near, fx=""), files=files)
    assert not ctx.errors
    base = r"mods\testmod\my_gun\aud_act_mosin_nagant_rifle_fire_0"
    waves = [f"{base}_{n:02d}" for n in (1, 2, 3)]
    for w in waves:
        assert rf"sound\wav\{w}.smf" in ctx.data["sound_high"] and rf"sound\wav\{w}.smf" in ctx.data["sound_low"]
    assert len({ctx.data["sound_high"][rf"sound\wav\{w}.smf"] for w in waves}) == 3
    ev = ctx.data["common"][r"sound\mods\testmod\my_gun_aud_act_mosin_nagant_rifle_fire_0.bsc"]
    assert [len(set(x)) for _, x in soundevent.layers(ev, lambda t: t in waves)] == [3, 3]
    s = {x.key: x.path for x in gunmodel.slots(ctx.data["art_high"][NEW_RGO])}
    assert s["aud_act_mosin_nagant_rifle_fire[0]"] == r"mods\testmod\my_gun_aud_act_mosin_nagant_rifle_fire_0"
    assert any("3 WAVs" in line for line in ctx.report)
    assert not any(line.startswith("warning") for line in ctx.report)


def test_build_more_wavs_than_variations_warns(make_project, make_ctx):
    files = {f"sounds/s{n}.wav": wav_bytes(tone(0.1, freq=300 + 50 * n)) for n in range(8)}
    lst = ", ".join(f'"sounds/s{n}.wav"' for n in range(8))
    near = f'"aud_act_mosin_nagant_rifle_fire[0]" = [{lst}]'
    ctx = ctx_of(make_project, make_ctx, UNIT.format(look="") + GUN.format(sounds=near, fx=""), files=files)
    assert not ctx.errors
    assert any(line.startswith("warning") and "s7.wav" in line and "7" in line for line in ctx.report)


def test_editor_writes_wav_list():
    assert recipe_edit.value(["sounds/a.wav", "sounds/b.wav"]) == '["sounds/a.wav", "sounds/b.wav"]'
    with pytest.raises(TypeError):
        recipe_edit.value([1, 2])

