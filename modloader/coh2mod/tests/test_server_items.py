import json
import os
import shutil
import struct
import zlib

import pytest

from coh2mod import itemsig, server_items
from coh2mod.errors import RecipeError

STOCK = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "third_party", "ageLANServer", "server", "resources",
                     "responses", "coh2", "itemDefinitions.json")
ITEMS = {"items": [{"id": 990001, "name": "my_cmdr", "copy_of": 5922}]}


@pytest.fixture
def env(tmp_path, game):
    if not os.path.isfile(STOCK):
        pytest.skip("ageLANServer source list not found")
    srv = tmp_path / "srv"
    (srv / "resources" / "responses" / "coh2").mkdir(parents=True)
    (srv / "resources" / "userData" / "coh2").mkdir(parents=True)
    shutil.copy(STOCK, srv / "resources" / "responses" / "coh2" / "itemDefinitions.json")
    player = {"metadata": {"version": 0}, "data": {"items": {"metadata": {"version": 0}, "data": {
        "1468061823": {"Id": 1468061823, "Metadata": {}, "DefinitionId": 5922, "DurabilityCount": 1,
                       "CreationDate": "2026-10-03T07:40:30Z", "LocationId": 3, "TradeId": -1,
                       "PermissionFlags": 63, "MaxCharges": -1}}}}}
    (srv / "resources" / "userData" / "coh2" / "STEAM_1.json").write_text(json.dumps(player), encoding="utf-8")
    cache = tmp_path / "cache"
    cache.mkdir()
    raw = open(STOCK, "rb").read()
    (cache / server_items.CACHE_NAME).write_bytes(struct.pack("<II", 4, len(raw)) + zlib.compress(raw))
    mod = tmp_path / "mod"
    mod.mkdir()
    return {"srv": str(srv), "cache": str(cache), "mod": str(mod), "game": game, "raw": raw,
            "list": srv / "resources" / "responses" / "coh2" / "itemDefinitions.json",
            "player": srv / "resources" / "userData" / "coh2" / "STEAM_1.json",
            "cachefile": cache / server_items.CACHE_NAME}


def run(env, running=lambda exe: False):
    return server_items.apply(env["mod"], env["srv"], env["game"], cache_dir=env["cache"], running=running,
                              stamp="20261008-2300")


def with_items(env, items=ITEMS):
    with open(os.path.join(env["mod"], "server_items.json"), "w", encoding="utf-8") as f:
        json.dump(items, f)


def cache_list(env):
    d = env["cachefile"].read_bytes()
    assert struct.unpack("<I", d[:4])[0] == 4
    return zlib.decompress(d[8:])


def test_apply_adds_item_everywhere(env):
    with_items(env)
    lines = run(env)
    new = env["list"].read_bytes()
    key = itemsig.relic_key(env["game"])
    assert itemsig.check(new, key) and b'"id":990001,' in new
    assert cache_list(env) == new
    items = json.loads(env["player"].read_text(encoding="utf-8"))["data"]["items"]["data"]
    assert items["2000990001"]["DefinitionId"] == 990001 and items["2000990001"]["LocationId"] == 3
    assert os.path.isfile(str(env["list"]) + ".stock")
    assert os.path.isfile(str(env["list"]) + ".bak-2e-20261008-2300")
    assert len(lines) == 3


def test_apply_twice_is_quiet(env):
    with_items(env)
    run(env)
    before = sorted(os.listdir(os.path.dirname(env["list"])))
    lines = run(env)
    assert all("already right" in x for x in lines)
    assert sorted(os.listdir(os.path.dirname(env["list"]))) == before


def test_mod_without_items_restores_stock(env):
    with_items(env)
    run(env)
    os.remove(os.path.join(env["mod"], "server_items.json"))
    run(env)
    assert env["list"].read_bytes() == env["raw"]
    assert cache_list(env) == env["raw"]
    items = json.loads(env["player"].read_text(encoding="utf-8"))["data"]["items"]["data"]
    assert "2000990001" not in items and "1468061823" in items


def test_switch_mod_rebuilds_from_stock(env):
    with_items(env)
    run(env)
    with_items(env, {"items": [{"id": 990002, "name": "other", "copy_of": 5922}]})
    run(env)
    ids = {d["id"] for d in json.loads(env["list"].read_bytes())["itemDefinitions"]}
    assert 990002 in ids and 990001 not in ids
    items = json.loads(env["player"].read_text(encoding="utf-8"))["data"]["items"]["data"]
    assert "2000990002" in items and "2000990001" not in items


def test_refuse_when_server_runs_writes_nothing(env):
    with_items(env)
    snap = {p: env[p].read_bytes() for p in ("list", "player", "cachefile")}
    with pytest.raises(RecipeError, match="close the server window"):
        run(env, running=lambda exe: exe == "server.exe")
    assert {p: env[p].read_bytes() for p in snap} == snap


def test_refuse_when_game_runs(env):
    with_items(env)
    with pytest.raises(RecipeError, match="Company of Heroes 2 is running"):
        run(env, running=lambda exe: exe == "RelicCoH2.exe")


def test_apply_nothing_to_do_without_list(tmp_path, game):
    mod = tmp_path / "mod"
    mod.mkdir()
    assert server_items.apply(str(mod), str(tmp_path / "nosrv"), game, cache_dir=str(tmp_path / "c"),
                              running=lambda e: True) == ["server items: none"]


def test_refuse_list_not_stock_without_stock_copy(env):
    env["list"].write_bytes(env["raw"].replace(b'"id":5922,', b'"id":5923,', 1))
    with_items(env)
    with pytest.raises(RecipeError, match="not stock"):
        run(env)


def test_missing_cache_is_fine(env):
    os.remove(env["cachefile"])
    with_items(env)
    lines = run(env)
    assert any("game cache: none" in x for x in lines)


@pytest.mark.parametrize("item", [
    {"id": "990001", "name": "my_cmdr", "copy_of": 5922},
    {"id": 12345, "name": "my_cmdr", "copy_of": 5922},
    {"id": 990001, "name": 'a","available":0,"x":"', "copy_of": 5922},
    {"id": 990001, "name": "my_cmdr"},
])
def test_bad_server_items_file_refused_writes_nothing(env, item):
    # review F2: the mod file may be hand-edited or come from someone else
    with_items(env, {"items": [item]})
    snap = {p: env[p].read_bytes() for p in ("list", "player", "cachefile")}
    with pytest.raises(RecipeError, match="server_items.json"):
        run(env)
    assert {p: env[p].read_bytes() for p in snap} == snap


def test_corrupt_cache_is_rewritten(env):
    # review F3: a cut cache file must not stop play
    env["cachefile"].write_bytes(env["cachefile"].read_bytes()[:50])
    with_items(env)
    run(env)
    assert cache_list(env) == env["list"].read_bytes()


def test_player_file_keeps_go_layout(env):
    # ageLANServer writes compact JSON + "\n" (measured on the real player file 2026-10-09)
    u = json.loads(env["player"].read_bytes())
    env["player"].write_bytes(json.dumps(u, separators=(",", ":")).encode() + b"\n")
    with_items(env)
    run(env)
    out = env["player"].read_bytes()
    assert out.endswith(b"}\n") and b'": ' not in out and b", " not in out
