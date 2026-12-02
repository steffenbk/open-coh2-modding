"""Step 7 (2026-10-23): the editor lists the project's WAVs and puts several into one sound slot."""
import os

import pytest

from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import ed  # noqa: F401  (fixture)
from coh2mod.tests.test_editor_soundfx import W, ed_unit  # noqa: F401  (fixture)
from test_audio_codec import wav_bytes, tone

SHOT = "aud_act_mosin_nagant_rifle_fire[0]"


def _wavs(ed, names):  # noqa: F811
    folder = os.path.join(ed.project_dir, "sounds")
    os.makedirs(os.path.join(folder, "sub"), exist_ok=True)
    for i, n in enumerate(names):
        with open(os.path.join(folder, n), "wb") as f:
            f.write(wav_bytes(tone(0.1, freq=300 + 100 * i)))


def test_project_wavs_listed(ed_unit):  # noqa: F811
    ed, _ = ed_unit
    assert ed.wavs() == []
    _wavs(ed, ["b.wav", "a.WAV", "sub/c.wav"])
    with open(os.path.join(ed.project_dir, "sounds", "notes.txt"), "w") as f:
        f.write("x")
    assert ed.wavs() == ["sounds/a.WAV", "sounds/b.wav", "sounds/sub/c.wav"]


def test_pick_several_wavs_then_build(ed_unit, tmp_path):  # noqa: F811
    ed, key = ed_unit
    _wavs(ed, ["a.wav", "b.wav", "c.wav"])
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, SHOT, ["sounds/a.wav", "sounds/b.wav", "sounds/c.wav"], s["etags"])
    row = s["slots"][0]
    assert row["own_wav"] and [os.path.basename(p) for p in row["pick"]] == ["a.wav", "b.wav", "c.wav"]
    with open(_gun_file(ed, s), encoding="utf-8") as f:
        assert f'"{SHOT}" = ["sounds/a.wav", "sounds/b.wav", "sounds/c.wav"]' in f.read()
    ed.build(out_root=str(tmp_path / "mods"))


def _gun_file(ed, s):
    return next(g.file for g in ed._proj().guns if g.key == s["gun"]["key"])


def test_pick_one_wav_in_a_list_is_plain(ed_unit):  # noqa: F811
    ed, key = ed_unit
    _wavs(ed, ["a.wav"])
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, SHOT, ["sounds/a.wav"], s["etags"])
    pick = s["slots"][0]["pick"]
    assert isinstance(pick, str) and os.path.basename(pick) == "a.wav" and s["slots"][0]["own_wav"]


@pytest.mark.parametrize("value, msg", [
    ([], "pick at least one WAV"),
    (["sounds/a.wav", "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire"], "a list holds WAVs only"),
    (["sounds/a.wav", "sounds/a.wav"], "twice"),
    (["../outside.wav"], "sounds folder"),
])
def test_bad_lists_refused(ed_unit, value, msg):  # noqa: F811
    ed, key = ed_unit
    _wavs(ed, ["a.wav"])
    s = ed.sound_look(key, W)
    with pytest.raises(RecipeError, match=msg):
        ed.pick(key, W, SHOT, value, s["etags"])
    assert ed.sound_look(key, W)["gun"] is None


def test_wav_list_into_effect_slot_refused(ed_unit):  # noqa: F811
    ed, key = ed_unit
    _wavs(ed, ["a.wav", "b.wav"])
    s = ed.sound_look(key, W)
    with pytest.raises(RecipeError, match="sound slot"):
        ed.pick(key, W, "shell_eject[0]", ["sounds/a.wav", "sounds/b.wav"], s["etags"])
