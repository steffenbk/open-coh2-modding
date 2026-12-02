"""v5 editor Repaint (spec 5) against the real game files. Builds go to tmp folders only."""
import os

import numpy as np
import pytest
from PIL import Image

from coh2mod.editor import effects
from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import _free, ed, _data  # noqa: F401  (fixture)

W = "mosin_nagant_rifle_conscript_mp"
SLOT = "fx_rifle_mosin_nagant_fire[0]"
KEY = "my_cons_fx_rifle_mosin_nagant_fire_0"


@pytest.fixture
def ed_unit(ed):  # noqa: F811
    ed.new_unit("conscript_squad_mp", "my_cons", "", "hq_mp", _free(ed))
    w = ed.weapon("my_cons", W)
    ed.save_weapon("my_cons", W, {"weapon_bag.damage.max": "120"}, w["etags"])
    return ed, "my_cons"


def _row(s, slot=SLOT):
    return next(x for x in s["slots"] if x["key"] == slot)


def test_effect_key():
    assert effects.effect_key("my_cons", "fx_rifle_mosin_nagant_fire[0]") == KEY
    assert effects.free_key("a", {"a", "a_2"}) == "a_3"


def test_repaint_writes_tables_and_pngs(ed_unit, tmp_path):
    ed, key = ed_unit
    s = ed.sound_look(key, W)
    assert _row(s)["repaint"]["ok"] and _row(s)["effect"] is None
    s = ed.repaint(key, W, SLOT, s["etags"])
    eff = _row(s)["effect"]
    assert eff["key"] == KEY and eff["copy"].endswith("rifle_mosin_nagant_muzzle")
    names = [t["name"] for t in eff["textures"]]
    assert "mosin_nagant_muzzle" in names and not any(t["painted"] for t in eff["textures"])
    for t in eff["textures"]:
        assert os.path.isfile(os.path.join(ed.project_dir, t["png"]))
    ed.build(out_root=str(tmp_path / "mods"))          # unpainted: builds, stock textures


def test_painted_shows_after_edit(ed_unit, tmp_path):
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    t = next(t for t in _row(s)["effect"]["textures"] if t["name"] == "mosin_nagant_muzzle")
    p = os.path.join(ed.project_dir, t["png"])
    a = np.asarray(Image.open(p).convert("RGBA")).copy()
    a[..., 1:3] //= 4
    Image.fromarray(a, "RGBA").save(p)
    s = ed.sound_look(key, W)
    assert next(t for t in _row(s)["effect"]["textures"] if t["name"] == "mosin_nagant_muzzle")["painted"]
    res = ed.build(out_root=str(tmp_path / "mods"))
    assert any("1 painted" in m["msg"] for m in res["messages"])      # Editor.build returns {"messages": [...]}


def test_back_to_stock_drops_table_keeps_pngs(ed_unit):
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    png = os.path.join(ed.project_dir, _row(s)["effect"]["textures"][0]["png"])
    s = ed.pick(key, W, SLOT, None, s["etags"])
    assert _row(s)["effect"] is None and os.path.isfile(png)
    assert not ed._proj().effects


def test_back_to_stock_keeps_shared_effect(ed_unit):                     # Review Focus 4
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    g = ed._gun_rec(s)
    from coh2mod.editor import recipe_stats
    recipe_stats.save(g.file, f"gun.{g.key}.fx", top={"shell_eject[0]": KEY}, expect=recipe_stats.etag(g.file))
    s = ed.sound_look(key, W)
    s = ed.pick(key, W, SLOT, None, s["etags"])
    assert [e.key for e in ed._proj().effects] == [KEY]


def test_change_on_repainted_slot_asks(ed_unit):
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    with pytest.raises(RecipeError, match="drops your repaint link"):
        ed.pick(key, W, SLOT, "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    s = ed.pick(key, W, SLOT, "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"], drop_effect=True)
    assert _row(s)["effect"] is None and not ed._proj().effects


def test_repaint_key_taken_gets_suffix(ed_unit):                         # Review Focus 5
    ed, key = ed_unit
    f = ed.unit(key)["entity"]["file"]
    with open(f, "a", encoding="utf-8", newline="\n") as h:
        h.write(f'\n[effect.{KEY}]\ncopy = "fx_weapons/muzzles/rifle_mosin_nagant_muzzle"\n')
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    assert _row(s)["effect"]["key"] == KEY + "_2"


def test_stock_unit_refused(ed):  # noqa: F811
    with pytest.raises(RecipeError, match="make a new unit"):
        ed.repaint("conscript_squad_mp", W, SLOT, {})


def test_repaint_twice_refused(ed_unit):
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    with pytest.raises(RecipeError, match="already repainted"):
        ed.repaint(key, W, SLOT, s["etags"])


def test_repaint_again_keeps_painted_png(ed_unit):                      # review W1: PNGs stay means stay
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    t = next(t for t in _row(s)["effect"]["textures"] if t["name"] == "mosin_nagant_muzzle")
    p = os.path.join(ed.project_dir, t["png"])
    a = np.asarray(Image.open(p).convert("RGBA")).copy()
    a[..., 1:3] //= 4
    Image.fromarray(a, "RGBA").save(p)
    s = ed.pick(key, W, SLOT, None, ed.sound_look(key, W)["etags"])
    s = ed.repaint(key, W, SLOT, s["etags"])
    assert _row(s)["effect"]["key"] == KEY
    assert np.array_equal(np.asarray(Image.open(p).convert("RGBA")), a)
    assert next(t for t in _row(s)["effect"]["textures"] if t["name"] == "mosin_nagant_muzzle")["painted"]


def test_bad_copy_by_hand_still_opens(ed_unit):                          # review W2: no "editor bug"
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    g = ed._gun_rec(s)
    from coh2mod.editor import recipe_stats
    recipe_stats.save(g.file, f"effect.{KEY}", top={"copy": "fx_weapons/nope"}, expect=recipe_stats.etag(g.file))
    eff = _row(ed.sound_look(key, W))["effect"]
    assert eff["key"] == KEY and eff["textures"]
    assert all(not t["can_repaint"] and "nope" in t["why"] for t in eff["textures"])


def test_gun_to_stock_drops_orphan_effect(ed_unit):
    ed, key = ed_unit
    s = ed.repaint(key, W, SLOT, ed.sound_look(key, W)["etags"])
    ed.gun_to_stock(key, W, s["etags"])
    assert not ed._proj().effects and not ed._proj().guns
