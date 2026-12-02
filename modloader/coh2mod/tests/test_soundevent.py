"""Sound event (.bsc) wave names (v3 spec 2). Measured 2026-10-07: the Mosin fire event (1716 bytes) holds 12 waves:
5 bolt waves (Weapons/M9130/Fire_mech/..., case as written in the file) then the 7 shot waves probe 2b replaced."""
import pytest

from coh2mod import soundevent

FIRE = r"sound\weapons\mosin_nagant_9130\mosin_nagant_9130_fire.bsc"
WAVES = ([rf"Weapons\M9130\Fire_mech\M9130_Rifle_mech_0{n}" for n in range(1, 6)]
         + [rf"weapons\m9130\fire\m9130_rifle_{n}" for n in ("01", "04", "06", "07", "08", "09", "10")])


@pytest.fixture(scope="module")
def bsc(fs):
    return fs.read_group("data", FIRE)


@pytest.fixture(scope="module")
def is_wave(fs):
    return lambda s: fs.has("sound_high", f"sound\\wav\\{s}.smf")


def test_waves_of_mosin_fire(bsc, is_wave):
    assert len(bsc) == 1716
    assert soundevent.waves(bsc, is_wave) == WAVES


def test_non_wave_strings_kept(bsc, is_wave):
    texts = [t for _, t in soundevent.strings(bsc)]
    assert r"weapon\classes\weapon_rifle" in texts and "<none>" in texts


def test_replace_waves_size(bsc, is_wave):
    name = r"mods\x\far_shot"
    new = soundevent.replace_waves(bsc, is_wave, name)
    assert len(new) == len(bsc) + sum(len(name) - len(w) for w in WAVES)


def test_replace_waves_longer_name(bsc, is_wave):
    # Review Focus 4: a longer name; every non-wave string keeps its text and order
    name = r"mods\testmod\my_cons_rifle_mosin_nagant\aud_act_mosin_nagant_rifle_fire_1"
    new = soundevent.replace_waves(bsc, is_wave, name)
    assert soundevent.waves(new, lambda s: s == name) == [name] * 12
    keep = [t for _, t in soundevent.strings(bsc) if not is_wave(t)]
    assert [t for _, t in soundevent.strings(new) if t != name] == keep


def test_event_without_waves_refused(is_wave):
    with pytest.raises(ValueError, match="no waves"):
        soundevent.replace_waves(b"easb\0\0\0\0\0sbhs" + b"\0" * 40, is_wave, "x")
