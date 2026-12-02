"""v4 spec 4 build. Builds into tmp_path only."""
import os

import pytest
from PIL import Image

from coh2mod import build, importart, mrks
from coh2mod.errors import BuildFailed
import relic_chunky as rc
from gunmesh_helpers import MUZZLE, move_marker, open_gun, stretch_positions

UNIT = '''
[weapon.{u}_rifle_mp]
copy = "mosin_nagant_rifle_conscript_mp"
set = {{ "weapon_bag.damage.max" = 20 }}

[unit.{u}]
copy = "conscript_squad_mp"
build_at = {{ building = "hq_mp", slot = {slot} }}

[unit.{u}.soldier]
key = "{u}_soldier_mp"
set = {{ "combat_ext.hardpoints[0].weapon_table[0].weapon" = "{u}_rifle_mp" }}

[gun.{u}_gun]
copy = "{copy}"
unit = "{u}"
model = "{model}"
'''
DIR = r"art\armies\soviet\weapons"


def _project(fs, game, tmp_path, make_project, units=(("my_cons", 1),), copy="rifle_mosin_nagant",
             model="long_mosin", edit=None):
    proj = make_project("".join(UNIT.format(u=u, slot=s, copy=copy, model=model) for u, s in units))
    work = tmp_path / "work"
    path = open_gun(fs, game, work)
    (edit or (lambda p, w: None))(path, work)
    importart.import_art(proj, path, fs, "long_mosin", None, str(work))
    return proj


def _out(proj, name, ext, group="art_high"):
    """Built files are staged under <project>\\.build\\<group>\\<rel> before packing (writer.write)."""
    root = os.path.join(proj, ".build", group)
    return [os.path.join(d, f) for d, _, fs_ in os.walk(root) for f in fs_ if f.lower() == f"{name}{ext}"]


def _built(game, proj, tmp_path):
    return build.build(proj, game, out_root=str(tmp_path / "mods"), check_game=False)


def _rgm(proj, key, group="art_high"):
    hits = _out(proj, key, ".rgm", group)
    assert len(hits) == 1, f"built .rgm in {group}: {hits}"
    return hits[0]


def _report(proj):
    with open(os.path.join(proj, ".build", "report.txt"), encoding="utf-8") as f:
        return f.read()


def _edit_long(path, work):
    stretch_positions(path, 0.1, 2.0)
    move_marker(path, MUZZLE, dx=0.65)


def test_model_on_gun_copy(fs, game, tmp_path, make_project):
    proj = _project(fs, game, tmp_path, make_project, edit=_edit_long)
    _built(game, proj, tmp_path)
    line = next(x for x in _report(proj).splitlines() if "gun my_cons_gun:" in x)
    assert "model long_mosin (" in line and "1 markers moved" in line and "texture stock" in line
    stock = rc.ChunkyFile.parse(fs.read_group("art_high", DIR + r"\rifle_mosin_nagant\rifle_mosin_nagant.rgm"))
    for grp in ("art_high", "art_low"):
        with open(_rgm(proj, "my_cons_gun", grp), "rb") as f:
            assert mrks.chunk(stock).data != mrks.chunk(rc.ChunkyFile.parse(f.read())).data


def test_same_gunmesh_two_units(fs, game, tmp_path, make_project):
    proj = _project(fs, game, tmp_path, make_project, units=(("my_cons", 1), ("my_cons2", 2)), edit=_edit_long)
    _built(game, proj, tmp_path)
    with open(_rgm(proj, "my_cons_gun"), "rb") as a, open(_rgm(proj, "my_cons2_gun"), "rb") as b:
        assert a.read() == b.read()


def _errors(e):
    return "\n".join(str(x) for x in e.value.errors)


def test_wrong_stock_gun_refused(fs, game, tmp_path, make_project):
    proj = _project(fs, game, tmp_path, make_project, copy="smg_ppsh41")
    with pytest.raises(BuildFailed) as e:
        _built(game, proj, tmp_path)
    assert "long_mosin is made from rifle_mosin_nagant" in _errors(e)


def test_unknown_gunmesh_refused(fs, game, tmp_path, make_project):
    proj = _project(fs, game, tmp_path, make_project, model="long_mosim")
    with pytest.raises(BuildFailed) as e:
        _built(game, proj, tmp_path)
    assert "no gunmesh 'long_mosim'" in _errors(e)


def test_gunmesh_gltf_from_other_gun_refused(fs, game, tmp_path, make_project):     # Review Focus 4
    proj = _project(fs, game, tmp_path, make_project)
    p = os.path.join(proj, "guns", "long_mosin.toml")
    with open(p, encoding="utf-8") as f:
        text = f.read().replace('copy = "rifle_mosin_nagant"', 'copy = "smg_ppsh41"')
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    with pytest.raises(BuildFailed) as e:
        _built(game, proj, tmp_path)
    assert "long_mosin.gltf was made from rifle_mosin_nagant, but the gunmesh copies smg_ppsh41" in _errors(e)


def test_unedited_png_keeps_stock_texture(fs, game, tmp_path, make_project):
    proj = _project(fs, game, tmp_path, make_project)
    _built(game, proj, tmp_path)
    assert not _out(proj, "my_cons_gun_dif", ".rgt", "common")


def test_edited_png_own_diffuse(fs, game, tmp_path, make_project):
    def red(path, work):
        im = Image.open(work / "rifle_mosin_nagant_dif.png").convert("RGBA")
        im.paste((255, 0, 0, 255), (0, 0, im.width, im.height))
        im.save(work / "rifle_mosin_nagant_dif.png")
    proj = _project(fs, game, tmp_path, make_project, edit=red)
    _built(game, proj, tmp_path)
    assert _out(proj, "my_cons_gun_dif", ".rgt", "common")
    assert "texture own" in next(x for x in _report(proj).splitlines() if "gun my_cons_gun:" in x)
    with open(_rgm(proj, "my_cons_gun"), "rb") as f:
        cf = rc.ChunkyFile.parse(f.read())
    tsets = [c.name.rstrip(b"\0").decode().lower() for c in cf.walk() if c.kind == b"FOLD" and c.tag == b"TSET"]
    assert any(t.endswith("\\my_cons_gun\\my_cons_gun_dif") for t in tsets)
    assert any(t.endswith("\\rifle_mosin_nagant\\rifle_mosin_nagant_nrm") for t in tsets)      # normal map stock


def test_edited_shared_diffuse_own_texture(fs, game, tmp_path, make_project):     # final review Important 2
    """mg42_light's diffuse lives in shared_textures: the edited PNG becomes the gun copy's own texture."""
    proj = make_project(UNIT.format(u="my_cons", slot=1, copy="mg42_light", model="mg42_red"))
    work = tmp_path / "work"
    path = open_gun(fs, game, work, "mg42_light")
    im = Image.open(work / "tex_ax_mg42_dif.png").convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, im.width, im.height))
    im.save(work / "tex_ax_mg42_dif.png")
    importart.import_art(proj, path, fs, "mg42_red", None, str(work))
    _built(game, proj, tmp_path)
    assert "texture own" in next(x for x in _report(proj).splitlines() if "gun my_cons_gun:" in x)
    assert _out(proj, "my_cons_gun_tex_ax_mg42_dif", ".rgt", "common")
    with open(_rgm(proj, "my_cons_gun"), "rb") as f:
        cf = rc.ChunkyFile.parse(f.read())
    tsets = [c.name.rstrip(b"\0").decode().lower() for c in cf.walk() if c.kind == b"FOLD" and c.tag == b"TSET"]
    assert any(t.endswith("\\my_cons_gun\\my_cons_gun_tex_ax_mg42_dif") for t in tsets), tsets
    assert not any(t.endswith("shared_textures\\tex_ax_mg42_dif") for t in tsets), tsets


def _materials(cf):
    return [c.name.rstrip(b"\0").decode() for c in cf.walk() if c.kind == b"FOLD" and c.tag == b"MTRL"]


def test_own_texture_renames_shared_material(fs, game, tmp_path, make_project):
    """Proven in game 2026-10-08: with stock MTRL name Shd_AX_MG42 (8 stock models) our copy drew the stock texture;
    renamed (same length) it drew its own. Every retextured material gets an own name, per gun copy."""
    proj = make_project("".join(UNIT.format(u=u, slot=s, copy="mg42_light", model="mg42_red")
                                for u, s in (("my_cons", 1), ("my_cons2", 2))))
    work = tmp_path / "work"
    path = open_gun(fs, game, work, "mg42_light")
    im = Image.open(work / "tex_ax_mg42_dif.png").convert("RGBA")
    im.paste((255, 0, 0, 255), (0, 0, im.width, im.height))
    im.save(work / "tex_ax_mg42_dif.png")
    importart.import_art(proj, path, fs, "mg42_red", None, str(work))
    _built(game, proj, tmp_path)
    names = {}
    for key in ("my_cons_gun", "my_cons2_gun"):
        for grp in ("art_high", "art_low"):
            with open(_rgm(proj, key, grp), "rb") as f:
                data = f.read()
            assert b"Shd_AX_MG42" not in data, (key, grp)
            (mat,) = _materials(rc.ChunkyFile.parse(data))
            assert len(mat) == len("Shd_AX_MG42") and data.count(mat.encode()) == 6, (key, grp, mat)
            names.setdefault(key, set()).add(mat)
    assert len(names["my_cons_gun"]) == 1 and names["my_cons_gun"] != names["my_cons2_gun"], names


def test_unedited_png_keeps_material_name(fs, game, tmp_path, make_project):
    proj = _project(fs, game, tmp_path, make_project)
    _built(game, proj, tmp_path)
    stock = rc.ChunkyFile.parse(fs.read_group("art_high", DIR + r"\rifle_mosin_nagant\rifle_mosin_nagant.rgm"))
    with open(_rgm(proj, "my_cons_gun"), "rb") as f:
        assert _materials(rc.ChunkyFile.parse(f.read())) == _materials(stock)


def test_build_runs_gun_check_weights(fs, game, tmp_path, make_project):     # final review Important 3
    from gunmesh_helpers import weight_to
    proj = _project(fs, game, tmp_path, make_project)
    weight_to(os.path.join(proj, "art", "guns", "long_mosin", "long_mosin.gltf"), "identity")
    with pytest.raises(BuildFailed) as e:
        _built(game, proj, tmp_path)
    assert "[gunmesh.long_mosin]" in _errors(e) and "weighted to bone 'identity'" in _errors(e)


def test_build_runs_gun_check_texture_size(fs, game, tmp_path, make_project):     # final review Important 3
    def red(path, work):
        im = Image.open(work / "rifle_mosin_nagant_dif.png").convert("RGBA")
        im.paste((255, 0, 0, 255), (0, 0, 8, 8))
        im.save(work / "rifle_mosin_nagant_dif.png")
    proj = _project(fs, game, tmp_path, make_project, edit=red)
    png = os.path.join(proj, "art", "guns", "long_mosin", "rifle_mosin_nagant_dif.png")
    Image.open(png).resize((300, 200)).save(png)
    with pytest.raises(BuildFailed) as e:
        _built(game, proj, tmp_path)
    assert "[gunmesh.long_mosin]" in _errors(e) and "power-of-two" in _errors(e)


def test_unused_gunmesh_reported(fs, game, tmp_path, make_project):
    proj = make_project("")
    work = tmp_path / "work"
    importart.import_art(proj, open_gun(fs, game, work), fs, "long_mosin", None, str(work))
    _built(game, proj, tmp_path)
    assert "gunmesh long_mosin: not used" in _report(proj)
