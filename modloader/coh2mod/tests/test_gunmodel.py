"""Gun model actions (v3 spec 2). Facts measured 2026-10-06 on rifle_mosin_nagant.rgo (ArtHigh, 4532 bytes)."""
import pytest

from coh2mod import _deps  # noqa: F401
import relic_chunky as rc
from coh2mod import gunmodel

MOSIN = r"art\armies\soviet\weapons\rifle_mosin_nagant\rifle_mosin_nagant.rgo"


@pytest.fixture(scope="module")
def rgo(fs):
    return fs.read("ArtHigh", MOSIN)


def test_every_action_round_trips(rgo):
    cf = rc.ChunkyFile.parse(rgo)
    acts = [c for c in cf.walk() if c.tag == b"ACTN"]
    assert len(acts) == 5
    for c in acts:
        assert gunmodel.dump_actn(gunmodel.parse_actn(c.data)) == c.data


def test_mosin_slots(rgo):
    got = [(s.key, s.kind, s.path) for s in gunmodel.slots(rgo)]
    assert got == [
        ("aud_act_mosin_nagant_rifle_fire[0]", "sound", r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire"),
        ("aud_act_mosin_nagant_rifle_fire[1]", "sound", r"weapons\mosin_nagant_9130\mosin_nagant_9130_fire_dist"),
        ("shell_eject[0]", "fx", r"fx_weapons\shell_casings\m1rifle_shell_spray_00"),
        ("fx_rifle_mosin_nagant_fire[0]", "fx", r"fx_weapons\muzzles\rifle_mosin_nagant_muzzle"),
        ("fx_rifle_mosin_nagant_fire[1]", "fx", r"fx_weapons\shell_casings\m1rifle_shell_spray_00"),
        ("fx_mosin_nagant_rifle_tracer[0]", "fx", r"fx_weapons\tracer_beams\rifle_tracer\rifle_tracer_soviet"),
    ]


def test_resolve_bare_name_one_entry(rgo):
    s = gunmodel.resolve_slot(gunmodel.slots(rgo), "fx_mosin_nagant_rifle_tracer", "fx")
    assert s.key == "fx_mosin_nagant_rifle_tracer[0]"


def test_resolve_bare_name_two_entries_refused(rgo):
    with pytest.raises(ValueError, match=r"aud_act_mosin_nagant_rifle_fire\[0\].*\[1\]"):
        gunmodel.resolve_slot(gunmodel.slots(rgo), "aud_act_mosin_nagant_rifle_fire", "sound")


def test_resolve_wrong_kind_refused(rgo):
    with pytest.raises(ValueError, match="is an effect slot"):
        gunmodel.resolve_slot(gunmodel.slots(rgo), "shell_eject[0]", "sound")


def test_resolve_unknown_slot_suggests(rgo):
    with pytest.raises(ValueError, match="did you mean"):
        gunmodel.resolve_slot(gunmodel.slots(rgo), "fx_rifle_mosin_nagant_fir[0]", "fx")


def test_rewrite_changes_only_that_path(rgo):
    new = gunmodel.rewrite(rgo, {"aud_act_mosin_nagant_rifle_fire[1]":
                                 r"weapons\vehicle_weapons\katyusha\katyusha_rocket_fire"})
    after = {s.key: s.path for s in gunmodel.slots(new)}
    before = {s.key: s.path for s in gunmodel.slots(rgo)}
    assert after.pop("aud_act_mosin_nagant_rifle_fire[1]") == r"weapons\vehicle_weapons\katyusha\katyusha_rocket_fire"
    before.pop("aud_act_mosin_nagant_rifle_fire[1]")
    assert after == before
    old_c = [c for c in rc.ChunkyFile.parse(rgo).walk() if not c.is_fold]
    new_c = [c for c in rc.ChunkyFile.parse(new).walk() if not c.is_fold]
    changed = [o.name for o, n in zip(old_c, new_c) if o.data != n.data]
    assert changed == [b"aud_act_mosin_nagant_rifle_fire\0"]


def test_rewrite_unknown_slot_refused(rgo):
    with pytest.raises(ValueError):
        gunmodel.rewrite(rgo, {"nope[0]": "x"})
