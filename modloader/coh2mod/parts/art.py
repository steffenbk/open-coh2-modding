"""Model copies: a stock model folder copied under a new name, with own meshes and textures.
Generalises make_new_unit_mod.copy_model, t26_unit.build_art and make_goh_tank_mod.build_art."""
import ntpath
import re

import numpy as np
from PIL import Image

from .. import _deps  # noqa: F401
import relic_chunky as rc
import rgt
from rgd_parser import DT_STRING
from .. import anim_gltf, model_gltf, paths, rga
from ..errors import RecipeError
from ..stock import suggest
from .art_hooks import HOOKS

GROUPS = ("common", "art_high", "art_low")
_TEX = re.compile(r"(.*)_(dif|nrm|alp|gls|spc|drt|ocl|tem)")
MOTION_TREE = r"art\armies\common\newmotiontree.abp"           # in ArtArmies
MOTION_TREE_REF = b"NewMotionTree.abp"
BASEHEAD = b'"base\\\\basehead\\\\basehead",'


def main_mesh(abp):
    """The model list's one entry without a folder: "conscript", "t34_76" (measured 2026-10-04)."""
    block = re.search(rb"model\s*=\s*\{(.*?)\}", abp, re.S)
    names = [s for s in re.findall(rb'"([^"]*)"', block.group(1))
             if b"\\" not in s and not s.lower().endswith(b".abp")] if block else []
    if len(names) != 1:
        raise ValueError(f"expected one main mesh in the model list, found {[n.decode() for n in names]}")
    return names[0].decode()


def texture_group(stem):
    m = _TEX.fullmatch(stem.lower())
    return m.group(1) if m else None


def _texture(spec, data, dst_rel, image=None):
    tex = rgt.Rgt.parse(data)
    if image is not None:
        img = image
    elif spec == "stock_median":
        med = np.median(np.asarray(tex.image()).reshape(-1, 4), 0).astype(np.uint8)
        img = Image.new("RGBA", (512, 512), tuple(int(x) for x in med))
    elif isinstance(spec, dict):
        size = spec["size"]
        noise = np.random.default_rng(spec["seed"]).normal(0, spec["noise"], (size, size, 1))
        rgb = np.clip(np.array(spec["color"], float) + noise, 0, 255)
        img = Image.fromarray(np.dstack([rgb, np.full((size, size), 255)]).astype(np.uint8), "RGBA")
    else:
        img = Image.open(spec)
    tex.replace_image(img, "tool:" + dst_rel[:-4] + ".tga")
    return tex.to_bytes()


class _Character:
    """A rigged glTF character on the copied soldier mesh (ports make_new_unit_mod)."""

    def __init__(self, gltf, ctx, src_dir, mesh):
        import char_import
        import normal_map
        import rgm_mesh
        self.gltf, self.mesh = gltf, mesh
        rgm = ctx.fs.read_group("art_high", f"{src_dir}\\{mesh}.rgm")
        skin = rgm_mesh.MergedMesh(rgm_mesh.find(rc.ChunkyFile.parse(rgm)).data).skin_bones()
        ch = char_import.Character(gltf, {b[0]: b[1][3].astype(float) for b in skin})
        ref = rgt.Rgt.parse(ctx.fs.read_group("common", f"{src_dir}\\{mesh}_dif.rgt")).image()
        self.dif = normal_map.match_tone(ch.atlas(), ref)
        self.nrm = normal_map.from_diffuse(self.dif)

    def put(self, cf):
        import char_import
        import rgm_build
        import rgm_mesh
        mesh = rgm_mesh.MergedMesh(rgm_mesh.find(cf).data)
        skin = mesh.skin_bones()
        names = [b[0] for b in skin]
        coh2 = {b[0]: b[1][3].astype(float) for b in skin}
        ch = char_import.Character(self.gltf, coh2)
        ch.retarget()
        ch.coh2_weights(names)
        ch.atlas()
        parts = [ch.coh2_part(name) if name.lower().startswith(self.mesh.lower()) else
                 char_import.placeholder_part(name, coh2["metarig_pelvis"], names.index("metarig_pelvis"))
                 for name, _, _, _ in mesh.parts]
        rgm_build.build(cf, parts)
        return f"character {self.gltf}: {sum(len(p['positions']) for p in parts)} vertices"


def _anims(r, ctx, out, mesh_l):
    """Merge the mesh glTF's animations (Blender actions) into every copied <mesh>.rga (rga spec step 3). The
    skeleton is the BUILT ArtHigh model's, else the ArtLow one (vehicles may move bones)."""
    m = r.model
    gname = ntpath.basename(m["mesh"])
    built = next((out[(g, "", name)] for g in ("art_high", "art_low") for (gg, sub, name) in sorted(out)
                  if gg == g and not sub and name.lower() == mesh_l + ".rgm"), None)
    if built is None:
        raise RecipeError(f"mesh {gname}: animations need the model's own {mesh_l}.rgm (not found)",
                          r.file, r.line_of("mesh"))
    cf = rc.ChunkyFile.parse(built)
    try:
        new = anim_gltf.from_gltf(cf, m["mesh"])
    except ValueError as e:
        raise RecipeError(f"mesh {gname}: {e}", r.file, r.line_of("mesh")) from None
    if not new:
        return
    targets = [k for k in out if not k[1] and k[2].lower() == mesh_l + ".rga"]
    if not targets:
        ctx.report.append(f"warning: {r.key}: {gname} holds {len(new)} animations, but soldier animations live in "
                          f"the shared motion tree; not built")
        return
    for k in sorted(targets):
        rcf = rc.ChunkyFile.parse(out[k])
        anims, edited, added = anim_gltf.merge(cf, rga.read(rcf), new)
        rga.write(rcf, anims)
        out[k] = rcf.to_bytes()
    ctx.report.append(f"  model {m['name']}.rga: {len(edited)} animations edited, {len(added)} new "
                      f"(new names play only once a blueprint or event names them)")


def apply(r, ctx):
    if not r.model:
        return
    try:
        _copy(r, ctx)
    except RecipeError:
        raise
    except (ValueError, KeyError, AssertionError, OSError) as e:
        raise RecipeError(f"model: {e}", r.file, r.line_of("model"))


def _copy(r, ctx):
    m = r.model
    ref = m["copy"].replace("/", "\\").strip("\\")
    if ref.lower().startswith("art\\"):
        ref = ref[4:]
    src_dir = "art\\" + ntpath.dirname(ref)
    new = m["name"]
    dst_dir = ntpath.join(ntpath.dirname(src_dir), new)
    try:
        abp = ctx.fs.read_group("common", f"art\\{ref}.abp")
        mesh = main_mesh(abp)
    except KeyError:
        # a map building's blueprint names its model folder directly, no .abp (buildings spec 6.2)
        if not ctx.fs.has("art_high", f"art\\{ref}.rgm"):
            raise RecipeError(f"no stock model '{m['copy']}' (no art\\{ref}.abp)", r.file, r.line_of("copy"))
        abp, mesh = None, ntpath.basename(ref)
    mesh_l = mesh.lower()
    hook = HOOKS.get(m["mesh_hook"]) if m["mesh_hook"] else None
    if m["mesh_hook"] and hook is None:
        raise RecipeError(f"unknown mesh_hook '{m['mesh_hook']}'" + suggest(m["mesh_hook"], HOOKS),
                          r.file, r.line_of("mesh_hook"))
    subs = [""]
    winter = f"{src_dir}\\skins\\winter"
    if any(ntpath.basename(n).lower() == mesh_l + ".rgm" for g in ("art_high", "art_low")
           for n in ctx.fs.names(g, winter)):
        subs.append("skins\\winter")

    files = {}   # (group, sub, stock name) -> (archive, rel)
    for g in GROUPS:
        for sub in subs:
            folder = f"{src_dir}\\{sub}" if sub else src_dir
            for rel, archive in ctx.fs.names(g, folder).items():
                name = ntpath.basename(rel)
                low = name.lower()
                if low.endswith(".abp") or not (low.startswith(mesh_l + ".") or low.startswith(mesh_l + "_")):
                    continue
                files[(g, sub, name)] = (archive, rel)

    character = _Character(m["character"], ctx, src_dir, mesh) if m["character"] else None
    if m["mesh"]:
        made_from = model_gltf.read_gltf(m["mesh"])[0]["model"]
        want = f"{src_dir}\\{mesh}.rgm"
        if made_from.lower() != want.lower():
            raise RecipeError(f"mesh {ntpath.basename(m['mesh'])} was made from {made_from}, but the model "
                              f"copies {want}", r.file, r.line_of("mesh"))
    out, referenced, meshes = {}, set(), 0
    for (g, sub, name), (archive, rel) in sorted(files.items()):
        if not name.lower().endswith(".rgm"):
            continue
        folder = f"{src_dir}\\{sub}" if sub else src_dir
        dfolder = f"{dst_dir}\\{sub}" if sub else dst_dir
        cf = rc.ChunkyFile.parse(ctx.fs.read(archive, rel))
        changed = rc.retexture(cf, f"{folder}\\{mesh}", f"{dfolder}\\{new}", keep_foreign=True)
        referenced |= {texture_group(ntpath.basename(p)) for p in changed}
        if m["mesh"] and not sub:
            notes = []
            try:
                cf = model_gltf.to_rgm(cf, m["mesh"], notes)
            except (ValueError, AssertionError) as e:
                raise RecipeError(f"mesh {ntpath.basename(m['mesh'])} ({g}): {e}", r.file, r.line_of("mesh")) from None
            note = f"glTF {ntpath.basename(m['mesh'])}" + "".join(f"; {n}" for n in notes)
        elif m["mesh"]:
            note = "winter skin: stock model (the glTF holds the summer model only)"
        else:
            note = character.put(cf) if character else (hook(cf, ctx) if hook else "copied")
        ctx.report.append(f"  model {g} {sub + chr(92) if sub else ''}{name}: {note}")
        out[(g, sub, name)] = cf.to_bytes()
        meshes += 1
    if not meshes:
        raise RecipeError(f"no {mesh}.rgm found for model '{m['copy']}'", r.file, r.line_of("copy"))

    auto = {}
    if character:
        for sub in subs:
            pre = f"{sub}\\" if sub else ""
            auto[f"{pre}{new}_dif".lower()] = character.dif
            auto[f"{pre}{new}_nrm".lower()] = character.nrm
    available = []
    for (g, sub, name), (archive, rel) in sorted(files.items()):
        low = name.lower()
        if low.endswith(".rgm"):
            continue
        if low.endswith(".rgt") and texture_group(low[:-4]) not in referenced:
            continue
        out[(g, sub, name)] = ctx.fs.read(archive, rel)
    if m["mesh"]:
        _anims(r, ctx, out, mesh_l)
    textures = dict(m["textures"])
    if abp is None:
        available += _shared_textures(r, ctx, out, textures, dst_dir, new)
    for (g, sub, name), data in sorted(out.items()):
        dst_name = new + name[len(mesh):]
        dfolder = f"{dst_dir}\\{sub}" if sub else dst_dir
        dst = f"{dfolder}\\{dst_name}"
        if dst_name.lower().endswith(".rgt"):
            key = (f"{sub}\\" if sub else "") + dst_name[:-4].lower()
            available.append(key)
            if key in textures:
                data = _texture(textures.pop(key), data, dst)
            elif key in auto:
                data = _texture(None, data, dst, image=auto[key])
        ctx.data[g][dst] = data
    if textures:
        bad = next(iter(textures))
        raise RecipeError(f"model has no texture '{bad}'" + suggest(bad, available)
                          + f" (textures: {', '.join(sorted(available))})", r.file, r.line_of(bad))

    if abp is not None:
        _write_abp(r, ctx, m, abp, ref, mesh, new, dst_dir, character)
    _repoint(r, ctx, m, ref, src_dir, mesh, dst_dir, new, meshes)


def _shared_textures(r, ctx, out, textures, dst_dir, new):
    """A map building's textures are its set's shared atlases (buildings spec 6.3). Each one the recipe names becomes
    an own copy <dst_dir>\\<new>_<stem>.rgt, and only this model's .rgm files point at it. Returns the stems."""
    rgms = [k for k in out if k[2].lower().endswith(".rgm")]
    named = {}
    for k in rgms:
        for c in rc.ChunkyFile.parse(out[k]).walk():
            if c.kind == b"FOLD" and c.tag == b"TSET":
                p = c.name.rstrip(b"\0").decode("ascii", "replace")
                named.setdefault(ntpath.basename(p).lower(), p)
    for stem in sorted(set(textures) & set(named)):
        old = named[stem]
        own = f"{dst_dir}\\{new}_{ntpath.basename(old)}"
        try:
            stock = ctx.fs.read_group("common", old + ".rgt")
        except KeyError:
            raise RecipeError(f"texture {stem}: the game has no {old}.rgt to start from", r.file, r.line_of(stem))
        ctx.data["common"][own + ".rgt"] = _texture(textures.pop(stem), stock, own + ".rgt")
        longer = [p for p in named.values() if p.lower().startswith(old.lower()) and p.lower() != old.lower()]
        if longer:                       # retexture swaps by prefix: never let it touch a second texture
            raise RecipeError(f"texture {stem}: {longer[0]} starts with the same name; cannot repaint it alone",
                              r.file, r.line_of(stem))
        for k in rgms:
            cf = rc.ChunkyFile.parse(out[k])
            rc.retexture(cf, old, own, keep_foreign=True)
            out[k] = cf.to_bytes()
        ctx.report.append(f"  model texture {ntpath.basename(old)}: own copy {own}.rgt")
    return sorted(named)


def _write_abp(r, ctx, m, abp, ref, mesh, new, dst_dir, character):
    line = f'"{mesh}"'.encode()
    if abp.count(line) != 1:
        raise RecipeError(f"{ref}.abp names its main mesh {abp.count(line)} times", r.file, r.line_of("copy"))
    abp = abp.replace(line, f'"{new}"'.encode())
    if character:
        if abp.count(MOTION_TREE_REF) != 1:
            raise RecipeError(f"a character needs the stock motion tree; {ref}.abp references it "
                              f"{abp.count(MOTION_TREE_REF)} times", r.file, r.line_of("character"))
        tree_name = m["motion_tree"] + ".abp"
        abp = abp.replace(MOTION_TREE_REF, tree_name.encode())
        tree = ctx.fs.read_group("common", MOTION_TREE)
        if tree.count(BASEHEAD) != 1:
            raise RecipeError("expected one basehead line in newmotiontree.abp", r.file, r.line_of("character"))
        # own head in the character mesh: drop the stock head (as Relic's proxy_newmotiontree does)
        ctx.data["common"][f"art\\armies\\common\\{tree_name}"] = \
            tree.replace(BASEHEAD, b"--" + BASEHEAD + b"  -- own head in the character mesh")
    ctx.data["common"][f"{dst_dir}\\{new}.abp"] = abp


def _repoint(r, ctx, m, ref, src_dir, mesh, dst_dir, new, meshes):
    old_ref, old_mesh = ref, f"{src_dir[4:]}\\{mesh}"
    new_ref = f"{dst_dir[4:]}\\{new}"
    n = 0
    for _, e in paths.leaves(ctx.rgd(r).root):
        if e.type != DT_STRING:
            continue
        v = e.value
        for old in (old_ref, old_mesh):
            v = re.sub(re.escape(old), lambda _m: new_ref, v, flags=re.I)
        if v != e.value:
            e.value = v
            n += 1
    if n == 0:
        raise RecipeError(f"{r.key} does not use model {m['copy']} (no blueprint string names it)",
                          r.file, r.line_of("copy"))
    ctx.report.append(f"  model {m['copy']} -> {new_ref}: {meshes} meshes, {n} blueprint strings")
