"""Veterancy, criticals and AI blocks of the unit page (editor expansion spec 15): fields picked from real game data, and
an edit saves through the normal save() like any other field."""
import pytest

UNIT = '''[unit.tp_tank_mp]
copy = "t_34_76_squad_mp"
name = "Topic Tank"

[unit.tp_tank_mp.vehicle]
key = "tp_tank_ebps_mp"
copy = "t_34_76_mp"
'''


@pytest.fixture
def ed(game, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    root = tmp_path / "p"
    (root / "units").mkdir(parents=True)
    (root / "mod.toml").write_text('[mod]\nid = "tp"\nname = "N"\nversion = "1.0"\nauthor = "a"\n', encoding="utf-8")
    (root / "units" / "units.toml").write_text(UNIT, encoding="utf-8")
    return api.Editor(game, str(root), tools_dir="", cache_dir=catalog_dir)


def _topic(u, tid):
    return next((t for t in u["topics"] if t["id"] == tid), None)


def _field(part, path):
    return next(f for f in part["fields"] if f["path"] == path)


def test_veterancy_ranks_xp_and_effects(ed):
    u = ed.unit("t_34_76_squad_mp")
    vet = _topic(u, "veterancy")
    assert [s["title"] for s in vet["sections"]] == ["Rank 1", "Rank 2", "Rank 3"]
    xp = [s["rows"][0] for s in vet["sections"]]
    assert all(r["label"] == "Experience needed" for r in xp)
    assert [_field(u["squad"], r["path"])["stock"] for r in xp] == [1410.0, 2820.0, 5640.0]
    reload = next(r for r in vet["sections"][1]["rows"] if r["label"] == "Reload weapon modifier")
    assert reload["path"].endswith(".value") and reload["hint"] == "x on hardpoint_01"
    assert _field(u["squad"], reload["path"])["stock"] == pytest.approx(0.7)
    assert "Upgrade add" in vet["sections"][2]["note"]
    for s in vet["sections"]:
        for r in s["rows"]:
            assert not _field(u["squad"], r["path"])["readonly"]


def test_criticals_bands_on_the_vehicle(ed):
    u = ed.unit("t_34_76_squad_mp")
    crit = _topic(u, "criticals")
    assert len(crit["sections"]) == 5
    first = crit["sections"][0]["rows"]
    assert first[0]["label"] == "Band starts at health left" and first[0]["part"] == "entity"
    assert _field(u["entity"], first[0]["path"])["stock"] == 1.0
    assert first[1]["label"] == "No critical" and first[1]["path"].endswith(".weight")


def test_ai_rows(ed):
    u = ed.unit("conscript_squad_mp")
    ai = _topic(u, "behaviour")
    paths = [r["path"] for r in ai["sections"][0]["rows"]]
    assert "squad_combat_behaviour_ext.squad_ai_file" in paths
    assert "squad_combat_behaviour_ext.suppression.pin_down_activate_threshold" in paths
    assert all(r["part"] == "squad" for r in ai["sections"][0]["rows"])


def test_buildings_get_no_topics(ed, tmp_path):
    (tmp_path / "p" / "units" / "b.toml").write_text('[building.tp_bld]\ncopy = "multisub_3x3x2_01"\n', encoding="utf-8")
    assert ed.unit("tp_bld")["topics"] == []


def test_edit_saves_through_save(ed):
    u = ed.unit("tp_tank_mp")
    vet, crit = _topic(u, "veterancy"), _topic(u, "criticals")
    xp = vet["sections"][0]["rows"][0]["path"]
    weight = crit["sections"][1]["rows"][1]["path"]
    u = ed.save("tp_tank_mp", "squad", {xp: "1000"}, u["etags"][u["squad"]["file"]])
    u = ed.save("tp_tank_mp", "entity", {weight: "5"}, u["etags"][u["entity"]["file"]])
    assert _field(u["squad"], xp)["own"] == 1000.0
    assert _field(u["entity"], weight)["own"] == 5.0
    assert _topic(u, "veterancy")["sections"][0]["rows"][0]["path"] == xp    # the picked rows stay the same


def test_page_shows_the_topic_blocks():
    import os
    from coh2mod.editor import server
    from coh2mod.tests import v3js
    js = v3js.script_text()
    for needle in ("data.topics", "topicBody(", "topicSummary(", 'x.type === "bool"'):
        assert needle in js
