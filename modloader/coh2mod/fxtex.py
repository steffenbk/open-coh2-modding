"""Effect textures (v5 spec 2B, 2D, 4.5): art\\fx\\textures[\\<folder>]\\<name>.rgt in group data.
Format decision (Task 1b gate, user 2026-10-08 19:07: "g3 blue ok" -> G3 passed): format 24 is repaintable."""
import ntpath

import numpy as np
from PIL import Image

from . import _deps  # noqa: F401
import rgt

REPAINT_FORMATS = {13, 15, 24}
ROOT = "art\\fx\\textures\\"


def stems(fs):
    cached = fs.__dict__.get("_fx_stems")
    if cached is None:
        from .stock import GROUP_ARCHIVES
        cached = {}
        for a in GROUP_ARCHIVES["data"]:
            for low, (rel, _) in fs.index(a).items():
                if low.startswith(ROOT) and low.endswith(".rgt"):
                    lst = cached.setdefault(ntpath.basename(low)[:-4], [])
                    if rel not in lst:
                        lst.append(rel)
        fs.__dict__["_fx_stems"] = cached
    return cached


def table_textures(st, folders, names):
    """The textures an effect can repaint: list B, then the list-A entries that name an fx texture and are not the
    name of a texture folder (only "fire" is both, in 513 effects: kept a folder; probe_list_a_kinds.md 2026-10-22)."""
    folder_names = {ntpath.basename(ntpath.dirname(r)).lower() for rels in st.values() for r in rels}
    out = list(names)
    seen = {n.lower() for n in names}
    for f in folders:
        if f.lower() in st and f.lower() not in folder_names and f.lower() not in seen:
            out.append(f)
            seen.add(f.lower())
    return out


def resolve(st, name, folders):
    hits = st.get(name.lower(), [])
    if len(hits) == 1:
        return hits[0]
    inside = [h for h in hits if ntpath.basename(ntpath.dirname(h)).lower() in {f.lower() for f in folders}]
    if len(inside) == 1:
        return inside[0]
    if not hits:
        raise LookupError(f"no texture {name} under art\\fx\\textures")
    raise LookupError(f"texture {name} is in {len(hits)} folders: " + ", ".join(hits))


def _rgt(fs, rel):
    return rgt.Rgt.parse(fs.read_group("data", rel))


def info(fs, rel):
    try:
        t = _rgt(fs, rel)
    except (ValueError, KeyError) as e:          # UnsupportedTexture is a ValueError
        return {"format": None, "width": 0, "height": 0, "ok": False, "why": str(e)}
    return {"format": t.format, "width": t.width, "height": t.height, "ok": True, "why": ""}


def decode(fs, rel):
    return _rgt(fs, rel).image()


def _png(path, size):
    try:
        img = Image.open(path).convert("RGBA")
    except OSError as e:
        raise ValueError(f"{ntpath.basename(path)}: not a readable PNG ({e})") from None
    if img.size != size:
        raise ValueError(f"{ntpath.basename(path)} is {img.size[0]} x {img.size[1]}; it must stay "
                         f"{size[0]} x {size[1]} like the stock texture")
    return img


def painted(fs, rel, png_path):
    stock = decode(fs, rel)
    img = _png(png_path, stock.size)
    return not np.array_equal(np.asarray(img), np.asarray(stock))


def repaint(fs, rel, png_path, new_rel):
    t = _rgt(fs, rel)
    if t.format not in REPAINT_FORMATS:
        raise rgt.UnsupportedTexture(f"{ntpath.basename(rel)[:-4]}: cannot repaint texture format {t.format}")
    n_mips = len(t.mips)
    t.replace_image(_png(png_path, (t.width, t.height)), "tool:" + new_rel[:-4] + ".tga")
    if len(t.mips) > n_mips:                     # stock may stop above 1x1: keep its mip count (largest last)
        t._write_mips(t.mips[len(t.mips) - n_mips:])
        t.mips = t._read_mips()
    return t.to_bytes()
