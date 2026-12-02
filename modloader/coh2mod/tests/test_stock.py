import pytest

from coh2mod import stock

SQUAD = r"attrib\sbps\races\soviet\soldiers\conscript_squad\conscript_squad_mp.rgd"


def test_find_by_name_and_by_path(bps):
    assert bps.find("conscript_squad_mp").lower() == SQUAD
    assert bps.find("sbps/races/soviet/soldiers/conscript_squad/conscript_squad_mp").lower() == SQUAD
    assert bps.find(r"attrib\sbps\races\soviet\soldiers\conscript_squad\conscript_squad_mp.rgd").lower() == SQUAD
    assert bps.find("Conscript_Squad_MP").lower() == SQUAD


def test_find_unknown_suggests(bps):
    with pytest.raises(LookupError, match="did you mean.*conscript_squad_mp"):
        bps.find("conscript_sqad_mp")


def test_load_reads_from_archive(bps):
    rgd = bps.load(bps.find("conscript_squad_mp"))
    assert rgd.root["squad_loadout_ext"]["unit_list"].value[0]["type"].value == "conscript_soldier_mp"


def test_empty_rgd_is_an_empty_blueprint(bps):
    # 484 stock .rgd files are 0 bytes (shared_timers, type_*); measured 2026-10-04
    rel = bps.find(r"shared_timers\allied_airstrike")
    rgd = bps.load(rel)
    assert rgd.root.value == []
    assert stock.parse_rgd(rgd.to_bytes()).root.value == []


def test_kind_and_exists(bps):
    assert stock.kind_of(SQUAD) == "sbps"
    assert bps.exists("sbps", "conscript_squad_mp")
    assert not bps.exists("ebps", "conscript_squad_mp")


def test_read_group_and_names(fs):
    abp = fs.read_group("common", r"art\armies\soviet\soldiers\conscript\conscript_newrifle.abp")
    assert b'"conscript"' in abp
    names = fs.names("art_high", r"art\armies\soviet\soldiers\conscript")
    assert {n.lower() for n in names} >= {r"art\armies\soviet\soldiers\conscript\conscript.rgm"}
    with pytest.raises(KeyError):
        fs.read_group("common", r"art\no\such\file.abp")
