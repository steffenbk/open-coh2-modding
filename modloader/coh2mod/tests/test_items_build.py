"""Item weapons spec 5: build check, report line, requirement warning."""
import pytest

from coh2mod import build as buildmod
from coh2mod.errors import BuildFailed
from coh2mod.parts.stats import ITEM_WEAPON
from coh2mod.tests.test_editor_api import _slot, ed  # noqa: F401  (fixture)


def test_unknown_weapon_in_slot_item_refused(make_project, game, tmp_path):
    d = make_project(f'''
        [slot_item.x_lmg_item]
        copy = "slot_item/german/small_arms/grenadier_mg42_lmg_mp"
        [slot_item.x_lmg_item.set]
        "{ITEM_WEAPON}" = "no_such_gun_mp"
    ''')
    with pytest.raises(BuildFailed) as e:
        buildmod.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert any("no weapon 'no_such_gun_mp'" in str(x) for x in e.value.errors)


def test_report_and_requirement_warning(ed, tmp_path):
    # probe_item_weapons.md: pioneer_minesweeper_mp checks upgrade_bag.requirements[2].requirements[3].slot_item
    # for pioneer_flamethrower_mp, the item pioneer_flamethrower_mp hands out
    ed.new_unit("pioneer_squad_mp", "it_pio_mp", "", "hq_mp", _slot(ed, "hq_mp"))
    w = ed.weapon("it_pio_mp", "pioneer_flamethrower_mp")
    ed.save_weapon("it_pio_mp", "pioneer_flamethrower_mp", {"weapon_bag.damage.max": "99"}, w["etags"])
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert "it_pio_mp_pioneer_flamethrower_mp_upgrade: hands out it_pio_mp_pioneer_flamethrower_mp_item" in res.report
    # since the upgrade_name auto-fix (2026-10-09) the minesweeper is a names-only copy; its item check stays stock
    warn = [x for x in res.report if x.startswith(("warning: it_pio_mp: stock upgrade pioneer_minesweeper_mp",
                                                   "warning: it_pio_mp: upgrade copy "
                                                   "it_pio_mp_pioneer_minesweeper_mp_upgrade"))]
    assert warn and "pioneer_flamethrower_mp" in warn[0] and "it_pio_mp_pioneer_flamethrower_mp_item" in warn[0]


def _item_weapon(ed, key, upgrade):
    return next(g["weapon"] for g in ed.weapons(key)["weapons"] if any(r["upgrade"] == upgrade for r in g["items"]))


def test_upgrade_name_rule_warning(ed, tmp_path):
    # review I1: grenadier_veteran_squad_leader_mp upgrade_bag.requirements[3].upgrade_name = grenadier_mg42_lmg_mp
    # (is_present False, scan3 2026-10-08): that rule still sees the stock upgrade, not the copy
    # the editor now fixes these names (upgrade_name auto-fix, 2026-10-09); a hand-written copy still gets the warning
    ed.new_unit("grenadier_squad_mp", "it_gren_mp", "", "hq_mp", _slot(ed, "hq_mp"))
    with open(ed.unit("it_gren_mp")["squad"]["file"], "a", encoding="utf-8") as f:
        f.write('\n[upgrade.it_gren_mp_grenadier_mg42_lmg_mp_upgrade]\ncopy = "upgrade/german/items/grenadier_mg42_lmg_mp"\n'
                '\n[unit.it_gren_mp.set]\n"squad_upgrade_ext.upgrades[0]" = "it_gren_mp_grenadier_mg42_lmg_mp_upgrade"\n')
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    warn = [x for x in res.report
            if x.startswith("warning: it_gren_mp: stock upgrade grenadier_veteran_squad_leader_mp names upgrade")]
    assert warn and "grenadier_mg42_lmg_mp" in warn[0] and "it_gren_mp_grenadier_mg42_lmg_mp_upgrade" in warn[0]


def test_warning_stays_when_both_upgrades_copied(ed, tmp_path):
    # review I2: both pioneer upgrades copied; each copy still checks the other's stock item
    ed.new_unit("pioneer_squad_mp", "it_pio_mp", "", "hq_mp", _slot(ed, "hq_mp"))
    for up in ("pioneer_flamethrower_mp", "pioneer_minesweeper_mp"):
        wn = _item_weapon(ed, "it_pio_mp", up)
        w = ed.weapon("it_pio_mp", wn)
        ed.save_weapon("it_pio_mp", wn, {"weapon_bag.damage.max": "99"}, w["etags"])
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    warn = [x for x in res.report
            if x.startswith("warning: it_pio_mp: upgrade copy it_pio_mp_pioneer_minesweeper_mp_upgrade checks for")]
    assert warn and "pioneer_flamethrower_mp" in warn[0] and "it_pio_mp_pioneer_flamethrower_mp_item" in warn[0]


PPSH = "conscript_ppsh-41_sub_machine_gun_mp"


def _ppsh_with_look(ed, look):
    """Conscript unit whose PPSh (upgrade item) copy gets a hand-written look."""
    from coh2mod.editor import recipe_stats
    ed.new_unit("conscript_squad_mp", "it_cons_mp", "", "hq_mp", _slot(ed, "hq_mp"))
    w = ed.weapon("it_cons_mp", PPSH)
    w = ed.save_weapon("it_cons_mp", PPSH, {"weapon_bag.damage.max": "99"}, w["etags"])
    recipe_stats.save(w["part"]["file"], w["part"]["table"], top={"look": look})


def test_item_weapon_look_gear_check(ed, tmp_path):
    # review M1: the soldier reaches the copy through slot item + upgrade copy; an MP40 is not in conscript gear
    _ppsh_with_look(ed, "pioneer_mp40_smg_mp")
    with pytest.raises(BuildFailed) as e:
        buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert any("not in the gear of it_cons_mp_soldier" in str(x) for x in e.value.errors)


def test_item_weapon_look_drops_role(ed, tmp_path):
    # review M1: PPSh state SubMachineGun_State, Mosin Rifle_State (measured 2026-10-08): the look changes the poses
    _ppsh_with_look(ed, "mosin_nagant_rifle_conscript_mp")
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert any("it_cons_mp_soldier: spawn action RoleVariation removed" in x for x in res.report)
