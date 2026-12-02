"""coh2mod open: a stock model -> glTF + PNG textures for Blender (spec section 2). The source is a
catalog squad ('conscript_squad_mp'), a model path ('armies/soviet/vehicles/t34_76/t34_76') or an
.rgm path. Our info goes into the glTF's scene extras.coh2 (schema 1 + copy, mesh, textures, unit)."""
import hashlib
import ntpath
import os

from . import _deps  # noqa: F401
from . import catalog, model_gltf
from .errors import RecipeError
from .parts.art import main_mesh
from .stock import game_build, suggest
import relic_chunky as rc
import rgt


def resolve(src, fs, game_dir, cache_dir=None):
    """-> (rgm rel, model ref or None, mesh name, catalog row or None)."""
    s = src.replace("/", "\\").strip("\\")
    if s.lower().endswith(".rgm"):
        rel = s if s.lower().startswith("art\\") else "art\\" + s
        return rel, None, ntpath.basename(rel)[:-4], None
    if "\\" in s:
        model = s[4:] if s.lower().startswith("art\\") else s
        try:
            mesh = main_mesh(fs.read_group("common", f"art\\{model}.abp"))
        except KeyError:
            raise RecipeError(f"no stock model '{src}' (no art\\{model}.abp)") from None
        return f"art\\{ntpath.dirname(model)}\\{mesh}.rgm", model, mesh, None
    rows = catalog.by_squad(catalog.load(game_dir, cache_dir))
    row = rows.get(s.lower())
    if row is None:
        # a map building by its blueprint name (100 of 350 differ from their model's name, 2026-10-22)
        b = {r["building"].lower(): r for r in catalog.load_buildings(game_dir, cache_dir)}.get(s.lower())
        if b is not None:
            return b["rgm"], None, ntpath.basename(b["model"]), b
        raise RecipeError(f"no stock squad '{src}' with a model" + suggest(s, rows))
    return row["rgm"], row["model"], row["mesh"], row


def open_stock(fs, game_dir, src, out_path, cache_dir=None):
    rel, model, mesh, row = resolve(src, fs, game_dir, cache_dir)
    try:
        cf = rc.ChunkyFile.parse(fs.read_group("art_high", rel))
    except KeyError:
        raise RecipeError(f"no {rel} in the game's art archives") from None
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    kind = model_gltf.model_kind(rel, cf)[0]
    building = row if row is not None and "building" in row and "squad" not in row else None
    if building:
        row = None                      # extras "building" names the blueprint; "unit" stays a squad row only
    if kind == "gun" and row is not None:
        # a squad's own model under \weapons\ is a team weapon (hmg_maxim, measured in
        # build\gunmesh\guns_vs_squads.md): out of v4 scope, it opens as in v3
        kind = "prop"
    # the model's own textures, not badges; a map building has none of its own: all its set's shared atlases open
    own = "" if kind == "building" else (ntpath.dirname(rel) + "\\" + mesh).lower()
    paths = sorted(t for t in {c.name.rstrip(b"\0").decode("ascii", "replace") for c in cf.walk()
                               if c.kind == b"FOLD" and c.tag == b"TSET"} if t.lower().startswith(own))
    if kind == "gun":
        # a gun's diffuse may live elsewhere (mg42_light: shared_textures) or not carry its name (lee_enfield's
        # rifle_grenade_launcher_dif): every material diffuse opens too (10 of 57 guns, final review Important 2)
        seen = {ntpath.basename(t).lower() for t in paths}
        for t in model_gltf.mrgm_diffuse(cf):
            if t and ntpath.basename(t).lower() not in seen:
                seen.add(ntpath.basename(t).lower())
                paths.append(t)
    # the work folder also holds the modder's edited PNGs: never overwrite one (checked before writing any)
    for path in paths:
        png = os.path.join(out_dir, ntpath.basename(path) + ".png")
        if os.path.exists(png):
            raise RecipeError(f"{png} already exists and may hold your edits; open the model into another folder")
    digests, missing = {}, []
    for path in paths:
        stem = ntpath.basename(path)
        try:
            img = rgt.Rgt.parse(fs.read_group("common", path + ".rgt")).image()
        except KeyError:
            missing.append(stem)      # stock often lacks alp/gls/spc .rgt (conscript 3, t34 9)
            continue
        png = os.path.join(out_dir, stem + ".png")
        img.save(png)
        with open(png, "rb") as f:
            digests[stem] = hashlib.sha1(f.read()).hexdigest()
    diffuse = model_gltf.mrgm_diffuse(cf)
    materials = [(ntpath.basename(t) + ".png") if t and ntpath.basename(t) in digests else None
                 for t in diffuse]
    # diffuse textures the material names but we could not write: those parts open untextured
    untextured = sorted({ntpath.basename(t) for t in diffuse if t and ntpath.basename(t) not in digests})
    copy = (model or ntpath.dirname(rel)[4:] + "\\" + mesh).replace("\\", "/")
    extra = {"copy": copy, "mesh": mesh, "textures": digests, "unit": row}
    if building:
        extra["building"] = building["building"]
    markers = None
    if kind == "gun":
        # v4: markers as empties; the bones the stock gun weights and its vertex count for the check rules.
        # copy = the stem, the same name [gun.*] copy uses
        markers = model_gltf.gun_markers(cf)
        weighted, verts = set(), 0
        for _, _, mm in model_gltf.merged_meshes(cf):
            verts += len(mm.vertices)
            sb = mm.skin_bones()
            if sb:
                idx, wt = mm.bones()
                weighted |= {sb[s][0] for col in range(4) for s in set(idx[wt[:, col] > 0, col].tolist())}
        copy = mesh
        extra.update(copy=copy, weighted=sorted(weighted), stock_verts=verts)
    try:
        info = model_gltf.open_model(cf, rel, out_path, game_build(game_dir), extra=extra, materials=materials,
                                     markers=markers, kind=kind)
    except ValueError as e:
        raise RecipeError(f"{rel}: {e}") from None
    return {**info, "gltf": out_path, "copy": copy, "mesh": mesh, "textures": sorted(digests), "unit": row,
            "building": extra.get("building"), "missing_textures": sorted(missing), "untextured": untextured}
