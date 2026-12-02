"""Repaint list A (v5.1 gate passed in game 2026-10-09; kinds measured 2026-10-22 in
build\\v5_effects\\probe_list_a_kinds.md): a list-A entry that names an fx texture is offered and builds like a
list-B name; a list-A entry that is also a texture folder name (only "fire") stays a folder."""
from coh2mod import bfx, fxtex
from coh2mod.editor import effects as ed_effects
from test_effects_build import COPY, ctx_of, project_text, red

LIST_A_TEX = "tex_dustblast_beam_00"          # Mosin muzzle: a root texture in list A (spec 10.1)


def test_mosin_offers_its_list_a_texture(fs):
    folders, names = bfx.table(fs.read_group("data", r"art\fx\fx_weapons\muzzles\rifle_mosin_nagant_muzzle.bfx"))
    assert LIST_A_TEX in folders and LIST_A_TEX not in names
    rows = {t["name"]: t for t in ed_effects.textures(fs, COPY.replace("/", "\\"))}
    assert LIST_A_TEX in rows and rows[LIST_A_TEX]["can_repaint"], rows.get(LIST_A_TEX)
    assert set(names) <= set(rows)
    assert not set(rows) & ({f for f in folders if f != LIST_A_TEX})       # folders are not offered


def test_folder_named_like_a_texture_stays_a_folder(fs):
    st = fxtex.stems(fs)
    assert "fire" in st                                                       # explosion_set_00\fire.rgt
    assert fxtex.table_textures(st, ["fire", LIST_A_TEX, "muzzle_flashes"], ["mosin_nagant_muzzle", LIST_A_TEX]) \
        == ["mosin_nagant_muzzle", LIST_A_TEX]


def test_list_a_texture_painted_builds(fs, make_project, make_ctx):
    rel = fxtex.resolve(fxtex.stems(fs), LIST_A_TEX, [])
    files = {f"effects/my_fx/{LIST_A_TEX}.png": red(fs, rel)}
    ctx = ctx_of(make_project, make_ctx, project_text(tex=(LIST_A_TEX,)), files)
    assert not ctx.errors, ctx.errors
    stock = fs.read_group("data", r"art\fx\fx_weapons\muzzles\rifle_mosin_nagant_muzzle.bfx")
    new = bfx.new_name("testmod", "my_fx", LIST_A_TEX, set(fxtex.stems(fs)))
    assert ctx.data["common"][r"art\fx\mods\testmod\my_fx.bfx"] == bfx.rename(stock, {LIST_A_TEX: new})
    assert rel.rsplit("\\", 1)[0] + f"\\{new}.rgt" in ctx.data["common"]
