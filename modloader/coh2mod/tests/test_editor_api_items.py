"""Item weapons spec 3-4 against the real game files. Builds go to tmp folders only."""
import tomllib

import pytest

from coh2mod import build as buildmod
from coh2mod.errors import RecipeError
from coh2mod.parts.stats import ITEM_WEAPON
from coh2mod.tests.test_editor_api import _slot, ed  # noqa: F401  (fixture)

LMG = "grenadier_mg42lmg_mp"
PPSH = "conscript_ppsh-41_sub_machine_gun_mp"


def _data(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def _build(ed, tmp_path):
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert res.files > 0
    return res


def _new(ed, squad, key):
    return ed.new_unit(squad, key, "", "hq_mp", _slot(ed, "hq_mp"))


def _g(ed, key, weapon):
    return next(g for g in ed.weapons(key)["weapons"] if g["weapon"] == weapon)


def test_upgrade_lmg_listed(ed):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    g = _g(ed, "it_gren_mp", LMG)
    assert g["labels"] == ["upgrade grenadier_mg42_lmg_mp (item grenadier_mg42_lmg_mp)"]
    assert g["slots"] == [] and g["copy"] is None and g["linked"] is None
    w = ed.weapon("it_gren_mp", LMG)
    assert w["readonly"] is False and w["shared_with"] == [] and w["items"][0]["upgrade"] == "grenadier_mg42_lmg_mp"


def test_spawn_lmg_listed(ed):
    _new(ed, "grenadier_squad_mg42lmg_mp", "it_mg_mp")
    assert _g(ed, "it_mg_mp", LMG)["labels"] == ["at spawn (item grenadier_mg42_lmg_mp)"]


def test_conscript_lists_rifle_ppsh_ptrs(ed):
    _new(ed, "conscript_squad_mp", "it_cons_mp")
    gs = ed.weapons("it_cons_mp")["weapons"]
    assert [g["weapon"] for g in gs] == ["mosin_nagant_rifle_conscript_mp", PPSH, "conscipt_ptrs_41_mp"]
    assert gs[1]["labels"] == ["upgrade conscript_assault_package_ingame "
                               "(items ppsh41_assault_package_slot_mp, ppsh41_assault_package_mp)"]


def test_stock_unit_item_rows_read_only(ed):
    w = ed.weapons("grenadier_squad_mp")
    assert w["readonly"] is True and any(g["weapon"] == LMG for g in w["weapons"])
    with pytest.raises(RecipeError, match="make a new unit"):
        ed.save_weapon("grenadier_squad_mp", LMG, {"weapon_bag.damage.max": "9"}, {})


def test_vehicle_has_no_item_rows(ed):
    _new(ed, "t_34_76_squad_mp", "it_t34_mp")
    assert all(not g["items"] for g in ed.weapons("it_t34_mp")["weapons"])


UP = "squad_upgrade_ext.upgrades[0]"


def _first_edit(ed, key, weapon, field="weapon_bag.damage.max", value="99"):
    w = ed.weapon(key, weapon)
    return ed.save_weapon(key, weapon, {field: value}, w["etags"])


def test_grenadier_upgrade_lmg_first_edit(ed, tmp_path):
    # Review Focus 4: item and upgrade share a name; both copies, two keys
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    ik, gk = "it_gren_mp_grenadier_mg42_lmg_mp_item", "it_gren_mp_grenadier_mg42_lmg_mp_upgrade"
    assert w["copy"] == "it_gren_mp_" + LMG and w["readonly"] is False and w["shared_with"] == []
    d = _data(w["part"]["file"])
    assert d["slot_item"][ik] == {"copy": "slot_item/german/small_arms/grenadier_mg42_lmg_mp",
                                  "set": {ITEM_WEAPON: w["copy"]}}
    assert d["upgrade"][gk] == {"copy": "upgrade/german/items/grenadier_mg42_lmg_mp",
                                "set": {"upgrade_bag.actions[0].slot_item": ik,
                                        "upgrade_bag.requirements[2].slot_item": ik,
                                        # upgrade_name auto-fix (user 2026-10-09): siblings' copies
                                        "upgrade_bag.requirements[4].upgrade_name":
                                            "it_gren_mp_light_infantry_package_upgrade",
                                        "upgrade_bag.requirements[5].upgrade_name":
                                            "it_gren_mp_grenadier_veteran_squad_leader_mp_upgrade"}}
    assert d["unit"]["it_gren_mp"]["set"][UP] == gk
    res = _build(ed, tmp_path)
    assert any(f"{UP}: 'grenadier_mg42_lmg_mp' -> '{gk}'" in x for x in res.report)
    assert any(f"upgrade_bag.actions[0].slot_item: 'grenadier_mg42_lmg_mp' -> '{ik}'" in x for x in res.report)
    assert any(f"{ITEM_WEAPON}: '{LMG}' -> '{w['copy']}'" in x for x in res.report)


def test_spawn_lmg_first_edit(ed, tmp_path):
    _new(ed, "grenadier_squad_mg42lmg_mp", "it_mg_mp")
    w = _first_edit(ed, "it_mg_mp", LMG)
    d = _data(w["part"]["file"])
    ik = "it_mg_mp_grenadier_mg42_lmg_mp_item"
    assert d["unit"]["it_mg_mp"]["set"]["squad_action_apply_ext.actions[0].slot_item"] == ik
    assert "upgrade" not in d and d["slot_item"][ik]["set"][ITEM_WEAPON] == w["copy"]
    _build(ed, tmp_path)


def test_conscript_ppsh_two_items(ed, tmp_path):
    # Review Focus 2
    _new(ed, "conscript_squad_mp", "it_cons_mp")
    w = _first_edit(ed, "it_cons_mp", PPSH)
    d = _data(w["part"]["file"])
    assert sorted(d["slot_item"]) == ["it_cons_mp_ppsh41_assault_package_mp_item",
                                      "it_cons_mp_ppsh41_assault_package_slot_mp_item"]
    gk = "it_cons_mp_conscript_assault_package_ingame_upgrade"     # siblings get names-only copies (2026-10-09)
    s = {p: v for p, v in d["upgrade"][gk]["set"].items() if p.endswith("slot_item")}
    assert len(s) == 4 and s["upgrade_bag.actions[0].slot_item"] == "it_cons_mp_ppsh41_assault_package_slot_mp_item"
    assert {s[f"upgrade_bag.actions[{n}].slot_item"] for n in (1, 2, 3)} == {"it_cons_mp_ppsh41_assault_package_mp_item"}
    _build(ed, tmp_path)


def test_second_edit_touches_weapon_copy_only(ed):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    before = _data(w["part"]["file"])
    w = ed.save_weapon("it_gren_mp", LMG, {"weapon_bag.damage.min": "7"}, w["etags"])
    after = _data(w["part"]["file"])
    assert after["slot_item"] == before["slot_item"] and after["upgrade"] == before["upgrade"]
    assert after["weapon"][w["copy"]]["set"]["weapon_bag.damage.min"] == 7


def test_existing_item_copy_gets_weapon_only(ed, tmp_path):
    # spec 4: a copy already made for this unit is reused, never made twice
    _new(ed, "grenadier_squad_mg42lmg_mp", "it_mg_mp")
    ik = "it_mg_mp_grenadier_mg42_lmg_mp_item"
    path = ed.unit("it_mg_mp")["squad"]["file"]
    with open(path, "a", encoding="utf-8") as f:
        f.write(f'\n[slot_item.{ik}]\ncopy = "slot_item/german/small_arms/grenadier_mg42_lmg_mp"\n'
                f'\n[unit.it_mg_mp.set]\n"squad_action_apply_ext.actions[0].slot_item" = "{ik}"\n')
    assert _g(ed, "it_mg_mp", LMG)["items"][0]["item_copies"] == {"grenadier_mg42_lmg_mp": ik}
    w = _first_edit(ed, "it_mg_mp", LMG)
    d = _data(path)
    assert list(d["slot_item"]) == [ik] and d["slot_item"][ik]["set"] == {ITEM_WEAPON: w["copy"]}
    _build(ed, tmp_path)


def test_key_taken_refused_nothing_written(ed):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    path = ed.unit("it_gren_mp")["squad"]["file"]
    with open(path, "a", encoding="utf-8") as f:
        f.write('\n[unit.it_gren_mp_grenadier_mg42_lmg_mp_upgrade]\ncopy = "conscript_squad_mp"\n')
    w = ed.weapon("it_gren_mp", LMG)
    before = open(path, "rb").read()
    with pytest.raises(RecipeError, match="'it_gren_mp_grenadier_mg42_lmg_mp_upgrade' is already used"):
        ed.save_weapon("it_gren_mp", LMG, {"weapon_bag.damage.max": "99"}, w["etags"])
    assert open(path, "rb").read() == before


def test_failed_chain_write_restores(ed, monkeypatch):
    from coh2mod.editor import recipe_stats
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = ed.weapon("it_gren_mp", LMG)
    path = w["part"]["file"]
    before = open(path, "rb").read()
    real, calls = recipe_stats.save, []

    def fourth_fails(*a, **k):
        calls.append(a[1])
        if len(calls) == 4:
            raise RecipeError("chain write failed")
        return real(*a, **k)
    monkeypatch.setattr(recipe_stats, "save", fourth_fails)
    with pytest.raises(RecipeError, match="chain write failed"):
        ed.save_weapon("it_gren_mp", LMG, {"weapon_bag.damage.max": "99"}, w["etags"])
    assert open(path, "rb").read() == before


TOMMY = "tommy_squad_tank_hunter_mp"


def test_back_to_stock_removes_chain(ed, tmp_path):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    w = ed.weapon_to_stock("it_gren_mp", LMG, w["etags"])
    d = _data(w["part"]["file"])
    assert w["copy"] is None and not {"weapon", "slot_item", "upgrade"} & set(d)
    assert UP not in d["unit"]["it_gren_mp"].get("set", {})
    _build(ed, tmp_path)


def test_two_weapons_one_upgrade(ed, tmp_path):
    # Review Focus 3: tommy_boys_at_piats gives Boys and PIAT (probe_item_weapons.md)
    _new(ed, TOMMY, "it_tommy_mp")
    rows = [g for g in ed.weapons("it_tommy_mp")["weapons"] if any(r["upgrade"] == "tommy_boys_at_piats"
                                                                   for r in g["items"])]
    assert len(rows) == 2
    a, b = rows[0]["weapon"], rows[1]["weapon"]
    wa = _first_edit(ed, "it_tommy_mp", a)
    wb = _first_edit(ed, "it_tommy_mp", b)
    d = _data(wb["part"]["file"])
    assert len(d["upgrade"]) == 1 and len(d["slot_item"]) == 2          # second edit reused the upgrade copy
    (gk,) = d["upgrade"]
    wa = ed.weapon_to_stock("it_tommy_mp", a, ed.weapon("it_tommy_mp", a)["etags"])
    d = _data(wb["part"]["file"])
    assert gk in d["upgrade"] and len(d["slot_item"]) == 1 and wb["copy"] in d["weapon"]
    assert ed.weapon("it_tommy_mp", b)["copy"] == wb["copy"] and wa["copy"] is None
    _build(ed, tmp_path)


def test_hand_added_upgrade_field_keeps_upgrade_copy(ed):
    from coh2mod import paths
    from coh2mod.editor import recipe_stats
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    gk = "it_gren_mp_grenadier_mg42_lmg_mp_upgrade"
    root = ed._stock_root("upgrade", "grenadier_mg42_lmg_mp")
    field, e = next((p, e) for p, e in paths.leaves(root) if isinstance(e.value, float))
    recipe_stats.save(w["part"]["file"], f"upgrade.{gk}", sets={field: e.value + 1})
    w = ed.weapon_to_stock("it_gren_mp", LMG, ed.weapon("it_gren_mp", LMG)["etags"])
    d = _data(w["part"]["file"])
    # + upgrade_name auto-fix (2026-10-09): the kept copy is still the squad's LMG upgrade, siblings point at it
    assert d["upgrade"][gk]["set"] == {field: e.value + 1,
                                       "upgrade_bag.requirements[4].upgrade_name":
                                           "it_gren_mp_light_infantry_package_upgrade",
                                       "upgrade_bag.requirements[5].upgrade_name":
                                           "it_gren_mp_grenadier_veteran_squad_leader_mp_upgrade"}
    assert d["unit"]["it_gren_mp"]["set"][UP] == gk
    assert "slot_item" not in d and "weapon" not in d


def test_shared_item_copy_back_to_stock_refused(ed):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    with open(w["part"]["file"], "a", encoding="utf-8") as f:
        f.write('\n[slot_item.my_other_item]\ncopy = "it_gren_mp_grenadier_mg42_lmg_mp_item"\n')
    w = ed.weapon("it_gren_mp", LMG)
    before = open(w["part"]["file"], "rb").read()
    with pytest.raises(RecipeError, match="my_other_item"):
        ed.weapon_to_stock("it_gren_mp", LMG, w["etags"])
    assert open(w["part"]["file"], "rb").read() == before


def test_hand_linked_upgrade_row_read_only(ed):
    # Review Focus 5
    from coh2mod.editor import recipe_stats
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    sq = ed.unit("it_gren_mp")["squad"]
    recipe_stats.save(sq["file"], sq["table"], sets={UP: "light_infantry_package"})
    g = _g(ed, "it_gren_mp", LMG)
    w = ed.weapon("it_gren_mp", LMG)
    assert g["linked"] == "light_infantry_package" and w["readonly"] is True
    before = open(sq["file"], "rb").read()
    with pytest.raises(RecipeError, match="by hand"):
        ed.save_weapon("it_gren_mp", LMG, {"weapon_bag.damage.max": "99"}, w["etags"])
    assert open(sq["file"], "rb").read() == before


def _item_weapon(ed, key, upgrade):
    return next(g["weapon"] for g in ed.weapons(key)["weapons"] if any(r["upgrade"] == upgrade for r in g["items"]))


def test_self_upgrade_name_repointed(ed, tmp_path):
    # review I1: engineer_flamethrower_mp names itself in an upgrade_name requirement (scan3 2026-10-08)
    from coh2mod import paths
    _new(ed, "combat_engineer_squad_mp", "it_eng_mp")
    root = ed._stock_root("upgrade", "engineer_flamethrower_mp")
    selfs = [p for p, e in paths.leaves(root) if p.endswith("upgrade_name") and str(e.value) == "engineer_flamethrower_mp"]
    assert selfs
    w = _first_edit(ed, "it_eng_mp", _item_weapon(ed, "it_eng_mp", "engineer_flamethrower_mp"))
    gk = "it_eng_mp_engineer_flamethrower_mp_upgrade"
    s = _data(w["part"]["file"])["upgrade"][gk]["set"]
    assert all(s[p] == gk for p in selfs)
    res = _build(ed, tmp_path)
    assert not [x for x in res.report if x.startswith("warning:") and f"names upgrade engineer_flamethrower_mp " in x
                and gk in x.split(" names ")[0]]
    wn = _item_weapon(ed, "it_eng_mp", "engineer_flamethrower_mp")
    w = ed.weapon_to_stock("it_eng_mp", wn, ed.weapon("it_eng_mp", wn)["etags"])
    assert not {"weapon", "slot_item", "upgrade"} & set(_data(w["part"]["file"]))


def test_back_to_stock_keeps_hand_named_upgrade_copy(ed, tmp_path):
    # review I3: a hand-added name on the upgrade copy is hand work too
    from coh2mod.editor import recipe_stats
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    gk = "it_gren_mp_grenadier_mg42_lmg_mp_upgrade"
    recipe_stats.save(w["part"]["file"], f"upgrade.{gk}", top={"name": "My LMG"})
    w = ed.weapon_to_stock("it_gren_mp", LMG, ed.weapon("it_gren_mp", LMG)["etags"])
    d = _data(w["part"]["file"])
    assert d["upgrade"][gk]["name"] == "My LMG" and d["unit"]["it_gren_mp"]["set"][UP] == gk
    assert "slot_item" not in d and "weapon" not in d
    _build(ed, tmp_path)


def test_back_to_stock_keeps_hand_edited_item_copy(ed, tmp_path):
    # review I3: hand lines on the item copy keep it; only its weapon goes back to stock
    from coh2mod.editor import recipe_stats
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    ik, gk = "it_gren_mp_grenadier_mg42_lmg_mp_item", "it_gren_mp_grenadier_mg42_lmg_mp_upgrade"
    recipe_stats.save(w["part"]["file"], f"slot_item.{ik}", sets={"slot_item_bag.drop_rate": 0.0})
    w = ed.weapon_to_stock("it_gren_mp", LMG, ed.weapon("it_gren_mp", LMG)["etags"])
    d = _data(w["part"]["file"])
    assert d["slot_item"][ik]["set"] == {"slot_item_bag.drop_rate": 0.0} and "weapon" not in d
    assert d["upgrade"][gk]["set"]["upgrade_bag.actions[0].slot_item"] == ik and d["unit"]["it_gren_mp"]["set"][UP] == gk
    assert w["copy"] is None
    _build(ed, tmp_path)


# upgrade_name auto-fix (user 2026-10-09: the editor writes it). Sibling names measured in
# build\items\probe_upgrade_names.md (37 squads, 107 leaves).
GK = "it_gren_mp_grenadier_mg42_lmg_mp_upgrade"
LEAD = "it_gren_mp_grenadier_veteran_squad_leader_mp_upgrade"
LIP = "it_gren_mp_light_infantry_package_upgrade"


def _names_warnings(res):
    return [x for x in res.report if x.startswith("warning:") and " names upgrade " in x]


def test_upgrade_name_fix_grenadier(ed, tmp_path):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    w = _first_edit(ed, "it_gren_mp", LMG)
    d = _data(w["part"]["file"])
    assert d["upgrade"][LEAD] == {"copy": "grenadier_veteran_squad_leader_mp",   # one stock blueprint: bare name
                                  "set": {"upgrade_bag.requirements[2].upgrade_name": LIP,
                                          "upgrade_bag.requirements[3].upgrade_name": GK}}
    assert d["upgrade"][LIP]["set"] == {"upgrade_bag.requirements[3].upgrade_name": LIP,
                                        "upgrade_bag.requirements[4].upgrade_name": GK}
    s = d["upgrade"][GK]["set"]
    assert s["upgrade_bag.requirements[4].upgrade_name"] == LIP and s["upgrade_bag.requirements[5].upgrade_name"] == LEAD
    assert {LEAD, LIP, GK} <= set(d["unit"]["it_gren_mp"]["set"].values())
    assert _names_warnings(_build(ed, tmp_path)) == []


def test_upgrade_name_fix_back_to_stock(ed, tmp_path):
    _new(ed, "grenadier_squad_mp", "it_gren_mp")
    _first_edit(ed, "it_gren_mp", LMG)
    w = ed.weapon_to_stock("it_gren_mp", LMG, ed.weapon("it_gren_mp", LMG)["etags"])
    d = _data(w["part"]["file"])
    assert not {"weapon", "slot_item", "upgrade"} & set(d)
    assert not d["unit"]["it_gren_mp"].get("set")
    _build(ed, tmp_path)


def test_upgrade_name_fix_conscripts_two_weapons(ed, tmp_path):
    # PPSh package, PTRS package and mobilize reserves name each other (probe_upgrade_names.md)
    _new(ed, "conscript_squad_mp", "it_cons_mp")
    _first_edit(ed, "it_cons_mp", PPSH)
    ptrs = "conscipt_ptrs_41_mp"
    w = _first_edit(ed, "it_cons_mp", ptrs)
    d = _data(w["part"]["file"])
    ptk = "it_cons_mp_conscript_ptrs_package_upgrade"
    mob = "it_cons_mp_mobilize_reserves_conscript_upgrade"
    assert d["upgrade"][ptk]["set"]["upgrade_bag.requirements[5].upgrade_name"] == mob
    assert any(k.endswith("slot_item") for k in d["upgrade"][ptk]["set"])         # the PTRS edit reused the copy
    assert _names_warnings(_build(ed, tmp_path)) == []
    w = ed.weapon_to_stock("it_cons_mp", PPSH, ed.weapon("it_cons_mp", PPSH)["etags"])
    d = _data(w["part"]["file"])
    # the PPSh package copy stays as a names-only copy: it names mobilize reserves, still copied for the PTRS copy
    ak = "it_cons_mp_conscript_assault_package_ingame_upgrade"
    assert d["upgrade"][ak]["set"] == {"upgrade_bag.requirements[3].upgrade_name": mob}
    assert d["upgrade"][mob]["set"] == {"upgrade_bag.requirements[0].upgrade_name": ak,
                                        "upgrade_bag.requirements[3].upgrade_name": ptk}
    assert not [k for k in [*d["slot_item"], *d["weapon"]] if "ppsh" in k] and len(d["weapon"]) == 1  # PTRS chain only
    assert _names_warnings(_build(ed, tmp_path)) == []
    w = ed.weapon_to_stock("it_cons_mp", ptrs, ed.weapon("it_cons_mp", ptrs)["etags"])
    d = _data(w["part"]["file"])
    assert not {"weapon", "slot_item", "upgrade"} & set(d) and not d["unit"]["it_cons_mp"].get("set")
    _build(ed, tmp_path)
