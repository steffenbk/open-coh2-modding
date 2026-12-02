"""[effect.*]: own copy of a stock effect with repainted textures (v5 spec 4). Gate: spec 10 (Task 1b)."""
import ntpath

from .. import bfx, fxtex
from ..errors import RecipeError
from ..stock import suggest


def by_key(proj, value):
    v = str(value).lower()
    return next((e for e in proj.effects if e.key.lower() == v), None)


def slot_path(proj, e):
    return f"mods\\{proj.id}\\{e.key}"


def copy_rel(proj, e):
    return f"art\\fx\\mods\\{proj.id}\\{e.key}.bfx"


def _err(e, msg, needle=None):
    return RecipeError(f"[effect.{e.key}] {msg}", e.file, e.line_of(needle) if needle else e.line)


def _effect(e, ctx, st, taken):
    proj, fs = ctx.project, ctx.fs
    if fs.has("data", f"art\\fx\\{e.key}.bfx"):
        raise _err(e, f"'{e.key}' is a stock effect name; pick another key")
    src = f"art\\fx\\{e.copy}.bfx"
    if not fs.has("data", src):
        raise _err(e, f"copy: no stock effect {src[:-4]}", "copy")
    data = fs.read_group("data", src)
    try:
        folders, names = bfx.table(data)
    except ValueError as x:
        raise _err(e, f"{e.copy}: {x}", "copy")
    names = fxtex.table_textures(st, folders, names)
    renames, stock = {}, 0
    for name, png in e.textures.items():
        if name not in names:
            raise _err(e, f"texture {name} is not in {ntpath.basename(e.copy)} (its textures: {', '.join(names)})"
                       + suggest(name, names), name)
        n = bfx.count(data, name)
        if n != 1:
            raise _err(e, f"texture {name} is named {n} times in the effect; it cannot be repainted", name)
        try:
            rel = fxtex.resolve(st, name, folders)
            if not fxtex.painted(fs, rel, png):
                stock += 1
                continue
            new = bfx.new_name(proj.id, e.key, name, taken)
            new_rel = ntpath.join(ntpath.dirname(rel), new + ".rgt")
            ctx.data["common"][new_rel] = fxtex.repaint(fs, rel, png, new_rel)
        except (LookupError, ValueError) as x:          # rgt.UnsupportedTexture is a ValueError
            raise _err(e, f"{name}: {x}", name)
        taken.add(new.lower())
        renames[name] = new
    ctx.data["common"][copy_rel(proj, e)] = bfx.rename(data, renames)
    ctx.report.append(f"effect {e.key} (copy of {e.copy}): {len(renames)} painted, {stock} stock")


def apply_all(proj, ctx):
    if not proj.effects:
        return
    used = {str(v).lower() for g in proj.guns for v in g.fx.values()}
    st = fxtex.stems(ctx.fs)
    taken = set(st)                                  # every stock fx .rgt stem (lower) + new names of this mod
    for e in proj.effects:
        if e.key.lower() not in used:
            ctx.report.append(f"effect {e.key}: not used by any gun slot (not built)")
            continue
        try:
            _effect(e, ctx, st, taken)
        except RecipeError as x:
            ctx.errors.append(x)
