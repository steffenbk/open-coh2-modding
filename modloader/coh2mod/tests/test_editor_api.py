"""Editor calls against the real game files (spec sections 4-5). Builds go to tmp folders, never ModLoader."""
import os
import tomllib

import pytest

from coh2mod import build as buildmod
from coh2mod.editor import api
from coh2mod.errors import RecipeError


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def _free(ed, building="hq_mp"):
    return next(s["slot"] for s in ed.slots(building) if not s["stock"] and not s["mine"])


def _new(ed, key="ed_conscript_mp", name="Ed Conscripts"):
    return ed.new_unit("conscript_squad_mp", key, name, "hq_mp", _free(ed))


def _data(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def test_new_unit(ed):
    u = _new(ed)
    assert u["mode"] == "new" and u["entity"]["key"] == "ed_conscript_mp_soldier"
    d = _data(u["squad"]["file"])["unit"]["ed_conscript_mp"]
    assert d["copy"] == "conscript_squad_mp" and d["soldier"]["key"] == "ed_conscript_mp_soldier"


def test_taken_slot_refused(ed):
    taken = next(s["slot"] for s in ed.slots("hq_mp") if s["stock"])
    with pytest.raises(RecipeError, match="taken"):
        ed.new_unit("conscript_squad_mp", "ed_x_mp", "X", "hq_mp", taken)


def test_save_entity_then_build(ed, tmp_path):
    u = _new(ed)
    f = u["entity"]["file"]
    u = ed.save(u["key"], "entity", {"health_ext.hitpoints": "160"}, u["etags"][f])
    row = next(r for r in u["entity"]["fields"] if r["path"] == "health_ext.hitpoints")
    assert row["own"] == 160 and row["stock"] == 80.0
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert res.files > 0


def test_stock_value_removes_line(ed):
    u = _new(ed)
    f = u["entity"]["file"]
    u = ed.save(u["key"], "entity", {"health_ext.hitpoints": "160"}, u["etags"][f])
    u = ed.save(u["key"], "entity", {"health_ext.hitpoints": "80"}, u["etags"][f])
    assert "health_ext.hitpoints" not in _data(f)["unit"]["ed_conscript_mp"]["soldier"].get("set", {})


def test_cost_goes_to_cost_key_even_with_blender_cost(ed):
    u = _new(ed)
    f = u["entity"]["file"]
    from coh2mod.editor import recipe_stats                # a cost key like the Blender add-on writes
    recipe_stats.save(f, "unit.ed_conscript_mp.soldier", top={"cost": {"manpower": 40}})
    u = ed.unit(u["key"])
    u = ed.save(u["key"], "entity", {"cost_ext.time_cost.cost.manpower": "55"}, u["etags"][f])
    sol = _data(f)["unit"]["ed_conscript_mp"]["soldier"]
    assert sol["cost"] == {"manpower": 55} and "cost_ext.time_cost.cost.manpower" not in sol.get("set", {})


def test_stock_unit_changes_shared_entity(ed):
    u = ed.unit("conscript_squad_mp")
    assert u["mode"] is None and u["entity"]["shared"] is True and u["entity"]["key"] == "conscript_soldier_mp"
    f = u["entity"]["file"]
    u = ed.save("conscript_squad_mp", "entity", {"health_ext.hitpoints": "100"}, u["etags"][f])
    assert _data(f)["unit"]["conscript_soldier_mp"]["set"] == {"health_ext.hitpoints": 100}
    assert u["mode"] == "stock"
    mine = ed.units()["mine"]
    assert [(x["squad"], x["mode"]) for x in mine] == [("conscript_squad_mp", "stock")]


def test_save_after_outside_change_refused(ed):
    u = _new(ed)
    f = u["entity"]["file"]
    old = u["etags"][f]
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("# Blender export\n")
    with pytest.raises(RecipeError, match="changed on disk"):
        ed.save(u["key"], "entity", {"health_ext.hitpoints": "160"}, old)


def test_bad_value_refused(ed):
    u = _new(ed)
    with pytest.raises(RecipeError, match="not a float"):
        ed.save(u["key"], "entity", {"health_ext.hitpoints": "lots"}, u["etags"][u["entity"]["file"]])


def test_int_out_of_range_refused(ed):
    u = _new(ed)
    f = u["entity"]["file"]
    row = next(r for r in u["squad"]["fields"] if r["type"] == "int" and not r["readonly"])
    before = open(f, "rb").read()
    with pytest.raises(RecipeError, match="range"):
        ed.save(u["key"], "squad", {row["path"]: str(2 ** 40)}, u["etags"][f])
    assert open(f, "rb").read() == before


def _set_then_stock(ed, path, own, stock_text):
    u = _new(ed)
    f = u["entity"]["file"]
    row = next(r for r in u["entity"]["fields"] if r["path"] == path)
    u = ed.save(u["key"], "entity", {path: own}, u["etags"][f])
    assert _data(f)["unit"]["ed_conscript_mp"]["soldier"]["set"]       # the change landed
    ed.save(u["key"], "entity", {path: stock_text}, u["etags"][f])
    return row, _data(f)["unit"]["ed_conscript_mp"]["soldier"].get("set", {})


def test_float32_stock_typed_short_removes_line(ed):
    row, sets = _set_then_stock(ed, "ui_ext.decorator_offset", "0.9", "0.3")
    assert row["stock"] == 0.30000001192092896 and "ui_ext.decorator_offset" not in sets


def test_unsigned_int_stock_typed_signed_removes_line(ed):
    row, sets = _set_then_stock(ed, "combat_ext.0x04A5BE69", "5", "-1")
    assert row["stock"] == 4294967295 and "combat_ext.0x04A5BE69" not in sets


def test_is_stock_helper():
    f = {"type": "float", "stock": 1.2999999523162842}
    assert api._is_stock(f, 1.3) and not api._is_stock(f, 1.31) and not api._is_stock(f, 1e300)
    i = {"type": "int", "stock": 4294967295}
    assert api._is_stock(i, -1) and api._is_stock(i, 4294967295) and not api._is_stock(i, 0)


def test_name_with_markup_round_trips(ed):
    u = _new(ed, name="Test <b>Ä</b>")
    assert u["name"] == "Test <b>Ä</b>"


def test_name_with_tab_refused_nothing_written(ed):
    import os
    with pytest.raises(RecipeError, match="tab"):
        _new(ed, name="a\tb")
    assert not os.path.exists(os.path.join(ed.project_dir, "units", "ed_conscript_mp.toml"))


def test_units_lists_mine_first(ed):
    _new(ed)
    r = ed.units(q="conscript")
    assert [x["squad"] for x in r["mine"]] == ["ed_conscript_mp"]
    assert any(x["squad"] == "conscript_squad_mp" for x in r["stock"])


def test_ini_goes_to_patched_path(ed, tmp_path):
    assert api.last_project() == ed.project_dir
    assert (tmp_path / "coh2mod.ini").is_file()


def test_new_project(ed, tmp_path):
    s = ed.new_project(str(tmp_path / "fresh"), "fresh-mod")
    assert s["project"].endswith("fresh") and ed.units()["mine"] == []
    with pytest.raises(RecipeError, match="already exists"):
        ed.new_project(str(tmp_path / "fresh"), "x")


# --- final-review fixes (F1, F4-F7, ini) -------------------------------------------------------------------
def _slot(ed, building):
    return next(s["slot"] for s in ed.slots(building) if not s["stock"] and not s["mine"])


def _build_ok(ed, tmp_path):
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert res.files > 0


def test_ambiguous_squad_name_opens(ed):
    # is-2 names an sbps and a type_squad_type: the editor looks up by kind
    assert ed.unit("is-2")["entity"] is not None
    assert ed.unit("sniper_team")["squad"]["rel"].lower().startswith("attrib\\sbps\\")


def test_ambiguous_building_has_slots(ed):
    assert len(ed.bps.by_name["hq"]) > 1                       # hq also names a type_unit_class
    assert len(ed.slots("hq")) == 12


def test_new_unit_from_ambiguous_squad_builds(ed, tmp_path):
    u = ed.new_unit("is-2", "ed_is2_mp", "Ed IS-2", "hq_mp", _slot(ed, "hq_mp"))
    assert "/" in _data(u["squad"]["file"])["unit"]["ed_is2_mp"]["copy"]    # path form: bare name is ambiguous
    _build_ok(ed, tmp_path)


def test_new_unit_in_ambiguous_building_builds(ed, tmp_path):
    slot = _slot(ed, "barracks")
    u = ed.new_unit("conscript_squad_mp", "ed_amb_b_mp", "X", "barracks", slot)
    assert "/" in _data(u["squad"]["file"])["unit"]["ed_amb_b_mp"]["build_at"]["building"]
    assert next(s for s in ed.slots("barracks") if s["slot"] == slot)["mine"] == "ed_amb_b_mp"
    _build_ok(ed, tmp_path)


def test_stock_ambiguous_squad_save_builds(ed, tmp_path):
    u = ed.unit("is-2")
    f = u["entity"]["file"]
    u = ed.save("is-2", "entity", {"health_ext.hitpoints": "123"}, u["etags"][f])
    assert u["entity"]["fields"] and any(r["path"] == "health_ext.hitpoints" and r["own"] == 123
                                         for r in u["entity"]["fields"])
    _build_ok(ed, tmp_path)


def test_path_form_copy_listed(ed):
    rel = ed.bps.by_name["is-2"][0]
    path = rel[len("attrib\\"):-4].replace("\\", "/")
    with open(os.path.join(ed.project_dir, "units", "pf.toml"), "w", encoding="utf-8") as f:
        f.write(f'[unit.my_is2_mp]\ncopy = "{path}"\n')
    assert [x["squad"] for x in ed.units()["mine"]] == ["my_is2_mp"]
    assert ed.unit("my_is2_mp")["mode"] == "new"


def test_unresolvable_squad_message(ed, monkeypatch):
    monkeypatch.setitem(ed.bps.by_name, "twin_squad",
                        ["attrib\\sbps\\a\\twin_squad.rgd", "attrib\\sbps\\b\\twin_squad.rgd"])
    with pytest.raises(RecipeError, match=r"^not editable in the editor yet: "):
        ed.unit("twin_squad")


def test_building_without_menu_refused(ed):
    rel = next(r for rs in ed.bps.by_name.values() for r in rs
               if r.lower().startswith("attrib\\ebps\\races\\") and "\\buildings\\" in r.lower()
               and api.build_menu._items(ed.bps.load(r)) is None)
    with pytest.raises(RecipeError, match="has no build menu"):
        ed.slots(rel[len("attrib\\"):-4].replace("\\", "/"))


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_blank_project_dir_refused(ed, bad, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    before = ed.project_dir
    with pytest.raises(RecipeError, match="give a project folder"):
        ed.open_project(bad)
    with pytest.raises(RecipeError, match="give a project folder"):
        ed.new_project(bad, "x")
    assert ed.project_dir == before
    assert not (tmp_path / "mod.toml").exists()                # nothing written into the cwd


def test_relative_dir_refused_from_page(ed):
    with pytest.raises(RecipeError, match="full folder path"):
        ed.open_project("some\\rel", absolute_only=True)
    with pytest.raises(RecipeError, match="full folder path"):
        ed.new_project("some\\rel", "x", absolute_only=True)


def test_stale_relic_tools_in_ini_is_a_warning(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    ini = tmp_path / "coh2mod.ini"
    ini.write_text("[editor]\nrelic_tools = Z:\\moved\\away\n", encoding="utf-8")
    monkeypatch.setattr(config, "INI", str(ini))
    monkeypatch.setattr(api, "default_tools_dir", lambda g: None)    # no Tools next to the game either
    st = api.Editor(game, make_project(""), cache_dir=catalog_dir).state()
    assert st["help_text"] is False and "Z:\\moved\\away" in st["warning"]


def test_explicit_wrong_relic_tools_is_clear_error(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    with pytest.raises(RecipeError, match="--relic-tools"):
        api.Editor(game, make_project(""), tools_dir=str(tmp_path / "nope"), cache_dir=catalog_dir)


def test_percent_in_project_path(ed, tmp_path):
    ed.new_project(str(tmp_path / "100%_mod"), "pct")
    assert api.last_project() == str(tmp_path / "100%_mod")


def test_ini_write_failure_is_not_fatal(ed, monkeypatch):
    first = ed.project_dir

    def boom(*a):
        raise OSError("disk full")
    monkeypatch.setattr(api, "_ini_set", boom)
    assert ed.open_project(first)["project"] == first


def test_play_error_names_real_command(ed, tmp_path, monkeypatch):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "empty.ini"))
    with pytest.raises(RecipeError) as e:
        ed.play()
    # UX audit 2026-10-24 (user OK): the page's Settings dialog sets the folders, no terminal command
    assert "set them in Settings" in str(e.value) and "coh2mod play" not in str(e.value)


def test_play_applies_server_items_before_the_game(ed, monkeypatch):
    # Phase 4 (2026-11-01): Test in game did not write the server list, so an own commander never showed
    from types import SimpleNamespace
    from coh2mod import config
    calls = []
    monkeypatch.setattr(config, "play_dirs", lambda **k: ("srv", "bs"))
    monkeypatch.setattr(api.playmod, "wait_for_exit", lambda exe: True)
    monkeypatch.setattr(api.buildmod, "build", lambda d, g: SimpleNamespace(mod_dir=os.path.join("mods", "m1")))
    monkeypatch.setattr(api.server_items, "apply", lambda mod, srv, game: calls.append(("items", mod, srv, game)))
    monkeypatch.setattr(api.playmod, "play", lambda game, mod, srv, bs: calls.append(("play", mod, srv, bs)))
    monkeypatch.setattr(ed, "_warned", lambda head, res: head)
    monkeypatch.setattr(ed, "_details", lambda res: [])
    ed.play()
    assert calls == [("items", os.path.join("mods", "m1"), "srv", ed.game), ("play", "m1", "srv", "bs")]


# 6 catalog squads have no screen_name/help_text in squad_ui_ext (probes\probe_nameless_squads.py, 2026-10-06)
NAMELESS = ["howitzer_105mm_dummy_squad", "panzer_iv_squad_tutorial", "proxy_riflemen_squad_mp",
            "commissar_squad_tow", "howitzer_105mm_le_fh18_artillery_minichallenge",
            "sdkfz_251_halftrack_squad_mp_2"]


def test_can_name_on_normal_squad(ed):
    assert ed.unit("conscript_squad_mp")["can_name"] is True


@pytest.mark.parametrize("squad", NAMELESS)
def test_nameless_squad_skips_name_and_builds(ed, tmp_path, squad):
    assert ed.unit(squad)["can_name"] is False
    u = ed.new_unit(squad, "ed_nameless_mp", "Some Name", "hq_mp", _slot(ed, "hq_mp"))
    assert u["can_name"] is False
    assert "no in-game name" in u["note"]
    assert "name" not in _data(u["squad"]["file"])["unit"]["ed_nameless_mp"]
    _build_ok(ed, tmp_path)
