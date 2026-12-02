# modloader/coh2mod/tests/test_art_mesh.py
import os

import numpy as np
import pytest

from coh2mod import _deps  # noqa: F401
from coh2mod import model_gltf
from coh2mod.errors import BuildFailed, RecipeError
from coh2mod.parts import art, stats
from coh2mod.tests.test_checks import poke
from coh2mod.tests.test_model_gltf_a2 import CONSCRIPT, T34, stock
import relic_chunky as rc

RECIPE = '''
[unit.conscript_soldier_mp.model]
copy = "armies/soviet/soldiers/conscript/conscript_newrifle"
name = "my_conscript"
mesh = "art/my_conscript/my_conscript.gltf"
'''
D = r"art\armies\soviet\soldiers\my_conscript"


def project_with_gltf(make_project, fs, rel=CONSCRIPT, recipe=RECIPE):
    root = make_project(recipe)
    from pathlib import Path
    path = Path(root) / "art" / "my_conscript" / "my_conscript.gltf"
    path.parent.mkdir(parents=True)
    model_gltf.open_model(stock(fs, rel), rel, str(path))
    return root, path


def run(make_ctx, root):
    proj, ctx = make_ctx(root)
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    return proj, ctx


def key(ctx, group, rel):
    return next(k for k in ctx.data[group] if k.lower() == rel.lower())


def test_mesh_key_builds_high_and_low_from_the_gltf(make_project, make_ctx, fs):
    root, path = project_with_gltf(make_project, fs)
    poke(path, "conscript", "POSITION", 0, 1, 0.05)
    poke(path, "conscript_LOD2", "POSITION", 0, 1, 0.05)
    _, ctx = run(make_ctx, root)
    assert not ctx.errors
    high = rc.ChunkyFile.parse(ctx.data["art_high"][key(ctx, "art_high", D + r"\my_conscript.rgm")])
    low = rc.ChunkyFile.parse(ctx.data["art_low"][key(ctx, "art_low", D + r"\my_conscript.rgm")])
    sh = model_gltf.merged_meshes(stock(fs, CONSCRIPT))[0][2]
    assert not np.array_equal(model_gltf.merged_meshes(high)[0][2].positions(), sh.positions())
    assert [p[0] for p in model_gltf.merged_meshes(low)[0][2].parts] == \
           [p[0] for p in model_gltf.merged_meshes(stock(fs, CONSCRIPT, "art_low"))[0][2].parts]
    winter = ctx.data["art_high"][key(ctx, "art_high", D + r"\skins\winter\my_conscript.rgm")]
    assert model_gltf.merged_meshes(rc.ChunkyFile.parse(winter))[0][2].positions().shape == \
           model_gltf.merged_meshes(stock(fs, r"art\armies\soviet\soldiers\conscript\skins\winter\conscript.rgm"))[0][2].positions().shape
    assert any("glTF my_conscript.gltf" in line for line in ctx.report)
    assert any("winter skin: stock model" in line for line in ctx.report)


def test_textures_still_point_at_the_new_name(make_project, make_ctx, fs):
    root, _ = project_with_gltf(make_project, fs)
    _, ctx = run(make_ctx, root)
    high = rc.ChunkyFile.parse(ctx.data["art_high"][key(ctx, "art_high", D + r"\my_conscript.rgm")])
    tsets = [c.name.rstrip(b"\0").decode() for c in high.walk() if c.kind == b"FOLD" and c.tag == b"TSET"]
    assert tsets and all("my_conscript" in t for t in tsets)


def test_gltf_from_another_model_is_an_error_on_the_mesh_line(make_project, make_ctx, fs):
    root, _ = project_with_gltf(make_project, fs, rel=T34)
    proj, ctx = make_ctx(root)
    stats.apply(proj.recipes[0], ctx)
    with pytest.raises(RecipeError, match="made from .*t34_76") as e:
        art.apply(proj.recipes[0], ctx)
    assert e.value.line == 5


def test_mesh_and_character_together_refused(make_project):
    from coh2mod import project
    root = make_project(RECIPE + 'character = "x.gltf"\n')
    with pytest.raises(BuildFailed) as e:
        project.load(root)
    assert any("one of mesh, character or mesh_hook" in str(x) for x in e.value.errors)


def test_missing_mesh_file(make_project):
    from coh2mod import project
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(RECIPE))
    assert any("file not found: art/my_conscript/my_conscript.gltf" in str(x) for x in e.value.errors)
