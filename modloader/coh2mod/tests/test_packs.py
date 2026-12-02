"""Content packs and dependencies (editor expansion spec 13): export, import preview + choices, build-time merge."""
import json
import os
import zipfile

import pytest

from coh2mod import build, packs, project
from coh2mod.editor import recipe_stats
from coh2mod.errors import BuildFailed, RecipeError

BUILD = "4.0.24336.0"
MESH = "art/my_tank/my_tank.gltf"
SOURCE = {
    "units/my_tank.toml": '''# my tank comment
[unit.my_tank_mp]
copy = "conscript_squad_mp"
name = "My Tank"
build_at = { building = "hq_mp", slot = 3 }

[unit.my_tank_mp.soldier]
key = "my_tank_soldier"
cost = { manpower = 40 }

[unit.my_tank_mp.soldier.model]
copy = "armies/soviet/soldiers/conscript/conscript_newrifle"
name = "my_tank"
mesh = "art/my_tank/my_tank.gltf"

[weapon.my_gun_w]
copy = "grenadier_kar_98k_rifle_mp"

[weapon.my_gun_w.set]
"weapon_bag.damage.max" = 1.5

[unit.my_tank_mp.soldier.set]
"combat_ext.hardpoints[0].weapon_table[0].weapon" = "my_gun_w"

[gun.my_tank_gun]
copy = "weapons/x"
unit = "my_tank_mp"
sounds = { first = "sounds/beep.wav" }
''',
    "units/other.toml": '''[unit.other_mp]
copy = "conscript_squad_mp"
name = "Other"

[upgrade.other_up]
copy = "mobilize_reserves_mp"
research_at = "other_building"

[building.other_building]
copy = "hq_mp"
''',
    "units/swaps.toml": '''[sounds]
"weapons/a/b" = "sounds/beep.wav"
''',
    "units/stockchange.toml": '''[unit.conscript_soldier_mp]
cost = { manpower = 30 }
''',
}
FILES = {MESH: b'{"asset":{}}', "art/my_tank/my_tank.bin": b"bin", "art/my_tank/skin_dif.png": b"png",
         "art/my_tank/work.blend": b"blend file", "sounds/beep.wav": b"RIFFbeep"}


def _project(root, mod_id, recipes, files=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "mod.toml").write_text(f'# keep me\n[mod]\nid = "{mod_id}"\nname = "N"\nversion = "1.2"\nauthor = "a"\n',
                                   encoding="utf-8")
    for rel, text in recipes.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    for rel, data in (files or {}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return str(root)


@pytest.fixture
def src(tmp_path):
    return _project(tmp_path / "src", "srcmod", SOURCE, FILES)


@pytest.fixture
def dst(tmp_path):
    return _project(tmp_path / "dst", "dstmod", {"units/units.toml": "# nothing yet\n"})


@pytest.fixture
def pack(src, tmp_path):
    out = str(tmp_path / "out" / "srcmod-1.2.coh2pack")
    packs.export(src, out, BUILD)
    return out


def _names(path):
    with zipfile.ZipFile(path) as z:
        return set(z.namelist())


def test_objects_list_kinds_files_and_needs(src):
    objs = {o.id: o for o in packs.read_objects(src)}
    u = objs["unit.my_tank_mp"]
    assert u.title == "My Tank" and u.names == ["my_tank_mp", "my_tank_soldier"] and u.models == ["my_tank"]
    assert "weapon.my_gun_w" in u.needs
    assert "art/my_tank/my_tank.bin" in u.files and "art/my_tank/skin_dif.png" in u.files
    assert "art/my_tank/work.blend" not in u.files
    assert objs["upgrade.other_up"].needs == ["building.other_building"]
    assert objs["unit.conscript_soldier_mp"].override == "conscript_soldier_mp"
    assert objs["sounds.weapons/a/b"].files == ["sounds/beep.wav"]


def test_closure_brings_needs_and_the_units_guns(src):
    objs = packs.read_objects(src)
    got = {o.id for o in packs.closure(objs, ["unit.my_tank_mp"])}
    assert got == {"unit.my_tank_mp", "weapon.my_gun_w", "gun.my_tank_gun"}
    with pytest.raises(LookupError):
        packs.closure(objs, ["unit.nope"])


def test_export_whole_project(src, pack):
    m = packs.read_manifest(pack)
    assert m["id"] == "srcmod" and m["version"] == "1.2" and m["game_build"] == BUILD and m["format"] == packs.FORMAT
    assert {o["id"] for o in m["objects"]} >= {"unit.my_tank_mp", "weapon.my_gun_w", "sounds.weapons/a/b"}
    names = _names(pack)
    assert MESH in names and "units/other.toml" in names and "sounds/beep.wav" in names and "mod.toml" not in names
    assert "art/my_tank/work.blend" not in names


def test_export_picked_keeps_comments_and_only_what_is_needed(src, tmp_path):
    out = str(tmp_path / "p.coh2pack")
    m = packs.export(src, out, BUILD, picked=["unit.my_tank_mp"], pack_id="tank", version="2")
    assert m["id"] == "tank" and m["version"] == "2"
    assert {o["id"] for o in m["objects"]} == {"unit.my_tank_mp", "weapon.my_gun_w", "gun.my_tank_gun"}
    assert m["recipes"] == ["units/my_tank.toml"]
    with zipfile.ZipFile(out) as z:
        text = z.read("units/my_tank.toml").decode("utf-8")
    assert "# my tank comment" in text and "other_mp" not in text


def test_export_refuses_what_it_should(src, tmp_path, pack):
    with pytest.raises(RecipeError, match="already exists"):
        packs.export(src, pack, BUILD)
    packs.export(src, pack, BUILD, overwrite=True)
    with pytest.raises(RecipeError, match="ends in"):
        packs.export(src, str(tmp_path / "x.zip"), BUILD)
    with pytest.raises(RecipeError, match="pack id"):
        packs.export(src, str(tmp_path / "x.coh2pack"), BUILD, pack_id="a b")


def test_export_refuses_a_file_outside_the_project(tmp_path):
    (tmp_path / "secret.wav").write_bytes(b"x")
    root = _project(tmp_path / "p", "m", {"units/s.toml": '[sounds]\n"weapons/a" = "../secret.wav"\n'})
    with pytest.raises(RecipeError, match="outside the project"):
        packs.export(root, str(tmp_path / "x.coh2pack"), BUILD)


def test_written_anew_when_the_text_cannot_be_cut_out(tmp_path):
    """A table written with dotted keys under [unit] has no header of its own: it is written back from the data."""
    root = _project(tmp_path / "p", "m", {"units/u.toml": '[unit]\nmine.copy = "conscript_squad_mp"\nmine.set = { "a.b" = 1.0 }\n'})
    out = str(tmp_path / "x.coh2pack")
    packs.export(root, out, BUILD)
    dst = _project(tmp_path / "d", "d", {"units/units.toml": "# x\n"})
    packs.import_pack(dst, out, BUILD)
    r = next(x for x in project.load(dst).recipes if x.key == "mine")
    assert r.copy == "conscript_squad_mp" and r.set == {"a.b": 1.0} and isinstance(r.set["a.b"], float)


def test_float_and_int_stay_as_written(src, dst, pack):
    packs.import_pack(dst, pack, BUILD)
    r = next(x for x in project.load(dst).recipes if x.key == "my_gun_w")
    assert r.set == {"weapon_bag.damage.max": 1.5}


def test_preview_clean_import(dst, pack):
    p = packs.preview(dst, pack, BUILD)
    assert p["refuse"] == "" and p["clashes"] == [] and p["files"]["clash"] == []
    assert "sounds/beep.wav" in p["files"]["new"] and {o["id"] for o in p["objects"]} >= {"unit.my_tank_mp"}
    assert not os.path.exists(os.path.join(dst, "units", "my_tank.toml"))


def test_import_copies_and_the_project_loads(dst, pack):
    rep = packs.import_pack(dst, pack, BUILD)
    assert "unit.my_tank_mp" in rep["objects"] and "units/my_tank.toml" in rep["written"]
    assert os.path.isfile(os.path.join(dst, *MESH.split("/")))
    assert not os.path.exists(os.path.join(dst, "art", "my_tank", "work.blend"))
    proj = project.load(dst)
    assert {r.key for r in proj.recipes} >= {"my_tank_mp", "my_gun_w", "other_mp"}
    with open(os.path.join(dst, "units", "my_tank.toml"), encoding="utf-8") as f:
        text = f.read()
    assert "From pack srcmod 1.2" in text and "# my tank comment" in text
    assert not os.path.isdir(os.path.join(dst, packs.UNPACKED, ".import"))


def test_game_build_mismatch_refused(dst, pack):
    assert "made for game build" in packs.preview(dst, pack, "9.9.9")["refuse"]
    with pytest.raises(RecipeError, match="game build"):
        packs.import_pack(dst, pack, "9.9.9")


def _clash_project(dst):
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('# my comment stays\n[unit.my_tank_mp]\ncopy = "conscript_squad_mp"\nname = "Mine"\n')
    return dst


def test_a_clash_is_never_silent(dst, pack):
    _clash_project(dst)
    p = packs.preview(dst, pack, BUILD)
    c = next(x for x in p["clashes"] if x["name"] == "my_tank_mp")
    assert c["type"] == "key" and c["object"] == "unit.my_tank_mp" and c["with"] == "units/units.toml" and c["can_rename"]
    before = open(os.path.join(dst, "units", "units.toml"), encoding="utf-8").read()
    with pytest.raises(RecipeError, match="open clashes"):
        packs.import_pack(dst, pack, BUILD)
    assert open(os.path.join(dst, "units", "units.toml"), encoding="utf-8").read() == before
    assert not os.path.exists(os.path.join(dst, "units", "my_tank.toml"))


def test_clash_skip(dst, pack):
    _clash_project(dst)
    rep = packs.import_pack(dst, pack, BUILD, skip=["unit.my_tank_mp"])
    assert rep["skipped"] == ["unit.my_tank_mp"]
    proj = project.load(dst)
    assert next(r for r in proj.recipes if r.key == "my_tank_mp").text["screen_name"] == "Mine"
    assert any(r.key == "other_mp" for r in proj.recipes)


def test_clash_replace(dst, pack):
    _clash_project(dst)
    rep = packs.import_pack(dst, pack, BUILD, replace=["unit.my_tank_mp"])
    assert rep["replaced"] == ["unit.my_tank_mp"]
    assert next(r for r in project.load(dst).recipes if r.key == "my_tank_mp").text["screen_name"] == "My Tank"
    text = open(os.path.join(dst, "units", "units.toml"), encoding="utf-8").read()
    assert "my comment stays" in text and "Mine" not in text


def test_clash_rename_follows_every_reference(dst, pack):
    _clash_project(dst)
    rep = packs.import_pack(dst, pack, BUILD, renames={"my_tank_mp": "pack_tank"})
    assert rep["renamed"] == {"my_tank_mp": "pack_tank"}
    proj = project.load(dst)
    assert next(r for r in proj.recipes if r.key == "my_tank_mp").text["screen_name"] == "Mine"
    assert next(r for r in proj.recipes if r.key == "pack_tank").text["screen_name"] == "My Tank"
    assert next(g for g in proj.guns if g.key == "my_tank_gun").unit == "pack_tank"


def test_rename_leaves_names_and_paths_alone(tmp_path):
    src = _project(tmp_path / "s", "s", {"units/a.toml": '''[unit.x]
copy = "conscript_squad_mp"
name = "x"
description = "x"
build_at = { building = "ebps/races/soviet/x", slot = 1 }

[unit.y]
copy = "x"

[unit.x.soldier]
key = "x_s"

[unit.x.soldier.model]
copy = "armies/x"
name = "x"
mesh = "art/x/x.gltf"
'''}, {"art/x/x.gltf": b"{}"})
    out = str(tmp_path / "a.coh2pack")
    packs.export(src, out, BUILD)
    dst = _project(tmp_path / "d", "d", {"units/b.toml": '[unit.x]\ncopy = "conscript_squad_mp"\n'})
    packs.import_pack(dst, out, BUILD, renames={"x": "new_x"})
    rs = {r.key: r for r in project.load(dst).recipes if r.file.endswith("a.toml")}
    n = rs["new_x"]
    assert n.text == {"screen_name": "x", "help_text": "x"}             # free text never changes
    assert n.build_at["building"] == "ebps/races/soviet/x"              # a path form is a stock path
    assert rs["y"].copy == "new_x"
    soldier = rs["x_s"]
    assert soldier.model["copy"] == "armies/x" and soldier.model["name"] == "new_x"
    assert soldier.model["mesh"].endswith(os.path.join("art", "x", "x.gltf"))


def test_rename_checks_the_new_name(dst, pack):
    _clash_project(dst)
    with pytest.raises(RecipeError, match="already used"):
        packs.import_pack(dst, pack, BUILD, renames={"my_tank_mp": "other_mp"})
    with pytest.raises(RecipeError, match="lower-case"):
        packs.import_pack(dst, pack, BUILD, renames={"my_tank_mp": "Bad Name"})
    with pytest.raises(RecipeError, match="already used"):
        packs.import_pack(dst, pack, BUILD, renames={"my_tank_mp": "hq_mp"}, stock_names={"hq_mp"})


def test_override_clash_cannot_be_renamed(dst, pack):
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.mine]\nstock = "conscript_soldier_mp"\n')
    c = next(x for x in packs.preview(dst, pack, BUILD)["clashes"] if x["type"] == "override")
    assert c["name"] == "conscript_soldier_mp" and not c["can_rename"] and c["with_id"] == "unit.mine"
    with pytest.raises(RecipeError, match="open clashes"):
        packs.import_pack(dst, pack, BUILD, renames={"conscript_soldier_mp": "x_y"})
    packs.import_pack(dst, pack, BUILD, replace=["unit.conscript_soldier_mp"])
    assert not any(r.key == "mine" for r in project.load(dst).recipes)


def test_swap_clash(dst, pack):
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('# stays\n[sounds]\n"weapons/a/b" = "stock:x/y"\n"weapons/c" = "stock:x/z"\n')
    assert [c["type"] for c in packs.preview(dst, pack, BUILD)["clashes"]] == ["swap"]
    with pytest.raises(RecipeError, match="open clashes"):
        packs.import_pack(dst, pack, BUILD)
    packs.import_pack(dst, pack, BUILD, replace=["sounds.weapons/a/b"])
    proj = project.load(dst)
    by = {s.target.lower(): s.source for s in proj.sounds}
    assert by["weapons\\c"] == "stock:x\\z" and by["weapons\\a\\b"].endswith("beep.wav")
    assert "# stays" in open(os.path.join(dst, "units", "units.toml"), encoding="utf-8").read()


def test_model_name_clash_is_found_and_renamed(dst, pack):
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.mine]\ncopy = "conscript_squad_mp"\n[unit.mine.soldier]\nkey = "mine_s"\n'
                '[unit.mine.soldier.model]\ncopy = "armies/a"\nname = "my_tank"\n')
    c = packs.preview(dst, pack, BUILD)["clashes"]
    assert [(x["type"], x["name"]) for x in c] == [("model", "my_tank")]
    packs.import_pack(dst, pack, BUILD, renames={"my_tank": "pack_model"})
    rs = {r.key: r for r in project.load(dst).recipes}
    assert rs["my_tank_soldier"].model["name"] == "pack_model" and rs["mine_s"].model["name"] == "my_tank"


def _file_clash(dst):
    p = os.path.join(dst, *MESH.split("/"))
    os.makedirs(os.path.dirname(p))
    with open(p, "wb") as f:
        f.write(b'{"mine":1}')


def test_same_file_is_no_clash(dst, pack):
    p = os.path.join(dst, "sounds", "beep.wav")
    os.makedirs(os.path.dirname(p))
    with open(p, "wb") as f:
        f.write(FILES["sounds/beep.wav"])
    f = packs.preview(dst, pack, BUILD)["files"]
    assert "sounds/beep.wav" in f["same"] and f["clash"] == []


def test_file_clash_needs_a_choice(dst, pack):
    _file_clash(dst)
    assert packs.preview(dst, pack, BUILD)["files"]["clash"] == [MESH]
    with pytest.raises(RecipeError, match="differ from yours"):
        packs.import_pack(dst, pack, BUILD)


def test_file_clash_keep(dst, pack):
    _file_clash(dst)
    rep = packs.import_pack(dst, pack, BUILD, files_choice="keep")
    assert rep["kept_files"] == [MESH]
    with open(os.path.join(dst, *MESH.split("/")), "rb") as f:
        assert f.read() == b'{"mine":1}'


def test_file_clash_replace(dst, pack):
    _file_clash(dst)
    packs.import_pack(dst, pack, BUILD, files_choice="replace")
    with open(os.path.join(dst, *MESH.split("/")), "rb") as f:
        assert f.read() == FILES[MESH]


def test_file_clash_subfolder_moves_all_and_follows_paths(dst, pack):
    _file_clash(dst)
    packs.import_pack(dst, pack, BUILD, files_choice="subfolder")
    with open(os.path.join(dst, *MESH.split("/")), "rb") as f:
        assert f.read() == b'{"mine":1}'
    moved = os.path.join(dst, "art", "srcmod", "my_tank")
    assert sorted(os.listdir(moved)) == ["my_tank.bin", "my_tank.gltf", "skin_dif.png"]
    proj = project.load(dst)
    r = next(x for x in proj.recipes if x.key == "my_tank_soldier")
    assert r.model["mesh"] == os.path.join(moved, "my_tank.gltf")
    g = next(x for x in proj.guns if x.key == "my_tank_gun")
    assert g.sounds["first"] == os.path.join(dst, "sounds", "srcmod", "beep.wav")     # still in the sounds folder


def test_recipe_file_taken_gets_a_name_beside_it(dst, pack):
    with open(os.path.join(dst, "units", "other.toml"), "w", encoding="utf-8") as f:
        f.write("# mine\n")
    rep = packs.import_pack(dst, pack, BUILD)
    assert "units/other_srcmod.toml" in rep["written"]
    assert open(os.path.join(dst, "units", "other.toml"), encoding="utf-8").read() == "# mine\n"


def test_failed_import_puts_everything_back(dst, pack, monkeypatch):
    real = project.load
    calls = []

    def fail(d):
        calls.append(d)
        if len(calls) > 1:                 # after writing (the first load reads what is there)
            raise BuildFailed([RecipeError("nope")])
        return real(d)
    monkeypatch.setattr(project, "load", fail)
    with pytest.raises(BuildFailed):
        packs.import_pack(dst, pack, BUILD)
    assert not os.path.exists(os.path.join(dst, "units", "my_tank.toml"))
    assert not os.path.exists(os.path.join(dst, *MESH.split("/")))


def _forge(tmp_path, pack, change):
    out = str(tmp_path / "forged.coh2pack")
    with zipfile.ZipFile(pack) as z:
        items = {n: z.read(n) for n in z.namelist()}
    m = json.loads(items[packs.MANIFEST])
    change(m, items)
    items[packs.MANIFEST] = json.dumps(m).encode()
    with zipfile.ZipFile(out, "w") as z:
        for n, d in items.items():
            z.writestr(n, d)
    return out


@pytest.mark.parametrize("member", ["../evil.png", "art/../../evil.png", "C:/evil.png", "/evil.png", ".git/x.png",
                                    "art\\evil.png"])
def test_a_pack_cannot_write_outside(tmp_path, pack, member):
    def change(m, items):
        items[member] = b"x"
        m["files"][member] = packs._hash(b"x")
    with pytest.raises(RecipeError, match="should not"):
        packs.read_manifest(_forge(tmp_path, pack, change))


def test_a_stray_member_is_refused(tmp_path, pack):
    def change(m, items):
        items["art/stray.png"] = b"x"
    with pytest.raises(RecipeError, match="should not"):
        packs.read_manifest(_forge(tmp_path, pack, change))


def test_a_toml_file_cannot_pose_as_a_source_file(tmp_path, pack):
    def change(m, items):
        items["art/sneak.toml"] = b"[unit.x]\n"
        m["files"]["art/sneak.toml"] = packs._hash(b"[unit.x]\n")
    with pytest.raises(RecipeError, match="wrong list"):
        packs.read_manifest(_forge(tmp_path, pack, change))


def test_newer_format_and_damage_refused(tmp_path, dst, pack):
    with pytest.raises(RecipeError, match="update the add-on"):
        packs.read_manifest(_forge(tmp_path, pack, lambda m, items: m.update(format=99)))

    def damage(m, items):
        items["sounds/beep.wav"] = b"other"
    with pytest.raises(RecipeError, match="damaged"):
        packs.preview(dst, _forge(tmp_path, pack, damage), BUILD)
    with pytest.raises(RecipeError, match="readable pack"):
        bad = tmp_path / "bad.coh2pack"
        bad.write_bytes(b"not a zip")
        packs.read_manifest(str(bad))


def test_a_pack_recipe_cannot_reach_outside(tmp_path, dst, pack):
    (tmp_path / "dst" / "..").resolve()
    (tmp_path / "secret.png").write_bytes(b"s")

    def change(m, items):
        t = b'[sounds]\n"weapons/z" = "../../../secret.png"\n'
        items["units/swaps.toml"] = t
        m["files"]["units/swaps.toml"] = packs._hash(t)
    forged = _forge(tmp_path, pack, change)
    with pytest.raises((RecipeError, BuildFailed)):
        packs.import_pack(dst, forged, BUILD)


# dependencies -------------------------------------------------------------------------------------------------------
def test_add_dependency_loads_with_marks(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    assert os.path.isfile(os.path.join(dst, "packs", "srcmod-1.2.coh2pack"))
    text = open(os.path.join(dst, "mod.toml"), encoding="utf-8").read()
    assert "# keep me" in text and "format = 2" in text and "[[depends]]" in text
    proj = project.load(dst)
    assert [d.id for d in proj.depends] == ["srcmod"]
    r = next(x for x in proj.recipes if x.key == "my_tank_mp")
    assert r.pack == "srcmod" and packs.UNPACKED in r.file
    assert next(x for x in proj.guns if x.key == "my_tank_gun").pack == "srcmod"
    assert proj.sounds[0].pack == "srcmod"
    nested = next(x for x in proj.recipes if x.key == "my_tank_soldier")
    assert nested.pack == "srcmod" and os.path.isfile(nested.model["mesh"])


def test_own_recipes_have_no_mark(dst, pack):
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.mine]\ncopy = "conscript_squad_mp"\n')
    packs.add_dependency(dst, pack, BUILD)
    assert next(x for x in project.load(dst).recipes if x.key == "mine").pack is None


def test_dependency_objects_are_read_only(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    r = next(x for x in project.load(dst).recipes if x.key == "my_tank_mp")
    with pytest.raises(RecipeError, match="read-only"):
        recipe_stats.save(r.file, "unit.my_tank_mp", top={"name": "x"})


def test_dependency_key_clash_refused_and_nothing_changed(dst, pack):
    _clash_project(dst)
    before = open(os.path.join(dst, "mod.toml"), encoding="utf-8").read()
    with pytest.raises(BuildFailed) as e:
        packs.add_dependency(dst, pack, BUILD)
    assert "made twice" in " ".join(map(str, e.value.errors))
    assert open(os.path.join(dst, "mod.toml"), encoding="utf-8").read() == before
    assert not os.path.exists(os.path.join(dst, "packs", "srcmod-1.2.coh2pack"))
    assert project.load(dst).depends == []


def test_dependency_override_clash_names_both(dst, pack):
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.mine]\nstock = "conscript_soldier_mp"\n')
    with pytest.raises(BuildFailed) as e:
        packs.add_dependency(dst, pack, BUILD)
    msg = " ".join(map(str, e.value.errors))
    assert "both change the game's conscript_soldier_mp" in msg and "pack srcmod" in msg


def test_two_own_recipes_on_one_stock_stay_as_before(tmp_path):
    root = _project(tmp_path / "p", "m", {"units/a.toml": '[unit.a]\nstock = "hq_mp"\n[unit.b]\nstock = "hq_mp"\n'})
    assert len(project.load(root).recipes) == 2


def test_add_dependency_twice_and_other_refusals(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    with pytest.raises(RecipeError, match="already a dependency"):
        packs.add_dependency(dst, pack, BUILD)
    with pytest.raises(RecipeError, match="not a dependency"):
        packs.remove_dependency(dst, "nope")


def test_wrong_game_build_refused(dst, pack):
    with pytest.raises(RecipeError, match="game build"):
        packs.add_dependency(dst, pack, "9.9.9")


def test_remove_dependency_leaves_the_file(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    packs.remove_dependency(dst, "srcmod")
    proj = project.load(dst)
    assert proj.depends == [] and not any(r.key == "my_tank_mp" for r in proj.recipes)
    assert os.path.isfile(os.path.join(dst, "packs", "srcmod-1.2.coh2pack"))
    assert not os.path.isdir(os.path.join(dst, packs.UNPACKED, "srcmod"))
    assert "# keep me" in open(os.path.join(dst, "mod.toml"), encoding="utf-8").read()


def test_merge_makes_them_own(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    rep = packs.merge_dependency(dst, "srcmod", BUILD)
    assert "unit.my_tank_mp" in rep["objects"]
    proj = project.load(dst)
    assert proj.depends == []
    r = next(x for x in proj.recipes if x.key == "my_tank_mp")
    assert r.pack is None and packs.UNPACKED not in r.file


def test_failed_merge_keeps_the_dependency(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    with pytest.raises(RecipeError):
        packs.merge_dependency(dst, "srcmod", "9.9.9")
    assert [d.id for d in project.load(dst).depends] == ["srcmod"]


def test_mod_toml_problems_are_plain_errors(dst, pack):
    packs.add_dependency(dst, pack, BUILD)
    p = os.path.join(dst, "mod.toml")
    text = open(p, encoding="utf-8").read()

    def fails(new, match):
        with open(p, "w", encoding="utf-8") as f:
            f.write(new)
        with pytest.raises(BuildFailed) as e:
            project.load(dst)
        assert match in " ".join(map(str, e.value.errors))
    fails(text.replace('version = "1.2"\npack', 'version = "9"\npack'), "is pack srcmod 1.2")
    fails(text.replace("packs/srcmod", "packs/nothere"), "file not found")
    fails(text.replace("format = 2", "format = 99"), "update the add-on")
    fails(text.replace('id = "srcmod"\n', ""), "needs id, version")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    project.load(dst)


def test_pack_replaced_on_disk_is_unpacked_again(src, dst, pack, tmp_path):
    packs.add_dependency(dst, pack, BUILD)
    copy = os.path.join(dst, "packs", "srcmod-1.2.coh2pack")
    with open(os.path.join(src, "units", "other.toml"), "a", encoding="utf-8") as f:
        f.write('\n[unit.late_mp]\ncopy = "conscript_squad_mp"\n')
    packs.export(src, copy, BUILD, overwrite=True)
    assert any(r.key == "late_mp" for r in project.load(dst).recipes)


def test_export_names_the_packs_it_needs(dst, pack, tmp_path):
    packs.add_dependency(dst, pack, BUILD)
    with open(os.path.join(dst, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.mine]\ncopy = "my_tank_mp"\n')
    out = str(tmp_path / "second.coh2pack")
    m = packs.export(dst, out, BUILD)
    assert m["depends"] == [{"id": "srcmod", "version": "1.2"}]
    assert {o["id"] for o in m["objects"]} == {"unit.mine"}
    third = _project(tmp_path / "third", "t", {"units/x.toml": "# x\n"})
    assert packs.preview(third, out, BUILD)["needs_packs"] == ["srcmod 1.2"]
    with pytest.raises(BuildFailed) as e:
        packs.add_dependency(third, out, BUILD)
    assert "needs pack srcmod" in " ".join(map(str, e.value.errors))


# real game: a dependency reaches the build ---------------------------------------------------------------------------
REAL = {"units/a.toml": '''[unit.pack_squad_mp]
copy = "conscript_squad_mp"
name = "Pack Squad"
build_at = { building = "hq_mp", slot = 3 }

[weapon.pack_rifle]
copy = "grenadier_kar_98k_rifle_mp"
'''}


def test_dependency_reaches_the_dry_build(game, tmp_path):
    from coh2mod.stock import game_build
    bid = game_build(game)
    src = _project(tmp_path / "s", "packer", REAL)
    out = str(tmp_path / "packer-1.2.coh2pack")
    packs.export(src, out, bid)
    dst = _project(tmp_path / "d", "user", {"units/u.toml": '[unit.user_squad_mp]\ncopy = "pack_squad_mp"\nname = "On top"\n'})
    packs.add_dependency(dst, out, bid)
    proj, ctx = build.prepare(dst, game)
    assert not ctx.errors, ctx.errors
    assert {"pack_squad_mp", "pack_rifle", "user_squad_mp"} <= set(ctx.made)


def test_dependency_of_another_game_build_stops_the_build(game, tmp_path):
    from coh2mod.stock import game_build
    src = _project(tmp_path / "s", "packer", REAL)
    out = str(tmp_path / "packer-1.2.coh2pack")
    packs.export(src, out, "1.2.3")
    dst = _project(tmp_path / "d", "user", {"units/u.toml": "# x\n"})
    packs.add_dependency(dst, out, "1.2.3")
    _, ctx = build.prepare(dst, game)
    assert game_build(game) != "1.2.3"
    assert any("made for game build 1.2.3" in str(e) for e in ctx.errors)
