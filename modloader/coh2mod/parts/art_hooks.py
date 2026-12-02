"""Mesh hooks: functions that rebuild a copied .rgm in place. Only the Gates of Hell test bodies
for now; a modder's own meshes come from Blender (pipeline step 3).
Each hook: fn(cf, ctx) -> short report text."""
from .. import _deps  # noqa: F401


def goh_t26(cf, ctx):
    import goh_vehicle
    import goh_t26_cfg
    if "goh_t26" not in ctx.cache:     # one fit per build, like t26_unit.build_art
        ctx.cache["goh_t26"] = goh_vehicle.GohVehicle(goh_t26_cfg.GOH_T26)
    rep = ctx.cache["goh_t26"].apply(cf)
    return f"GoH T-26 body: {rep['vertices']} vertices, turret shifted {rep['turret_shift_m']:.2f} m"


def goh_t34_76(cf, ctx):
    import rgm_build
    import make_goh_tank_mod as goh   # GoH .mdl path: its own default (or a *.mdl argument)
    parts, s, res = goh.goh_parts(cf)
    rgm_build.build(cf, parts, which=goh.healthy_index(cf)[0])
    return f"GoH T-34/76 healthy mesh, scale {s:.3f}, fit residual max {res.max() * 100:.1f} cm"


HOOKS = {"goh_t26": goh_t26, "goh_t34_76": goh_t34_76}
