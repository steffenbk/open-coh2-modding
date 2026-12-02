"""Editor recipe writes (spec section 5): own keys change, everything else stays, verify before write."""
import os
import tomllib

import pytest

from coh2mod.editor import recipe_stats
from coh2mod.errors import RecipeError

HAND = '''# my notes stay
[unit.conscript_soldier_mp]
cost = { manpower = 20 }   # hand comment

[unit.conscript_soldier_mp.set]
"health_ext.regeneration" = 1.0

[unit.other_squad_mp]
copy = "conscript_squad_mp"
'''


def _write(tmp_path, text):
    p = tmp_path / "u.toml"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_keeps_hand_lines_and_adds(tmp_path):
    p = _write(tmp_path, HAND)
    recipe_stats.save(p, "unit.conscript_soldier_mp", sets={"health_ext.hitpoints": 160.0},
                      expect=recipe_stats.etag(p))
    text = open(p, encoding="utf-8").read()
    assert "# my notes stay" in text and '"health_ext.regeneration" = 1.0' in text
    d = tomllib.loads(text)["unit"]
    assert d["conscript_soldier_mp"]["set"] == {"health_ext.regeneration": 1.0, "health_ext.hitpoints": 160}
    assert d["other_squad_mp"] == {"copy": "conscript_squad_mp"}


def test_none_removes(tmp_path):
    p = _write(tmp_path, HAND)
    recipe_stats.save(p, "unit.conscript_soldier_mp", sets={"health_ext.regeneration": None})
    assert tomllib.loads(open(p, encoding="utf-8").read())["unit"]["conscript_soldier_mp"].get("set", {}) == {}


def test_cost_written_whole(tmp_path):
    p = _write(tmp_path, HAND)
    recipe_stats.save(p, "unit.conscript_soldier_mp", top={"cost": {"manpower": 50, "fuel": 5}})
    assert tomllib.loads(open(p, encoding="utf-8").read())["unit"]["conscript_soldier_mp"]["cost"] == \
        {"manpower": 50, "fuel": 5}


def test_inline_set_becomes_table(tmp_path):
    p = _write(tmp_path, '[unit.x_mp]\ncopy = "conscript_squad_mp"\nset = { "a.b" = 1, "c" = true }\n')
    recipe_stats.save(p, "unit.x_mp", sets={"d.e": 2.5})
    assert tomllib.loads(open(p, encoding="utf-8").read())["unit"]["x_mp"]["set"] == {"a.b": 1, "c": True, "d.e": 2.5}


def test_new_file(tmp_path):
    p = str(tmp_path / "units" / "new_mp.toml")
    assert recipe_stats.etag(p) == ""
    recipe_stats.save(p, "unit.new_mp", top={"copy": "conscript_squad_mp", "name": "Test <b>Ä</b>"}, expect="")
    d = tomllib.loads(open(p, encoding="utf-8").read())
    assert d["unit"]["new_mp"] == {"copy": "conscript_squad_mp", "name": "Test <b>Ä</b>"}


def test_changed_on_disk_refused(tmp_path):
    p = _write(tmp_path, HAND)
    tag = recipe_stats.etag(p)
    with open(p, "a", encoding="utf-8") as f:
        f.write("# added by Blender\n")
    before = open(p, "rb").read()
    with pytest.raises(RecipeError, match="changed on disk"):
        recipe_stats.save(p, "unit.conscript_soldier_mp", sets={"health_ext.hitpoints": 1.0}, expect=tag)
    assert open(p, "rb").read() == before


def test_single_quoted_hand_key_refused(tmp_path):
    p = _write(tmp_path, "[unit.x_mp.set]\n'health_ext.hitpoints' = 100\n")
    before = open(p, "rb").read()
    with pytest.raises(RecipeError):
        recipe_stats.save(p, "unit.x_mp", sets={"health_ext.hitpoints": 160.0})
    assert open(p, "rb").read() == before


def test_bad_toml_refused(tmp_path):
    p = _write(tmp_path, "[unit.x_mp\n")
    with pytest.raises(RecipeError, match="not valid TOML"):
        recipe_stats.save(p, "unit.x_mp", sets={"a": 1})


# ---- risks the controller asked to check -------------------------------------------------------

def test_new_set_section_between_tables(tmp_path):
    """[x] followed by [y], no [x.set] yet: the new set section must keep y intact and parse."""
    p = _write(tmp_path, '[unit.x_mp]\ncopy = "a"\n\n[unit.y_mp]\ncopy = "b"\n')
    recipe_stats.save(p, "unit.x_mp", sets={"a.b": 1.5})
    d = tomllib.loads(open(p, encoding="utf-8").read())["unit"]
    assert d["x_mp"] == {"copy": "a", "set": {"a.b": 1.5}}
    assert d["y_mp"] == {"copy": "b"}


def test_new_set_section_when_table_has_sub_table(tmp_path):
    p = _write(tmp_path, '[unit.x_mp]\ncopy = "a"\n\n[unit.x_mp.soldier]\nkey = "s"\n')
    recipe_stats.save(p, "unit.x_mp", sets={"a.b": 1}, top={"name": "N"})
    d = tomllib.loads(open(p, encoding="utf-8").read())["unit"]["x_mp"]
    assert d == {"copy": "a", "name": "N", "set": {"a.b": 1}, "soldier": {"key": "s"}}


def test_remove_last_set_leaves_empty_header(tmp_path):
    p = _write(tmp_path, HAND)
    recipe_stats.save(p, "unit.conscript_soldier_mp", sets={"health_ext.regeneration": None})
    text = open(p, encoding="utf-8").read()
    assert "[unit.conscript_soldier_mp.set]" in text
    d = tomllib.loads(text)["unit"]
    assert d["conscript_soldier_mp"]["set"] == {} and d["other_squad_mp"]["copy"] == "conscript_squad_mp"


def test_crlf_file(tmp_path):
    p = tmp_path / "u.toml"
    p.write_bytes(HAND.replace("\n", "\r\n").encode("utf-8"))
    recipe_stats.save(str(p), "unit.conscript_soldier_mp", sets={"health_ext.hitpoints": 160.0})
    raw = p.read_bytes()
    assert b"\r" not in raw                      # written back as LF
    d = tomllib.loads(raw.decode("utf-8"))["unit"]
    assert d["conscript_soldier_mp"]["set"]["health_ext.hitpoints"] == 160
    assert d["conscript_soldier_mp"]["cost"] == {"manpower": 20} and "# hand comment" in raw.decode()


def test_bom_file(tmp_path):
    p = tmp_path / "u.toml"
    p.write_bytes(b"\xef\xbb\xbf" + HAND.encode("utf-8"))
    recipe_stats.save(str(p), "unit.conscript_soldier_mp", sets={"health_ext.hitpoints": 160.0})
    raw = p.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")   # BOM dropped, data unchanged
    d = tomllib.loads(raw.decode("utf-8"))["unit"]
    assert d["conscript_soldier_mp"]["set"]["health_ext.hitpoints"] == 160
    assert d["other_squad_mp"] == {"copy": "conscript_squad_mp"}


def test_tmp_removed_when_write_fails(tmp_path, monkeypatch):
    p = _write(tmp_path, HAND)
    before = open(p, "rb").read()

    def boom(a, b):
        raise OSError("locked")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        recipe_stats.save(p, "unit.conscript_soldier_mp", sets={"health_ext.hitpoints": 1.0})
    assert not os.path.exists(p + ".tmp")
    assert open(p, "rb").read() == before


def test_verify_blocks_unowned_change(tmp_path):
    """A duplicate-key line that the line editor cannot see: nothing written."""
    p = _write(tmp_path, "[unit.x_mp]\ncopy = 'a'\n'copy' = 'a'\n")  # invalid TOML (dup) -> refused up front
    before = open(p, "rb").read()
    with pytest.raises(RecipeError):
        recipe_stats.save(p, "unit.x_mp", top={"name": "n"})
    assert open(p, "rb").read() == before


def test_single_quoted_top_key_refused(tmp_path):
    p = _write(tmp_path, "[unit.x_mp]\n'name' = 'old'\n")
    before = open(p, "rb").read()
    with pytest.raises(RecipeError):
        recipe_stats.save(p, "unit.x_mp", top={"name": "new"})
    assert open(p, "rb").read() == before


# ---- fix round 1 -------------------------------------------------------------------------------

def _refused(tmp_path, text_or_bytes, **kw):
    p = tmp_path / "u.toml"
    p.write_bytes(text_or_bytes if isinstance(text_or_bytes, bytes) else text_or_bytes.encode("utf-8"))
    before = p.read_bytes()
    with pytest.raises(RecipeError):
        recipe_stats.save(str(p), "unit.x_mp", **kw)
    assert p.read_bytes() == before
    assert not os.path.exists(str(p) + ".tmp")


def test_inline_array_set_refused(tmp_path):
    _refused(tmp_path, '[unit.x_mp]\nset = { "a" = [1, 2] }\n', sets={"b": 1})


def test_caller_list_value_refused(tmp_path):
    _refused(tmp_path, '[unit.x_mp]\ncopy = "a"\n', sets={"q": [1]})


def test_non_utf8_file_refused(tmp_path):
    _refused(tmp_path, b'# \xc4\n[unit.x_mp]\ncopy = "a"\n', sets={"b": 1})


def test_etag_checked_on_the_bytes_parsed(tmp_path, monkeypatch):
    """etag() is not used for the check, so a write between etag() and the parse cannot slip through."""
    p = _write(tmp_path, HAND)
    tag = recipe_stats.etag(p)
    monkeypatch.setattr(recipe_stats, "etag", lambda path: tag)   # old code would be fooled by this
    with open(p, "a", encoding="utf-8") as f:
        f.write("# outside\n")
    before = open(p, "rb").read()
    with pytest.raises(RecipeError, match="changed on disk"):
        recipe_stats.save(p, "unit.conscript_soldier_mp", sets={"a": 1}, expect=tag)
    assert open(p, "rb").read() == before
