"""Value sense checks (UX audit #9): rules, editor save refusal, build + Check mod warnings for hand-edited values."""
import os

import pytest

from coh2mod import build as buildmod
from coh2mod import sanity
from coh2mod.editor import api
from coh2mod.errors import RecipeError


def test_hard_rules():
    assert "below 0" in sanity.hard("cost_ext.time_cost.cost.manpower", -50)
    assert "below 0" in sanity.hard("weapon_bag.range.max", -1.0)
    assert "at least 1" in sanity.hard("squad_loadout_ext.unit_list[0].num", 0)
    assert sanity.hard("cost_ext.time_cost.cost.manpower", 0) is None
    assert sanity.hard("health_ext.hitpoints", 0) is None            # stock bridges: only a warning
    assert sanity.hard("weapon_bag.accuracy.mid", 1.5) is None       # stock goes above 1
    assert sanity.hard("ui_ext.screen_name", "x") is None


def test_soft_rules():
    stock = {"weapon_bag.damage.min": 10.0, "weapon_bag.damage.max": 20.0}
    got = sanity.soft({"weapon_bag.damage.min": 30.0}, stock.get)
    assert got == ["weapon_bag.damage: min 30 is above max 20 (the game picks a value between them; check the two)"]
    assert sanity.soft({"weapon_bag.damage.min": 15.0}, stock.get) == []
    assert sanity.soft({"weapon_bag.damage.min": 30.0, "weapon_bag.damage.max": 40.0}, stock.get) == []
    assert sanity.soft({"health_ext.hitpoints": 0}, stock.get)[0].startswith("hitpoints 0")


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def _new(ed):
    slot = next(s["slot"] for s in ed.slots("hq_mp") if not s["stock"] and not s["mine"])
    return ed.new_unit("conscript_squad_mp", "san_conscript_mp", "San", "hq_mp", slot)


def test_save_refuses_negative_cost(ed):
    u = _new(ed)
    f = u["entity"]["file"]
    with pytest.raises(RecipeError, match="below 0"):
        ed.save(u["key"], "entity", {"cost_ext.time_cost.cost.manpower": "-50"}, u["etags"][f])
    with open(f, encoding="utf-8") as fh:
        assert "-50" not in fh.read()


def test_build_warns_about_hand_edited_values(ed, tmp_path):
    _new(ed)
    f = os.path.join(ed.project_dir, "units", "units.toml")
    with open(f, encoding="utf-8") as fh:
        text = fh.read()
    with open(f, "w", encoding="utf-8", newline="") as fh:     # what a hand edit of the recipe can do
        fh.write(text + '\n[unit.san_bad_mp]\ncopy = "conscript_soldier_mp"\ncost = { manpower = -50 }\n')
    res = buildmod.build(ed.project_dir, ed.game, out_root=str(tmp_path / "mods"), check_game=False)
    assert any("san_bad_mp" in w and "below 0" in w for w in res.warnings)
    assert res.report[0].startswith("WARNING san_bad_mp")
    msg = api.Editor._warned("Build OK.", res)
    assert "1 warning: san_bad_mp" in msg
