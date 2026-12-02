"""Editor v2 calls against the real game files (spec sections 4-6). Builds go to tmp folders only."""
import tomllib

import pytest

from coh2mod import build as buildmod
from coh2mod.editor import recipe_stats
from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import _slot, ed  # noqa: F401  (fixture)

RIFLE = "mosin_nagant_rifle_conscript_mp"
LINK = "combat_ext.hardpoints[0].weapon_table[0].weapon"


def _data(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def _build_ok(ed, tmp_path):
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert res.files > 0
    return res


def _new(ed, squad="conscript_squad_mp", key="wp_cons_mp"):
    return ed.new_unit(squad, key, "", "hq_mp", _slot(ed, "hq_mp"))


def test_stock_unit_weapons_read_only(ed):
    w = ed.weapons("conscript_squad_mp")
    assert w["readonly"] is True and [g["weapon"] for g in w["weapons"]] == [
        RIFLE, "conscript_ppsh-41_sub_machine_gun_mp", "conscipt_ptrs_41_mp"]
    with pytest.raises(RecipeError, match="make a new unit"):
        ed.save_weapon("conscript_squad_mp", RIFLE, {"weapon_bag.damage.max": "99"}, {})


def test_first_save_makes_copy_and_link_then_builds(ed, tmp_path):
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    assert w["copy"] is None and w["readonly"] is False and w["part"]["fields"][0]["common"]
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    assert w["copy"] == "wp_cons_mp_" + RIFLE
    d = _data(w["part"]["file"])
    assert d["weapon"][w["copy"]]["copy"] == RIFLE
    assert d["weapon"][w["copy"]]["set"]["weapon_bag.damage.max"] == 120
    assert d["unit"]["wp_cons_mp"]["soldier"]["set"][LINK] == w["copy"]
    res = _build_ok(ed, tmp_path)
    assert any("weapon_bag.damage.max: 12.0 -> 120.0" in line for line in res.report)


def test_second_save_edits_copy_only_and_stock_value_removes_line(ed):
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.min": "100"}, w["etags"])
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "12"}, w["etags"])   # stock value
    s = _data(w["part"]["file"])["weapon"][w["copy"]]["set"]
    assert s == {"weapon_bag.damage.min": 100}
    assert ed.weapon("wp_cons_mp", RIFLE)["copy"] == w["copy"]          # all-stock keeps the copy (spec 5)


def test_nothing_changed_makes_no_copy(ed):
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "12"}, w["etags"])
    assert w["copy"] is None and "weapon" not in _data(w["part"]["file"])


def test_back_to_stock_removes_copy_and_links(ed, tmp_path):
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    w = ed.weapon_to_stock("wp_cons_mp", RIFLE, w["etags"])
    d = _data(w["part"]["file"])
    assert w["copy"] is None and "weapon" not in d
    assert LINK not in d["unit"]["wp_cons_mp"]["soldier"].get("set", {})
    _build_ok(ed, tmp_path)


def test_vehicle_three_slots(ed, tmp_path):
    _new(ed, "t_34_76_squad_mp", "wp_t34_mp")
    gs = ed.weapons("wp_t34_mp")["weapons"]
    assert [g["weapon"] for g in gs] == ["t34_76mm_mp", "t34_76_85_coaxial_vehicle_turret_mp",
                                         "t34_76_85_coaxial_vehicle_hull_mp"]
    w = ed.weapon("wp_t34_mp", "t34_76mm_mp")
    w = ed.save_weapon("wp_t34_mp", "t34_76mm_mp", {"weapon_bag.damage.max": "200"}, w["etags"])
    assert w["copy"] == "wp_t34_mp_t34_76mm_mp"
    _build_ok(ed, tmp_path)


def test_same_weapon_two_slots_one_copy(ed, tmp_path):
    squad = next(r["squad"] for r in ed.rows if r.get("entity") == "dodge_wc51_50cal_mp")
    _new(ed, squad, "wp_dodge_mp")
    g = next(g for g in ed.weapons("wp_dodge_mp")["weapons"] if len(g["slots"]) >= 2)
    w = ed.weapon("wp_dodge_mp", g["weapon"])
    w = ed.save_weapon("wp_dodge_mp", g["weapon"], {"weapon_bag.damage.max": "77"}, w["etags"])
    ent = ed.unit("wp_dodge_mp")["entity"]
    links = [v for v in ed._raw(ent["file"], ent["table"])["set"].values()]
    assert links.count(w["copy"]) == len(g["slots"])
    _build_ok(ed, tmp_path)


def test_copy_key_taken_refused(ed):
    # Review Focus 1
    _new(ed)
    path = ed.unit("wp_cons_mp")["squad"]["file"]
    with open(path, "a", encoding="utf-8") as f:
        f.write(f'\n[unit.wp_cons_mp_{RIFLE}]\ncopy = "conscript_squad_mp"\n')
    w = ed.weapon("wp_cons_mp", RIFLE)
    before = open(path, encoding="utf-8").read()
    with pytest.raises(RecipeError, match=f"'wp_cons_mp_{RIFLE}' is already used"):
        ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    assert open(path, encoding="utf-8").read() == before


def test_weapon_save_stale_etag_refused(ed):
    # Review Focus 2
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    path = w["part"]["file"]
    with open(path, "a", encoding="utf-8") as f:
        f.write("# hand edit\n")
    before = open(path, encoding="utf-8").read()
    with pytest.raises(RecipeError, match="changed on disk"):
        ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    assert open(path, encoding="utf-8").read() == before


def test_failed_link_restores_file(ed, monkeypatch):
    # Review Focus 3
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    path = w["part"]["file"]
    before = open(path, "rb").read()
    real, calls = recipe_stats.save, []

    def second_fails(*a, **k):
        calls.append(a[1])
        if len(calls) == 2:
            raise RecipeError("link write failed")
        return real(*a, **k)
    monkeypatch.setattr(recipe_stats, "save", second_fails)
    with pytest.raises(RecipeError, match="link write failed"):
        ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    assert open(path, "rb").read() == before


def test_shared_copy_back_to_stock_refused(ed):
    # Review Focus 5: a hand-written copy linked by two units must not be deleted from one of them
    _new(ed)
    _new(ed, key="wp_cons2_mp")
    path = ed.unit("wp_cons_mp")["squad"]["file"]
    with open(path, "a", encoding="utf-8") as f:
        f.write(f'\n[weapon.shared_rifle_mp]\ncopy = "{RIFLE}"\n')
    for key in ("wp_cons_mp", "wp_cons2_mp"):
        p = ed.unit(key)["entity"]
        recipe_stats.save(p["file"], p["table"], sets={LINK: "shared_rifle_mp"})
    w = ed.weapon("wp_cons_mp", RIFLE)
    assert w["copy"] == "shared_rifle_mp"
    with pytest.raises(RecipeError, match="wp_cons2_mp"):
        ed.weapon_to_stock("wp_cons_mp", RIFLE, w["etags"])


def test_copy_used_by_another_weapon_back_to_stock_refused(ed):
    # a [weapon] that copies this unit's copy would lose its source: refuse, name it
    _new(ed)
    w = ed.weapon("wp_cons_mp", RIFLE)
    w = ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    with open(w["part"]["file"], "a", encoding="utf-8") as f:
        f.write(f'\n[weapon.my_other_rifle_mp]\ncopy = "{w["copy"]}"\n')
    w = ed.weapon("wp_cons_mp", RIFLE)
    before = open(w["part"]["file"], "rb").read()
    with pytest.raises(RecipeError, match="my_other_rifle_mp"):
        ed.weapon_to_stock("wp_cons_mp", RIFLE, w["etags"])
    assert open(w["part"]["file"], "rb").read() == before


def test_unknown_weapon_refused(ed):
    _new(ed)
    with pytest.raises(RecipeError, match="no weapon slot"):
        ed.weapon("wp_cons_mp", "t34_76mm_mp")


def test_weapon_name_with_space_gets_a_copy(ed, tmp_path):
    # final review #1, reproduced: penal battalion's SMG is "shock troops_ppsh-41_sub_machine_gun_mp"
    _new(ed, "penal_battalion_mp", "wp_pen_mp")
    g = next(g for g in ed.weapons("wp_pen_mp")["weapons"] if " " in g["weapon"])
    w = ed.weapon("wp_pen_mp", g["weapon"])
    w = ed.save_weapon("wp_pen_mp", g["weapon"], {"weapon_bag.damage.max": "77"}, w["etags"])
    assert w["copy"] and " " not in w["copy"]
    res = _build_ok(ed, tmp_path)
    assert any(f"-> '{w['copy']}'" in line for line in res.report)


def test_shared_copy_is_read_only(ed):
    # final review #6: editing a hand-written copy that another unit links would change that unit too
    _new(ed)
    _new(ed, key="wp_cons2_mp")
    path = ed.unit("wp_cons_mp")["squad"]["file"]
    with open(path, "a", encoding="utf-8") as f:
        f.write(f'\n[weapon.shared_rifle_mp]\ncopy = "{RIFLE}"\n')
    for key in ("wp_cons_mp", "wp_cons2_mp"):
        p = ed.unit(key)["entity"]
        recipe_stats.save(p["file"], p["table"], sets={LINK: "shared_rifle_mp"})
    w = ed.weapon("wp_cons_mp", RIFLE)
    assert w["readonly"] is True and w["shared_with"] == ["wp_cons2_mp_soldier"]
    before = open(path, "rb").read()
    with pytest.raises(RecipeError, match="wp_cons2_mp_soldier"):
        ed.save_weapon("wp_cons_mp", RIFLE, {"weapon_bag.damage.max": "120"}, w["etags"])
    assert open(path, "rb").read() == before
