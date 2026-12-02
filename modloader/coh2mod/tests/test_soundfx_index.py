"""v3 index (spec 3). Counts from spec sections 2 and 10 (probe_gunfx, 2026-10-07, build 4.0.24336.0)."""
import json
import os

from coh2mod import soundfx_index as sfx


def test_index_counts_and_mosin(fs, game, tmp_path):
    idx = sfx.load(fs, game, cache_dir=str(tmp_path))
    ev = {e["path"].lower(): e for e in idx["events"]}
    assert ev[r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire"]["waves"] == 12      # 5 bolt + 7 shot (Task 1 ruling)
    fx = {e["path"].lower() for e in idx["effects"]}
    assert r"fx_weapons\muzzles\rifle_mosin_nagant_muzzle" in fx
    g = idx["guns"][r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant"]
    assert [s["key"] for s in g["slots"]][:2] == ["aud_act_mosin_nagant_rifle_fire[0]",
                                                 "aud_act_mosin_nagant_rifle_fire[1]"]
    assert "rifle_mosin_nagant" in idx["used_by"][r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire"]
    assert len(idx["effects"]) == 3560          # Data.sga art\fx .bfx (probe 2c, spec 2)
    assert len(idx["events"]) == 22887          # spec 10 checksum: events read
    assert len({p for p in os.listdir(tmp_path) if p.startswith("soundfx-")}) == 1


def test_look_fields_in_index(fs, game, tmp_path):
    idx = sfx.load(fs, game, cache_dir=str(tmp_path))
    assert idx["weapon_vis"]["conscript_ppsh-41_sub_machine_gun_mp"] == "smg_ppsh41_visible"
    assert "rifle_mosin_nagant_visible" in idx["gun_vis"][r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant"]


def test_cache_is_used(fs, game, tmp_path):
    sfx.load(fs, game, cache_dir=str(tmp_path))
    (name,) = [p for p in os.listdir(tmp_path) if p.startswith("soundfx-")]
    p = tmp_path / name
    d = json.loads(p.read_text(encoding="utf-8"))
    d["effects"] = [{"path": "marker"}]
    p.write_text(json.dumps(d), encoding="utf-8")
    assert sfx.load(fs, game, cache_dir=str(tmp_path))["effects"] == [{"path": "marker"}]


def test_search():
    rows = [{"path": r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire"},
            {"path": r"weapons\vehicle_weapons\katyusha\katyusha_rocket_fire"},
            {"path": r"explosions\rocket\katyusha_impact"}]
    assert [r["path"] for r in sfx.search(rows, "katyusha fire")] == [rows[1]["path"]]
    assert [r["path"] for r in sfx.search(rows, "", folder="explosions")] == [rows[2]["path"]]
