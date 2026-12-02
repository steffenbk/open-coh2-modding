import os

import pytest

from coh2mod import build, project
from coh2mod.errors import BuildFailed
from conftest import png_bytes
import sga_extract  # noqa: E402  (on sys.path through coh2mod._deps)


UNIT = '''
    [unit.my_squad_mp]
    copy = "conscript_squad_mp"
    name = "My Squad"
    icon = "art/my_icon.png"
    build_at = { building = "hq_mp", slot = 10 }
    [unit.my_squad_mp.soldier]
    key = "my_soldier_mp"
    set = { "health_ext.hitpoints" = 160 }
'''


def sga_files(path):
    with open(path, "rb") as f:
        hdr = sga_extract.read_header(f)
        return {p.lower() for p in sga_extract.build_file_paths(sga_extract.read_data_header(f, hdr))}


def test_build_writes_mod_folder(make_project, game, tmp_path):
    d = make_project(UNIT, files={"art/my_icon.png": png_bytes()})
    out = str(tmp_path / "mods")
    res = build.build(d, game, out_root=out, check_game=False)
    mod = os.path.join(out, "testmod")
    assert res.mod_dir == mod
    ini = open(os.path.join(mod, "mod.ini")).read()
    assert "id = testmod" in ini and "icons = ui\\modicons\\testmod\\icons.swf" in ini
    assert "[attrib:common]\narchive = Archives\\Attrib" in ini
    assert "[data:common:01]\narchive = Archives\\Data" in ini
    assert "[locale:English]\nfolder = Locale\\English" in ini
    attrib = sga_files(os.path.join(mod, "Archives", "Attrib.sga"))
    assert r"attrib\sbps\races\soviet\soldiers\my_squad\my_squad_mp.rgd" in attrib
    assert r"attrib\ebps\races\soviet\buildings\base_building\hq\hq_mp.rgd" in attrib
    assert r"ui\modicons\testmod\icons.swf" in sga_files(os.path.join(mod, "Archives", "Data.sga"))
    ucs = open(os.path.join(mod, "Locale", "English", "testmod.English.ucs"), "rb").read()
    assert ucs.startswith(b"\xff\xfe") and "20000001\tMy Squad\r\n" in ucs[2:].decode("utf-16-le")
    assert os.path.isfile(os.path.join(d, "mod.lock"))
    assert len(res.fingerprint) == 16


def test_rebuild_is_identical(make_project, game, tmp_path):
    # Review Focus 2
    d = make_project(UNIT, files={"art/my_icon.png": png_bytes()})
    out = str(tmp_path / "mods")
    a = build.build(d, game, out_root=out, check_game=False)
    b = build.build(d, game, out_root=out, check_game=False)
    assert a.fingerprint == b.fingerprint


def test_rebuild_is_identical_across_clock_ticks(make_project, game, tmp_path, monkeypatch):
    # build_gamemode_sga stamps time.time() into each SGA file entry; builds a second apart differed
    import time
    d = make_project(UNIT, files={"art/my_icon.png": png_bytes()})
    out = str(tmp_path / "mods")
    monkeypatch.setattr(time, "time", lambda: 1_000_000_000.0)
    a = build.build(d, game, out_root=out, check_game=False)
    monkeypatch.setattr(time, "time", lambda: 1_000_000_999.0)
    b = build.build(d, game, out_root=out, check_game=False)
    assert a.fingerprint == b.fingerprint


def test_refuses_foreign_mod_folder(make_project, game, tmp_path):
    # Review Focus 4
    d = make_project(UNIT, files={"art/my_icon.png": png_bytes()})
    mod = tmp_path / "mods" / "testmod"
    mod.mkdir(parents=True)
    (mod / "notes.txt").write_text("mine")
    with pytest.raises(BuildFailed) as e:
        build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert "not made by coh2mod" in str(e.value.errors[0])
    assert (mod / "notes.txt").read_text() == "mine"


def test_failed_squad_with_soldier_lists_errors(make_project, game, tmp_path):
    # the nested soldier of a squad that failed must not crash the build (KeyError on the parent)
    d = make_project('''
        [unit.a_squad_mp]
        copy = "conscript_sqad_mp"
        [unit.a_squad_mp.soldier]
        key = "a_soldier_mp"
    ''')
    with pytest.raises(BuildFailed) as e:
        build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    msgs = [str(x) for x in e.value.errors]
    assert any("did you mean conscript_squad_mp" in m for m in msgs)
    assert any("a_squad_mp could not be built" in m for m in msgs)


def test_errors_stop_before_writing(make_project, game, tmp_path):
    d = make_project('[unit.a_squad_mp]\ncopy = "conscript_squad_mp"\nbuild_at = { building = "hq_mp", slot = 11 }\n')
    out = tmp_path / "mods"
    with pytest.raises(BuildFailed):
        build.build(d, game, out_root=str(out), check_game=False)
    assert not out.exists()
