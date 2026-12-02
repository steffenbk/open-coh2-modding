"""v5 build (spec 4). Builds only into tmp_path."""
import io

import numpy as np
import pytest
from PIL import Image

from coh2mod import bfx, build, fxtex, gunmodel
from coh2mod.parts import effects, guns

COPY = "fx_weapons/muzzles/rifle_mosin_nagant_muzzle"
MUZZLE = r"art\fx\textures\muzzle_flashes\mosin_nagant_muzzle.rgt"
FLASH = r"art\fx\textures\flashes\soft_asymetrical_flash.rgt"
SLOT = "fx_rifle_mosin_nagant_fire[0]"
UNIT = '''
[unit.my_cons]
copy = "conscript_squad_mp"

[unit.my_cons.soldier]
key = "my_cons_soldier_mp"

[gun.my_gun]
copy = "rifle_mosin_nagant"
unit = "my_cons"

[gun.my_gun.fx]
"{slot}" = "{value}"
'''
EFFECT = '''
[effect.{key}]
copy = "{copy}"

[effect.{key}.textures]
{lines}
'''


def png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def red(fs, rel):
    a = np.asarray(fxtex.decode(fs, rel)).copy()
    a[..., 1:3] //= 4
    return png(Image.fromarray(a, "RGBA"))


def project_text(key="my_fx", value=None, tex=("mosin_nagant_muzzle",), copy=COPY):
    lines = "\n".join(f'{t} = "effects/{key}/{t}.png"' for t in tex)
    return UNIT.format(slot=SLOT, value=value or key) + EFFECT.format(key=key, copy=copy, lines=lines)


def ctx_of(make_project, make_ctx, text, files):
    from coh2mod.parts import stats, art
    proj, ctx = make_ctx(make_project(text, files=files))
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    guns.apply_all(proj, ctx)
    effects.apply_all(proj, ctx)
    return ctx


def test_painted_texture_renamed_and_written(fs, make_project, make_ctx):
    files = {"effects/my_fx/mosin_nagant_muzzle.png": red(fs, MUZZLE)}
    ctx = ctx_of(make_project, make_ctx, project_text(), files)
    assert not ctx.errors, ctx.errors
    copy = ctx.data["common"][r"art\fx\mods\testmod\my_fx.bfx"]
    stock = fs.read_group("data", r"art\fx\fx_weapons\muzzles\rifle_mosin_nagant_muzzle.bfx")
    new = bfx.new_name("testmod", "my_fx", "mosin_nagant_muzzle", {s for s in fxtex.stems(fs)})
    assert copy == bfx.rename(stock, {"mosin_nagant_muzzle": new})
    assert rf"art\fx\textures\muzzle_flashes\{new}.rgt" in ctx.data["common"]
    rgo = next(v for k, v in ctx.data["art_high"].items() if k.lower().endswith(r"\my_gun.rgo"))
    assert next(s for s in gunmodel.slots(rgo) if s.key == SLOT).path == r"mods\testmod\my_fx"
    assert any("effect my_fx (copy of" in line and "1 painted, 0 stock" in line for line in ctx.report)


def test_unpainted_keeps_stock_bytes(fs, make_project, make_ctx):        # Review Focus 3
    files = {"effects/my_fx/mosin_nagant_muzzle.png": png(fxtex.decode(fs, MUZZLE))}
    ctx = ctx_of(make_project, make_ctx, project_text(), files)
    assert not ctx.errors
    stock = fs.read_group("data", r"art\fx\fx_weapons\muzzles\rifle_mosin_nagant_muzzle.bfx")
    assert ctx.data["common"][r"art\fx\mods\testmod\my_fx.bfx"] == stock
    assert not [k for k in ctx.data["common"] if k.lower().endswith(".rgt")]


def test_effect_shared_by_two_guns(fs, make_project, make_ctx):           # Review Focus 1
    text = project_text() + '''
[unit.my_cons2]
copy = "conscript_squad_mp"

[unit.my_cons2.soldier]
key = "my_cons2_soldier_mp"

[gun.my_gun2]
copy = "rifle_mosin_nagant"
unit = "my_cons2"

[gun.my_gun2.fx]
"fx_rifle_mosin_nagant_fire[0]" = "my_fx"
'''
    ctx = ctx_of(make_project, make_ctx, text, {"effects/my_fx/mosin_nagant_muzzle.png": red(fs, MUZZLE)})
    assert not ctx.errors, ctx.errors
    assert len([k for k in ctx.data["common"] if k.lower().endswith(".bfx")]) == 1
    rgos = [v for k, v in ctx.data["art_high"].items() if k.lower().endswith(".rgo")]
    assert len(rgos) == 2 and all(next(s for s in gunmodel.slots(r) if s.key == SLOT).path == r"mods\testmod\my_fx"
                                  for r in rgos)


def test_two_effects_same_texture(fs, make_project, make_ctx):            # Review Focus 2
    text = project_text() + EFFECT.format(key="other_fx", copy=COPY,
                                          lines='mosin_nagant_muzzle = "effects/other_fx/mosin_nagant_muzzle.png"')
    text = text.replace(f'"{SLOT}" = "my_fx"', f'"{SLOT}" = "my_fx"\n"shell_eject[0]" = "other_fx"')
    files = {"effects/my_fx/mosin_nagant_muzzle.png": red(fs, MUZZLE),
             "effects/other_fx/mosin_nagant_muzzle.png": red(fs, MUZZLE)}
    ctx = ctx_of(make_project, make_ctx, text, files)
    assert not ctx.errors, ctx.errors
    rgts = [k for k in ctx.data["common"] if k.lower().endswith(".rgt")]
    assert len(rgts) == 2 and len(set(rgts)) == 2


@pytest.mark.parametrize("change,msg", [
    (dict(value="no_such_fx"), "no own effect 'no_such_fx'"),
    (dict(copy="fx_weapons/muzzles/no_such_muzzle"), "no stock effect art\\fx\\fx_weapons\\muzzles\\no_such_muzzle"),
    (dict(tex=("fire",)), "texture fire is not in"),
])
def test_build_errors(fs, make_project, make_ctx, change, msg):
    tex = change.get("tex", ("mosin_nagant_muzzle",))
    files = {f"effects/my_fx/{t}.png": red(fs, MUZZLE) for t in tex}
    ctx = ctx_of(make_project, make_ctx, project_text(**change), files)
    assert msg in " | ".join(map(str, ctx.errors))


def test_png_wrong_size(fs, make_project, make_ctx):
    files = {"effects/my_fx/mosin_nagant_muzzle.png": png(Image.new("RGBA", (64, 64), (255, 0, 0, 255)))}
    ctx = ctx_of(make_project, make_ctx, project_text(), files)
    assert "must stay 128 x 256" in " | ".join(map(str, ctx.errors))


def test_key_equal_to_root_stock_effect_refused(fs, make_project, make_ctx):
    from coh2mod.stock import GROUP_ARCHIVES
    root = sorted(low[len("art\\fx\\"):-4] for a in GROUP_ARCHIVES["data"] for low in fs.index(a)
                  if low.startswith("art\\fx\\") and low.endswith(".bfx") and low.count("\\") == 2
                  and all(c in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in low[7:-4]))
    if not root:
        pytest.skip("no stock effect at the art\\fx root with a key-shaped name (measured)")
    key = root[0]
    files = {f"effects/{key}/mosin_nagant_muzzle.png": red(fs, MUZZLE)}
    ctx = ctx_of(make_project, make_ctx, project_text(key=key), files)
    assert "is a stock effect name" in " | ".join(map(str, ctx.errors))


def test_unused_effect_warns(fs, make_project, make_ctx):
    text = UNIT.format(slot=SLOT, value=COPY) + EFFECT.format(key="lonely", copy=COPY, lines="")
    ctx = ctx_of(make_project, make_ctx, text, {})
    assert not ctx.errors
    assert "effect lonely: not used by any gun slot (not built)" in ctx.report
    assert not [k for k in ctx.data["common"] if k.lower().endswith(".bfx")]


def test_format24_painted(fs, make_project, make_ctx):
    files = {"effects/my_fx/soft_asymetrical_flash.png": red(fs, FLASH)}
    ctx = ctx_of(make_project, make_ctx, project_text(tex=("soft_asymetrical_flash",)), files)
    if 24 in fxtex.REPAINT_FORMATS:
        assert not ctx.errors, ctx.errors
    else:
        assert "cannot repaint texture format 24" in " | ".join(map(str, ctx.errors))


def test_full_build(fs, game, make_project, tmp_path):
    files = {"effects/my_fx/mosin_nagant_muzzle.png": red(fs, MUZZLE)}
    res = build.build(make_project(project_text(), files=files), game, out_root=str(tmp_path / "mods"),
                      check_game=False)
    assert any(line.startswith("effect my_fx") for line in res.report)
