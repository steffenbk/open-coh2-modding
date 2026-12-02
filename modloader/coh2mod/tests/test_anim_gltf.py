""".rga anims as glTF animations on the model's translation-only bones (spec
docs\\superpowers\\specs\\2026-10-09-coh2-rga-animations-design.md, step 2). Real game files only."""
import json
import math

import numpy as np
import pytest

from coh2mod import _deps, anim_gltf, rga  # noqa: F401
import relic_chunky as rc

GREN = r"art\armies\german\soldiers\grenadier\grenadier.rgm"
WEHR = r"art\armies\german\soldiers\wehrmacht\wehrmacht.rga"
PARA = r"art\armies\aef\soldiers\paratrooper\paratrooper.rga"   # 12 anims on the same rig
T34 = r"art\armies\soviet\vehicles\t34_76\t34_76"
S = np.diag([-1.0, 1.0, 1.0])


@pytest.fixture(scope="module")
def gren(fs):
    return rc.ChunkyFile.parse(fs.read_group("art_high", GREN))


@pytest.fixture(scope="module")
def wehr(fs):
    return rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", WEHR)))


def _qmat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _m4(R, p):
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = R, p
    return m


def test_bones_at_bind_get_identity(gren, wehr):
    a = next(x for x in wehr if x.name == "dirt_wehrmacht_body")
    tr = anim_gltf.tracks(gren, a)
    bind = {b[0].lower(): b for b in anim_gltf.bind(gren)}
    still = 0
    for c in a.channels:
        b = bind.get(c.name[5:].lower())
        if b is None or c.type not in (3, 4, 5):
            continue
        dot = abs(float(np.dot(c.rotations()[0], anim_gltf._quat(b[2]))))
        if math.degrees(2 * math.acos(min(1.0, dot))) < 0.05:      # key == bind (f32 acos noise ~0.02 deg)
            q = tr[b[0]][1][0]
            assert math.degrees(2 * math.acos(min(1.0, abs(q[3])))) < 0.05, c.name
            assert tr[b[0]][2][0] == pytest.approx(list(S @ b[3] if b[1] < 0 else _rest(gren, b)), abs=1e-5)
            still += 1
    assert still == 28         # 2026-10-09: 28 of 49 grenadier bones within 0.05 deg of bind


def _rest(cf, b):
    """The glTF node translation of bone b (open_model: mirrored world offset from the parent)."""
    W = {}
    for name, parent, R, p in anim_gltf.bind(cf):
        W[name] = _m4(R, p) if parent < 0 else W[anim_gltf.bind(cf)[parent][0]] @ _m4(R, p)
    parent = anim_gltf.bind(cf)[b[1]][0]
    return S @ (W[b[0]][:3, 3] - W[parent][:3, 3])


@pytest.fixture(scope="module")
def para(fs):
    return rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", PARA)))


@pytest.mark.parametrize("anim", ["dirt_wehrmacht_body", 0, 7, 9])
def test_gltf_world_times_ibm_is_the_game_skinning_mirrored(gren, wehr, para, anim):
    """world_gltf * IBM == S W_anim W_bind^-1 S for every bone (first key of each channel)."""
    a = wehr[0] if isinstance(anim, str) else para[anim]
    tr = anim_gltf.tracks(gren, a)
    keys = {c.name[5:].lower(): c for c in a.channels if c.type in (3, 4, 5)}
    bind = anim_gltf.bind(gren)
    Wb, Wa, G = [], [], []
    for name, parent, R, p in bind:
        c = keys.get(name.lower())
        Ra, pa = (_qmat(c.rotations()[0]), np.array(c.positions()[0]) if c.type != 3 else p) if c else (R, p)
        Lb, La = _m4(R, p), _m4(Ra, pa)
        Wb.append(Lb if parent < 0 else Wb[parent] @ Lb)
        Wa.append(La if parent < 0 else Wa[parent] @ La)
        rest = S @ p if parent < 0 else S @ (Wb[-1][:3, 3] - Wb[parent][:3, 3])
        if name in tr:
            q, t = tr[name][1][0], tr[name][2][0]
            loc = _m4(_qmat(q), t)
        else:
            loc = _m4(np.eye(3), rest)
        G.append(loc if parent < 0 else G[parent] @ loc)
    S4 = np.diag([-1.0, 1, 1, 1])
    n = 0
    for k, (name, _, _, _) in enumerate(bind):
        ibm = _m4(np.eye(3), -(S @ Wb[k][:3, 3]))
        want = S4 @ Wa[k] @ np.linalg.inv(Wb[k]) @ S4
        assert G[k] @ ibm == pytest.approx(want, abs=2e-4), name
        n += 1
    assert n == 49


def test_tracks_use_seconds_and_skip_unknown_channels(gren, para):
    a = para[7]
    tr = anim_gltf.tracks(gren, a)
    c = next(c for c in a.channels if c.name[5:] in tr)
    assert tr[c.name[5:]][0] == pytest.approx([t * a.length for t in c.times])
    names = {b[0] for b in anim_gltf.bind(gren)}
    assert set(tr) <= names


def test_write_makes_one_gltf_animation_per_anim(gren, para, tmp_path):
    out = tmp_path / "a.gltf"
    info = anim_gltf.write(gren, GREN, para[:3], str(out))
    g = json.loads(out.read_text())
    assert [x["name"] for x in g["animations"]] == [a.name for a in para[:3]]
    assert info["anims"] == 3 and "meshes" not in g
    joints = [g["nodes"][j]["name"] for j in g["skins"][0]["joints"]]
    assert set(b[0] for b in anim_gltf.bind(gren)) <= set(joints)
    for an in g["animations"]:
        for ch in an["channels"]:
            assert ch["target"]["path"] in ("rotation", "translation")
            assert g["nodes"][ch["target"]["node"]]["name"] in joints


def test_t34_tracks_match_its_bones(fs):
    cf = rc.ChunkyFile.parse(fs.read_group("art_high", T34 + ".rgm"))
    anims = rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", T34 + ".rga")))
    a = next(x for x in anims if x.name == "vehicle\\engine_hatch_open")
    tr = anim_gltf.tracks(cf, a)
    assert "bone_engine_hatch" in {n.lower() for n in tr}


def _cli(args, capsys):
    from coh2mod import cli
    code = cli.main(args + ["--json"])
    return code, [json.loads(x) for x in capsys.readouterr().out.splitlines()]


def test_cli_anims_takes_the_rga_beside_the_model(game, tmp_path, capsys):
    out = tmp_path / "t.gltf"
    code, lines = _cli(["anims", "armies/soviet/vehicles/t34_76/t34_76", str(out), "--game", game], capsys)
    assert code == 0 and lines[-1]["type"] == "result"
    g = json.loads(out.read_text())
    assert lines[-1]["anims"] == len(g["animations"]) > 10
    assert r"vehicle\engine_hatch_open" in [a["name"] for a in g["animations"]]


def test_cli_anims_with_another_rga(game, fs, tmp_path, capsys):
    local = tmp_path / "p.rga"
    local.write_bytes(fs.read_group("art_high", PARA))
    for src in (PARA, str(local)):
        out = tmp_path / "g.gltf"
        code, lines = _cli(["anims", GREN, str(out), "--rga", src, "--game", game], capsys)
        assert code == 0 and lines[-1]["anims"] == 12, src


def test_cli_anims_without_an_rga_says_how(game, tmp_path, capsys):
    code, lines = _cli(["anims", GREN, str(tmp_path / "x.gltf"), "--game", game], capsys)
    assert code == 1 and "--rga" in lines[-1]["msg"]


def _expected(cf, anim, key, rest_bl):
    """Blender world-space posed (head, tail) per bone with each channel at key index. glTF (x, y, z) is Blender
    (x, -z, y); the rest tail comes from Blender (its own bone heuristic) and moves with the bone's glTF world."""
    tr = anim_gltf.tracks(cf, anim)
    G, out, Wb = [], {}, []
    for name, parent, R, p in anim_gltf.bind(cf):
        Wb.append(_m4(R, p) if parent < 0 else Wb[parent] @ _m4(R, p))
        rest = S @ p if parent < 0 else S @ (Wb[-1][:3, 3] - Wb[parent][:3, 3])
        loc = _m4(_qmat(tr[name][1][key]), tr[name][2][key]) if name in tr else _m4(np.eye(3), rest)
        G.append(loc if parent < 0 else G[parent] @ loc)
        T = S @ Wb[-1][:3, 3]                                  # rest world position in glTF
        tx, ty, tz = rest_bl[name][1]
        tail = G[-1][:3, :3] @ (np.array([tx, tz, -ty]) - T) + G[-1][:3, 3]
        out[name] = [[G[-1][0, 3], -G[-1][2, 3], G[-1][1, 3]], [tail[0], -tail[2], tail[1]]]
    return out


@pytest.mark.parametrize("model, src, n", [(GREN, PARA, 12), (T34 + ".rgm", T34 + ".rga", None)])
def test_blender_puts_the_anims_on_the_model_armature(fs, run_blender, tmp_path, model, src, n):
    from coh2mod import model_gltf
    from coh2mod.tests.test_addon_blender import ADDON
    import os
    cf = rc.ChunkyFile.parse(fs.read_group("art_high", model))
    anims = rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", src)))
    m, a, res = tmp_path / "m.gltf", tmp_path / "a.gltf", tmp_path / "r.json"
    model_gltf.open_model(cf, model, str(m))
    anim_gltf.write(cf, model, anims, str(a))
    run_blender(os.path.join(os.path.dirname(__file__), "blender_scripts", "anim_import.py"),
                [os.path.dirname(ADDON), m, a, res], tmp_path)
    r = json.loads(res.read_text())
    assert sorted(r["actions"]) == sorted(a.name for a in anims if anim_gltf.tracks(cf, a))
    assert n is None or len(r["actions"]) == n
    checked = 0
    for an in anims:
        tr = anim_gltf.tracks(cf, an)
        if not tr:
            continue                        # no channel for this model's bones: no action
        got = r["actions"][an.name]
        if any(t[0][0] != 0 or len(t[0]) > 1 and abs(t[0][-1] - an.length) > 1e-4 for t in tr.values()):
            continue                        # a channel not spanning the whole anim (1 key = held for all of it)
        assert set(got["bones"]) == set(tr)
        for key, frame in ((0, got["frames"][0]), (-1, got["frames"][1])):
            want = _expected(cf, an, key, r["rest"])
            pose = got["poses"][str(frame)]
            for bone, (head, tail) in want.items():
                assert pose[bone][0] == pytest.approx(head, abs=1e-3), (an.name, bone, key)
                assert pose[bone][1] == pytest.approx(tail, abs=1e-3), (an.name, bone, key, "tail")
        checked += 1
    assert checked >= 3


def test_blender_import_animations_button(fs, game, run_blender, tmp_path, para):
    from coh2mod import model_gltf
    from coh2mod.tests.test_addon_blender import addons_copy, engine_env
    import os
    m = tmp_path / "m.gltf"
    model_gltf.open_model(rc.ChunkyFile.parse(fs.read_group("art_high", GREN)), GREN, str(m))
    run_blender(os.path.join(os.path.dirname(__file__), "blender_scripts", "anim_op.py"),
                [addons_copy(tmp_path), game, m, PARA, "|".join(a.name for a in para)], tmp_path, engine_env())
