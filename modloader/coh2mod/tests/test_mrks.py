"""MRKS v1 marker chunk (spec 2 B, 7.1). Real game files only."""
import numpy as np
import pytest

from coh2mod import _deps, mrks  # noqa: F401
import relic_chunky as rc

MOSIN = r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant.rgm"
PPSH = r"art\armies\soviet\weapons\smg_ppsh41\smg_ppsh41.rgm"
MUZZLE = "marker_mosin_nagant_sniper_muzzle"


def _cf(fs, rel):
    return rc.ChunkyFile.parse(fs.read_group("art_high", rel))


def test_mosin_markers(fs):
    ms = mrks.parse(mrks.chunk(_cf(fs, MOSIN)).data)
    assert [(m.name, m.parent) for m in ms] == [
        ("weightnode_donotdelete", ""), (MUZZLE, "mosin_nagant_bone"),
        ("marker_mosin_nagant_sniper_shell_eject", "mosin_nagant_bone")]


def test_dump_is_byte_equal_on_every_gun(fs):
    from coh2mod.stock import GROUP_ARCHIVES
    n = 0
    for a in GROUP_ARCHIVES["art_high"]:
        for low, (rel, _) in fs.index(a).items():
            if low.endswith(".rgm") and "\\weapons\\" in low:
                c = mrks.chunk(rc.ChunkyFile.parse(fs.read(a, rel)))
                if c is not None:
                    assert mrks.dump(mrks.parse(c.data)) == c.data, rel
                    n += 1
    assert n >= 150          # probe_gunmesh.md: "MRKS parse: ok: 150" (one per gun; files in 2 archives count twice)


def test_parse_refuses_short_bytes(fs):
    d = mrks.chunk(_cf(fs, MOSIN)).data
    with pytest.raises(ValueError):
        mrks.parse(d[:-1])


def test_mua_reader(fs):
    text = fs.read_group("common", MOSIN[:-4] + ".mua").decode("latin-1")
    m = mrks.parse_mua(text)
    assert set(m) == {"weightnode_donotdelete", MUZZLE, "marker_mosin_nagant_sniper_shell_eject"}
    assert len(m[MUZZLE]) == 12


def test_layout_matches_mua_on_mosin_and_ppsh(fs):
    for rel in (MOSIN, PPSH):
        cf = _cf(fs, rel)
        mua = mrks.parse_mua(fs.read_group("common", rel[:-4] + ".mua").decode("latin-1"))
        for m in mrks.parse(mrks.chunk(cf).data):
            got = mrks.to_matrix(m, mrks.bones(cf))
            assert np.abs(got - mrks._mua_matrix(mua[m.name])).max() <= 1e-4, (rel, m.name)


def test_rewrite_one_marker_round_trip(fs):
    cf = _cf(fs, MOSIN)
    old = mrks.chunk(cf).data
    ms = mrks.parse(old)
    bones = mrks.bones(cf)
    i = next(k for k, m in enumerate(ms) if m.name == MUZZLE)
    M = mrks.to_matrix(ms[i], bones)
    M[0, 3] -= 0.65                                       # muzzle further along the barrel (-x)
    ms2 = list(ms)
    ms2[i] = mrks.with_matrix(ms[i], M, bones)
    new = mrks.dump(ms2)
    assert len(new) == len(old)
    diff = [k for k in range(len(old)) if old[k] != new[k]]
    start = old.index(ms[i].raw)
    assert diff and all(start <= k < start + 48 for k in diff)   # only that marker's 48 float bytes changed
    back = mrks.to_matrix(mrks.parse(new)[i], bones)
    assert np.abs(back - M).max() < 1e-6
    # decode then encode is not guaranteed bit-exact (float math), so the build never re-encodes an unmoved marker
    # (Task 3 compares matrices with a tolerance and keeps raw). Recorded in spec 10, not asserted:
    same = mrks.with_matrix(ms[i], mrks.to_matrix(ms[i], bones), bones).raw == ms[i].raw
    print("decode/encode bit-exact on the Mosin muzzle:", same)
