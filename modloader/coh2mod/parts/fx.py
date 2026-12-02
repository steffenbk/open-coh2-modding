"""[fx]: replace stock effects (art\\fx\\...\\*.bfx) by path. Probe 2c, in-game check passed 2026-10-04."""
from ..errors import RecipeError
from ..project import STOCK
from .sounds import unknown_target, shown

MAGIC = b"easb"     # first 4 bytes of every stock .bfx (301 of 301 sampled from Data.sga, 2026-10-04)


def stock_rel(path):
    return f"art\\fx\\{path}.bfx"


def apply_all(proj, ctx):
    n = 0
    for s in proj.fx:
        rel = stock_rel(s.target)
        if not ctx.fs.has("data", rel):
            ctx.errors.append(_err(unknown_target(ctx, "data", rel), s))
            continue
        if s.source.startswith(STOCK):
            src = stock_rel(s.source[len(STOCK):])
            if not ctx.fs.has("data", src):
                ctx.errors.append(_err(unknown_target(ctx, "data", src), s))
                continue
            data = ctx.fs.read_group("data", src)
        else:
            with open(s.source, "rb") as f:
                data = f.read()
            if not data.startswith(MAGIC):
                ctx.errors.append(_err(f"{s.source}: not a .bfx effect file", s))
                continue
        ctx.data["common"][rel] = data
        ctx.report.append(f"  fx {s.target} <- {shown(s.source, proj)}")
        n += 1
    if proj.fx:
        ctx.report.append(f"fx: {n} replaced")


def _err(msg, s):
    return RecipeError(f"[fx] {msg}", s.file, s.line)
