import json
import os

import pytest

from coh2mod import build, paths
from coh2mod.errors import BuildFailed
from coh2mod.parts import commanders

CMDR = '''
[commander.my_cmdr]
copy = "conscripts_support_tactics"
name = "My Commander"
description = "Test commander."
'''


def _built(make_project, game, tmp_path, recipe=CMDR):
    d = make_project(recipe)
    res = build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    return d, res


def _fails(make_project, game, tmp_path, recipe):
    """str(BuildFailed) is only 'N error(s)': the joined error texts."""
    with pytest.raises(BuildFailed) as e:
        _built(make_project, game, tmp_path, recipe)
    return "\n".join(str(x) for x in e.value.errors)


def test_commander_built_in_race_folder_with_id_and_text(make_project, game, tmp_path):
    d = make_project(CMDR)
    res = build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    staged = os.path.join(d, ".build", "attrib", "attrib", "commander", "soviet", "my_cmdr.rgd")
    assert os.path.isfile(staged)
    from coh2mod.stock import parse_rgd
    rgd = parse_rgd(open(staged, "rb").read())
    assert paths.resolve(rgd.root, commanders.SERVER_ID_PATH).value == 990001
    assert paths.resolve(rgd.root, "0xC687A189.0x776902BE").value == "my_cmdr"
    assert paths.resolve(rgd.root, "0xC687A189.name").value >= 20_000_001
    assert paths.resolve(rgd.root, "0x913614F7").value >= 20_000_001   # pbgid
    items = json.load(open(os.path.join(res.mod_dir, "server_items.json"), encoding="utf-8"))
    assert items == {"items": [{"id": 990001, "name": "my_cmdr", "copy_of": 5922}]}
    assert any("commander my_cmdr: id 990001, copy of conscripts_support_tactics, 5 slots" in r for r in res.report)


def test_slots_rewritten(make_project, game, tmp_path):
    d, res = _built(make_project, game, tmp_path, CMDR + 'slots = ["kv1_unlock", "rapid_conscription"]\n')
    from coh2mod.stock import parse_rgd
    rgd = parse_rgd(open(os.path.join(d, ".build", "attrib", "attrib", "commander", "soviet", "my_cmdr.rgd"),
                         "rb").read())
    t = paths.resolve(rgd.root, "0xC687A189.0x829C471D")
    assert [c.value for c in t.value] == ["kv1_unlock", "rapid_conscription"]
    assert len({c.hash for c in t.value}) == 1


@pytest.mark.parametrize("extra,msg", [
    ('slots = ["conscript_squad_mp"]\n', "not a commander ability"),
    ('slots = []\n', "1 to 5"),
    ('slots = ["kv1_unlock","kv1_unlock","kv1_unlock","kv1_unlock","kv1_unlock","kv1_unlock"]\n', "1 to 5"),
])
def test_bad_slots_refused(make_project, game, tmp_path, extra, msg):
    assert msg in _fails(make_project, game, tmp_path, CMDR + extra)


def test_copy_must_be_a_commander(make_project, game, tmp_path):
    assert "not a stock commander" in _fails(make_project, game, tmp_path,
                                             '[commander.my_cmdr]\ncopy = "conscript_squad_mp"\n')


def test_key_may_not_be_stock_stem(make_project, game, tmp_path):
    assert "already a stock" in _fails(make_project, game, tmp_path,
                                       '[commander.conscripts_support_tactics]\ncopy = "conscripts_support_tactics"\n')


def test_unknown_field(make_project, game, tmp_path):
    assert "unknown field 'icon'" in _fails(make_project, game, tmp_path, CMDR + 'icon = "x.png"\n')


def test_server_id_stable_and_not_stock(make_project, game, tmp_path):
    two = CMDR + '\n[commander.b_cmdr]\ncopy = "conscripts_support_tactics"\n'
    d, res = _built(make_project, game, tmp_path, two)
    first = json.load(open(os.path.join(res.mod_dir, "server_items.json")))["items"]
    res2 = build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert json.load(open(os.path.join(res2.mod_dir, "server_items.json")))["items"] == first
    assert sorted(i["id"] for i in first) == [990001, 990002]
    from coh2mod.ids import Lock
    lk = Lock(str(tmp_path / "x.lock"))
    assert lk.server_item("k", taken={990001, 990002}) == 990003


def test_mod_without_commander_writes_no_server_items(make_project, game, tmp_path):
    d, res = _built(make_project, game, tmp_path, '[unit.conscript_soldier_mp]\ncost = { manpower = 20 }\n')
    assert not os.path.exists(os.path.join(res.mod_dir, "server_items.json"))
