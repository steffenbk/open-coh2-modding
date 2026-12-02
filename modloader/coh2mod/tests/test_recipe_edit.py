import tomllib

from coh2mod import recipe_edit

UNIT = {"key": "my_conscripts_mp", "kind": "soldier", "copy": "conscript_squad_mp", "name": "My Conscripts",
        "building": "hq_mp", "slot": 3, "entity_key": "my_conscripts_mp_soldier", "cost": {"manpower": 45},
        "model_copy": "armies/soviet/soldiers/conscript/conscript_newrifle", "model_name": "my_conscript",
        "mesh": "art/my_conscript/my_conscript.gltf", "textures": {"my_conscript_dif": "art/my_conscript/conscript_dif.png"}}


def load(p):
    return tomllib.loads(p.read_text(encoding="utf-8"))


def test_new_file(tmp_path):
    p = tmp_path / "units" / "my_conscript.toml"
    recipe_edit.write_unit(str(p), UNIT)
    u = load(p)["unit"]["my_conscripts_mp"]
    assert u["copy"] == "conscript_squad_mp" and u["name"] == "My Conscripts"
    assert u["build_at"] == {"building": "hq_mp", "slot": 3}
    s = u["soldier"]
    assert s["key"] == "my_conscripts_mp_soldier" and s["cost"] == {"manpower": 45}
    assert s["model"]["copy"] == UNIT["model_copy"] and s["model"]["mesh"] == UNIT["mesh"]
    assert s["model"]["textures"] == UNIT["textures"]
    assert p.read_text().startswith("# Written by the CoH2 Blender add-on")


def test_hand_edits_and_comments_survive(tmp_path):
    # Review Focus 2
    p = tmp_path / "u.toml"
    recipe_edit.write_unit(str(p), UNIT)
    text = p.read_text().replace(
        "[unit.my_conscripts_mp]",
        "# my notes about this unit\n[unit.my_conscripts_mp]\ndescription = \"hand written\"  # keep me")
    text += "\n[unit.my_conscripts_mp.soldier.set]\n\"health_ext.hitpoints\" = 120\n"
    p.write_text(text)
    recipe_edit.write_unit(str(p), {**UNIT, "name": "Renamed", "cost": {"manpower": 50}})
    out = p.read_text()
    u = load(p)["unit"]["my_conscripts_mp"]
    assert "# my notes about this unit" in out and "# keep me" in out
    assert u["description"] == "hand written" and u["soldier"]["set"]["health_ext.hitpoints"] == 120
    assert u["name"] == "Renamed" and u["soldier"]["cost"] == {"manpower": 50}
    assert out.count("name = ") == 2             # unit name + model name, no duplicates


def test_renamed_unit_key_renames_tables(tmp_path):
    # Review Focus 2
    p = tmp_path / "u.toml"
    recipe_edit.write_unit(str(p), UNIT)
    recipe_edit.write_unit(str(p), {**UNIT, "key": "other_mp", "entity_key": "other_mp_soldier"})
    data = load(p)["unit"]
    assert list(data) == ["other_mp"] and data["other_mp"]["soldier"]["key"] == "other_mp_soldier"
    assert "my_conscripts_mp]" not in p.read_text()


def test_value_escaping_and_numbers(tmp_path):
    assert recipe_edit.value('a "b" \\ c') == '"a \\"b\\" \\\\ c"'
    assert recipe_edit.value(45.0) == "45" and recipe_edit.value(4.5) == "4.5"
    p = tmp_path / "u.toml"
    recipe_edit.write_unit(str(p), {**UNIT, "name": 'The "Best" \\ Squad'})
    assert load(p)["unit"]["my_conscripts_mp"]["name"] == 'The "Best" \\ Squad'


def test_no_building_no_build_at_no_textures(tmp_path):
    p = tmp_path / "u.toml"
    recipe_edit.write_unit(str(p), {**UNIT, "building": None, "textures": {}, "cost": {}})
    u = load(p)["unit"]["my_conscripts_mp"]
    assert "build_at" not in u and "cost" not in u["soldier"] and "textures" not in u["soldier"]["model"]


import pytest

from coh2mod.errors import RecipeError


def test_second_unit_updated_first_untouched(tmp_path):
    p = tmp_path / "u.toml"
    p.write_text('[unit.b_mp]\ncopy = "b_stock"\nname = "B"\n\n[unit.my_conscripts_mp]\nname = "old"\n')
    recipe_edit.write_unit(str(p), UNIT)
    d = load(p)["unit"]
    assert d["b_mp"] == {"copy": "b_stock", "name": "B"} and d["my_conscripts_mp"]["name"] == "My Conscripts"


def test_several_units_new_key_refused(tmp_path):
    p = tmp_path / "u.toml"
    text = '[unit.b_mp]\nname = "B"\n\n[unit.c_mp]\nname = "C"\n'
    p.write_text(text)
    with pytest.raises(RecipeError):
        recipe_edit.write_unit(str(p), UNIT)
    assert p.read_text() == text


def test_multiline_cost_refused_file_unchanged(tmp_path):
    p = tmp_path / "u.toml"
    recipe_edit.write_unit(str(p), UNIT)
    text = p.read_text().replace('cost = { manpower = 45 }', 'cost = {\n  manpower = 45,\n  fuel = 1,\n}')
    p.write_text(text)
    with pytest.raises(RecipeError):
        recipe_edit.write_unit(str(p), {**UNIT, "cost": {"manpower": 50}})
    assert p.read_text() == text


def test_multiline_string_never_polluted(tmp_path):
    p = tmp_path / "u.toml"
    text = ("[unit.my_conscripts_mp]\nnotes = '''\ncopy = \"c\"\n[unit.my_conscripts_mp.soldier]\n'''\n")
    p.write_text(text)
    try:
        recipe_edit.write_unit(str(p), UNIT)
    except RecipeError:
        assert p.read_text() == text
        return
    u = load(p)["unit"]["my_conscripts_mp"]
    assert u["notes"] == 'copy = "c"\n[unit.my_conscripts_mp.soldier]\n' and u["copy"] == "conscript_squad_mp"


def test_unparseable_original_refused(tmp_path):
    p = tmp_path / "u.toml"
    p.write_text("[unit.x\n")
    with pytest.raises(RecipeError):
        recipe_edit.write_unit(str(p), UNIT)
    assert p.read_text() == "[unit.x\n"


def test_crlf_input(tmp_path):
    p = tmp_path / "u.toml"
    recipe_edit.write_unit(str(p), UNIT)
    p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
    recipe_edit.write_unit(str(p), {**UNIT, "name": "N2"})
    assert load(p)["unit"]["my_conscripts_mp"]["name"] == "N2"


def test_hash_backslash_control_roundtrip(tmp_path):
    p = tmp_path / "u.toml"
    nm = "Tank # 1 C:\\mods\\x\r\nline\x01\x7f"
    recipe_edit.write_unit(str(p), {**UNIT, "name": nm})
    assert load(p)["unit"]["my_conscripts_mp"]["name"] == nm
