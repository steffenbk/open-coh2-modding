"""CoH2 soldier normal map (_nrm.rgt pixels) from a diffuse texture.

Channel layout (measured 2026-10-03 on stock conscript_nrm vs conscript_dif):
  A = normal X (corr -0.23 with d(brightness)/dx), G = normal Y (corr -0.26 with d/dy, image y down),
  R = specular (stock median 16), B = gloss (median 24). x^2 + y^2 <= 1 everywhere (z rebuilt in shader).
Height is taken from diffuse brightness (bright = raised), slope strength matched to the stock map.
"""
import numpy as np
from PIL import Image, ImageFilter

STOCK_XY_STD = 0.247     # std of (A, G) * 2 - 1 on stock conscript_nrm (measured by __main__, 2026-10-03)
SPEC, GLOSS = 16, 24


def from_diffuse(img, xy_std=STOCK_XY_STD, blur=1.0):
    lum = np.asarray(img.convert("L").filter(ImageFilter.GaussianBlur(blur))).astype(float) / 255
    dx, dy = np.gradient(lum, axis=1), np.gradient(lum, axis=0)
    std = np.sqrt((dx.std() ** 2 + dy.std() ** 2) / 2) or 1
    x, y = -dx * xy_std / std, -dy * xy_std / std
    n = np.sqrt(np.maximum(1, x * x + y * y + 0.2))      # keep x^2 + y^2 < 1
    x, y = np.clip(x / n, -0.99, 0.99), np.clip(y / n, -0.99, 0.99)
    spec = np.clip(SPEC * (0.5 + lum), 0, 255)
    out = np.stack([spec, (y + 1) * 127.5, np.full_like(lum, GLOSS), (x + 1) * 127.5], -1)
    return Image.fromarray(np.round(out).astype(np.uint8), "RGBA")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, r"..\..\relic_formats")
    import rgt
    from make_new_unit_mod import stock_files
    d0 = r"art\armies\soviet\soldiers\conscript"
    nrm = np.asarray(rgt.Rgt.parse(stock_files("ArtSovietEF", d0)[d0 + r"\conscript_nrm.rgt"]).image()).astype(float)
    print("stock xy std:", round(float(((nrm[..., [3, 1]] / 127.5) - 1).std()), 3))


def match_tone(img, ref, lo=8):
    """Brightness curve L' = a * L^g so img's mean and 95th-percentile brightness (pixels above lo)
    match ref's. CoH2 soldier diffuses are dark (stock conscript: mean 64, p95 112) because the game
    lighting brightens them; a bright source texture looks washed out in game (2026-10-03)."""
    def stats(im):
        L = np.asarray(im.convert("L")).astype(float)
        L = L[L > lo]
        return L.mean(), np.percentile(L, 95)
    (m, p), (rm, rp) = stats(img), stats(ref)
    g = np.log(rp / rm) / np.log(p / m)
    a = rm / m ** g
    rgba = np.asarray(img.convert("RGBA")).astype(float)
    L = np.asarray(img.convert("L")).astype(float)
    k = np.where(L > 0, a * np.maximum(L, 1) ** g / np.maximum(L, 1), 1.0)
    rgba[..., :3] = np.clip(rgba[..., :3] * k[..., None], 0, 255)
    return Image.fromarray(rgba.astype(np.uint8), "RGBA")
