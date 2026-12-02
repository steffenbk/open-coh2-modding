"""Commanders view (editor expansion spec 12): the editor writes what the build reads."""
import pytest

from coh2mod import build, paths, project
from coh2mod.errors import RecipeError
from coh2mod.parts import commanders as cmd


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def _dry(ed):
    return build.prepare(ed.project_dir, ed.game)[1]


def test_lists_read_stock(ed):
    d = ed.commanders()
    assert d["own"] == [] and d["own_abilities"] == []
    assert len(d["stock"]) == 77          # 5 slots, survey 2026-11-01
    assert len(d["abilities"]) == 225     # in a stock slot, survey 2026-11-01
    row = next(a for a in d["abilities"] if a["name"] == "shock_152mm_artillery")
    assert row["points"] == 12.0 and row["active"] and row["faction"] == "soviet"
    assert row["upgrade"] == "shock_152mm_artillery_mp"


def test_game_commander_page_is_read_only(ed):
    c = ed.commander("conscripts_support_tactics")
    assert c["mode"] is None and c["faction"] == "soviet" and c["name"]
    assert [s["name"] for s in c["slots"]] == ["kv1_unlock", "conscript_repair_kit", "conscript_assault_package",
                                               "rapid_conscription", "shock_152mm_artillery"]
    with pytest.raises(RecipeError, match="game commander"):
        ed.save_commander("conscripts_support_tactics", {"name": "x"}, "")
    with pytest.raises(LookupError):
        ed.commander("no_such_commander")


def test_new_commander_save_then_build(ed):
    c = ed.new_commander("conscripts_support_tactics", "my_cmdr", "My Commander")
    assert c["mode"] == "new" and c["name"] == "My Commander" and len(c["slots"]) == 5
    a = ed.new_commander_ability("kv1_unlock", "my_kv", "My KV")
    assert a["mode"] == "new" and a["upgrade"] == "kv1_unlock" and not a["upgrade_own"]
    slots = ["my_kv"] + [s["name"] for s in c["slots"][1:]]
    c = ed.save_commander("my_cmdr", {"description": "Own text.", "slots": slots}, c["etag"])
    assert c["slots"][0]["own"] and c["slots"][0]["title"] == "My KV"
    assert c["description"] == "Own text."
    ctx = _dry(ed)
    assert not ctx.errors, ctx.errors
    assert [x.value for x in paths.resolve(ctx.attrib[ctx.made["my_cmdr"]].root, cmd.SLOTS_PATH).value] == slots
    ids = ed.commanders()
    assert [o["key"] for o in ids["own"]] == ["my_cmdr"] and ids["own"][0]["faction"] == "soviet"
    assert [o["name"] for o in ids["own_abilities"]] == ["my_kv"]
    assert [u["key"] for u in ed.commander_ability("my_kv")["users"]] == ["my_cmdr"]


def test_own_parts_and_points(ed):
    a = ed.new_commander_ability("shock_152mm_artillery", "my_arty", "My Arty")
    assert a["points"] == 12.0 and a["points_own"] is None
    a = ed.own_ability_part("my_arty", "upgrade", a["etag"])
    assert a["upgrade"] == "my_arty_upgrade" and a["upgrade_own"] and a["points"] == 12.0
    a = ed.own_ability_part("my_arty", "ability", a["etag"])
    assert a["ability"] == "my_arty_ability" and a["ability_own"]
    a = ed.save_commander_ability("my_arty", {"command_points": 3, "name": "Barrage"}, a["etag"])
    assert a["points"] == 3 and a["points_own"] == 3 and a["title"] == "Barrage"
    ctx = _dry(ed)
    assert not ctx.errors, ctx.errors
    assert cmd.command_points(ctx.attrib[ctx.made["my_arty_upgrade"]], "upgrade") == 3.0
    assert cmd.command_points(ctx.attrib[ctx.made["my_arty_ability"]], "abilities") == 3.0
    a = ed.save_commander_ability("my_arty", {"command_points": None}, a["etag"])
    assert a["points"] == 12.0
    with pytest.raises(RecipeError, match="already your own"):
        ed.own_ability_part("my_arty", "upgrade", a["etag"])
    (r,) = [x for x in project.load(ed.project_dir).recipes if x.key == "my_arty"]
    assert r.command_points is None and r.links == {"upgrade": "my_arty_upgrade", "ability": "my_arty_ability"}


@pytest.mark.parametrize("call,msg", [
    (lambda e: e.new_commander("conscripts_support_tactics", "kv1_unlock", ""), "already used"),
    (lambda e: e.new_commander("conscripts_support_tactics", "bad-key", ""), "lower-case letters, digits and _"),
    (lambda e: e.new_commander("conscript_squad_mp", "x_c", ""), "commander"),
    (lambda e: e.new_commander_ability("conscript_squad_mp", "x_a", ""), "commander ability"),
])
def test_new_refused(ed, call, msg):
    with pytest.raises((RecipeError, LookupError)) as err:
        call(ed)
    assert msg in str(err.value)
    assert not any(r.key in ("x_c", "x_a") for r in project.load(ed.project_dir).recipes)


def test_save_refused(ed):
    c = ed.new_commander("conscripts_support_tactics", "my_cmdr", "")
    with pytest.raises(RecipeError, match="1 to 5"):
        ed.save_commander("my_cmdr", {"slots": []}, c["etag"])
    with pytest.raises(RecipeError, match="no commander ability"):
        ed.save_commander("my_cmdr", {"slots": ["nope"]}, c["etag"])
    a = ed.new_commander_ability("kv1_unlock", "my_kv", "")
    with pytest.raises(RecipeError, match="whole number"):
        ed.save_commander_ability("my_kv", {"command_points": 2.5}, a["etag"])
    with pytest.raises((RecipeError, LookupError)):
        ed.save_commander_ability("my_kv", {"upgrade": "no_such_upgrade"}, a["etag"])
