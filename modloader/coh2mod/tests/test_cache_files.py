"""stock.write_cache: atomic write, then the other -v<N> copies of the same kind and game build are deleted."""
import json
import os

from coh2mod.stock import write_cache


def _touch(folder, name):
    p = os.path.join(folder, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write("{}")
    return p


def test_writes_and_drops_old_versions_of_own_kind_only(tmp_path):
    d = str(tmp_path)
    for n in ("graph-4.0.24336.0-v4.json", "graph-4.0.24336.0-v3.json",      # dead: same kind + build
              "graph-4.0.99999.0-v4.json",                                   # other game build: kept
              "catalog-4.0.24336.0-v1.json", "construction-4.0.24336.0-v1.json",
              "coh2mod.ini", "blend_files.json"):
        _touch(d, n)
    p = os.path.join(d, "graph-4.0.24336.0-v5.json")
    write_cache(p, {"nodes": {}, "links": []})
    with open(p, encoding="utf-8") as f:
        assert json.load(f) == {"nodes": {}, "links": []}
    assert sorted(os.listdir(d)) == ["blend_files.json", "catalog-4.0.24336.0-v1.json", "coh2mod.ini",
                                     "construction-4.0.24336.0-v1.json", "graph-4.0.24336.0-v5.json",
                                     "graph-4.0.99999.0-v4.json"]


def test_name_outside_the_pattern_is_written_and_nothing_else_touched(tmp_path):
    d = str(tmp_path)
    _touch(d, "graph-4.0.24336.0-v4.json")
    p = os.path.join(d, "scratch.json")
    write_cache(p, [1, 2])
    assert sorted(os.listdir(d)) == ["graph-4.0.24336.0-v4.json", "scratch.json"]
