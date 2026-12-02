"""Packs view of the editor (editor expansion spec 13): lists, preview with suggestions, import and dependency calls."""
import os

import pytest

from coh2mod import build, packs, project
from coh2mod.errors import BuildFailed, RecipeError
from coh2mod.stock import game_build

UNIT = '''[unit.pk_unit_mp]
copy = "conscript_squad_mp"
name = "Pack Unit"

[weapon.pk_gun_w]
copy = "grenadier_kar_98k_rifle_mp"

[unit.pk_unit_mp.set]
"x" = "pk_gun_w"
'''
PLAIN = '''[unit.pk_unit_mp]
copy = "conscript_squad_mp"
name = "Pack Unit"
'''


def _project(root, mod_id, recipes=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "mod.toml").write_text(f'[mod]\nid = "{mod_id}"\nname = "N"\nversion = "1.0"\nauthor = "a"\n', encoding="utf-8")
    (root / "units").mkdir(exist_ok=True)
    for name, text in (recipes or {"units.toml": "# nothing\n"}).items():
        (root / "units" / name).write_text(text, encoding="utf-8")
    return str(root)


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / "Downloads").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(h))
    monkeypatch.setenv("HOME", str(h))
    return h


@pytest.fixture
def ed(game, tmp_path, monkeypatch, catalog_dir, home):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    return api.Editor(game, _project(tmp_path / "projects" / "dst", "dstmod"), tools_dir="", cache_dir=catalog_dir)


@pytest.fixture
def pack(game, tmp_path):
    src = _project(tmp_path / "projects" / "src", "srcmod", {"a.toml": PLAIN})
    out = os.path.join(src, "exports", "srcmod-1.0.coh2pack")
    packs.export(src, out, game_build(game))
    return out


def _write(ed, name, text):
    with open(os.path.join(ed.project_dir, "units", name), "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_packs_lists_objects_with_what_they_bring(ed):
    _write(ed, "mine.toml", UNIT.replace('"x" = "pk_gun_w"', '"combat_ext.hardpoints[0].weapon_table[0].weapon" = "pk_gun_w"'))
    d = ed.packs()
    rows = {o["id"]: o for o in d["objects"]}
    assert rows["unit.pk_unit_mp"]["brings"] == ["weapon.pk_gun_w"] and rows["unit.pk_unit_mp"]["title"] == "Pack Unit"
    assert rows["weapon.pk_gun_w"]["brings"] == []
    assert d["id"] == "dstmod" and d["version"] == "1.0" and d["deps"] == [] and d["files"] == []


def test_files_come_from_exports_beside_downloads_and_mark_bad_ones(ed, pack, home):
    with open(home / "Downloads" / "broken.coh2pack", "wb") as f:
        f.write(b"not a zip")
    with open(home / "Downloads" / "notes.txt", "wb") as f:
        f.write(b"no pack")
    files = {f["file"]: f for f in ed.packs()["files"]}
    assert set(files) == {"srcmod-1.0.coh2pack", "broken.coh2pack"}
    good = files["srcmod-1.0.coh2pack"]
    assert good["where"] == "src" and good["id"] == "srcmod" and good["objects"] == 1 and not good["refuse"]
    assert files["broken.coh2pack"]["where"] == "Downloads" and "not a readable pack" in files["broken.coh2pack"]["error"]


def test_other_game_build_is_marked(ed, tmp_path):
    src = _project(tmp_path / "projects" / "old", "oldmod", {"a.toml": PLAIN})
    packs.export(src, os.path.join(src, "exports", "old-1.coh2pack"), "1.2.3", pack_id="old", version="1")
    row = next(f for f in ed.packs()["files"] if f["id"] == "old")
    assert "1.2.3" in row["refuse"]
    assert "1.2.3" in ed.pack_preview(row["path"])["refuse"]
    with pytest.raises(RecipeError, match="1.2.3"):
        ed.pack_import(row["path"])
    with pytest.raises(RecipeError, match="1.2.3"):
        ed.pack_add_dep(row["path"])


@pytest.mark.parametrize("path, word", [("", "give a pack"), ("rel.coh2pack", "full path"),
                                        ("C:\\no\\such.txt", "not a pack"), ("C:\\no\\such.coh2pack", "not there")])
def test_bad_paths_refused(ed, path, word):
    with pytest.raises(RecipeError, match=word):
        ed.pack_preview(path)


def test_preview_suggests_a_name_and_import_uses_it(ed, pack):
    _write(ed, "mine.toml", PLAIN)
    v = ed.pack_preview(pack)
    c = v["clashes"][0]
    assert c["object"] == "unit.pk_unit_mp" and c["can_rename"] and c["suggest"] == "pk_unit_mp_srcmod"
    with pytest.raises(RecipeError, match="open clashes"):
        ed.pack_import(pack)
    r = ed.pack_import(pack, renames={"pk_unit_mp": c["suggest"]})
    assert r["renamed"] == {"pk_unit_mp": "pk_unit_mp_srcmod"}
    assert {u["squad"] for u in ed.units()["mine"]} == {"pk_unit_mp", "pk_unit_mp_srcmod"}


def test_rename_to_a_stock_name_refused(ed, pack):
    _write(ed, "mine.toml", PLAIN)
    with pytest.raises(RecipeError, match="already used"):
        ed.pack_import(pack, renames={"pk_unit_mp": "conscript_squad_mp"})


def test_export_whole_picked_and_asks_before_overwrite(ed):
    _write(ed, "mine.toml", UNIT.replace('"x" = "pk_gun_w"', '"combat_ext.hardpoints[0].weapon_table[0].weapon" = "pk_gun_w"')
           + '\n[upgrade.pk_up]\ncopy = "mobilize_reserves_mp"\n')
    r = ed.pack_export()
    assert r["file"] == "dstmod-1.0.coh2pack" and r["size"] > 0 and len(r["objects"]) == 3
    assert os.path.dirname(r["path"]) == os.path.join(ed.project_dir, "exports")
    assert ed.pack_export()["exists"]
    assert len(ed.pack_export(overwrite=True)["objects"]) == 3
    p = ed.pack_export(["unit.pk_unit_mp"], "part", "2")
    assert p["file"] == "part-2.coh2pack" and sorted(p["objects"]) == ["unit.pk_unit_mp", "weapon.pk_gun_w"]
    for bad in ("../up", "a b"):
        with pytest.raises(RecipeError, match="pack id"):
            ed.pack_export(pack_id=bad)
    with pytest.raises(RecipeError, match="pack version"):
        ed.pack_export(version="1/2")


def test_export_of_an_empty_project_refused(ed):
    with pytest.raises(RecipeError, match="nothing to pack"):
        ed.pack_export()


def test_dependency_marks_rows_and_is_read_only(ed, pack):
    r = ed.pack_add_dep(pack)
    assert r == {"id": "srcmod", "version": "1.0", "objects": 1}
    d = ed.packs()
    assert d["deps"][0]["id"] == "srcmod" and d["deps"][0]["objects"][0]["title"] == "Pack Unit"
    assert d["objects"] == []                          # only own objects can be shared
    row = next(u for u in ed.units()["mine"] if u["squad"] == "pk_unit_mp")
    assert row["pack"] == "srcmod"
    assert next(x for x in ed.overview() if x["key"] == "pk_unit_mp")["pack"] == "srcmod"
    u = ed.unit("pk_unit_mp")
    assert u["pack"] == "srcmod"
    with pytest.raises(RecipeError, match="read-only"):
        f = next(x for x in u["squad"]["fields"] if isinstance(x["stock"], float))
        ed.save("pk_unit_mp", "squad", {f["path"]: 1.5}, u["etags"][u["squad"]["file"]])
    assert next(f for f in d["files"] if f["id"] == "srcmod")["dependency"]
    assert ed.pack_remove_dep("srcmod") == {"id": "srcmod"}
    assert ed.packs()["deps"] == [] and ed.units()["mine"] == []


def test_own_rows_are_not_from_a_pack(ed):
    _write(ed, "mine.toml", PLAIN)
    assert ed.units()["mine"][0]["pack"] is None and ed.unit("pk_unit_mp")["pack"] is None


def test_add_dep_clash_refused_and_file_left_out(ed, pack):
    _write(ed, "mine.toml", PLAIN)
    before = open(os.path.join(ed.project_dir, "mod.toml"), "rb").read()
    with pytest.raises(BuildFailed):
        ed.pack_add_dep(pack)
    assert open(os.path.join(ed.project_dir, "mod.toml"), "rb").read() == before


def test_merge_preview_does_not_clash_with_itself_then_merge(ed, pack):
    ed.pack_add_dep(pack)
    v = ed.pack_preview(dep="srcmod")
    assert v["clashes"] == [] and v["path"].endswith("srcmod-1.0.coh2pack")
    r = ed.pack_merge_dep("srcmod")
    assert r["objects"] == ["unit.pk_unit_mp"]
    assert ed.packs()["deps"] == []
    row = next(u for u in ed.units()["mine"] if u["squad"] == "pk_unit_mp")
    assert row["pack"] is None
    assert not build.prepare(ed.project_dir, ed.game)[1].errors


def test_merge_when_own_recipe_copies_the_packs_object(ed, pack):
    """The dependency goes away first in a merge: an own copy of its unit must not stop that."""
    ed.pack_add_dep(pack)
    _write(ed, "mine.toml", '[unit.my_copy_mp]\ncopy = "pk_unit_mp"\nname = "Mine"\n')
    assert project.load(ed.project_dir).depends
    ed.pack_merge_dep("srcmod")
    assert {r.key for r in project.load(ed.project_dir).recipes} == {"pk_unit_mp", "my_copy_mp"}


def test_preview_of_unknown_dependency_refused(ed):
    with pytest.raises(RecipeError, match="not a dependency"):
        ed.pack_preview(dep="nope")
    with pytest.raises(RecipeError, match="not a dependency"):
        ed.pack_merge_dep("nope")


def test_page_routes_exist():
    from coh2mod.editor import server
    assert {"packs", "pack_preview"} <= set(server.GET)
    assert {"pack_export", "pack_import", "pack_add_dep", "pack_remove_dep", "pack_merge_dep"} <= set(server.POST)
