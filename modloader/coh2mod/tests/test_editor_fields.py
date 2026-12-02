"""Field rows the editor shows (spec section 4). Stock values below were read from the game dump 2026-10-05:
conscript_soldier_mp manpower 40, hitpoints 80, speed_max 3.0; conscript_squad_mp unit_list[0].num 6."""
import os

import pytest

from coh2mod.editor import fields, relic_schema
from coh2mod.errors import RecipeError

TOOLS = os.environ.get("COH2_TOOLS", r"G:\SteamLibrary\steamapps\common\Company of Heroes 2 Tools")


@pytest.fixture(scope="module")
def soldier(bps):
    return {r["path"]: r for r in fields.blueprint_fields(bps.load(bps.find("conscript_soldier_mp")).root)}


def test_soldier_common_rows(soldier):
    assert soldier["health_ext.hitpoints"]["stock"] == 80.0
    assert soldier["health_ext.hitpoints"]["common"] == "Hitpoints"
    assert soldier["cost_ext.time_cost.cost.manpower"]["stock"] == 40.0
    assert soldier["cost_ext.time_cost.cost.manpower"]["common"] == "Manpower (per soldier/vehicle)"
    assert soldier["moving_ext.speed_max"]["stock"] == 3.0
    assert soldier["cost_ext.$REF"]["readonly"] is True
    assert soldier["health_ext.hitpoints"]["own"] is None


def test_squad_men(bps):
    rows = {r["path"]: r for r in fields.blueprint_fields(bps.load(bps.find("conscript_squad_mp")).root)}
    assert rows["squad_loadout_ext.unit_list[0].num"]["stock"] == 6.0
    assert rows["squad_loadout_ext.unit_list[0].num"]["common"] == "Men per squad"


def test_merge_own_copies(soldier):
    rows = list(soldier.values())
    merged = {r["path"]: r for r in fields.merge_own(rows, {"health_ext.hitpoints": 160})}
    assert merged["health_ext.hitpoints"]["own"] == 160
    assert soldier["health_ext.hitpoints"]["own"] is None          # input rows untouched


def test_parse_value(soldier):
    hp = soldier["health_ext.hitpoints"]
    assert fields.parse_value(hp, "160") == 160.0
    with pytest.raises(RecipeError):
        fields.parse_value(hp, "abc")
    with pytest.raises(RecipeError):
        fields.parse_value(soldier["cost_ext.$REF"], "x")
    row = dict(hp, min=0.0, max=100000.0)
    with pytest.raises(RecipeError, match="at least 0"):
        fields.parse_value(row, "-5")
    assert fields.parse_value({"path": "a", "type": "bool", "readonly": False, "min": None, "max": None}, "true") is True
    assert fields.parse_value({"path": "a", "type": "int", "readonly": False, "min": None, "max": None}, "7") == 7


def test_common_paths_exist_in_dump(bps):
    """Every COMMON path exists on the blueprint it is meant for (soldier, squad, vehicle)."""
    def rows(key):
        return {r["path"] for r in fields.blueprint_fields(bps.load(bps.find(key)).root)}
    soldier, squad, tank = rows("conscript_soldier_mp"), rows("conscript_squad_mp"), rows("t_34_76_mp")
    for p, _ in fields.COMMON:
        if p.startswith("squad_loadout_ext"):
            assert p in squad, p
        else:
            assert p in soldier, p
    for p in ("health_ext.hitpoints", "moving_ext.speed_max", "cost_ext.time_cost.cost.manpower",
              "cost_ext.time_cost.cost.fuel", "cost_ext.time_cost.time_seconds"):
        assert p in tank, p


def test_types_match_parse_value(soldier):
    assert {r["type"] for r in soldier.values()} <= {"float", "int", "bool", "string", "wstring", "table"} | {
        r["type"] for r in soldier.values() if r["type"].isdigit()}
    assert soldier["health_ext.hitpoints"]["type"] == "float"


def test_real_schema_gives_help_and_limits(bps):
    if not os.path.isdir(os.path.join(TOOLS, relic_schema.TEMPLATES)):
        pytest.skip(f"Relic Tools not found at {TOOLS} (set COH2_TOOLS)")
    rows = {r["path"]: r for r in fields.blueprint_fields(bps.load(bps.find("conscript_soldier_mp")).root,
                                                            relic_schema.Schema(TOOLS))}
    hp = rows["health_ext.hitpoints"]
    # measured 2026-10-05: Relic's health_ext.xml has description="" for hitpoints, so only the limits arrive
    assert hp["min"] == 0.0 and hp["max"] == 100000.0
    speed = rows["moving_ext.speed_max"]
    assert speed["help"] == "Movement speed of the unit in ms" and speed["max"] == 10000.0
    assert sum(1 for r in rows.values() if r["help"]) > 50          # help text flows through for real rows
