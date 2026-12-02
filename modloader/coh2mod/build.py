"""coh2mod build: project -> mod folder."""
import os
from dataclasses import dataclass

from . import _deps  # noqa: F401
from . import project as projectmod
from .context import Context
from .errors import BuildFailed, RecipeError
from .ids import Lock
from .parts import stats, text, icons, art, build_menu, construction, guns, sounds, fx, items, effects, commanders, soldier_anims
from .parts import requires, abilities
from .stock import StockFS, Blueprints
from . import writer


@dataclass
class Result:
    mod_dir: str
    fingerprint: str
    files: int
    report: list
    warnings: list = ()        # "<key>: <msg>" lines, also first in report


def prepare(project_dir, game_dir, fs=None, bps=None):
    """Every part on the project, nothing written (mod.lock not saved): (project, context). The errors are in
    ctx.errors. The build writes the result; the content graph (graph.py) reads it."""
    proj = projectmod.load(project_dir)
    fs = fs or StockFS(game_dir)
    lock = Lock(os.path.join(proj.dir, "mod.lock"))
    ctx = Context(proj, fs, bps or Blueprints(fs), lock)
    if proj.depends:
        from .stock import game_build
        for d in proj.depends:
            if d.manifest["game_build"] != game_build(game_dir):
                ctx.errors.append(RecipeError(f"pack {d.id} was made for game build {d.manifest['game_build']}, this "
                                              f"game is {game_build(game_dir)}", os.path.join(proj.dir, "mod.toml")))
    commanders.resolve_copies(proj, ctx)
    for r in proj.recipes:
        try:
            stats.apply(r, ctx)
            text.apply(r, ctx)
            icons.apply(r, ctx)
            art.apply(r, ctx)
        except RecipeError as e:
            ctx.errors.append(e)
    build_menu.apply_all(proj.recipes, ctx)
    construction.apply_all(proj.recipes, ctx)    # after build_menu: an own builder squad is complete
    requires.apply_all(proj.recipes, ctx)        # every own blueprint exists: names in trees resolve
    abilities.apply_all(proj.recipes, ctx)       # give_to / drop_abilities (spec 16.2)
    items.apply_all(proj, ctx)
    commanders.apply_all(proj, ctx)
    guns.apply_all(proj, ctx)
    soldier_anims.apply_all(proj, ctx)           # after guns: their copies and .abp chains exist
    effects.apply_all(proj, ctx)
    sounds.apply_all(proj, ctx)
    fx.apply_all(proj, ctx)
    return proj, ctx


def build(project_dir, game_dir, out_root=None, check_game=True):
    proj, ctx = prepare(project_dir, game_dir)
    lock = ctx.lock
    if ctx.errors:
        raise BuildFailed(ctx.errors)
    try:
        mod_dir = writer.write(ctx, out_root or os.path.join(game_dir, "ModLoader", "mods"), check_game)
    except RecipeError as e:
        raise BuildFailed([e])
    lock.save()
    from mod_fingerprint import fingerprint
    fp, n = fingerprint(mod_dir)
    report = ctx.report + [f"text: {len(ctx.ucs)} strings", f"icons: {len(ctx.icons)}",
                           f"{proj.id} -> {mod_dir} ({n} files, fingerprint {fp})"]
    with open(os.path.join(proj.dir, ".build", "report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    return Result(mod_dir, fp, n, report, [f"{r.key}: {m}" for r, m in ctx.warnings])
