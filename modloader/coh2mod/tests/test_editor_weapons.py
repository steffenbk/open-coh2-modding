"""Editor v2 parts without HTTP: weapon slots, weapon labels, table removal (spec sections 2, 4, 5)."""
import os
import tomllib

import pytest

from coh2mod import paths
from coh2mod.editor import fields, recipe_stats, relic_schema, weapons
from coh2mod.errors import RecipeError
from coh2mod.parts.stats import ITEM_WEAPON
from coh2mod.stock import kind_of

TOOLS = os.environ.get("COH2_TOOLS", r"G:\SteamLibrary\steamapps\common\Company of Heroes 2 Tools")


def ebps(bps, name):
    (rel,) = [h for h in bps.by_name[name] if kind_of(h) == "ebps"]
    return bps.load(rel).root


def test_conscript_has_one_slot(bps):
    assert weapons.slots(ebps(bps, "conscript_soldier_mp")) == [
        ("combat_ext.hardpoints[0].weapon_table[0].weapon", "mosin_nagant_rifle_conscript_mp")]


def test_t34_has_three_slots(bps):
    # dump 2026-10-06
    assert [w for _, w in weapons.slots(ebps(bps, "t_34_76_mp"))] == [
        "t34_76mm_mp", "t34_76_85_coaxial_vehicle_turret_mp", "t34_76_85_coaxial_vehicle_hull_mp"]


def test_same_weapon_twice_is_one_group(bps):
    # probes/probe_weapon_slots.py 2026-10-06: dodge_wc51_50cal_mp has the same weapon in 2 slots
    gs = weapons.groups(weapons.slots(ebps(bps, "dodge_wc51_50cal_mp")), {}, set())
    assert any(len(g["slots"]) >= 2 for g in gs)
    assert len({g["weapon"].lower() for g in gs}) == len(gs)


def test_table_index_label(bps):
    # probe: brit_25_pounder_howitzer_mp uses weapon_table[m] with m > 0
    labels = [weapons.label(p) for p, _ in weapons.slots(ebps(bps, "brit_25_pounder_howitzer_mp"))]
    assert any(" table " in x for x in labels) and "hardpoint 0" in labels


def test_no_weapons(bps):
    # probe: brit_17_pounder_pit_mp has none
    assert weapons.slots(ebps(bps, "brit_17_pounder_pit_mp")) == []


def test_groups_copy_and_hand_link():
    stock = [("combat_ext.hardpoints[0].weapon_table[0].weapon", "gun_a"),
             ("combat_ext.hardpoints[1].weapon_table[0].weapon", "gun_a"),
             ("combat_ext.hardpoints[2].weapon_table[0].weapon", "gun_b")]
    links = {"combat_ext.hardpoints[0].weapon_table[0].weapon": "my_u_gun_a",
             "combat_ext.hardpoints[1].weapon_table[0].weapon": "my_u_gun_a",
             "combat_ext.hardpoints[2].weapon_table[0].weapon": "other_stock_gun"}
    a, b = weapons.groups(stock, links, {"my_u_gun_a"})
    assert a["weapon"] == "gun_a" and a["copy"] == "my_u_gun_a" and a["labels"] == ["hardpoint 0", "hardpoint 1"]
    assert b["copy"] is None and b["linked"] == "other_stock_gun"


def test_copy_key():
    assert weapons.copy_key("My_T34_mp", "T34_76mm_mp") == "my_t34_mp_t34_76mm_mp"


def test_weapon_common_paths_exist(bps):
    # every friendly label must name a real field of a rifle and a tank gun (spec 2 names them from dumps)
    for name in ("mosin_nagant_rifle_conscript_mp", "t34_76mm_mp"):
        (rel,) = [h for h in bps.by_name[name] if kind_of(h) == "weapon"]
        have = {p for p, _ in paths.leaves(bps.load(rel).root)}
        assert [p for p, _ in fields.WEAPON_COMMON if p not in have] == [], name


def test_weapon_rows_get_weapon_labels(bps):
    (rel,) = [h for h in bps.by_name["mosin_nagant_rifle_conscript_mp"] if kind_of(h) == "weapon"]
    rows = fields.blueprint_fields(bps.load(rel).root, None, fields.WEAPON_COMMON)
    assert rows[0]["path"] == fields.WEAPON_COMMON[0][0] and rows[0]["common"] == fields.WEAPON_COMMON[0][1]


def test_weapon_rows_get_help_text(bps):
    # spec 7.2 / section 10: weapon paths map only from templates\weapon.xml as the root template
    if not os.path.isdir(os.path.join(TOOLS, relic_schema.TEMPLATES)):
        pytest.skip(f"Relic Tools not found at {TOOLS} (set COH2_TOOLS)")
    (rel,) = [h for h in bps.by_name["mosin_nagant_rifle_conscript_mp"] if kind_of(h) == "weapon"]
    rows = fields.blueprint_fields(bps.load(rel).root, relic_schema.Schema(TOOLS), fields.WEAPON_COMMON,
                                   fields.WEAPON_TEMPLATE)
    row = next(r for r in rows if r["path"] == "weapon_bag.aim.fire_aim_time.max")
    # seen 2026-10-06 in templates\weapon.xml: "Minimum of 1 frame (due to code restrictions)", min 0.125
    assert row["help"].startswith("Minimum of 1 frame") and row["min"] == 0.125


TEXT = ('# mine\n[unit.u]\ncopy = "conscript_squad_mp"\n\n[weapon.u_gun]\ncopy = "gun"\n# about the gun\n'
        '\n[weapon.u_gun.set]\n"weapon_bag.damage.max" = 1.0\n\n[weapon.other]\ncopy = "gun2"\n')


def test_drop_table_removes_table_and_subtables(tmp_path):
    p = tmp_path / "u.toml"
    p.write_text(TEXT, encoding="utf-8")
    recipe_stats.drop_table(str(p), "weapon.u_gun", expect=recipe_stats.etag(str(p)))
    d = tomllib.loads(p.read_text(encoding="utf-8"))
    assert "u_gun" not in d["weapon"] and d["weapon"]["other"] == {"copy": "gun2"} and d["unit"]["u"]
    assert p.read_text(encoding="utf-8").startswith("# mine\n")


def test_drop_table_stale_etag_refused(tmp_path):
    p = tmp_path / "u.toml"
    p.write_text(TEXT, encoding="utf-8")
    with pytest.raises(RecipeError, match="changed on disk"):
        recipe_stats.drop_table(str(p), "weapon.u_gun", expect="stale")
    assert p.read_text(encoding="utf-8") == TEXT


def test_drop_table_inline_form_refused(tmp_path):
    p = tmp_path / "u.toml"
    text = '[weapon]\nu_gun = { copy = "gun" }\n'
    p.write_text(text, encoding="utf-8")
    with pytest.raises(RecipeError, match="edit it by hand"):
        recipe_stats.drop_table(str(p), "weapon.u_gun", expect=recipe_stats.etag(str(p)))
    assert p.read_text(encoding="utf-8") == text


def test_copy_key_is_a_valid_recipe_key():
    # final review #1: 19 stock slot values have a space or '&' (e.g. penal_battalion_troops_mp's SMG); the
    # copy key must still pass project.KEY, so other characters become '_'
    from coh2mod import project
    k = weapons.copy_key("wp_pen_mp", "shock troops_ppsh-41_sub_machine_gun_mp")
    assert k == "wp_pen_mp_shock_troops_ppsh-41_sub_machine_gun_mp" and project.KEY.fullmatch(k)
    assert project.KEY.fullmatch(weapons.copy_key("u", "weapon_crew_&_pioneer_mp40_smg_mp"))


def test_drop_table_keeps_comment_above_next_table(tmp_path):
    # final review #2: a comment right above the next header belongs to that table, not to the dropped one
    p = tmp_path / "u.toml"
    p.write_text('[weapon.u_gun]\ncopy = "gun"\n\n# my note\n[unit.u.soldier.set]\n"a" = 1\n', encoding="utf-8")
    recipe_stats.drop_table(str(p), "weapon.u_gun", expect=recipe_stats.etag(str(p)))
    assert p.read_text(encoding="utf-8") == '\n# my note\n[unit.u.soldier.set]\n"a" = 1\n'


def _load(bps):
    def load(kind, name):
        hits = [h for h in bps.by_name.get(str(name).lower(), []) if kind_of(h) == kind]
        return bps.load(hits[0]).root if len(hits) == 1 else None
    return load


def _squad(bps, name):
    return _load(bps)("sbps", name)


def test_spawn_item_source(bps):
    # probe_item_weapons.md: grenadier_squad_mg42lmg_mp spawn row
    leaf = "squad_action_apply_ext.actions[0].slot_item"
    assert weapons.item_sources(_squad(bps, "grenadier_squad_mg42lmg_mp"), _load(bps)) == [
        {"path": leaf, "upgrade": None, "items": {"grenadier_mg42_lmg_mp": "grenadier_mg42lmg_mp"},
         "refs": {leaf: "grenadier_mg42_lmg_mp"}}]


def test_upgrade_item_sources_grenadier(bps):
    s = weapons.item_sources(_squad(bps, "grenadier_squad_mp"), _load(bps))
    assert [x["upgrade"] for x in s] == ["grenadier_mg42_lmg_mp", "light_infantry_package",
                                         "grenadier_veteran_squad_leader_mp"]
    assert s[0] == {"path": "squad_upgrade_ext.upgrades[0]", "upgrade": "grenadier_mg42_lmg_mp",
                    "items": {"grenadier_mg42_lmg_mp": "grenadier_mg42lmg_mp"},
                    "refs": {"upgrade_bag.actions[0].slot_item": "grenadier_mg42_lmg_mp",
                             "upgrade_bag.requirements[2].slot_item": "grenadier_mg42_lmg_mp"}}


def test_conscript_two_items_one_weapon(bps):
    s = weapons.item_sources(_squad(bps, "conscript_squad_mp"), _load(bps))
    ppsh = s[0]
    assert ppsh["upgrade"] == "conscript_assault_package_ingame"
    assert ppsh["items"] == {"ppsh41_assault_package_slot_mp": "conscript_ppsh-41_sub_machine_gun_mp",
                             "ppsh41_assault_package_mp": "conscript_ppsh-41_sub_machine_gun_mp"}
    assert len(ppsh["refs"]) == 4
    assert s[1]["upgrade"] == "conscript_ptrs_package" and set(s[1]["items"].values()) == {"conscipt_ptrs_41_mp"}


def test_nested_spawn_leaf(bps):
    # probe: rear_echelon_squad_mp hands out its rifle grenade item under action_table
    s = weapons.item_sources(_squad(bps, "rear_echelon_squad_mp"), _load(bps))
    assert any(x["path"] == "squad_action_apply_ext.actions[0].action_table[0].slot_item" for x in s)


def test_item_and_upgrade_keys_differ():
    # Review Focus 4: grenadier_mg42_lmg_mp is a slot item AND an upgrade
    assert weapons.item_key("u", "grenadier_mg42_lmg_mp") == "u_grenadier_mg42_lmg_mp_item"
    assert weapons.upgrade_key("u", "grenadier_mg42_lmg_mp") == "u_grenadier_mg42_lmg_mp_upgrade"


def test_item_labels():
    up = {"upgrade": "g1"}
    assert weapons.item_label({"upgrade": None}, ["i1"]) == "at spawn (item i1)"
    assert weapons.item_label(up, ["i1", "i2"]) == "upgrade g1 (items i1, i2)"


SRC_UP = {"path": "squad_upgrade_ext.upgrades[0]", "upgrade": "g1", "items": {"i1": "w1", "i2": "w1", "i3": "w2"},
          "refs": {"upgrade_bag.actions[0].slot_item": "i1", "upgrade_bag.actions[1].slot_item": "i2",
                   "upgrade_bag.actions[2].slot_item": "i3", "upgrade_bag.requirements[0].slot_item": "i1"}}
SRC_SPAWN = {"path": "squad_action_apply_ext.actions[0].slot_item", "upgrade": None, "items": {"i9": "w1"},
             "refs": {"squad_action_apply_ext.actions[0].slot_item": "i9"}}


def _own(*recs):
    return {k.lower(): {"key": k, "category": c, "source": s, "set": st} for k, c, s, st in recs}


def test_item_rows_stock():
    rows = weapons.item_rows([SRC_UP, SRC_SPAWN], {}, {})
    assert [(r["weapon"], r["items"], r["label"]) for r in rows] == [
        ("w1", ["i1", "i2"], "upgrade g1 (items i1, i2)"), ("w2", ["i3"], "upgrade g1 (item i3)"),
        ("w1", ["i9"], "at spawn (item i9)")]
    assert all(r["copy"] is None and r["linked"] is None and r["upgrade_copy"] is None for r in rows)
    assert rows[0]["refs"] == {"upgrade_bag.actions[0].slot_item": "i1", "upgrade_bag.actions[1].slot_item": "i2",
                               "upgrade_bag.requirements[0].slot_item": "i1"}


def test_item_rows_own_chain():
    own = _own(("u_g1_upgrade", "upgrade", "g1", {"upgrade_bag.actions[0].slot_item": "u_i1_item",
                                                  "upgrade_bag.requirements[0].slot_item": "u_i1_item"}),
               ("u_i1_item", "slot_item", "i1", {ITEM_WEAPON: "u_w1"}),
               ("u_w1", "weapon", "w1", {}))
    w1, w2 = weapons.item_rows([SRC_UP], {"squad_upgrade_ext.upgrades[0]": "u_g1_upgrade"}, own)
    assert w1["upgrade_copy"] == "u_g1_upgrade" and w1["item_copies"] == {"i1": "u_i1_item", "i2": None}
    assert w1["copy"] == "u_w1" and w1["linked"] is None
    # the upgrade copy made for w1 leaves w2 stock but known (it is reused on w2's first edit)
    assert w2["upgrade_copy"] == "u_g1_upgrade" and w2["item_copies"] == {"i3": None} and w2["copy"] is None


def test_item_rows_item_copy_without_weapon():
    own = _own(("u_i9_item", "slot_item", "i9", {}))
    (r,) = weapons.item_rows([SRC_SPAWN], {"squad_action_apply_ext.actions[0].slot_item": "u_i9_item"}, own)
    assert r["item_copies"] == {"i9": "u_i9_item"} and r["copy"] is None and r["linked"] is None


def test_item_rows_hand_links():
    # Review Focus 5: a link that is not this chain's copy makes the row linked
    (r, _) = weapons.item_rows([SRC_UP], {"squad_upgrade_ext.upgrades[0]": "other_stock_upgrade"}, {})
    assert r["linked"] == "other_stock_upgrade"
    own = _own(("u_g1_upgrade", "upgrade", "g1", {"upgrade_bag.actions[0].slot_item": "someone_elses_item"}))
    (r, _) = weapons.item_rows([SRC_UP], {"squad_upgrade_ext.upgrades[0]": "u_g1_upgrade"}, own)
    assert r["linked"] == "someone_elses_item"
    own = _own(("u_i9_item", "slot_item", "i9", {ITEM_WEAPON: "stock_other_weapon"}))
    (r,) = weapons.item_rows([SRC_SPAWN], {"squad_action_apply_ext.actions[0].slot_item": "u_i9_item"}, own)
    assert r["linked"] == "stock_other_weapon"


def test_groups_merge_hardpoint_and_item():
    # Review Focus 1
    stock = [("combat_ext.hardpoints[0].weapon_table[0].weapon", "w1")]
    rows = weapons.item_rows([SRC_SPAWN], {}, {})
    (g,) = weapons.groups(stock, {}, set(), rows)
    assert g["labels"] == ["hardpoint 0", "at spawn (item i9)"] and g["items"] == rows and g["copy"] is None
    rows[0]["copy"] = "u_w1"
    (g,) = weapons.groups(stock, {"combat_ext.hardpoints[0].weapon_table[0].weapon": "u_w1"}, {"u_w1"}, rows)
    assert g["copy"] == "u_w1" and g["linked"] is None
    rows[0]["copy"] = "u_w1_b"                                   # two different own copies: read-only
    (g,) = weapons.groups(stock, {"combat_ext.hardpoints[0].weapon_table[0].weapon": "u_w1"}, {"u_w1"}, rows)
    assert g["linked"] == "u_w1, u_w1_b"


def test_item_only_group_has_no_slots():
    (g,) = weapons.groups([], {}, set(), weapons.item_rows([SRC_SPAWN], {}, {}))
    assert g["weapon"] == "w1" and g["slots"] == [] and g["labels"] == ["at spawn (item i9)"]
