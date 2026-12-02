import json

from coh2mod import catalog, cli


def test_stock_texts(game):
    assert catalog.stock_texts(game)["11006679"] == "Conscript Infantry Squad"


def test_conscript_row(catalog_rows):
    r = catalog.by_squad(catalog_rows)["conscript_squad_mp"]
    assert r["name"] == "Conscript Infantry Squad" and r["faction"] == "soviet" and r["kind"] == "soldier"
    assert r["entity"] == "conscript_soldier_mp"
    assert r["model"] == r"armies\soviet\soldiers\conscript\conscript_newrifle" and r["mesh"] == "conscript"
    assert r["rgm"] == r"art\armies\soviet\soldiers\conscript\conscript.rgm"
    assert r["cost"] == {"manpower": 40.0}
    assert r["building"] == "hq_mp" and 12 not in r["free_slots"] and r["free_slots"]


def test_t34_row(catalog_rows):
    r = catalog.by_squad(catalog_rows)["t_34_76_squad_mp"]
    assert r["name"] == "T-34/76 Medium Tank" and r["kind"] == "vehicle" and r["mesh"] == "t34_76"
    assert r["building"] == "tank_depot_mp"


def test_counts_with_checksum(catalog_rows, catalog_dir, game):
    # measured 2026-10-04: 474 sbps, 325 with a model chain (planning probe)
    assert len(catalog_rows) == 325
    cache = json.load(open(catalog.cache_path(game, catalog_dir), encoding="utf-8"))
    assert len(cache["rows"]) + sum(cache["skipped"].values()) == 474


def test_cache_is_used(catalog_dir, game, monkeypatch):
    monkeypatch.setattr(catalog, "scan", lambda *a, **k: 1 / 0)
    assert len(catalog.load(game, cache_dir=catalog_dir)) == 325


def test_corrupt_cache_is_rescanned(game, tmp_path, monkeypatch):
    fake = [{"squad": "x_squad_mp"}]
    monkeypatch.setattr(catalog, "scan", lambda *a, **k: (fake, {}))
    path = catalog.cache_path(game, str(tmp_path))
    for bad in ('{"rows": [{"squ', '{"no_rows": 1}'):
        with open(path, "w", encoding="utf-8") as f:
            f.write(bad)
        assert catalog.load(game, cache_dir=str(tmp_path)) == fake
        assert json.load(open(path, encoding="utf-8"))["rows"] == fake
    assert [p.name for p in tmp_path.iterdir()] == [path.rsplit("\\", 1)[-1]]


def test_cli_json_catalog(catalog_rows, game, monkeypatch, capsys):
    monkeypatch.setattr(catalog, "load", lambda *a, **k: catalog_rows[:3])
    assert cli.main(["catalog", "--game", game, "--json"]) == 0
    last = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert last["type"] == "result" and len(last["rows"]) == 3 and "squad" in last["rows"][0]
