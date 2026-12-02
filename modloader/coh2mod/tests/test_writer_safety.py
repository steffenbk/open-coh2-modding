import os

import pytest

from coh2mod import build, writer
from coh2mod.errors import BuildFailed

BAL = '[unit.conscript_soldier_mp]\ncost = { manpower = 20 }\n'


def test_pack_crash_keeps_old_mod(make_project, game, tmp_path, monkeypatch):
    # Review Focus 1: a crash while packing must not leave the player without the mod
    d = make_project(BAL)
    out = str(tmp_path / "mods")
    build.build(d, game, out_root=out, check_game=False)
    attrib = os.path.join(out, "testmod", "Archives", "Attrib.sga")
    before = open(attrib, "rb").read()

    def boom(*a):
        raise RuntimeError("packer died")
    monkeypatch.setattr(writer, "build_stripped_attrib_sga", boom)
    with pytest.raises(RuntimeError):
        build.build(d, game, out_root=out, check_game=False)
    assert open(attrib, "rb").read() == before
    monkeypatch.undo()
    build.build(d, game, out_root=out, check_game=False)      # next build cleans the leftover
    assert not os.path.exists(os.path.join(out, ".testmod.new"))


def test_marker_written(make_project, game, tmp_path):
    d = make_project(BAL)
    build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    with open(tmp_path / "mods" / "testmod" / "mod.ini") as f:
        assert f.readline().strip() == "; made by coh2mod"


def test_same_id_hand_made_folder_is_kept(make_project, game, tmp_path):
    # Review Focus 2: same id in mod.ini is not enough to delete someone's folder
    d = make_project(BAL)
    mod = tmp_path / "mods" / "testmod"
    (mod / "Archives").mkdir(parents=True)
    (mod / "mod.ini").write_text("[mod]\nid = testmod\n")
    (mod / "Archives" / "MyOwn.sga").write_bytes(b"x")
    with pytest.raises(BuildFailed) as e:
        build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert "not made by coh2mod" in str(e.value.errors[0])
    assert (mod / "Archives" / "MyOwn.sga").exists()


def test_pre_marker_coh2mod_folder_is_replaced(make_project, game, tmp_path):
    # folders built before the marker existed (same id, only files coh2mod writes)
    d = make_project(BAL)
    mod = tmp_path / "mods" / "testmod"
    (mod / "Archives").mkdir(parents=True)
    (mod / "mod.ini").write_text("[mod]\nid = testmod\n")
    (mod / "Archives" / "Attrib.sga").write_bytes(b"old")
    build.build(d, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert (mod / "Archives" / "Attrib.sga").read_bytes() != b"old"
