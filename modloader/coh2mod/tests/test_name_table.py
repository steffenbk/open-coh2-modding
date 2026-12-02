"""The default name table is built once and handed out as copies (improvement plan 2026-11-11, Task 1)."""
import time

from coh2mod import _deps  # noqa: F401
import rgd_hash


def test_tables_do_not_share_added_names_or_unknown_hashes():
    a, b = rgd_hash.get_default_table(), rgd_hash.get_default_table()
    assert a is not b and len(a) == len(b) > 10000
    h = a.hash("only_in_table_a_zz")
    assert a.lookup(h) == "only_in_table_a_zz"
    assert b.lookup(h) == f"0x{h:08X}"                    # b never heard of it
    assert b.get_unknown_hashes() == {h} and a.get_unknown_hashes() == set()
    assert rgd_hash.get_default_table().lookup(h) == f"0x{h:08X}"   # nor does a later one


def test_copy_equals_a_fresh_table():
    fresh = rgd_hash.RgdHashTable(rgd_hash._DEFAULT_DICT)
    got = rgd_hash.get_default_table()
    assert got._hash_to_name == fresh._hash_to_name and got._name_to_hash == fresh._name_to_hash


def test_another_dictionary_path_gets_its_own_table(tmp_path, monkeypatch):
    d = tmp_path / "dic.txt"
    d.write_text("0x00000001=made_up_name\n", encoding="utf-8")
    monkeypatch.setattr(rgd_hash, "_DEFAULT_DICT", str(d))     # what _deps does in the frozen exe
    t = rgd_hash.get_default_table()
    assert t.lookup(1) == "made_up_name" and len(t) < 10100
    monkeypatch.undo()
    assert rgd_hash.get_default_table().lookup(1) != "made_up_name"


def test_a_table_is_cheap_after_the_first():
    rgd_hash.get_default_table()
    t = time.perf_counter()
    for _ in range(20):
        rgd_hash.get_default_table()
    assert (time.perf_counter() - t) / 20 < 0.01           # a fresh build is about 25 ms
