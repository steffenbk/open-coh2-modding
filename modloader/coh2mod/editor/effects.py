"""Editor Repaint (v5 spec 5): effect keys, the textures of a stock effect, PNG export, painted state."""
import os
import re

from .. import bfx, fxtex

_BAD = re.compile(r"[^a-z0-9_]")


def effect_key(unit, slot):
    return _BAD.sub("_", f"{unit}_{slot}".lower()).rstrip("_")


def free_key(base, taken):
    taken = {t.lower() for t in taken}
    if base not in taken:
        return base
    i = 2
    while f"{base}_{i}" in taken:
        i += 1
    return f"{base}_{i}"


def textures(fs, copy):
    data = fs.read_group("data", f"art\\fx\\{copy}.bfx")
    folders, names = bfx.table(data)
    st = fxtex.stems(fs)
    out = []
    for n in fxtex.table_textures(st, folders, names):
        row = {"name": n, "rel": None, "format": None, "ok": False, "can_repaint": False, "why": ""}
        try:
            row["rel"] = fxtex.resolve(st, n, folders)
        except LookupError as e:
            row["why"] = str(e)
            out.append(row)
            continue
        i = fxtex.info(fs, row["rel"])
        row.update(format=i["format"], ok=i["ok"], why=i["why"])
        if i["ok"] and bfx.count(data, n) != 1:
            row["why"] = f"named {bfx.count(data, n)} times in the effect"
        elif i["ok"] and i["format"] not in fxtex.REPAINT_FORMATS:
            row["why"] = f"texture format {i['format']} cannot be repainted (exported for reference)"
        else:
            row["can_repaint"] = i["ok"]
        out.append(row)
    return out


def export(fs, texs, folder, project_dir):
    os.makedirs(folder, exist_ok=True)
    out = {}
    for t in texs:
        p = os.path.join(folder, t["name"] + ".png")
        if not os.path.exists(p):                    # Back to stock keeps PNGs: a later Repaint must not wipe them
            fxtex.decode(fs, t["rel"]).save(p)
        out[t["name"]] = os.path.relpath(p, project_dir).replace("\\", "/")
    return out


def state(fs, e, project_dir):
    try:
        can, bad = {t["name"]: t for t in textures(fs, e.copy)}, "not in the effect"
    except (KeyError, ValueError) as x:              # copy edited by hand: show why, keep the page working
        can, bad = {}, str(x).strip("'\"")
    rows = []
    for name, png in e.textures.items():
        t = can.get(name, {"rel": None, "can_repaint": False, "why": bad})
        try:
            painted = bool(t["rel"]) and os.path.isfile(png) and fxtex.painted(fs, t["rel"], png)
            why = t["why"]
        except ValueError as x:
            painted, why = False, str(x)
        rows.append({"name": name, "png": os.path.relpath(png, project_dir).replace("\\", "/"),
                     "painted": painted, "can_repaint": t["can_repaint"], "why": why})
    return {"key": e.key, "copy": e.copy.replace("\\", "/"), "textures": rows}
