import pytest

from coh2mod import paths
from coh2mod.stock import parse_rgd
import rgd_parser
from rgd_parser import RgdEntry, DT_TABLE, DT_TABLE_INT, DT_FLOAT, DT_INTEGER, DT_BOOL, DT_STRING


def squad(bps):
    return bps.load(bps.find("conscript_squad_mp"))


def test_resolve_names_lists_and_hashes(bps):
    root = squad(bps).root
    assert paths.resolve(root, "squad_loadout_ext.unit_list[0].num").value == 6
    assert paths.resolve(root, "squad_loadout_ext.unit_list[0].type").value == "conscript_soldier_mp"
    # Review Focus 1: any case, and hash spelling
    assert paths.resolve(root, "Squad_Loadout_Ext.Unit_List[0].TYPE").value == "conscript_soldier_mp"
    assert paths.resolve(root, "0x913614F7").value == paths.resolve(root, "0x913614f7").value


def test_resolve_errors_suggest(bps):
    root = squad(bps).root
    with pytest.raises(paths.PathError, match="did you mean.*squad_loadout_ext"):
        paths.resolve(root, "squad_loadot_ext.unit_list[0].num")
    with pytest.raises(paths.PathError, match=r"has 1 entries"):
        paths.resolve(root, "squad_loadout_ext.unit_list[3].num")
    with pytest.raises(paths.PathError, match="is a value"):
        paths.resolve(root, "squad_loadout_ext.unit_list[0].num.x")


def test_coerce_types():
    f = RgdEntry(0, DT_FLOAT, 1.0, "f")
    i = RgdEntry(0, DT_INTEGER, 1, "i")
    b = RgdEntry(0, DT_BOOL, True, "b")
    s = RgdEntry(0, DT_STRING, "x", "s")
    t = RgdEntry(0, DT_TABLE, [], "t")
    assert paths.coerce(f, 5, "f") == 5.0 and isinstance(paths.coerce(f, 5, "f"), float)
    assert paths.coerce(i, 7, "i") == 7
    assert paths.coerce(i, -1, "i") == 0xFFFFFFFF
    assert paths.coerce(b, False, "b") is False
    assert paths.coerce(s, "abc", "s") == "abc"
    for entry, bad in ((i, 1.5), (i, True), (b, 1), (s, "Ä"), (s, 3), (f, "1")):
        with pytest.raises(paths.PathError, match="stock value"):
            paths.coerce(entry, bad, "p")
    with pytest.raises(paths.PathError, match="is a table"):
        paths.coerce(t, 1, "t")


def test_repeated_keys_use_index():
    # 1,534 stock files repeat a key inside a plain table (measured 2026-10-04)
    a = RgdEntry(0x1DBE271A, DT_FLOAT, 1.0, "0x1DBE271A")
    b = RgdEntry(0x1DBE271A, DT_FLOAT, 2.0, "0x1DBE271A")
    root = RgdEntry(0, DT_TABLE, [RgdEntry(5, DT_TABLE, [a, b], "t")], "GameData")
    got = dict(paths.leaves(root))
    assert set(got) == {"t[0]", "t[1]"}
    assert paths.resolve(root, "t[1]") is b


def test_leaves_round_trip_on_stock(bps):
    """Every path the dump prints must resolve back to the same entry (every 20th stock file)."""
    names = sorted(r for rs in bps.by_name.values() for r in rs)[::20]
    checked = 0
    for rel in names:
        root = bps.load(rel).root
        for path, entry in paths.leaves(root):
            assert paths.resolve(root, path) is entry, f"{rel}: {path}"
            checked += 1
    assert checked > 10_000


def test_toml_value():
    assert paths.toml_value(RgdEntry(0, DT_FLOAT, 6.0, "n")) == "6.0"
    assert paths.toml_value(RgdEntry(0, DT_FLOAT, 0.30000001192092896, "n")) == "0.300000012"
    assert paths.toml_value(RgdEntry(0, DT_INTEGER, 49, "n")) == "49"
    assert paths.toml_value(RgdEntry(0, DT_BOOL, True, "n")) == "true"
    assert paths.toml_value(RgdEntry(0, DT_STRING, "a\\b", "n")) == '"a\\\\b"'
