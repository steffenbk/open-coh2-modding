import pytest

from coh2mod import paths
from coh2mod.parts import stats, art
from coh2mod.errors import RecipeError

SOLDIER_ABP = b'model =\n{\n\t"..\\\\..\\\\..\\\\Common\\\\NewMotionTree.abp",\n\t-- Main Mesh\n\t"conscript",\n}\n'
TANK_ABP = (b'model =\n{\n\t"t34_76",\n\t"..\\\\..\\\\..\\\\common\\\\vehicles\\\\turret_spotter\\\\turret_spotter",\n}\n'
            b'simvis_attributes =\n{\n\tvehicle_physics = 1,\n}\n')


def test_main_mesh():
    assert art.main_mesh(SOLDIER_ABP) == "conscript"
    assert art.main_mesh(TANK_ABP) == "t34_76"
    with pytest.raises(ValueError):
        art.main_mesh(b'model = { "a", "b" }')


def test_texture_group():
    assert art.texture_group("conscript_dif") == "conscript"
    assert art.texture_group("conscript_hat_dif") == "conscript_hat"
    assert art.texture_group("t34_76_treads_nrm") == "t34_76_treads"
    assert art.texture_group("t34_76") is None


def run(make_project, make_ctx, recipes):
    proj, ctx = make_ctx(make_project(recipes))
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    return proj, ctx


def test_vehicle_copy_without_hook(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.t_34_76_mp.model]
        copy = "armies/soviet/vehicles/t34_76/t34_76"
        name = "my_t34"
        [unit.t_34_76_mp.model.textures]
        my_t34_dif = { color = [78, 86, 52], noise = 6, seed = 1 }
        my_t34_nrm = "stock_median"
    ''')
    assert not ctx.errors
    d = r"art\armies\soviet\vehicles\my_t34"
    common = {k.lower() for k in ctx.data["common"]}
    assert {f"{d}\\my_t34.abp", f"{d}\\my_t34_dif.rgt", f"{d}\\my_t34_treads_dif.rgt",
            f"{d}\\my_t34_wrecked_nrm.rgt", f"{d}\\my_t34.sua"} <= common
    assert not any("skins" in k for k in common)
    assert {k.lower() for k in ctx.data["art_high"]} == {f"{d}\\my_t34.rga", f"{d}\\my_t34.rgm", f"{d}\\my_t34.rgo"}
    abp = ctx.data["common"][next(k for k in ctx.data["common"] if k.lower().endswith("my_t34.abp"))]
    assert b'"my_t34"' in abp and b'"t34_76"' not in abp
    strings = [e.value for _, e in paths.leaves(ctx.rgd(proj.recipes[0]).root) if isinstance(e.value, str)]
    assert sum(r"vehicles\my_t34\my_t34" in s for s in strings) == 4
    assert not any(r"vehicles\t34_76\t34_76" in s for s in strings)


def test_soldier_copy_includes_winter(make_project, make_ctx):
    proj, ctx = run(make_project, make_ctx, '''
        [unit.conscript_soldier_mp.model]
        copy = "armies/soviet/soldiers/conscript/conscript_newrifle"
        name = "my_conscript"
    ''')
    assert not ctx.errors
    d = r"art\armies\soviet\soldiers\my_conscript"
    high = {k.lower() for k in ctx.data["art_high"]}
    assert high == {f"{d}\\my_conscript.rgm", f"{d}\\my_conscript.rgo", f"{d}\\skins\\winter\\my_conscript.rgm"}
    common = {k.lower() for k in ctx.data["common"]}
    assert f"{d}\\my_conscript_drt.rgt" in common and not any("_hat_" in k or "_head_" in k for k in common)
    assert f"{d}\\skins\\winter\\my_conscript_dif.rgt" in common
    animator = paths.resolve(ctx.rgd(proj.recipes[0]).root, "entity_blueprint_ext.animator").value
    assert animator == r"armies\soviet\soldiers\my_conscript\my_conscript"


def test_unknown_texture_key(make_project, make_ctx):
    proj, ctx = make_ctx(make_project('''
        [unit.t_34_76_mp.model]
        copy = "armies/soviet/vehicles/t34_76/t34_76"
        name = "my_t34"
        textures = { my_t34_dfi = "stock_median" }
    '''))
    stats.apply(proj.recipes[0], ctx)
    with pytest.raises(RecipeError, match="did you mean my_t34_dif"):
        art.apply(proj.recipes[0], ctx)
