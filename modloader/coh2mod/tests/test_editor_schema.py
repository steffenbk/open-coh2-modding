"""Relic attribute templates (CoH2 Tools) -> help text and limits per blueprint field (editor spec section 2)."""
import os

import pytest

from coh2mod.editor import relic_schema

TOOLS = os.environ.get("COH2_TOOLS", r"G:\SteamLibrary\steamapps\common\Company of Heroes 2 Tools")


def _fake(tmp_path, files):
    root = tmp_path / relic_schema.TEMPLATES
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return relic_schema.Schema(str(tmp_path))


def test_ref_switches_template(tmp_path):
    s = _fake(tmp_path, {
        "ebpextensions/action_apply_ext.xml":
            '<template><list name="actions"><template_reference name="action" /></list></template>',
        "action/heal.xml":
            '<template><float name="amount" description="hp healed" min="0" max="500" default="1" /></template>'})
    refs = {"action_apply_ext": "ebpextensions\\action_apply_ext.lua", "action_apply_ext.actions[0]": "action\\heal.lua"}
    assert s.field("action_apply_ext.actions[0].amount", refs) == {
        "tag": "float", "description": "hp healed", "min": 0.0, "max": 500.0, "default": "1"}
    assert s.field("action_apply_ext.actions[0].amount") is None      # no $REF: nothing to follow


def test_unknown_paths_are_none(tmp_path):
    s = _fake(tmp_path, {"ebpextensions/health_ext.xml": '<template><float name="hitpoints" min="0" max="100" /></template>'})
    assert s.field("health_ext.no_such") is None
    assert s.field("0x64FBA68D") is None
    assert s.field("health_ext.$REF") is None
    assert s.field("health_ext") is None                               # a table, not a field


def test_flat_template_reference_fields_are_found(tmp_path):
    # real case: action\ui_unit_modifier_action.xml holds only a flat template_reference to tables\ui_info
    s = _fake(tmp_path, {
        "action/ui_mod.xml":
            '<template><template_reference name="ui_info" default="tables\\ui_info" export_flat="True" /></template>',
        "tables/ui_info.xml": '<template><string name="hotkey_name" description="key" /></template>',
        "ebpextensions/x_ext.xml": '<template><list name="actions"><template_reference name="action" /></list></template>'})
    refs = {"x_ext": "ebpextensions\\x_ext.lua", "x_ext.actions[0]": "action\\ui_mod.lua"}
    assert s.field("x_ext.actions[0].hotkey_name", refs)["description"] == "key"
    assert s.field("x_ext.actions[0].nope", refs) is None


def test_missing_folder_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        relic_schema.Schema(str(tmp_path))


@pytest.fixture(scope="module")
def real():
    if not os.path.isdir(os.path.join(TOOLS, relic_schema.TEMPLATES)):
        pytest.skip(f"Relic Tools not found at {TOOLS} (set COH2_TOOLS)")
    return relic_schema.Schema(TOOLS)


def test_real_hitpoints(real):
    # seen 2026-10-05 in templates\EBPExtensions\health_ext.xml: min 0, max 100000
    f = real.field("health_ext.hitpoints", {"health_ext": "ebpextensions\\health_ext.lua"})
    assert f["tag"] == "float" and f["min"] == 0.0 and f["max"] == 100000.0


def test_real_list_item(real):
    # seen 2026-10-05 in templates\sbpextensions\squad_loadout_ext.xml: max 3.402823E+38 = no limit
    f = real.field("squad_loadout_ext.unit_list[0].num")
    assert f["description"] == "number of these units" and f["min"] == 1.0 and f["max"] is None


def test_real_speed(real):
    f = real.field("moving_ext.speed_max")
    assert f["description"] == "Movement speed of the unit in ms" and f["max"] == 10000.0


def test_default_tools_dir(game):
    d = relic_schema.default_tools_dir(game)
    assert d is None or os.path.isdir(os.path.join(d, relic_schema.TEMPLATES))


def test_root_template_makes_first_part_a_child(tmp_path):
    # editor v2: a weapon blueprint's whole file is templates\weapon.xml; its first dump part (weapon_bag) is a
    # child of that template, not a template name like health_ext
    s = _fake(tmp_path, {"weapon.xml": '<template><group name="weapon_bag"><float name="dmg" min="0" max="9" />'
                                       '</group></template>'})
    assert s.field("weapon_bag.dmg") is None                           # no root: weapon_bag is no template
    assert s.field("weapon_bag.dmg", root="weapon")["max"] == 9.0
    assert s.field("weapon_bag.no_such", root="weapon") is None
    assert s.field("weapon_bag.dmg", root="no_such_template") is None


def test_real_weapon_accuracy_near(real):
    # seen 2026-10-06 in templates\weapon.xml: weapon_bag.accuracy.near "Accuracy at min range"
    f = real.field("weapon_bag.accuracy.near", root="weapon")
    assert f["description"] == "Accuracy at min range" and f["min"] == 0.0
