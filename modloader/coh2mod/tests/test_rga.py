""".rga animations (spec docs\\superpowers\\specs\\2026-10-09-coh2-rga-animations-design.md, step 1).
Real game files only; format facts in build\\anim\\rga_format_notes.md."""
import math
import struct

import pytest

from coh2mod import _deps, rga  # noqa: F401
import relic_chunky as rc

T34 = r"art\armies\soviet\vehicles\t34_76\t34_76.rga"
CHUTE_T5 = r"art\armies\common\ordnance\supply_drop_medical\supply_drop_medical.rga"
GUNNER = r"art\armies\common\vehicles\crew\gunner_m36_left\gunner_m36_left.rga"  # every part nears 0
CHUTE_T4 = r"art\armies\common\ordnance\parachute_ammo\parachute_ammo.rga"


@pytest.fixture(scope="module")
def stock(fs):
    """{rel: bytes} of every stock .rga (first archive wins)."""
    from coh2mod.stock import GROUP_ARCHIVES
    out = {}
    for archives in GROUP_ARCHIVES.values():
        for a in archives:
            for low, (rel, _) in fs.index(a).items():
                if low.endswith(".rga") and low not in out:
                    out[low] = (a, rel)
    return {rel: fs.read(a, rel) for a, rel in out.values()}


def _find(stock, tail):
    return next(d for rel, d in stock.items() if rel.lower().endswith(tail.lower().split("\\")[-1]))


def _anim(stock, tail, name):
    return next(a for a in rga.read(rc.ChunkyFile.parse(_find(stock, tail))) if a.name == name)


def _chan(anim, bone):
    return next(c for c in anim.channels if c.name == "bone:" + bone)


def _angle(a, b):
    dot = abs(sum(x * y for x, y in zip(a, b)))
    return math.degrees(2 * math.acos(min(1.0, dot / math.sqrt(sum(x * x for x in a) * sum(x * x for x in b)))))


def test_every_stock_chrc_dumps_byte_equal(stock):
    n = 0
    for rel, d in stock.items():
        for ch in rc.ChunkyFile.parse(d).walk():
            if ch.tag == b"CHRC":
                assert rga.dump_chrc(rga.parse_chrc(ch.data)) == ch.data, rel
                n += 1
    assert n == 16659          # probe_rga_tree.md: every ANIM has one CHRC


def test_every_stock_file_writes_back_byte_equal(stock):
    assert len(stock) == 1206
    for rel, d in stock.items():
        cf = rc.ChunkyFile.parse(d)
        rga.write(cf, rga.read(cf))
        assert cf.to_bytes() == d, rel


def test_t34_hatch_open_is_the_measured_quat(stock):
    a = _anim(stock, T34, "vehicle\\engine_hatch_open")
    ch = next(c for c in a.channels if c.type == 4 and abs(c.rotations()[0][0] - 0.99619) < 1e-4)
    assert ch.rotations()[0] == pytest.approx((0.99619, 0, 0, -0.08716), abs=1e-4)
    assert len(ch.positions()) == len(ch.times)


def test_parachute_type5_matches_its_type4_twin(stock):
    k5 = _chan(_anim(stock, CHUTE_T5, "desent01"), "parachute_connector")
    k4 = _chan(_anim(stock, CHUTE_T4, "desent01"), "parachute_connector")
    assert (k5.type, k4.type, len(k5.times)) == (5, 4, 61)
    assert max(_angle(a, b) for a, b in zip(k5.rotations(), k4.rotations())) < 0.05
    assert len(set(k5.positions())) == 1 and len(k5.positions()) == 61


def test_length_and_new_anim_info(stock):
    a = _anim(stock, T34, "critical_hits\\engine_red")
    assert a.length == pytest.approx(1.2)
    b = rga.Anim("x", 2.5, [])
    assert struct.unpack("<13f", b.info) == (2.5, -1, -1, -1, 1, 1, 1, -1, -1, -1, 1, 1, 1)
    assert b.info_version == 2


def test_encode5_reproduces_stock_type5_keys(stock):
    n = 0
    for rel in (T34, CHUTE_T5, r"art\environment\nature\trees_l\oak_01\oak_01.rga", GUNNER):
        for a in rga.read(rc.ChunkyFile.parse(_find(stock, rel))):
            for c in a.channels:
                if c.type != 5:
                    continue
                q = c.rotations()
                d = rga.encode5(q, c.positions()[0])
                bits = d[44:48]
                assert list(bits).count(255) == 1 and sum(b for b in bits if b != 255) == 28
                again = rga.Channel(c.name, 5, 1.0, c.times, d).rotations()
                assert max(_angle(x, y) for x, y in zip(q, again)) < 0.05, (rel, a.name, c.name)  # all stock type 5: worst 0.016
                n += 1
    assert n > 20


def test_bone_channel_picks_the_type_like_burn():
    t = [i / 9 for i in range(10)]
    q = [(0, 0, math.sin(i * 0.05), math.cos(i * 0.05)) for i in range(10)]
    assert rga.bone_channel("bone:a", t, q).type == 3
    assert rga.bone_channel("bone:a", t, q, [(1, 2, 3)] * 10).type == 5
    assert rga.bone_channel("bone:a", t, q, [(1, 2, i) for i in range(10)]).type == 4
    assert rga.bone_channel("bone:a", t[:4], q[:4], [(1, 2, 3)] * 4).type == 4    # Burn: type 5 needs > 4 keys
    c = rga.bone_channel("bone:a", t, q, [(1, 2, 3)] * 10)
    assert max(_angle(x, y) for x, y in zip(q, c.rotations())) < 0.1
    assert c.positions()[0] == pytest.approx((1, 2, 3))


def test_bone_channel_flips_quat_signs_to_be_continuous():
    t = [0, 0.5, 1]
    c = rga.bone_channel("bone:a", t, [(0, 0, 0, 1), (0, 0, 0, -1), (0, 0, 0, 1)])
    assert [r[3] for r in c.rotations()] == [1, 1, 1]


@pytest.mark.parametrize("times, quats, msg", [
    ([0, 0.5, 0.4], [(0, 0, 0, 1)] * 3, "rising"),
    ([0, 0.5, 1.5], [(0, 0, 0, 1)] * 3, "0..1"),
    ([0, 1], [(0, 0, 0, 1), (0, 0, 0, 0)], "zero"),
    ([0, 1], [(0, 0, 0, 1), (0, float("nan"), 0, 1)], "finite"),
    ([0, 1], [(0, 0, 0, 1)], "count"),
])
def test_bone_channel_refuses_bad_input(times, quats, msg):
    with pytest.raises(ValueError, match=msg):
        rga.bone_channel("bone:a", times, quats)


def test_bone_channel_refuses_more_keys_than_the_game_stores():
    n = 65536
    with pytest.raises(ValueError, match="65535"):
        rga.bone_channel("bone:a", [i / (n - 1) for i in range(n)], [(0, 0, 0, 1)] * n)


def test_parse_chrc_refuses_short_bytes(stock):
    d = next(c for c in rc.ChunkyFile.parse(_find(stock, T34)).walk() if c.tag == b"CHRC").data
    with pytest.raises(ValueError):
        rga.parse_chrc(d[:-1])
