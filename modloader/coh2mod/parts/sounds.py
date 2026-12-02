"""[sounds]: replace stock waves (sound\\wav\\...\\*.smf) by path. Probe 2b, in-game check passed
2026-10-04. A WAV goes into sound_high as PCM and into sound_low as IMA ADPCM (audio_codec)."""
import ntpath
import os

from .. import audio_codec
from ..errors import RecipeError
from ..project import STOCK
from ..stock import suggest

GROUPS = ("sound_high", "sound_low")


def stock_rel(path):
    return f"sound\\wav\\{path}.smf"


def unknown_target(ctx, group, rel):
    """'no stock file' message with the closest names in the same folder."""
    folder, name = ntpath.split(rel)
    names = {ntpath.basename(n)[:-4] for n in ctx.fs.names(group, folder)}
    if not names:
        return f"no stock folder {folder}"
    return f"no stock {rel}" + suggest(name[:-4], names)


def shown(source, proj):
    return source if source.startswith(STOCK) else os.path.relpath(source, proj.dir)


def apply_all(proj, ctx):
    n = 0
    for s in proj.sounds:
        rel = stock_rel(s.target)
        groups = [g for g in GROUPS if ctx.fs.has(g, rel)]
        if not groups:
            ctx.errors.append(_err(unknown_target(ctx, "sound_high", rel), s))
            continue
        if s.source.startswith(STOCK):
            src = stock_rel(s.source[len(STOCK):])
            missing = [g for g in groups if not ctx.fs.has(g, src)]
            if missing:
                ctx.errors.append(_err(unknown_target(ctx, missing[0], src), s))
                continue
            data = {g: ctx.fs.read_group(g, src) for g in groups}
        elif not s.source.lower().endswith(".wav"):
            ctx.errors.append(_err(f"{s.source}: use a .wav file", s))
            continue
        else:
            with open(s.source, "rb") as f:
                wav = f.read()
            try:
                data = {"sound_high": audio_codec.smf_high(wav), "sound_low": audio_codec.smf_low(wav)}
            except ValueError as e:
                ctx.errors.append(_err(f"{s.source}: {e}", s))
                continue
        for g in groups:
            ctx.data[g][rel] = data[g]
        ctx.report.append(f"  sound {s.target} <- {shown(s.source, proj)} ({', '.join(groups)})")
        n += 1
    if proj.sounds:
        ctx.report.append(f"sounds: {n} replaced")


def _err(msg, s):
    return RecipeError(f"[sounds] {msg}", s.file, s.line)
