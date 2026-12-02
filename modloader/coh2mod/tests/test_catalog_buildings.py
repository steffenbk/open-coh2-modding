"""Map-building catalog (buildings spec 6.4): one row per map-building ebps with a model, cached per game build."""
import collections
import json

from coh2mod import catalog

SETS = {"normandy_urban": 136, "ardenes_urban": 98, "normandy_industrial": 60, "ardenes_rural": 32,
        "eastern_rural": 24}


def test_scan_buildings_rows_and_sets(game, fs, tmp_path):
    rows, skipped = catalog.scan_buildings(game, fs)
    per_set = collections.Counter(r["set"] for r in rows)
    # every map-building ebps is a row or one skip reason; the sets sum to the row count
    assert sum(per_set.values()) == len(rows)
    # measured 2026-10-22: all 350 have a model (36+98+24+60+136 = 350), none skipped
    assert len(rows) + sum(skipped.values()) == 350 and not skipped
    assert dict(per_set) == SETS
    house = next(r for r in rows if r["building"] == "multisub_3x3x2_01")
    assert house == {"building": "multisub_3x3x2_01", "set": "ardenes_rural",
                     "model": r"environment\buildings\ardenes_rural\buildings\multisub_3x3x2_01\multisub_3x3x2_01"
                              r"\multisub_3x3x2_01",
                     "rgm": r"art\environment\buildings\ardenes_rural\buildings\multisub_3x3x2_01\multisub_3x3x2_01"
                            r"\multisub_3x3x2_01.rgm",
                     "ebps": r"attrib\ebps\environment\art_ambient\buildings\ardenes_rural\buildings"
                             r"\multisub_3x3x2_01\multisub_3x3x2_01.rgd"}


def test_load_buildings_caches(game, fs, tmp_path, monkeypatch):
    rows = catalog.load_buildings(game, str(tmp_path), fs=fs)
    path = catalog.buildings_cache_path(game, str(tmp_path))
    with open(path, encoding="utf-8") as f:
        assert json.load(f)["rows"] == rows
    monkeypatch.setattr(catalog, "scan_buildings", lambda *a, **k: (_ for _ in ()).throw(AssertionError("rescan")))
    assert catalog.load_buildings(game, str(tmp_path)) == rows
