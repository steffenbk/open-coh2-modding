"""coh2mod soldier-anims list|import (spec docs\\superpowers\\specs\\2026-10-21-coh2-soldier-animations-design.md,
Design > Engine > CLI). Real game files only."""
import hashlib
import json

import pytest

from coh2mod import _deps, cli, rga, soldier_anims  # noqa: F401
import relic_chunky as rc

CONSCRIPT_ABP = r"art\armies\soviet\soldiers\conscript\conscript_newrifle.abp"
CONSCRIPT_RGM = r"art\armies\soviet\soldiers\conscript\conscript"
BASEMOTION = "art\\armies\\Common\\base\\basemotion\\basemotion"
RIFLE_NEW = "art\\armies\\Common\\weapons\\rifle_new\\rifle_new"
SMG = "art\\armies\\Common\\weapons\\sub_machine_guns\\sub_machine_guns"
MG42 = "art\\armies\\german\\weapons\\mg42_light\\mg42_light"
# measured 2026-10-21 (conscript tree): in basemotion, rifle_new and mg42_light, nowhere else
DUP = "aim\\crouch\\stop\\pivot\\left_135\\01"
RECIPE = '[unit.my_conscript_mp]\ncopy = "conscript_squad_mp"\n'


def _reader(fs):
    return lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None


def _files(fs):
    return soldier_anims.motion_files(_reader(fs), CONSCRIPT_ABP, lambda p: fs.has("art_high", p + ".rga"))


def _anims(fs, file):
    return rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", file + ".rga")))


def _run(capsys, *argv):
    code = cli.main(list(argv))
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.strip()]
    return code, lines


def _list(capsys, game, proj, source):
    code, lines = _run(capsys, "soldier-anims", "list", proj, source, "--json", "--game", game)
    assert code == 0, lines
    rows = [x for x in lines if "keys" in x]
    summary = lines[-1]
    return rows, summary


def _import(capsys, game, proj, source, picks, tmp_path, name="a.gltf"):
    pick = tmp_path / "pick.json"
    pick.write_text(json.dumps(picks), encoding="utf-8")
    out = str(tmp_path / name)
    code, lines = _run(capsys, "soldier-anims", "import", proj, source, out, "--pick", str(pick), "--json",
                       "--game", game)
    return code, lines, out


def _gltf(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def listed(fs, game, tmp_path_factory):
    """(rows, summary) of `list` for the stock conscript squad, once."""
    import io
    import sys
    from coh2mod import config
    mp = pytest.MonkeyPatch()
    mp.setattr(config, "INI", str(tmp_path_factory.mktemp("ini") / "coh2mod.ini"))
    proj = tmp_path_factory.mktemp("proj")
    (proj / "mod.toml").write_text('[mod]\nid = "t"\nname = "T"\nversion = "1"\nauthor = "t"\n', encoding="utf-8")
    old, buf = sys.stdout, io.StringIO()
    sys.stdout = buf
    try:
        code = cli.main(["soldier-anims", "list", str(proj), "conscript_squad_mp", "--json", "--game", game])
    finally:
        sys.stdout = old
        mp.undo()
    assert code == 0
    lines = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    return [x for x in lines if "keys" in x], lines[-1]


def test_list_conscript(fs, listed):
    rows, summary = listed
    files = _files(fs)
    assert len(files) == 20
    expected = {f: _anims(fs, f) for f in files}
    total = sum(len(a) for a in expected.values())
    assert total > 4000 and summary["count"] == total == len(rows)
    assert summary["files"] == files
    assert [r["file"] for r in rows] == [f for f in files for _ in expected[f]]
    first = rows[0]
    assert set(first) >= {"file", "name", "length", "keys", "also_in"}
    a0 = expected[files[0]][0]
    assert (first["name"], first["length"]) == (a0.name, pytest.approx(a0.length))
    assert first["keys"] == sum(len(c.times) for c in a0.channels)
    # the duplicate: in basemotion, rifle_new, mg42_light - each row lists the other two, in tree order
    got = {r["file"]: r["also_in"] for r in rows if r["name"] == DUP}
    assert got == {BASEMOTION: [RIFLE_NEW, MG42], RIFLE_NEW: [BASEMOTION, MG42], MG42: [BASEMOTION, RIFLE_NEW]}
    # a name in one file only
    only = next(r for r in rows if r["file"] == files[3])
    assert only["also_in"] == [x for x in files if x != files[3]
                               and any(a.name == only["name"] for a in expected[x])]


def test_list_by_unit_key_equals_stock_squad(make_project, game, capsys, listed):
    proj = make_project(RECIPE)
    rows, summary = _list(capsys, game, proj, "my_conscript_mp")
    assert summary == listed[1] and rows == listed[0]


def test_list_unknown_unit_is_an_error(make_project, game, capsys):
    proj = make_project(RECIPE)
    code, lines = _run(capsys, "soldier-anims", "list", proj, "no_such_squad_mp", "--json", "--game", game)
    assert code == 1 and lines[-1]["type"] == "error" and "no_such_squad_mp" in lines[-1]["msg"]


def test_list_names_round_trip(make_project, game, capsys, tmp_path, listed):
    """Names hold backslashes: list -> pick file (JSON) -> import -> glTF extras -> same strings."""
    rows, _ = listed
    rows = [r for r in rows if "\\" in r["name"]]
    picks = [[rows[0]["file"], rows[0]["name"]], [rows[400]["file"], rows[400]["name"]],
             [rows[-1]["file"], rows[-1]["name"]]]
    proj = make_project(RECIPE)
    code, lines, out = _import(capsys, game, proj, "my_conscript_mp", picks, tmp_path)
    assert code == 0, lines
    g = _gltf(out)
    mapping = g["scenes"][0]["extras"]["coh2"]["soldier_anims"]
    assert sorted((m["file"], m["anim"]) for m in mapping.values()) == sorted(map(tuple, picks))
    assert {a["name"] for a in g["animations"]} == set(mapping)
    for gname, m in mapping.items():
        assert gname == m["anim"]            # no duplicate name picked here: the stock name


def test_import_picks(fs, make_project, game, capsys, tmp_path, listed):
    rows, _ = listed
    third = next(r for r in rows if r["file"] == SMG and not r["also_in"])
    picks = [[BASEMOTION, DUP], [RIFLE_NEW, DUP], [SMG, third["name"]]]
    proj = make_project(RECIPE)
    code, lines, out = _import(capsys, game, proj, "my_conscript_mp", picks, tmp_path)
    assert code == 0, lines
    res = lines[-1]
    assert res["type"] == "result" and res["anims"] == 3 and res["out"] == out
    assert isinstance(res["skipped_channels"], int) and res["skipped_channels"] > 0     # IK / helper channels
    g = _gltf(out)
    x = g["scenes"][0]["extras"]["coh2"]
    assert [a["name"] for a in g["animations"]] == ["basemotion:" + DUP, "rifle_new:" + DUP, third["name"]]
    assert x["soldier_anims"] == {"basemotion:" + DUP: {"file": BASEMOTION, "anim": DUP},
                                  "rifle_new:" + DUP: {"file": RIFLE_NEW, "anim": DUP},
                                  third["name"]: {"file": SMG, "anim": third["name"]}}
    assert x["asset"] == "my_conscript_mp"
    # the rig is the union of the soldier, the picked files' models and the gear guns; it round-trips
    srcs = soldier_anims.rig_sources(fs, _reader(fs), CONSCRIPT_RGM, CONSCRIPT_ABP, [BASEMOTION, RIFLE_NEW, SMG])
    bones = soldier_anims.rig(srcs)
    assert soldier_anims.rig_matches(bones, x["rig"]) and len(x["rig"]) == len(bones)
    joints = g["skins"][0]["joints"]
    assert [g["nodes"][j]["name"] for j in joints] == [b[0] for b in bones]
    # preview meshes: soldier + main gun, skinned, flagged
    prev = [n for n in g["nodes"] if (n.get("extras", {}).get("coh2") or {}).get("preview")]
    assert len(prev) >= 2 and all("mesh" in n and n.get("skin") == 0 for n in prev)
    assert not any("preview" in (n.get("extras", {}).get("coh2") or {}) for n in g["nodes"][:len(joints) + 1])


def test_import_unknown_pick_is_an_error(make_project, game, capsys, tmp_path):
    proj = make_project(RECIPE)
    for picks, word in (([[BASEMOTION, "no\\such\\anim"]], "no\\such\\anim"),
                        ([["art\\armies\\Common\\weapons\\bazooka_zzz\\x", "a"]], "bazooka_zzz"),
                        ([[BASEMOTION, DUP], [BASEMOTION, DUP]], "twice")):
        code, lines, out = _import(capsys, game, proj, "my_conscript_mp", picks, tmp_path, "bad.gltf")
        assert code == 1 and lines[-1]["type"] == "error" and word in lines[-1]["msg"], lines
        assert not (tmp_path / "bad.gltf").exists()
    code, lines = _run(capsys, "soldier-anims", "import", proj, "my_conscript_mp", str(tmp_path / "b.gltf"),
                       "--pick", str(tmp_path / "missing.json"), "--json", "--game", game)
    assert code == 1 and lines[-1]["type"] == "error"


def test_names_fit_63(fs, make_project, game, capsys, tmp_path, listed):
    """Real names over 63 characters (Task 1: 106 on the whole game, longest 79) are shortened to exactly 63."""
    rows, _ = listed
    long_rows = [r for r in rows if len(r["name"]) > 63]
    assert len(long_rows) >= 4
    picks = [[r["file"], r["name"]] for r in long_rows[:4]]
    proj = make_project(RECIPE)
    code, lines, out = _import(capsys, game, proj, "my_conscript_mp", picks, tmp_path)
    assert code == 0, lines
    g = _gltf(out)
    mapping = g["scenes"][0]["extras"]["coh2"]["soldier_anims"]
    names = [a["name"] for a in g["animations"]]
    assert len(names) == len(set(names)) == 4 and all(len(n) <= 63 for n in names)
    for gname, m in mapping.items():
        full = m["anim"]
        assert len(gname) == 63 and gname == hashlib.sha1(full.encode()).hexdigest()[:8] + "~" + full[-54:]
    assert sorted((m["file"], m["anim"]) for m in mapping.values()) == sorted(map(tuple, picks))
    # the same long name from two files: prefixed first, then shortened from the prefixed name
    full = long_rows[0]["name"]
    two = soldier_anims.gltf_names([("art\\x\\a\\a", full), ("art\\y\\b\\b", full)])
    assert len(set(two)) == 2 and all(len(n) == 63 for n in two)
    for n, stem in zip(two, ("a", "b")):
        whole = stem + ":" + full
        assert n == hashlib.sha1(whole.encode()).hexdigest()[:8] + "~" + whole[-54:]
    assert soldier_anims.gltf_names([("art\\x\\a\\a", "n"), ("art\\y\\b\\b", "m")]) == ["n", "m"]
