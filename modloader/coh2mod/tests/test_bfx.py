"""v5 bfx helpers (spec 4) on the real Mosin muzzle effect."""
import hashlib

import pytest

from coh2mod import bfx

MOSIN = r"art\fx\fx_weapons\muzzles\rifle_mosin_nagant_muzzle.bfx"
NAMES = ["mosin_nagant_muzzle", "soft_asymetrical_flash", "lingering_smoke_anim_thin_partial", "sniper_muzzle_01"]


@pytest.fixture(scope="module")
def mosin(fs):
    return fs.read_group("data", MOSIN)


def test_table_mosin(mosin):
    folders, names = bfx.table(mosin)
    assert folders == ["muzzle_flashes", "flashes", "smoke_clouds", "tex_dustblast_beam_00"]
    assert names == NAMES
    assert all(bfx.count(mosin, n) == 1 for n in names)


def test_table_refuses_other_files():
    with pytest.raises(ValueError, match="not a .bfx"):
        bfx.table(b"RIFF....")


@pytest.mark.parametrize("rel", [r"art\fx\fx_weapons\shell_casings\m1rifle_shell_spray_00.bfx",
                                 r"art\fx\fx_explosion\75mm_dirt_explosion_combo_00.bfx"])
def test_table_other_layout_says_layout(fs, rel):       # Task 7 browser test: Repaint greyed "bad text length ..."
    with pytest.raises(ValueError, match="^effect layout not known"):
        bfx.table(fs.read_group("data", rel))


def test_rename_changes_only_name_bytes(mosin):
    out = bfx.rename(mosin, {"mosin_nagant_muzzle": "mosin_nagan1234567a", "sniper_muzzle_01": "sniper_m89abcdef"})
    assert len(out) == len(mosin)
    diff = [i for i, (a, b) in enumerate(zip(mosin, out)) if a != b]
    spans = []
    for old in ("mosin_nagant_muzzle", "sniper_muzzle_01"):
        p = mosin.index(len(old).to_bytes(4, "little") + old.encode()) + 4
        spans.append(range(p, p + len(old)))
    assert diff and all(any(i in s for s in spans) for i in diff)
    assert bfx.table(out)[1] == ["mosin_nagan1234567a", "soft_asymetrical_flash",
                                 "lingering_smoke_anim_thin_partial", "sniper_m89abcdef"]


@pytest.mark.parametrize("renames,msg", [
    ({"no_such_texture": "no_such_texturX"}, "not in the effect"),
    ({"mosin_nagant_muzzle": "short"}, "same length"),
])
def test_rename_refuses(mosin, renames, msg):
    with pytest.raises(ValueError, match=msg):
        bfx.rename(mosin, renames)


def test_rename_refuses_name_twice(mosin):
    twice = mosin + (19).to_bytes(4, "little") + b"mosin_nagant_muzzle"
    with pytest.raises(ValueError, match="2 times"):
        bfx.rename(twice, {"mosin_nagant_muzzle": "mosin_nagan1234567a"})


def test_new_name_rule():
    name = "soft_asymetrical_flash"
    want = name[:-8] + hashlib.sha1(b"mymod|my_fx|soft_asymetrical_flash").hexdigest()[:8]
    got = bfx.new_name("mymod", "my_fx", name, set())
    assert got == want and len(got) == len(name)
    assert bfx.new_name("mymod", "my_fx", name, set()) == got                 # stable
    assert bfx.new_name("mymod", "other", name, set()) != got                 # key is in the hash


def test_new_name_clash_rehashes():
    name = "mosin_nagant_muzzle"
    first = bfx.new_name("m", "k", name, set())
    second = bfx.new_name("m", "k", name, {first.lower()})
    want = name[:-8] + hashlib.sha1(b"m|k|mosin_nagant_muzzle|1").hexdigest()[:8]
    assert second == want != first


@pytest.mark.parametrize("name", ["fire", "x_00", "a", "flash_01"])   # fire / x_00: shortest measured (Task 1a, 4 chars)
def test_new_name_short(name):
    got = bfx.new_name("m", "k", name, {name})
    assert len(got) == len(name) and got != name
    assert all(c in "0123456789abcdef" for c in got)          # k = len: the whole name is hex
