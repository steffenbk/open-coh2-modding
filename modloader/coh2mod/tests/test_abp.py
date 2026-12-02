"""Animator lists (.abp, text). Read 2026-10-06: conscript_newrifle.abp and sovietcommongear.abp (ArtSovietEF)."""
import pytest

from coh2mod import abp

SOLDIER = r"art\armies\soviet\soldiers\conscript\conscript_newrifle.abp"
GEAR = r"art\armies\soviet\sovietcommongear.abp"


def test_soldier_entries(fs):
    got = abp.entries(fs.read_group("common", SOLDIER))
    assert got == ["..\\..\\..\\Common\\NewMotionTree.abp", "..\\..\\..\\common\\engineer.abp",
                   "..\\..\\props\\parachute\\parachute", "..\\..\\sovietcommongear.abp",
                   "..\\..\\weapons\\mine_tm35\\mine_tm35", "..\\..\\..\\aef\\weapons\\smg_m1_thompson\\smg_m1_thompson",
                   "conscript"]


def test_commented_lines_skipped(fs):
    got = abp.entries(fs.read_group("common", GEAR))
    assert "weapons\\rifle_mosin_nagant\\rifle_mosin_nagant" in got
    assert not any("ptrs41" in e or "dp28" in e for e in got)
    assert len(got) == 8


def test_resolve():
    assert abp.resolve(SOLDIER, "..\\..\\sovietcommongear.abp") == r"art\armies\soviet\sovietcommongear.abp"
    assert abp.resolve(GEAR, "weapons\\rifle_mosin_nagant\\rifle_mosin_nagant") == \
        r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant"


def test_replace_entry_one_line(fs):
    text = fs.read_group("common", GEAR)
    new = abp.replace_entry(text, "weapons\\rifle_mosin_nagant\\rifle_mosin_nagant", "weapons\\my_gun\\my_gun")
    got = abp.entries(new)
    assert "weapons\\my_gun\\my_gun" in got and "weapons\\rifle_mosin_nagant\\rifle_mosin_nagant" not in got
    assert len(new) == len(text) + len("my_gun") * 2 - len("rifle_mosin_nagant") * 2


def test_replace_entry_missing_refused(fs):
    with pytest.raises(ValueError, match="not in the model list"):
        abp.replace_entry(fs.read_group("common", GEAR), "weapons\\lmg_dp28\\lmg_dp28", "x")  # commented out


def test_guns_in_conscript_gear(fs):
    read = lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None   # noqa: E731
    got = abp.guns_in(read, SOLDIER, lambda p: fs.has("art_high", p + ".rgo"))
    assert r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant" in got
    # measured 2026-10-07: NewMotionTree.abp (first entry of every soldier list) names ~45 shared guns, dp28 among
    # them, so dp28 is reached although sovietcommongear.abp comments it out
    assert r"art\armies\soviet\weapons\lmg_dp28\lmg_dp28" in got
    assert r"art\armies\soviet\weapons\smg_ppsh41\smg_ppsh41" in got
