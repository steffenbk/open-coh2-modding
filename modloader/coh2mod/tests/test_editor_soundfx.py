"""Editor v3 calls (spec 4, 5) against the real game files. Builds go to tmp folders only."""
import pytest

from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import _free, ed  # noqa: F401  (fixture)

W = "mosin_nagant_rifle_conscript_mp"


@pytest.fixture
def ed_unit(ed):  # noqa: F811
    """A new unit my_cons whose rifle already has an own copy (v2 save_weapon)."""
    ed.new_unit("conscript_squad_mp", "my_cons", "", "hq_mp", _free(ed))
    w = ed.weapon("my_cons", W)
    ed.save_weapon("my_cons", W, {"weapon_bag.damage.max": "120"}, w["etags"])
    return ed, "my_cons"


def test_sound_look_lists_slots(ed_unit):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    assert not s["readonly"] and s["look"] is None and s["gun"] is None
    assert [x["label"] for x in s["slots"]][:2] == ["shot", "far shot"]
    options = [o["weapon"] for o in s["look_options"]]
    assert "conscript_ppsh-41_sub_machine_gun_mp" in options
    assert "pioneer_mp40_smg_mp" not in options          # its gun is not in the conscript gear (build refuses it)


def test_save_look_then_build(ed_unit, tmp_path):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    s = ed.save_look(key, W, "conscript_ppsh-41_sub_machine_gun_mp", s["etags"])
    assert s["look"] == "conscript_ppsh-41_sub_machine_gun_mp"
    ed.build(out_root=str(tmp_path / "mods"))


def test_pick_makes_gun_table_then_build(ed_unit, tmp_path):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, "aud_act_mosin_nagant_rifle_fire[0]", "weapons/vehicle_weapons/katyusha/katyusha_rocket_fire",
                s["etags"])
    assert s["gun"]["stock"].lower().endswith("rifle_mosin_nagant")
    assert s["slots"][0]["pick"] == r"weapons\vehicle_weapons\katyusha\katyusha_rocket_fire"
    ed.build(out_root=str(tmp_path / "mods"))


def test_last_slot_back_to_stock_drops_table(ed_unit):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    assert s["gun"] is not None
    s = ed.pick(key, W, "shell_eject[0]", None, s["etags"])
    assert s["gun"] is None


def test_look_change_with_slots_needs_drop_gun(ed_unit):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    with pytest.raises(RecipeError, match="belong to the old gun"):
        ed.save_look(key, W, "conscript_ppsh-41_sub_machine_gun_mp", s["etags"])
    s = ed.save_look(key, W, "conscript_ppsh-41_sub_machine_gun_mp", s["etags"], drop_gun=True)
    assert s["gun"] is None and s["look"] == "conscript_ppsh-41_sub_machine_gun_mp"


def test_stock_unit_refused(ed):  # noqa: F811
    with pytest.raises(RecipeError, match="make a new unit to change its sound and look"):
        ed.pick("conscript_squad_mp", W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", {})


def test_pick_stale_etag_refused(ed_unit):
    # Review Focus 5
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    f = next(iter(s["etags"]))
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("\n# hand edit\n")
    with pytest.raises(RecipeError, match="changed on disk"):
        ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])


def test_wav_outside_sounds_folder_refused(ed_unit):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    with pytest.raises(RecipeError, match="sounds folder"):
        ed.pick(key, W, "aud_act_mosin_nagant_rifle_fire[1]", "../outside.wav", s["etags"])


def test_browse_and_audio(ed):  # noqa: F811
    rows = ed.browse("sound", "mosin fire", "")["rows"]
    assert r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire" in [r["path"] for r in rows]
    data, ctype = ed.sound_audio(r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire")
    # SoundHigh formats measured 2026-10-07: 0 = RIFF WAV, 2 = MP3 frames (FF FB)
    assert (ctype, data[:4]) == ("audio/wav", b"RIFF") or (ctype, data[:2]) == ("audio/mpeg", b"\xff\xfb")


def test_labels_follow_the_sound_not_the_entry_number():
    # browser test 2026-10-07: on the PPSh gun entry [1] is a shell-casing sound, the far sound is entry [2]
    from coh2mod.editor import soundfx
    S = "\\"
    slots = [{"key": "audio_act_ppsh_41_fire[0]", "kind": "sound", "path": S.join(["weapons", "ppsh_41", "ppsh_41_fire"])},
             {"key": "audio_act_ppsh_41_fire[1]", "kind": "sound",
              "path": S.join(["weapons", "m1a1thompson", "m1a1thompson_shellcasing"])},
             {"key": "audio_act_ppsh_41_fire[2]", "kind": "sound", "path": S.join(["weapons", "ppsh_41", "ppsh_41_distant"])},
             {"key": "audio_act_ppsh_41_ring_out[0]", "kind": "sound",
              "path": S.join(["weapons", "ppsh_41", "ppsh_41_ring_out"])},
             {"key": "fx_a[0]", "kind": "fx", "path": S.join(["fx_weapons", "muzzles", "smg_generic_sidemuzzle"])},
             {"key": "fx_a[1]", "kind": "fx", "path": S.join(["fx_weapons", "muzzles", "smg_generic_muzzle"])}]
    assert [s["label"] for s in soundfx.labelled(slots)] == [
        "shot", "audio_act_ppsh_41_fire[1]", "far shot", "audio_act_ppsh_41_ring_out[0]", "muzzle flash", "muzzle flash 2"]


@pytest.mark.parametrize("slot,value,msg", [
    ("aud_act_mosin_nagant_rifle_fire[0]", "weapons/nope/nope", "no sound event"),
    ("shell_eject[0]", "fx_weapons/nope", "no effect"),
])
def test_pick_unknown_stock_path_refused(ed_unit, slot, value, msg):
    # adversarial review 2026-10-07: refuse at pick, not at the next build
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    with pytest.raises(RecipeError, match=msg):
        ed.pick(key, W, slot, value, s["etags"])
    assert ed.sound_look(key, W)["etags"] == s["etags"]


def test_gun_to_stock_and_look_back_to_stock(ed_unit):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    s = ed.gun_to_stock(key, W, s["etags"])
    assert s["gun"] is None
    s = ed.save_look(key, W, "conscript_ppsh-41_sub_machine_gun_mp", s["etags"])
    s = ed.save_look(key, W, None, s["etags"])
    assert s["look"] is None and s["slots"][0]["label"] == "shot"


def test_look_with_same_gun_keeps_picks(ed_unit):
    # v3 final minor: a look that shows the same gun model needs no drop_gun and keeps the picks
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    same = [o for o in s["look_options"] if o["same_gun"] and o["weapon"] != W]
    assert same, s["look_options"]
    assert not next(o for o in s["look_options"] if o["weapon"] == "conscript_ppsh-41_sub_machine_gun_mp")["same_gun"]
    s = ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    s = ed.save_look(key, W, same[0]["weapon"], s["etags"])
    assert s["look"] == same[0]["weapon"] and s["gun"] is not None
    assert s["slots"][[x["key"] for x in s["slots"]].index("shell_eject[0]")]["pick"]


def test_missing_etag_refused(ed_unit):
    # v3 final minor: a request without the file version must not skip the changed-on-disk check
    ed, key = ed_unit
    with pytest.raises(RecipeError, match="reload"):
        ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", {})
    with pytest.raises(RecipeError, match="reload"):
        ed.save_look(key, W, "conscript_ppsh-41_sub_machine_gun_mp", {})
    with pytest.raises(RecipeError, match="reload"):
        ed.save_weapon(key, W, {"weapon_bag.damage.max": "130"}, {})
    with pytest.raises(RecipeError, match="reload"):
        ed.save(key, "squad", {}, None)
