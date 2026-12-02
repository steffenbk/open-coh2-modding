"""v4 spec 3: the Start-from-stock-gun list. Real game files; cache in a module tmp folder."""
import glob
import json
import os
import shutil

import pytest

from coh2mod import gunlist


@pytest.fixture(scope="module")
def gun_cache(tmp_path_factory, catalog_dir):
    """Cache folder seeded with the session catalog and, when there is one, the user's soundfx index (reading every
    sound event takes minutes); the guns list itself is built here once."""
    from coh2mod import config
    d = str(tmp_path_factory.mktemp("guns"))
    for f in glob.glob(os.path.join(catalog_dir, "catalog-*.json")):
        shutil.copy(f, d)
    for home in (config.HOME, os.path.join(os.environ.get("APPDATA", ""), "coh2mod")):
        for f in glob.glob(os.path.join(home, "soundfx-*.json")):
            shutil.copy(f, d)
    return d


@pytest.fixture(scope="module")
def rows(fs, game, gun_cache):
    return gunlist.load(fs, game, cache_dir=gun_cache)


def test_gear_guns_control_count(fs, game, gun_cache):
    # build\gunmesh\probe_gunmesh.md: "in soldier gear: True: 86"
    assert len(gunlist._gear_guns(fs, game, gun_cache)) == 86


def test_guns_list(fs, game, gun_cache, rows):
    # probe_gunmesh.md "gear gun, roundtrip art_high: same-data: 61" minus art\armies\common\weapons\bazooka (shared
    # common gun, spec 1 out of scope) = 60 (checked row by row 2026-10-08), minus the 3 that are also a catalog
    # squad's own model (team weapons, spec 1 out of scope; build\gunmesh\guns_vs_squads.md) = 57
    assert len(rows) == 57
    names = {r["name"] for r in rows}
    assert {"rifle_mosin_nagant", "smg_ppsh41"} <= names
    assert not names & {"hmg_maxim", "hmg_dshk38", "granatwerfer_34"}
    assert "smg_mk2_sten" not in {n.lower() for n in names}         # TRIM mesh (probe_gunmesh.md B row), out of scope
    assert not any(r["rgm"].lower().startswith("art\\armies\\common\\") for r in rows)
    mosin = next(r for r in rows if r["name"] == "rifle_mosin_nagant")
    assert "mosin_nagant_rifle_conscript_mp" in mosin["used_by"] and mosin["verts"] == 513
    assert len(glob.glob(os.path.join(gun_cache, "guns-*-v2.json"))) == 1
    assert gunlist.load(fs, game, cache_dir=gun_cache) == rows           # second call from the cache


def test_cli_guns(game, gun_cache, rows, monkeypatch, capsys):
    from coh2mod import cli, config
    monkeypatch.setattr(config, "HOME", gun_cache)
    assert cli.main(["guns", "--game", game, "--json"]) == 0
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert len(last["rows"]) == len(rows)
