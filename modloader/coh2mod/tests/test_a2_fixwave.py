"""A2 final fix wave (I1-I4, M1-M2): engine-side checks here, the add-on flow in fixwave_flow.py."""
import os

import pytest

from coh2mod import _deps  # noqa: F401
from coh2mod import model_gltf, open_cmd
from coh2mod.errors import RecipeError
from coh2mod.tests.test_addon_blender import SCRIPTS, addons_copy, engine_env
from coh2mod.tests.test_model_gltf import SIGN, _edit, _open, stock


def test_open_refuses_to_overwrite_a_png(fs, game, catalog_dir, tmp_path):
    # I1: the work folder also holds the modder's edited PNGs; a second open must not replace them
    out = tmp_path / "my_conscript" / "my_conscript_stock.gltf"
    open_cmd.open_stock(fs, game, "conscript_squad_mp", str(out), cache_dir=catalog_dir)
    png = out.parent / "conscript_dif.png"
    png.write_bytes(b"edited by the modder")
    with pytest.raises(RecipeError, match="conscript_dif.png") as e:
        open_cmd.open_stock(fs, game, "conscript_squad_mp", str(out.parent / "again.gltf"), cache_dir=catalog_dir)
    assert "Traceback" not in str(e.value)
    assert png.read_bytes() == b"edited by the modder"
    assert not (out.parent / "again.gltf").exists()


def test_not_a_stock_part_says_how_to_fix(fs, tmp_path):
    # I3: the message gives the way forward (join into a stock part)
    path = _open(fs, tmp_path, SIGN, "s")

    def strip(g):
        n = next(n for n in g["nodes"] if "mesh" in n)
        n["name"] = "my_new_box"
        del n["extras"]
    _edit(path, strip)
    with pytest.raises(ValueError) as e:
        model_gltf.to_rgm(stock(fs, SIGN), str(path))
    msg = str(e.value)
    assert msg.startswith("object 'my_new_box' is not a part of the stock model"), msg
    assert "join it into a stock part (select it, then the part, Ctrl+J)" in msg, msg


def test_fixwave_flow(run_blender, game, tmp_path):
    # I1, I2, I4, M1, M2 inside background Blender
    projects = tmp_path / "projects"
    projects.mkdir()
    out = run_blender(os.path.join(SCRIPTS, "fixwave_flow.py"),
                      [addons_copy(tmp_path), game, projects], tmp_path, engine_env(), timeout=1800)
    # M2: a warning, and the start still finished (the script asserts FINISHED)
    assert "m1919a4_hmg_squad_mp is a prop; only soldiers and vehicles can go into a mod yet" in out, out[-3000:]
