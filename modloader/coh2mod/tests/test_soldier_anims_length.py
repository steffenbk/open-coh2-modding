"""soldier_anims.merge_channels length rule: an edit may lengthen an anim but never shorten it (keys that end before
the stock length are common: the import carries no stock length, so the new length is only the last key). Real game
files only."""
import math

import pytest

from coh2mod import _deps, anim_gltf, rga, soldier_anims  # noqa: F401
import relic_chunky as rc

CONSCRIPT = r"art\armies\soviet\soldiers\conscript\conscript"
RIFLE_NEW = r"art\armies\common\weapons\rifle_new\rifle_new"
MOSIN = r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant"
BASEMOTION = "art\\armies\\Common\\base\\basemotion\\basemotion"
DEAD = "death\\flames\\flamethrower_reaction_01_dead"        # 4.17 s long, every key at t=0
FIRE = "aim\\crouch\\fast\\fire\\fire"


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


@pytest.fixture(scope="module")
def bones(fs):
    models = [rc.ChunkyFile.parse(fs.read_group("art_high", r + ".rgm")) for r in (CONSCRIPT, RIFLE_NEW, MOSIN)]
    return soldier_anims.rig(models)


def _anim(fs, rel, name):
    return next(a for a in rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", rel + ".rga"))) if a.name == name)


def _edited(bones, anim, times=None):
    """(stock channel, the same bone channel with its last key turned 30 degrees, optionally at other times)."""
    ch = next(c for c in anim.channels if anim_gltf._bone_index(bones, c) is not None)
    h = math.radians(30) / 2
    quats = [list(q) for q in ch.rotations()]
    quats[-1] = list(_qmul(quats[-1], (0.0, math.sin(h), 0.0, math.cos(h))))
    return ch, rga.bone_channel(ch.name, tuple(times) if times is not None else ch.times, quats,
                                ch.positions() if ch.type != 3 else None)


def test_edit_keeps_stock_length_when_keys_end_early(fs, bones):
    """Every key of the stock anim is at t=0 and the import gives the edit a one-frame length: the stock length stays
    and the edited key stays at t=0."""
    dead = _anim(fs, BASEMOTION, DEAD)
    assert dead.length > 4.0 and all(t == 0.0 for c in dead.channels for t in c.times)
    ch, ed = _edited(bones, dead)
    m = soldier_anims.merge_channels(bones, dead, rga.Anim(dead.name, 1.0 / 30.0, [ed]))
    assert m.length == dead.length
    got = m.channels[dead.channels.index(ch)]
    assert got is not ch and all(t == 0.0 for t in got.times)


def test_edit_past_keep_length_lengthens(fs, bones):
    """An edit whose last key is past the stock length + KEEP_LENGTH takes the longer length, its keys at their
    absolute times."""
    fire = _anim(fs, RIFLE_NEW, FIRE)
    ch, ed = _edited(bones, fire)
    new_len = fire.length + anim_gltf.KEEP_LENGTH + 0.5
    ed = rga.Channel(ed.name, ed.type, ed.weight, tuple(t * fire.length / new_len for t in ed.times), ed.data)
    m = soldier_anims.merge_channels(bones, fire, rga.Anim(fire.name, new_len, [ed]))
    assert m.length == pytest.approx(new_len)
    got = m.channels[fire.channels.index(ch)]
    assert [t * m.length for t in got.times] == pytest.approx([t * fire.length for t in ch.times])


def test_edit_within_keep_length_keeps_stock_length(fs, bones):
    """New length a little shorter or longer than stock (within KEEP_LENGTH): stock length, keys at the same seconds."""
    fire = _anim(fs, RIFLE_NEW, FIRE)
    ch, ed = _edited(bones, fire)
    for d in (-0.03, 0.03):
        new_len = fire.length + d
        ed2 = rga.Channel(ed.name, ed.type, ed.weight, tuple(t * fire.length / new_len for t in ed.times), ed.data)
        m = soldier_anims.merge_channels(bones, fire, rga.Anim(fire.name, new_len, [ed2]))
        assert m.length == fire.length
        got = m.channels[fire.channels.index(ch)]
        assert max(got.times) <= 1.0
        # the edited key times are the glTF seconds / stock length (capped at 1.0)
        assert list(got.times) == pytest.approx([min(1.0, t * new_len / fire.length) for t in ed2.times])


def test_edit_much_shorter_keeps_stock_length_and_seconds(fs, bones):
    """Keys end well before the stock length: stock length, the edited keys at the same seconds as in the glTF."""
    fire = _anim(fs, RIFLE_NEW, FIRE)
    ch, ed = _edited(bones, fire)
    new_len = fire.length * 0.5
    m = soldier_anims.merge_channels(bones, fire, rga.Anim(fire.name, new_len, [ed]))
    assert m.length == fire.length
    got = m.channels[fire.channels.index(ch)]
    assert [t * m.length for t in got.times] == pytest.approx([t * new_len for t in ed.times])
