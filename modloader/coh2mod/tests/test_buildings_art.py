"""Building models (buildings spec 6.2 / 6.3): a map building names its model folder directly (no .abp); the copy keeps
every stem file under the new name, re-points the blueprint's 4 model strings, and owns only the shared textures the
recipe names."""
import ntpath
from pathlib import Path

import pytest

from coh2mod import model_gltf, open_cmd, paths
from coh2mod.errors import RecipeError
from coh2mod.parts import art, stats
from coh2mod.tests.conftest import png_bytes
from rgd_parser import DT_STRING
import relic_chunky as rc

MODEL = r"art\environment\buildings\ardenes_rural\buildings\multisub_3x3x2_01\multisub_3x3x2_01\multisub_3x3x2_01"
COPY = "environment/buildings/ardenes_rural/buildings/multisub_3x3x2_01/multisub_3x3x2_01/multisub_3x3x2_01"
NEW = r"art\environment\buildings\ardenes_rural\buildings\multisub_3x3x2_01\my_house\my_house"
SUBST = r"art\environment\buildings\ardenes_rural\shared_textures\substances\substance_ardenes_rural_dif"


def recipe(model_extra=""):
    return f'''
[building.my_house]
copy = "multisub_3x3x2_01"

[building.my_house.model]
copy = "{COPY}"
name = "my_house"
{model_extra}
'''


def build(make_project, make_ctx, text, files=None):
    proj, ctx = make_ctx(make_project(text, files=files))
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    return proj, ctx


def ours(ctx, group):
    return {k.lower(): v for k, v in ctx.data[group].items() if k.lower().startswith(ntpath.dirname(NEW).lower())}


def tsets(data):
    return sorted(c.name.rstrip(b"\0").decode() for c in rc.ChunkyFile.parse(data).walk()
                  if c.kind == b"FOLD" and c.tag == b"TSET")


def test_direct_model_copies_every_stem_file_under_the_new_name(make_project, make_ctx, fs):
    _, ctx = build(make_project, make_ctx, recipe())
    got = {g: sorted(ntpath.basename(k) for k in ours(ctx, g)) for g in ("common", "art_high", "art_low")}
    assert got == {"common": ["my_house.mua", "my_house.muax", "my_house.puax", "my_house.rpb", "my_house.sua"],
                   "art_high": ["my_house.rga", "my_house.rgm", "my_house.rgo"],
                   "art_low": ["my_house.rga", "my_house.rgm", "my_house.rgo"]}
    assert sum(len(v) for v in got.values()) == 11
    for g, names in got.items():                     # no mesh, no texture: every file is the stock bytes
        for n in names:
            assert ours(ctx, g)[(NEW + n[len("my_house"):]).lower()] == fs.read_group(g, MODEL + n[len("my_house"):])
    assert not any(k.lower().endswith(".abp") for g in ctx.data.values() for k in g)
    assert not any(k.lower().startswith(ntpath.dirname(MODEL).lower()) for g in ctx.data.values() for k in g)


def test_direct_model_repoints_the_four_blueprint_strings(make_project, make_ctx):
    proj, ctx = build(make_project, make_ctx, recipe())
    text = [e.value for _, e in paths.leaves(ctx.rgd(proj.recipes[0]).root) if e.type == DT_STRING]
    assert len([v for v in text if NEW[4:].lower() in v.lower()]) == 4
    assert not [v for v in text if MODEL[4:].lower() in v.lower()]
    assert any("model environment" in line and "4 blueprint strings" in line for line in ctx.report)


def test_direct_model_with_mesh_rebuilds_both_rgm(make_project, make_ctx, fs, game, tmp_path):
    gltf = tmp_path / "proj" / "art" / "my_house" / "my_house.gltf"
    gltf.parent.mkdir(parents=True)
    open_cmd.open_stock(fs, game, MODEL + ".rgm", str(gltf))
    _, ctx = build(make_project, make_ctx, recipe('mesh = "art/my_house/my_house.gltf"'))
    for g in ("art_high", "art_low"):     # the report names the stock file it was rebuilt from
        assert any(f"model {g} multisub_3x3x2_01.rgm: glTF my_house.gltf" in line for line in ctx.report), g


def test_no_abp_and_no_rgm_is_the_no_stock_model_error(make_project, make_ctx):
    text = recipe().replace(COPY, "environment/buildings/nothing/here")
    with pytest.raises(RecipeError) as e:
        build(make_project, make_ctx, text)
    assert "no stock model" in e.value.msg


def test_named_shared_texture_becomes_an_own_copy(make_project, make_ctx, fs):
    files = {"art/my_house/substance_ardenes_rural_dif.png": png_bytes((64, 64))}
    _, ctx = build(make_project, make_ctx,
                   recipe('textures = { substance_ardenes_rural_dif = "art/my_house/substance_ardenes_rural_dif.png" }'),
                   files)
    own = NEW.rsplit("\\", 1)[0] + "\\my_house_substance_ardenes_rural_dif"
    assert (own + ".rgt").lower() in ours(ctx, "common")
    for g in ("art_high", "art_low"):
        names = [n.lower() for n in tsets(ours(ctx, g)[(NEW + ".rgm").lower()])]
        stock = [n.lower() for n in tsets(fs.read_group(g, MODEL + ".rgm"))]
        assert own.lower() in names and SUBST.lower() not in names, g
        assert sorted(names) == sorted(own.lower() if n == SUBST.lower() else n for n in stock), g
    assert not any(k.lower().startswith(r"art\environment\buildings\ardenes_rural\shared_textures")
                   for g in ctx.data.values() for k in g)


def test_unknown_texture_names_the_stems(make_project, make_ctx):
    files = {"art/my_house/x.png": png_bytes()}
    with pytest.raises(RecipeError) as e:
        build(make_project, make_ctx, recipe('textures = { substance_nope_dif = "art/my_house/x.png" }'), files)
    assert "substance_ardenes_rural_dif" in e.value.msg and "substance_nope_dif" in e.value.msg
