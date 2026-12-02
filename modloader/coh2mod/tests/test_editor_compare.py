"""Compare + History views of the editor (editor expansion spec 14): side by side values, veterancy / criticals / AI from
real game data, what the mod changes, routes record history steps, every POST route is sorted."""
import pytest

from coh2mod.editor import server

UNIT = '''[unit.cp_unit_mp]
copy = "conscript_squad_mp"
name = "Compare Unit"

[unit.cp_unit_mp.set]
"squad_veterancy_ext.0xDC7AA21E[0].0x3B625A4C.veterancy_rank_info[0].experience_value" = 999.0

[unit.cp_unit_mp.soldier]
key = "cp_soldier_mp"
copy = "conscript_soldier_mp"

[unit.cp_unit_mp.soldier.set]
"health_ext.hitpoints" = 160.0
'''


@pytest.fixture
def ed(game, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    root = tmp_path / "p"
    (root / "units").mkdir(parents=True)
    (root / "mod.toml").write_text('[mod]\nid = "cmp"\nname = "N"\nversion = "1.0"\nauthor = "a"\n', encoding="utf-8")
    (root / "units" / "units.toml").write_text(UNIT, encoding="utf-8")
    return api.Editor(game, str(root), tools_dir="", cache_dir=catalog_dir)


def _row(sections, name):
    return next(r for s in sections for r in s["rows"] if r["id"] == name)


def test_compare_stock_against_own_copy(ed):
    out = ed.compare(["conscript_squad_mp", "cp_unit_mp"])
    stock, own = out["columns"]
    assert stock["name"] and stock["mode"] is None
    assert own["key"] == "cp_unit_mp" and own["mode"] == "new" and own["copy_of"] == "conscript_squad_mp"
    assert stock["stats"]["hp"] == [80.0, 80.0]
    assert own["stats"]["hp"] == [160.0, 80.0]
    assert stock["stats"]["armor"][0] == 1.0
    assert stock["stats"]["sight"][0] == 35.0
    assert stock["stats"]["ai"][0] == "riflemen-infantry-plan"
    assert stock["stats"]["can_supp"][0] is True
    assert _row(out["sections"], "armor")["label"] == "Armour"


def test_squad_total_is_men_times_cost(ed):
    c = ed.compare(["conscript_squad_mp"])["columns"][0]["stats"]
    assert c["squad_mp"][0] == pytest.approx(c["men"][0] * c["mp"][0])
    assert c["squad_fu"][0] == 0


def test_veterancy_ranks_and_own_value(ed):
    stock, own = ed.compare(["t_34_76_squad_mp", "cp_unit_mp"])["columns"]
    v = stock["veterancy"]
    assert [r["xp"][0] for r in v["ranks"]] == [1410.0, 2820.0, 5640.0]
    what = {e["what"] for e in v["ranks"][1]["effects"]}
    assert {"horizontal_speed_weapon_modifier", "reload_weapon_modifier"} <= what
    reload = next(e for e in v["ranks"][1]["effects"] if e["what"] == "reload_weapon_modifier")
    assert reload["value"][0] == 0.7 and reload["usage"] == "multiplication" and reload["target"] == "hardpoint_01"
    assert "upgrade_add" in v["ranks"][2]["actions"]
    assert "apply_modifiers_action" not in v["ranks"][2]["actions"]
    assert own["veterancy"]["ranks"][0]["xp"][0] == 999.0


def test_criticals_bands(ed):
    tank = ed.compare(["t_34_76_squad_mp"])["columns"][0]
    assert [b["health"] for b in tank["criticals"]] == [1.0, 0.75, 0.5, 0.2, 0.0]
    first = tank["criticals"][0]["rows"][0]
    assert first == {"critical": "_no_critical", "weight": 100.0}


def test_weapons_listed_with_stats(ed):
    c = ed.compare(["t_34_76_squad_mp"])["columns"][0]
    assert c["weapons"]
    w = c["weapons"][0]
    assert w["stats"]["range"][0] > 0 and w["stats"]["pen"] is not None


def test_limit_duplicates_and_unknown(ed):
    out = ed.compare(["conscript_squad_mp", "CONSCRIPT_SQUAD_MP", "", "no_such_squad", "t_34_76_squad_mp", "cp_unit_mp",
                      "m3a1_scout_car_squad_mp"])
    assert len(out["columns"]) == 4
    bad = out["columns"][1]
    assert bad["key"] == "no_such_squad" and bad["error"]


def test_balance_lists_each_change_once_with_percent(ed):
    out = ed.balance()
    assert out["problems"] == []
    hp = next(r for r in out["rows"] if r["path"] == "health_ext.hitpoints")
    assert hp["unit"] == "cp_unit_mp" and hp["where"] == "Soldier / vehicle"
    assert hp["own"] == 160.0 and hp["stock"] == 80.0 and hp["pct"] == 100.0
    assert hp["label"] == "Hitpoints"
    keys = [(r["unit"], r["where"], r["path"]) for r in out["rows"]]
    assert len(keys) == len(set(keys))


def test_balance_leaves_out_links_to_own_copies(ed, tmp_path):
    (tmp_path / "p" / "units" / "w.toml").write_text(
        '[weapon.cp_w]\ncopy = "mosin_nagant_rifle_conscript_mp"\n\n[weapon.cp_w.set]\n"weapon_bag.damage.max" = 50.0\n',
        encoding="utf-8")
    assert not [r for r in ed.balance()["rows"] if str(r["own"]) == "cp_w"]


def test_every_post_route_is_sorted():
    assert set(server.POST) == set(server.RECORDED) | set(server.NOT_RECORDED)
    assert not set(server.RECORDED) & set(server.NOT_RECORDED)


def test_recording_route_makes_a_step_and_undo_goes_back(ed):
    fn = server.POST["new_upgrade"]
    before = ed.history_state()
    assert before["undo"] == ""
    fn(ed, {"copy": "conscript_assault_package", "key": "cp_up_mp", "name": "Up"})
    state = ed.history_state()
    assert "cp_up_mp" in state["undo"]
    assert any(r.key == "cp_up_mp" for r in ed._proj().recipes)
    assert ed.history_undo() == {"undone": state["undo"]}
    assert not any(r.key == "cp_up_mp" for r in ed._proj().recipes)    # the project cache follows the files
    assert "cp_up_mp" in ed.history_state()["redo"]
    ed.history_redo()
    assert any(r.key == "cp_up_mp" for r in ed._proj().recipes)


def test_failed_route_makes_no_step(ed):
    from coh2mod.errors import RecipeError
    with pytest.raises((RecipeError, LookupError)):
        server.POST["new_upgrade"](ed, {"copy": "no_such_upgrade_at_all", "key": "cp_x_mp", "name": "X"})
    assert [s["label"] for s in ed.history()["steps"]] == ["Project as it was"]


def test_history_diff_and_snapshot_routes(ed):
    assert server.POST["history_snapshot"](ed, {"name": "start"}) == {"name": "start"}
    server.POST["new_upgrade"](ed, {"copy": "conscript_assault_package", "key": "cp_up_mp", "name": "Up"})
    steps = ed.history()["steps"]
    d = server.GET["history_diff"](ed, {"step": str(steps[0]["id"])})
    assert any("cp_up_mp" in line for f in d["files"] for line in f["lines"])
    d = server.GET["history_diff"](ed, {"snapshot": "start"})
    assert d["files"]
    server.POST["history_snapshot_restore"](ed, {"name": "start"})
    assert not any(r.key == "cp_up_mp" for r in ed._proj().recipes)
    server.POST["history_snapshot_delete"](ed, {"name": "start"})
    assert ed.history()["snapshots"] == []


def test_history_trouble_does_not_stop_a_save(ed, monkeypatch):
    from coh2mod import history
    monkeypatch.setattr(history, "_scan", lambda root: (_ for _ in ()).throw(OSError("disk")))
    server.POST["new_upgrade"](ed, {"copy": "conscript_assault_package", "key": "cp_up_mp", "name": "Up"})
    monkeypatch.undo()
    assert any(r.key == "cp_up_mp" for r in ed._proj().recipes)


def test_page_has_the_new_views():
    import os
    root = os.path.dirname(server.__file__)
    from coh2mod.tests import v3js
    js = v3js.script_text()
    for needle in ('data-nav="compare"', 'data-nav="history"', '"history_undo"', '"history_redo"', '"compare"', '"balance"'):
        assert needle in js
