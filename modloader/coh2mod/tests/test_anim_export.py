""".rga export: glTF animations (Blender actions) back to .rga keys and merged into a model's .rga (spec
docs\\superpowers\\specs\\2026-10-09-coh2-rga-animations-design.md, step 3). Real game files only."""
import json
import os
import math
import struct

import numpy as np
import pytest

from coh2mod import _deps, anim_gltf, rga  # noqa: F401
import relic_chunky as rc

T34 = r"art\armies\soviet\vehicles\t34_76\t34_76"
FIRE = "weapons\\main_gun_fire"


@pytest.fixture(scope="module")
def t34(fs):
    return rc.ChunkyFile.parse(fs.read_group("art_high", T34 + ".rgm"))


@pytest.fixture(scope="module")
def t34_rga(fs):
    return fs.read_group("art_high", T34 + ".rga")


@pytest.fixture
def stock(t34_rga):
    return rga.read(rc.ChunkyFile.parse(t34_rga))


def _gltf_with_list(cf, anims, path, bones=None):
    """anim_gltf.write + the scene list the add-on writes: {anim: [bones]} (default: every bone of its tracks)."""
    anim_gltf.write(cf, T34 + ".rgm", anims, str(path))
    g = json.loads(path.read_text())
    lst = {a.name: sorted(anim_gltf.tracks(cf, a)) for a in anims if anim_gltf.tracks(cf, a)}
    lst.update(bones or {})
    g["scenes"][0]["extras"]["coh2"]["anims"] = lst
    path.write_text(json.dumps(g))
    return path


def _add_channel(path, anim_name, bone, kind, secs, vals):
    """Append one sampler + channel (e.g. a scale track) to a written glTF."""
    g = json.loads(path.read_text())
    binp = path.parent / g["buffers"][0]["uri"]
    buf = bytearray(binp.read_bytes())
    acc = []
    for arr, typ in ((np.array(secs, np.float32).reshape(-1, 1), "SCALAR"), (np.array(vals, np.float32), typ_of(vals))):
        while len(buf) % 4:
            buf.append(0)
        g["bufferViews"].append({"buffer": 0, "byteOffset": len(buf), "byteLength": arr.nbytes})
        buf += arr.tobytes()
        a = {"bufferView": len(g["bufferViews"]) - 1, "componentType": 5126, "count": len(arr), "type": typ}
        if typ == "SCALAR":
            a["min"], a["max"] = [float(arr.min())], [float(arr.max())]
        g["accessors"].append(a)
        acc.append(len(g["accessors"]) - 1)
    an = next(a for a in g["animations"] if a["name"] == anim_name)
    an["samplers"].append({"input": acc[0], "output": acc[1], "interpolation": "LINEAR"})
    node = next(k for k, n in enumerate(g["nodes"]) if n.get("name") == bone)
    an["channels"].append({"sampler": len(an["samplers"]) - 1, "target": {"node": node, "path": kind}})
    g["buffers"][0]["byteLength"] = len(buf)
    binp.write_bytes(bytes(buf))
    path.write_text(json.dumps(g))


def typ_of(vals):
    return {3: "VEC3", 4: "VEC4"}[len(vals[0])]


def _deg(q0, q1):
    d = abs(float(np.dot(np.asarray(q0) / np.linalg.norm(q0), np.asarray(q1) / np.linalg.norm(q1))))
    return math.degrees(2 * math.acos(min(1.0, d)))


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _edited(cf, a, deg=30.0):
    """a with its first model bone channel turned deg about the bone's local Y at the last key."""
    c = next(c for c in a.channels if c.type in (3, 4, 5) and c.name[5:] in anim_gltf.tracks(cf, a))
    h = math.radians(deg) / 2
    quats = [list(q) for q in c.rotations()]
    quats[-1] = list(_qmul(quats[-1], (0.0, math.sin(h), 0.0, math.cos(h))))
    pos = c.positions() if c.type != 3 else None
    new = rga.bone_channel(c.name, c.times, quats, pos)
    return rga.Anim(a.name, a.length, [new if x is c else x for x in a.channels]), new


def test_from_gltf_gives_back_the_stock_keys(t34, stock, tmp_path):
    p = _gltf_with_list(t34, stock, tmp_path / "a.gltf")
    got = {a.name: a for a in anim_gltf.from_gltf(t34, str(p))}
    with_tracks = [a for a in stock if anim_gltf.tracks(t34, a)]
    assert set(got) == {a.name for a in with_tracks} and len(got) == 52
    for a in with_tracks:
        assert anim_gltf.unchanged(t34, a, got[a.name]), a.name
        new = {c.name.lower(): c for c in got[a.name].channels}
        for c in a.channels:
            if c.name.lower() not in new:
                continue
            for q0, q1 in zip(c.rotations(), new[c.name.lower()].rotations()):
                assert _deg(q0, q1) < 0.1, (a.name, c.name)


def test_merge_of_untouched_anims_is_byte_equal(t34, stock, t34_rga, tmp_path):
    p = _gltf_with_list(t34, stock, tmp_path / "a.gltf")
    anims, edited, added = anim_gltf.merge(t34, stock, anim_gltf.from_gltf(t34, str(p)))
    assert edited == [] and added == []
    cf = rc.ChunkyFile.parse(t34_rga)
    rga.write(cf, anims)
    assert cf.to_bytes() == t34_rga


def test_edited_anim_replaces_and_new_anim_is_added(t34, stock, t34_rga, tmp_path):
    fire = next(a for a in stock if a.name == FIRE)
    ed, want = _edited(t34, fire)
    wave = next(a for a in stock if a.name == "vehicle\\engine_hatch_closed_to_open")
    wave = rga.Anim("custom\\wave", wave.length, wave.channels)
    p = _gltf_with_list(t34, [ed, wave], tmp_path / "a.gltf")
    anims, edited, added = anim_gltf.merge(t34, stock, anim_gltf.from_gltf(t34, str(p)))
    assert edited == [FIRE] and added == ["custom\\wave"]
    cf = rc.ChunkyFile.parse(t34_rga)
    rga.write(cf, anims)
    back = rga.read(rc.ChunkyFile.parse(cf.to_bytes()))
    assert len(back) == 61 and back[-1].name == "custom\\wave"
    modl = next(c for c in rc.ChunkyFile.parse(cf.to_bytes()).chunks if c.tag == b"MODL")
    info = next(c for c in modl.children if c.tag == b"INFO")
    assert struct.unpack_from("<I", info.data, 20)[0] == 61
    got = next(c for c in next(a for a in back if a.name == FIRE).channels if c.name.lower() == want.name.lower())
    assert _deg(got.rotations()[-1], want.rotations()[-1]) < 0.1
    assert _deg(got.rotations()[-1], fire_last(fire, want)) > 29


def fire_last(fire, want):
    return next(c for c in fire.channels if c.name == want.name).rotations()[-1]


def test_only_listed_bones_are_written(t34, stock, tmp_path):
    fire = next(a for a in stock if a.name == FIRE)
    one = sorted(anim_gltf.tracks(t34, fire))[0]
    p = _gltf_with_list(t34, [fire], tmp_path / "a.gltf", {FIRE: [one]})
    (a,) = anim_gltf.from_gltf(t34, str(p))
    assert [c.name for c in a.channels] == ["bone:" + one]


def test_merge_keeps_channels_blender_cannot_carry(t34, stock, tmp_path):
    fire = next(a for a in stock if a.name == FIRE)
    extra = [rga.Channel("material:x", 0, 1.0, (0.0,), struct.pack("<f", 1.0)),
             rga.Channel("bone:not_in_model", 3, 1.0, (0.0,), struct.pack("<4f", 0, 0, 0, 1))]
    st = rga.Anim(FIRE, fire.length, fire.channels + extra)
    ed, _ = _edited(t34, fire)
    p = _gltf_with_list(t34, [ed], tmp_path / "a.gltf")
    anims, edited, _ = anim_gltf.merge(t34, [st], anim_gltf.from_gltf(t34, str(p)))
    assert edited == [FIRE]
    names = [c.name for c in anims[0].channels]
    assert "material:x" in names and "bone:not_in_model" in names
    kept = {c.name: c for c in anims[0].channels}
    assert kept["material:x"].data == extra[0].data and kept["bone:not_in_model"].data == extra[1].data


def test_one_key_anim_and_length_rules(t34, stock, tmp_path):
    hatch = next(a for a in stock if a.name == "vehicle\\engine_hatch_open")
    p = _gltf_with_list(t34, [hatch], tmp_path / "a.gltf")
    anims, edited, _ = anim_gltf.merge(t34, stock, anim_gltf.from_gltf(t34, str(p)))
    assert edited == [] and next(a for a in anims if a.name == hatch.name).length == hatch.length
    fire = next(a for a in stock if a.name == FIRE)
    ed, _ = _edited(t34, fire)
    late = rga.Anim(FIRE, fire.length + 0.03, ed.channels)       # last key 0.03 s past the stock end
    anims, edited, _ = anim_gltf.merge(t34, [fire], [late])
    assert edited == [FIRE] and anims[0].length == fire.length
    assert max(t for c in anims[0].channels for t in c.times) <= 1.0
    bone = sorted(anim_gltf.tracks(t34, hatch))[0]
    one = rga.Anim("custom\\pose", 0.5, [rga.bone_channel("bone:" + bone, (0.0,), [(0, 0, 0, 1)])])
    (a,) = anim_gltf.from_gltf(t34, str(_gltf_with_list(t34, [one], tmp_path / "b.gltf")))
    assert a.length == pytest.approx(1 / 30)


def test_refusals(t34, stock, tmp_path):
    fire = next(a for a in stock if a.name == FIRE)
    bone = sorted(anim_gltf.tracks(t34, fire))[0]
    p = _gltf_with_list(t34, [fire], tmp_path / "a.gltf")
    _add_channel(p, FIRE, bone, "scale", [0.0, 0.5], [[1, 1, 1], [2, 2, 2]])
    with pytest.raises(ValueError) as e:
        anim_gltf.from_gltf(t34, str(p))
    assert FIRE in str(e.value) and "scale" in str(e.value)
    p = _gltf_with_list(t34, [fire], tmp_path / "b.gltf", {FIRE: [bone, "nope"]})
    with pytest.raises(ValueError) as e:
        anim_gltf.from_gltf(t34, str(p))
    assert "nope" in str(e.value)


def test_scale_of_one_is_fine(t34, stock, tmp_path):
    fire = next(a for a in stock if a.name == FIRE)
    bone = sorted(anim_gltf.tracks(t34, fire))[0]
    p = _gltf_with_list(t34, [fire], tmp_path / "a.gltf")
    _add_channel(p, FIRE, bone, "scale", [0.0, 0.5], [[1, 1, 1], [1, 1, 1.00001]])
    assert len(anim_gltf.from_gltf(t34, str(p))) == 1


def test_blender_export_round_trip(t34, stock, run_blender, tmp_path):
    """The add-on's asset export carries the actions + the keyed-bone list; merged, only the edited and the new
    anim differ from stock."""
    from coh2mod import model_gltf
    from coh2mod.tests.test_addon_blender import ADDON
    m, a, out = tmp_path / "m.gltf", tmp_path / "a.gltf", tmp_path / "out.gltf"
    model_gltf.open_model(t34, T34 + ".rgm", str(m))
    anim_gltf.write(t34, T34 + ".rgm", stock, str(a))
    run_blender(os.path.join(os.path.dirname(__file__), "blender_scripts", "anim_export.py"),
                [os.path.dirname(ADDON), m, a, out, FIRE], tmp_path)
    listed = json.loads(out.read_text())["scenes"][0]["extras"]["coh2"]["anims"]
    assert "other\\act" not in listed and "custom\\wave" in listed and FIRE in listed
    new = anim_gltf.from_gltf(t34, str(out))
    anims, edited, added = anim_gltf.merge(t34, stock, new)
    assert edited == [FIRE] and added == ["custom\\wave"]
    assert sum(x is y for x, y in zip(anims, stock)) == len(stock) - 1
    wave = next(x for x in new if x.name == "custom\\wave")
    assert min(t for c in wave.channels for t in c.times) == 0.0 and len(wave.channels) == 1
