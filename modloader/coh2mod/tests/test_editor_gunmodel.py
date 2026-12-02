"""Editor v4 Model row (spec 5) against the real game files. Builds go to tmp folders only."""
import pytest

from coh2mod import importart
from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import _free, ed  # noqa: F401  (fixture)
from coh2mod.tests.test_editor_soundfx import W, ed_unit  # noqa: F401  (fixture)
from gunmesh_helpers import open_gun

PPSH_LOOK = "conscript_ppsh-41_sub_machine_gun_mp"


@pytest.fixture
def with_mesh(ed_unit, fs, game, tmp_path):  # noqa: F811
    ed, key = ed_unit
    work = tmp_path / "work"
    importart.import_art(ed.project_dir, open_gun(fs, game, work), fs, "long_mosin", None, str(work))
    pw = tmp_path / "work_ppsh"
    importart.import_art(ed.project_dir, open_gun(fs, game, pw, "smg_ppsh41"), fs, "fat_ppsh", None, str(pw))
    return ed, key


def test_model_options_only_same_gun(with_mesh):
    ed, key = with_mesh
    s = ed.sound_look(key, W)
    assert s["model"]["current"] is None
    assert [o["name"] for o in s["model"]["options"]] == ["long_mosin"]
    assert s["model"]["options"][0]["verts"] == 513 and s["model"]["options"][0]["edited_texture"] is False


def test_set_model_creates_gun_table_then_build(with_mesh, tmp_path):
    ed, key = with_mesh
    s = ed.sound_look(key, W)
    s = ed.set_model(key, W, "long_mosin", s["etags"])
    assert s["model"]["current"] == "long_mosin" and s["gun"] is not None
    ed.build(out_root=str(tmp_path / "mods"))


def test_model_back_to_stock_drops_empty_table(with_mesh):
    ed, key = with_mesh
    s = ed.set_model(key, W, "long_mosin", ed.sound_look(key, W)["etags"])
    s = ed.model_to_stock(key, W, s["etags"])
    assert s["model"]["current"] is None and s["gun"] is None


def test_other_gun_mesh_refused(with_mesh):
    ed, key = with_mesh
    with pytest.raises(RecipeError, match="fat_ppsh is made from smg_ppsh41"):
        ed.set_model(key, W, "fat_ppsh", ed.sound_look(key, W)["etags"])


def test_stock_unit_refused(ed):  # noqa: F811
    s = ed.sound_look("conscript_squad_mp", W)
    with pytest.raises(RecipeError, match="make a new unit"):
        ed.set_model("conscript_squad_mp", W, "long_mosin", s["etags"])


def test_sounds_back_to_stock_keeps_model(with_mesh, tmp_path):       # Review Focus 1
    ed, key = with_mesh
    s = ed.set_model(key, W, "long_mosin", ed.sound_look(key, W)["etags"])
    s = ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    s = ed.gun_to_stock(key, W, s["etags"])
    assert s["model"]["current"] == "long_mosin"
    assert all(x["pick"] is None for x in s["slots"])
    ed.build(out_root=str(tmp_path / "mods"))


def test_last_slot_back_keeps_model(with_mesh):                        # Review Focus 1
    ed, key = with_mesh
    s = ed.set_model(key, W, "long_mosin", ed.sound_look(key, W)["etags"])
    s = ed.pick(key, W, "shell_eject[0]", "fx_explosion/75mm_dirt_explosion_combo_00", s["etags"])
    s = ed.pick(key, W, "shell_eject[0]", None, s["etags"])
    assert s["gun"] is not None and s["model"]["current"] == "long_mosin"


def test_look_change_with_model_needs_drop_and_drops_model(with_mesh):
    ed, key = with_mesh
    s = ed.set_model(key, W, "long_mosin", ed.sound_look(key, W)["etags"])
    with pytest.raises(RecipeError, match="belong to the old gun"):
        ed.save_look(key, W, PPSH_LOOK, s["etags"])
    s = ed.save_look(key, W, PPSH_LOOK, s["etags"], drop_gun=True)
    assert s["look"] == PPSH_LOOK and s["model"]["current"] is None
    assert [o["name"] for o in s["model"]["options"]] == ["fat_ppsh"]


def test_set_model_stale_etag_refused(with_mesh):
    ed, key = with_mesh
    s = ed.sound_look(key, W)
    ed.set_model(key, W, "long_mosin", s["etags"])
    with pytest.raises(RecipeError, match="changed on disk"):
        ed.model_to_stock(key, W, s["etags"])          # old etags
