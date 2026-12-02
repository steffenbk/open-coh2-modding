"""Build: animations from the recipe's mesh glTF merged into the copied <new>.rga (rga spec step 3). The glTF
reader (anim_gltf.from_gltf) is replaced here; test_anim_export covers it on real files."""
from pathlib import Path

import pytest

from coh2mod import _deps, anim_gltf, model_gltf, rga  # noqa: F401
from coh2mod.parts import art, stats
from coh2mod.tests.test_anim_export import FIRE, _edited
from coh2mod.tests.test_model_gltf_a2 import CONSCRIPT, stock
import relic_chunky as rc

T34 = r"art\armies\soviet\vehicles\t34_76\t34_76"
D = r"art\armies\soviet\vehicles\my_t34"
TANK = '''
[unit.t_34_76_mp.model]
copy = "armies/soviet/vehicles/t34_76/t34_76"
name = "my_t34"
mesh = "art/my_t34/my_t34.gltf"
'''
SOLDIER = '''
[unit.conscript_soldier_mp.model]
copy = "armies/soviet/soldiers/conscript/conscript_newrifle"
name = "my_conscript"
mesh = "art/my_conscript/my_conscript.gltf"
'''
NOTE = "(new names play only once a blueprint or event names them)"


def build(make_project, make_ctx, fs, recipe, rel, folder):
    root = make_project(recipe)
    path = Path(root) / "art" / folder / f"{folder}.gltf"
    path.parent.mkdir(parents=True)
    model_gltf.open_model(stock(fs, rel), rel, str(path))
    proj, ctx = make_ctx(root)
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    return ctx


def rga_of(ctx, group):
    k = next(k for k in ctx.data[group] if k.lower() == (D + r"\my_t34.rga").lower())
    return ctx.data[group][k]


@pytest.fixture
def t34_anims(fs):
    cf = rc.ChunkyFile.parse(fs.read_group("art_high", T34 + ".rgm"))
    st = rga.read(rc.ChunkyFile.parse(fs.read_group("art_high", T34 + ".rga")))
    ed, _ = _edited(cf, next(a for a in st if a.name == FIRE))
    wave = next(a for a in st if a.name == "vehicle\\engine_hatch_closed_to_open")
    return [ed, rga.Anim("custom\\wave", wave.length, wave.channels)]


def test_build_writes_edited_and_new_anims_into_both_rga(make_project, make_ctx, fs, monkeypatch, t34_anims):
    monkeypatch.setattr(anim_gltf, "from_gltf", lambda cf, path: t34_anims)
    ctx = build(make_project, make_ctx, fs, TANK, T34 + ".rgm", "my_t34")
    assert not ctx.errors
    for g in ("art_high", "art_low"):
        back = rga.read(rc.ChunkyFile.parse(rga_of(ctx, g)))
        assert len(back) == 61 and back[-1].name == "custom\\wave", g
        stock_fire = next(a for a in rga.read(rc.ChunkyFile.parse(fs.read_group(g, T34 + ".rga"))) if a.name == FIRE)
        assert next(a for a in back if a.name == FIRE).channels != stock_fire.channels, g
    assert any(f"1 animations edited, 1 new {NOTE}" in line for line in ctx.report)


def test_build_without_anims_copies_rga_unchanged(make_project, make_ctx, fs, monkeypatch):
    monkeypatch.setattr(anim_gltf, "from_gltf", lambda cf, path: [])
    ctx = build(make_project, make_ctx, fs, TANK, T34 + ".rgm", "my_t34")
    assert not ctx.errors
    for g in ("art_high", "art_low"):
        assert rga_of(ctx, g) == fs.read_group(g, T34 + ".rga"), g
    assert not any("animations edited" in line for line in ctx.report)


def test_soldier_with_anims_warns(make_project, make_ctx, fs, monkeypatch, t34_anims):
    monkeypatch.setattr(anim_gltf, "from_gltf", lambda cf, path: t34_anims[:1])
    ctx = build(make_project, make_ctx, fs, SOLDIER, CONSCRIPT, "my_conscript")
    assert not ctx.errors
    assert any(line.startswith("warning:") and "soldier animations live in the shared motion tree; not built" in line
               for line in ctx.report)


def _recipe():
    from types import SimpleNamespace
    return SimpleNamespace(model={"mesh": "art/my_t34/my_t34.gltf", "name": "my_t34"}, key="t_34_76_mp",
                           file="units/x.toml", line_of=lambda k: 5)


def test_anims_fall_back_to_art_low_model(fs, make_ctx, make_project, monkeypatch):
    """A model with only an ArtLow main .rgm still gets its anims (no StopIteration)."""
    seen = []
    monkeypatch.setattr(anim_gltf, "from_gltf", lambda cf, path: seen.append(cf) or [])
    _, ctx = make_ctx(make_project(""))
    out = {("art_low", "", "t34_76.rgm"): fs.read_group("art_low", T34 + ".rgm")}
    art._anims(_recipe(), ctx, out, "t34_76")
    assert len(seen) == 1


def test_anims_without_main_model_is_a_recipe_error(fs, make_ctx, make_project, monkeypatch):
    from coh2mod.errors import RecipeError
    monkeypatch.setattr(anim_gltf, "from_gltf", lambda cf, path: [])
    _, ctx = make_ctx(make_project(""))
    out = {("art_high", "skins\\winter", "t34_76.rgm"): fs.read_group("art_low", T34 + ".rgm")}
    with pytest.raises(RecipeError) as e:
        art._anims(_recipe(), ctx, out, "t34_76")
    assert "t34_76.rgm" in e.value.msg and e.value.line == 5


def test_bad_anim_is_a_recipe_error(make_project, make_ctx, fs, monkeypatch):
    def bad(cf, path):
        raise ValueError("animation x: bone 'nope' is not a bone of this model")
    monkeypatch.setattr(anim_gltf, "from_gltf", bad)
    with pytest.raises(Exception) as e:
        build(make_project, make_ctx, fs, TANK, T34 + ".rgm", "my_t34")
    from coh2mod.errors import RecipeError
    assert isinstance(e.value, RecipeError)
    assert "nope" in str(e.value) and "my_t34.gltf" in str(e.value) and e.value.line == 5
