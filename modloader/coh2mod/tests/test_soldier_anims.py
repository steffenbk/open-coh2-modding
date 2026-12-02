"""Soldier animations engine core: motion files, union rig, bones-list anim functions, per-channel merge (spec
docs\\superpowers\\specs\\2026-10-21-coh2-soldier-animations-design.md, Design > Engine). Real game files only."""
import json
import math

import numpy as np
import pytest

from coh2mod import _deps, abp, anim_gltf, rga, soldier_anims  # noqa: F401
import relic_chunky as rc

CONSCRIPT_ABP = r"art\armies\soviet\soldiers\conscript\conscript_newrifle.abp"
GREN_ABP = r"art\armies\german\soldiers\grenadier\grenadier.abp"
CONSCRIPT = r"art\armies\soviet\soldiers\conscript\conscript"
RIFLE_NEW = r"art\armies\common\weapons\rifle_new\rifle_new"
MOSIN = r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant"
FIRE = "aim\\crouch\\fast\\fire\\fire"          # rifle_new anim with rig_world / ctrl_* / helper IK channels
T34 = r"art\armies\soviet\vehicles\t34_76\t34_76"
C = "art\\armies\\common\\"
# build\anim\probe_soldier_anims.md: the motion tree lists, in order
NEW_TREE = [C + "base\\basemotion\\basemotion", C + "base\\basematerial\\basematerial", C + "base\\basehead\\basehead",
            C + "weapons\\bazooka\\bazooka", C + "weapons\\flamethrowers\\flamethrowers", C + "weapons\\grenade\\grenade",
            C + "weapons\\pistol\\pistol", C + "weapons\\rifle_new\\rifle_new",
            C + "weapons\\sub_machine_guns\\sub_machine_guns", C + "props\\sandbag\\sandbag",
            C + "props\\shovel_digin\\shovel_digin", C + "props\\fire\\fire",
            "art\\armies\\german\\weapons\\mg42_light\\mg42_light"]
COMPLETE_TREE = [x if "rifle_new" not in x else C + "weapons\\rifle\\rifle" for x in NEW_TREE if "pistol" not in x]
# build\anim\soldier_gate_pick.md (20 files) / measured 2026-10-21: what the soldier .abp reaches after its tree
CONSCRIPT_REST = ["art\\armies\\soviet\\props\\demolitions\\demolitions", C + "props\\mine_detector\\mine_detector",
                  C + "props\\blow_torch\\blow_torch", C + "props\\wire_cutters\\wire_cutters", C + "props\\spool\\spool",
                  C + "weapons\\mine\\mine", "art\\armies\\soviet\\props\\parachute\\parachute"]
GREN_REST = ["art\\armies\\german\\weapons\\panzerfaust_100\\panzerfaust_100", C + "props\\medic_kit\\medic_kit"]


def _reader(fs):
    return lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None


def _has_rga(fs):
    return lambda rel: fs.has("art_high", rel + ".rga")


def _rgm(fs, rel):
    return rc.ChunkyFile.parse(fs.read_group("art_high", rel + ".rgm"))


@pytest.fixture(scope="module")
def models(fs):
    return [_rgm(fs, r) for r in (CONSCRIPT, RIFLE_NEW, MOSIN)]


@pytest.fixture(scope="module")
def bones(models):
    return soldier_anims.rig(models)


@pytest.fixture(scope="module")
def fire(fs):
    return next(a for a in rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", RIFLE_NEW + ".rga")))
                if a.name == FIRE)


def _low(xs):
    return [x.lower() for x in xs]


def test_motion_files_conscript_and_grenadier(fs):
    """The motion tree's files come first in tree order (probe table), then the rest the soldier .abp reaches."""
    con = soldier_anims.motion_files(_reader(fs), CONSCRIPT_ABP, _has_rga(fs))
    gren = soldier_anims.motion_files(_reader(fs), GREN_ABP, _has_rga(fs))
    assert _low(con[:13]) == _low(NEW_TREE) and _low(gren[:12]) == _low(COMPLETE_TREE)
    assert _low(con) == _low(NEW_TREE + CONSCRIPT_REST) and len(con) == 20
    assert _low(gren) == _low(COMPLETE_TREE + GREN_REST) and len(gren) == 14
    assert len(set(_low(con))) == len(con)
    # the rel is given as abp.resolve gives it (the archive spells "Common")
    assert con[7] == "art\\armies\\Common\\weapons\\rifle_new\\rifle_new"


def test_rig_union(models, bones):
    sold = anim_gltf.bind(models[0])
    names = [b[0] for b in bones]
    assert len(set(_low(names))) == len(names)
    assert names[:29] == [b[0] for b in sold] and len(sold) == 29
    assert names[29:31] == ["rifle_bone", "rifle_magbone"] and names[-1] == "mosin_nagant_bone"
    assert len(names) == 29 + 16 + 1          # rifle_new adds the weapon bones + 14 finger bones, mosin one bone
    by = {b[0]: b for b in bones}
    assert names[by["rifle_bone"][1]] == "metarig_ribcage"
    assert names[by["rifle_magbone"][1]] == "rifle_bone" and names[by["mosin_nagant_bone"][1]] == "rifle_bone"
    for k, (_, parent, R, p) in enumerate(bones):
        assert parent < k
    # first owner's bind: the soldier's own, and rifle_bone from rifle_new (not mosin)
    for k, (n, _, R, p) in enumerate(sold):
        assert np.array_equal(bones[k][2], R) and np.array_equal(bones[k][3], p)
    rn = {b[0]: b for b in anim_gltf.bind(models[1])}
    assert np.array_equal(by["rifle_bone"][2], rn["rifle_bone"][2])
    assert np.array_equal(by["rifle_bone"][3], rn["rifle_bone"][3])


def test_rig_parent_missing_raises(monkeypatch):
    fake = [("a", -1, np.eye(3), np.zeros(3)), ("b", 5, np.eye(3), np.zeros(3))]
    monkeypatch.setattr(anim_gltf, "bind", lambda cf: fake)
    with pytest.raises(ValueError) as e:
        soldier_anims.rig([object()])
    assert "b" in str(e.value)


def test_rig_sources_order(fs, bones):
    srcs = soldier_anims.rig_sources(fs, _reader(fs), CONSCRIPT + ".rgm", CONSCRIPT_ABP, [RIFLE_NEW])
    assert len(srcs) > 3
    rig = soldier_anims.rig(srcs)
    names = [b[0] for b in rig]
    assert names[:len(bones) - 1] == [b[0] for b in bones][:-1]      # soldier, rifle_new, then the gear guns
    assert "mosin_nagant_bone" in names and "lmg_gun_bone" in names


def _list_of(cf, anims):
    return {a.name: sorted(anim_gltf.tracks(cf, a)) for a in anims if anim_gltf.tracks(cf, a)}


def test_bones_variants_equal_old(fs, tmp_path):
    t34 = _rgm(fs, T34)
    stock = rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", T34 + ".rga")))
    b = anim_gltf.bind(t34)
    for a in stock:
        assert json.dumps(anim_gltf.tracks(t34, a)) == json.dumps(anim_gltf.tracks_b(b, a)), a.name
    p = tmp_path / "a.gltf"
    anim_gltf.write(t34, T34 + ".rgm", stock, str(p))
    g = json.loads(p.read_text())
    listed = _list_of(t34, stock)
    g["scenes"][0]["extras"]["coh2"]["anims"] = listed
    p.write_text(json.dumps(g))
    old, new = anim_gltf.from_gltf(t34, str(p)), anim_gltf.from_gltf_b(b, str(p), listed)
    assert len(old) == len(new) == 52
    for x, y in zip(old, new):
        assert (x.name, x.length, rga.dump_chrc(x.channels)) == (y.name, y.length, rga.dump_chrc(y.channels))
    by = {a.name: a for a in stock}
    flags = [anim_gltf.unchanged(t34, by[a.name], a) for a in new]
    assert flags == [anim_gltf.unchanged_b(b, by[a.name], a) for a in new] and all(flags)
    swapped = [anim_gltf.unchanged(t34, x, y) for x, y in zip(stock, stock[1:])]
    assert swapped == [anim_gltf.unchanged_b(b, x, y) for x, y in zip(stock, stock[1:])] and not all(swapped)


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _reencode(bones, anim, ch):
    """ch -> glTF track (tracks_b) -> back to an .rga channel, the way the export path does it."""
    name = ch.name[5:]
    secs, quats, trans = anim_gltf.tracks_b(bones, rga.Anim(anim.name, anim.length, [ch]))[name]
    k = [b[0].lower() for b in bones].index(name.lower())
    return anim_gltf._channel(bones, anim_gltf._mirrored_world(bones), k, secs, quats, trans, anim.length)


def _bone_chans(bones, anim):
    return [c for c in anim.channels if anim_gltf._bone_index(bones, c) is not None]


def _deg(q0, q1):
    d = abs(float(np.dot(np.asarray(q0) / np.linalg.norm(q0), np.asarray(q1) / np.linalg.norm(q1))))
    return math.degrees(2 * math.acos(min(1.0, d)))


def test_merge_keeps_untouched_channels_byte_equal(bones, fire):
    assert any(c.name.lower().startswith("bone:helper_") for c in fire.channels)
    bc = _bone_chans(bones, fire)
    keep1, keep2, ed = bc[0], bc[1], bc[2]
    r1, r2 = _reencode(bones, fire, keep1), _reencode(bones, fire, keep2)
    assert anim_gltf.channel_unchanged(bones, keep1, r1, fire.length, fire.length)
    assert anim_gltf.channel_unchanged(bones, keep2, r2, fire.length, fire.length)
    h = math.radians(30) / 2
    quats = [list(q) for q in ed.rotations()]
    quats[-1] = list(_qmul(quats[-1], (0.0, math.sin(h), 0.0, math.cos(h))))
    edited = rga.bone_channel(ed.name, ed.times, quats, ed.positions() if ed.type != 3 else None)
    assert not anim_gltf.channel_unchanged(bones, ed, edited, fire.length, fire.length)
    new = rga.Anim(fire.name, fire.length, [r1, edited, r2])
    m = soldier_anims.merge_channels(bones, fire, new)
    assert (m.name, m.length, m.info, m.info_version) == (fire.name, fire.length, fire.info, fire.info_version)
    assert len(m.channels) == len(fire.channels)
    for s, got in zip(fire.channels, m.channels):
        if s is ed:
            assert got is not s and got.name == s.name
            assert _deg(got.rotations()[-1], quats[-1]) < 0.1 and _deg(got.rotations()[-1], s.rotations()[-1]) > 29
        else:
            assert got is s and rga.dump_chrc([got]) == rga.dump_chrc([s])
    assert soldier_anims.merge_channels(bones, fire, rga.Anim(fire.name, fire.length, [r1, r2])) is fire
    assert soldier_anims.merge_channels(bones, None, new) is new


def test_merge_adds_channel_for_new_bone(bones, fire):
    """A bone the stock anim does not key gets its new channel appended; all stock channels stay as they are."""
    bc = _bone_chans(bones, fire)
    gone = bc[3]
    stock = rga.Anim(fire.name, fire.length, [c for c in fire.channels if c is not gone], fire.info,
                     fire.info_version)
    add = _reencode(bones, fire, gone)
    add = rga.Channel(gone.name.upper(), add.type, add.weight, add.times, add.data)     # case differs
    m = soldier_anims.merge_channels(bones, stock, rga.Anim(fire.name, fire.length, [add, _reencode(bones, fire, bc[0])]))
    assert len(m.channels) == len(stock.channels) + 1
    assert all(x is y for x, y in zip(m.channels, stock.channels))
    assert m.channels[-1].data == add.data and m.channels[-1].name.lower() == gone.name.lower()


def test_merge_length_rule(bones, fire):
    """Step 3 rule: an edited anim ending within KEEP_LENGTH of stock keeps the stock length, its key times fitted;
    a clearly longer one takes its own length."""
    bc = _bone_chans(bones, fire)
    h = math.radians(30) / 2
    quats = [list(q) for q in bc[0].rotations()]
    quats[-1] = list(_qmul(quats[-1], (0.0, math.sin(h), 0.0, math.cos(h))))
    ed = rga.bone_channel(bc[0].name, bc[0].times, quats, bc[0].positions() if bc[0].type != 3 else None)
    m = soldier_anims.merge_channels(bones, fire, rga.Anim(fire.name, fire.length + 0.03, [ed]))
    assert m.length == fire.length and max(m.channels[fire.channels.index(bc[0])].times) <= 1.0
    m = soldier_anims.merge_channels(bones, fire, rga.Anim(fire.name, fire.length + 1.0, [ed]))
    assert m.length == pytest.approx(fire.length + 1.0) and m.name == fire.name


def test_rig_extras_round_trip_and_rotation_change_detected(bones):
    ex = soldier_anims.rig_extras(bones)
    ex = json.loads(json.dumps(ex))
    assert len(ex) == len(bones) and ex[0]["parent"] is None
    assert ex[[e["name"] for e in ex].index("rifle_bone")]["parent"] == "metarig_ribcage"
    assert soldier_anims.rig_matches(bones, ex)
    k = [b[0] for b in bones].index("metarig_rarmupper1")
    a = math.radians(1.0)
    Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    turned = list(bones)
    n, p, R, pos = bones[k]
    turned[k] = (n, p, R @ Rz, pos)
    assert not soldier_anims.rig_matches(turned, ex)
    moved = list(bones)
    moved[k] = (n, p, R, pos + np.array([0.0, 1e-3, 0.0]))
    assert not soldier_anims.rig_matches(moved, ex)
    assert not soldier_anims.rig_matches(bones[:-1], ex)
