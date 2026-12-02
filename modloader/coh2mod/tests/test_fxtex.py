"""v5 fx textures (spec 2B/2D, 4.5) on real game files."""
import numpy as np
import pytest
from PIL import Image

from coh2mod import _deps  # noqa: F401
import rgt  # noqa: E402
from coh2mod import fxtex  # noqa: E402

MUZZLE = r"art\fx\textures\muzzle_flashes\mosin_nagant_muzzle.rgt"     # DXT5 128 x 256
FLASH = r"art\fx\textures\flashes\soft_asymetrical_flash.rgt"          # format 24
FOLDERS = ["muzzle_flashes", "flashes", "smoke_clouds", "tex_dustblast_beam_00"]


def test_resolve(fs):
    st = fxtex.stems(fs)
    assert fxtex.resolve(st, "mosin_nagant_muzzle", FOLDERS) == MUZZLE
    assert fxtex.resolve(st, "tex_dustblast_beam_00", FOLDERS) == r"art\fx\textures\tex_dustblast_beam_00.rgt"
    with pytest.raises(LookupError, match="no texture"):
        fxtex.resolve(st, "no_such_texture", FOLDERS)


def test_info_formats(fs):
    assert fxtex.info(fs, MUZZLE)["format"] == 15
    i = fxtex.info(fs, FLASH)
    assert i["format"] == 24 and i["ok"]


def _png(tmp_path, img, name="t.png"):
    p = tmp_path / name
    img.save(p)
    return str(p)


def test_painted(fs, tmp_path):
    img = fxtex.decode(fs, MUZZLE)
    assert img.size == (128, 256)
    assert not fxtex.painted(fs, MUZZLE, _png(tmp_path, img))
    a = np.asarray(img).copy()
    a[0, 0, 0] ^= 0xFF
    assert fxtex.painted(fs, MUZZLE, _png(tmp_path, Image.fromarray(a, "RGBA"), "p.png"))


def test_painted_size_mismatch(fs, tmp_path):
    with pytest.raises(ValueError, match="128 x 256"):
        fxtex.painted(fs, MUZZLE, _png(tmp_path, Image.new("RGBA", (64, 64))))


@pytest.mark.parametrize("rel", [MUZZLE, FLASH])
def test_repaint_keeps_size_format_mips(fs, tmp_path, rel):
    stock = rgt.Rgt.parse(fs.read_group("data", rel))
    if stock.format not in fxtex.REPAINT_FORMATS:
        with pytest.raises(rgt.UnsupportedTexture, match="cannot repaint"):
            fxtex.repaint(fs, rel, _png(tmp_path, fxtex.decode(fs, rel)), rel[:-4] + "_x.rgt")
        return
    red = np.asarray(fxtex.decode(fs, rel)).copy()
    red[..., 1:3] //= 4
    out = rgt.Rgt.parse(fxtex.repaint(fs, rel, _png(tmp_path, Image.fromarray(red, "RGBA")), rel[:-4] + "_x.rgt"))
    assert (out.width, out.height, out.format, len(out.mips)) == (stock.width, stock.height, stock.format, len(stock.mips))
    assert np.asarray(out.image())[..., 1].mean() < np.asarray(stock.image())[..., 1].mean()
