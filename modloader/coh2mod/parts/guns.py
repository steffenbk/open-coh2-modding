"""look + [gun.*]: own weapon look and own gun model copies (v3 spec 5). Gate passed in game: see spec 9 item 1."""
import hashlib
import ntpath
import os

from .. import _deps  # noqa: F401
import relic_chunky as rc
from .. import abp, audio_codec, checks, gunmodel, model_gltf, mrks, paths, soundevent
from . import art, effects
from .stats import ITEM_WEAPON
from ..errors import RecipeError
from ..stock import suggest

LOOK_PREFIXES = ("weapon_bag.anim_table.", "weapon_bag.fx_")
ANIMATOR = "entity_blueprint_ext.animator"
GUN_EXT_SKIP = (".rgt",)            # textures stay stock (spec 5)
SHARED_GUNS = "art\\armies\\common\\"
STATE = "weapon_bag.anim_table.state_name"
ROLE = "RoleVariation"


def _err(g, msg, needle=None):
    return RecipeError(f"[gun.{g.key}] {msg}", g.file, g.line_of(needle) if needle else g.line)


def find_gun(fs, name):
    """'rifle_mosin_nagant' or 'armies/soviet/weapons/rifle_mosin_nagant/rifle_mosin_nagant' -> art\\...\\x\\x."""
    n = name.replace("/", "\\").strip("\\")
    if n.lower().startswith("art\\"):
        n = n[4:]
    if "\\" in n:
        rel = f"art\\{n}"
        if fs.has("art_high", rel + ".rgo"):
            return rel
        raise LookupError(f"no stock gun model '{name}'")
    hits, names = [], set()
    for a in ("ArtHigh", "ArtHighXP1", "ArtHighXP2"):
        for low, (rel, _) in fs.index(a).items():
            if low.endswith(".rgo") and "\\weapons\\" in low:
                stem = ntpath.basename(rel)[:-4]
                names.add(stem.lower())
                if stem.lower() == n.lower() and ntpath.basename(ntpath.dirname(rel)).lower() == n.lower():
                    hits.append(rel[:-4])
    hits = sorted(set(hits))
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise LookupError(f"gun model '{name}' is in {len(hits)} places; use the path form: "
                          + ", ".join(h[4:].replace("\\", "/") for h in hits))
    raise LookupError(f"no stock gun model '{name}'" + suggest(n.lower(), names))


def gun_dir(stock_gun, key):
    return ntpath.join(ntpath.dirname(ntpath.dirname(stock_gun)), key)


def soldier_of(proj, unit_key):
    return next((r for r in proj.recipes if r.parent is not None and r.parent.key.lower() == unit_key.lower()), None)


def _abp_bytes(ctx, rel):
    return ctx.data["common"].get(rel) or ctx.fs.read_group("common", rel)


def _gear_chain(ctx, top_rel, gun_rel, depth=0):
    """[(abp rel, entry)] from the soldier .abp down to the line naming gun_rel; [] if not reachable."""
    for e in abp.entries(_abp_bytes(ctx, top_rel)):
        p = abp.resolve(top_rel, e)
        if p.lower() == gun_rel.lower():
            return [(top_rel, e)]
        if p.lower().endswith(".abp") and depth < 4 and (p in ctx.data["common"] or ctx.fs.has("common", p)):
            sub = _gear_chain(ctx, p, gun_rel, depth + 1)
            if sub:
                return [(top_rel, e)] + sub
    return []


def _read_abp(ctx):
    return lambda rel: ctx.data["common"].get(rel) or (
        ctx.fs.read_group("common", rel) if ctx.fs.has("common", rel) else None)


def _guns_in_gear(ctx, top_rel):
    return abp.guns_in(_read_abp(ctx), top_rel, lambda p: ctx.fs.has("art_high", p + ".rgo"))


def _animator_rel(ctx, soldier):
    return "art\\" + str(paths.resolve(ctx.rgd(soldier).root, ANIMATOR).value) + ".abp"


def _names(rec, keys):
    return any(str(v).lower() in keys for v in rec.set.values())


def _soldiers_using(ctx, weapon_key):
    """Soldier recipes carrying weapon copy weapon_key: on a hardpoint, or through a slot item copy the squad gets at
    spawn or from an upgrade copy (item-weapons review M1)."""
    recs = ctx.project.recipes
    w = {weapon_key.lower()}
    tops = [x for x in recs if x.parent is None]
    items = {x.key.lower() for x in tops if str(x.set.get(ITEM_WEAPON, "")).lower() in w}
    ups = {x.key.lower() for x in tops if items and _names(x, items)}
    squads = {x.key.lower() for x in tops if _names(x, items | ups)}
    return [s for s in recs if s.parent is not None and (_names(s, w) or s.parent.key.lower() in squads)]


def _look(r, ctx):
    try:
        look_rel = ctx.find(r.look)
    except LookupError as e:
        raise RecipeError(f"look: {e}", r.file, r.line_of("look"))
    own_rel = ctx.find(r.key) if r.copy else ""
    if not r.copy or not own_rel.lower().startswith("attrib\\weapon\\"):
        raise RecipeError("look works on a weapon copy (a [weapon.*] table with copy)", r.file, r.line_of("look"))
    if not look_rel.lower().startswith("attrib\\weapon\\"):
        raise RecipeError(f"look {r.look} is not a weapon", r.file, r.line_of("look"))
    both = sorted(p for p in r.set if p.startswith(LOOK_PREFIXES))
    if both:
        raise RecipeError(f"set and look both change {', '.join(both)}; drop one", r.file, r.line_of(both[0]))
    src = ctx.bps.load(look_rel).root
    vis = str(paths.resolve(src, "weapon_bag.anim_table.visibility_name").value)
    if not vis:                                    # b"" is in every gun model: the gear check would pass it
        raise RecipeError(f"look {r.look} shows no gun model (empty visibility_name)", r.file, r.line_of("look"))
    users = _soldiers_using(ctx, r.key)
    for s in users:
        # Task 2 rule: case-insensitive; shared motion-tree guns under art\armies\common\ hold every name
        gear = [g for g in _guns_in_gear(ctx, _animator_rel(ctx, s)) if not g.lower().startswith(SHARED_GUNS)]
        if not any(vis.lower().encode() in ctx.fs.read_group("art_high", g + ".rgo").lower() for g in gear):
            raise RecipeError(f"look {r.look}: its gun is not in the gear of {s.key} (gear: "
                              + ", ".join(ntpath.basename(g) for g in gear) + ")", r.file, r.line_of("look"))
    dst = ctx.rgd(r).root
    old_state = str(paths.resolve(dst, STATE).value)
    n = 0
    for p, e in paths.leaves(src):
        if p.startswith(LOOK_PREFIXES):
            paths.resolve(dst, p).value = e.value
            n += 1
    ctx.report.append(f"  {r.key}: look of {r.look} ({n} fields)")
    if old_state.lower() != str(paths.resolve(src, STATE).value).lower():
        for s in users:
            _drop_role(ctx, s)


def _drop_role(ctx, soldier):
    """Proven in game 2026-10-07 (spec 9 item 1): a soldier spawned with RoleVariation=Rifleman01 keeps rifle
    run/crouch poses under an SMG look; without that action the look's poses work."""
    try:
        actions = paths.resolve(ctx.rgd(soldier).root, "action_apply_ext.actions")
    except paths.PathError:
        return
    keep = [a for a in actions.value if not any(
        (c.name or "") == "state_machine_name" and c.value == ROLE for c in a.value)]
    if len(keep) != len(actions.value):
        actions.value[:] = keep
        ctx.report.append(f"  {soldier.key}: spawn action {ROLE} removed (the look changes the weapon's poses)")


def _own_wav(g, ctx, slot, wav_path, stock_rgo):
    """wav_path: one WAV (every wave of the event) or a list (step 7: each random layer takes them in turn)."""
    s = next(x for x in gunmodel.slots(stock_rgo) if x.key == slot.key)
    is_wave = lambda t: ctx.fs.has("sound_high", f"sound\\wav\\{t}.smf")   # noqa: E731
    try:
        bsc = ctx.fs.read_group("data", f"sound\\{s.path}.bsc")
    except KeyError:
        raise _err(g, f"{slot.key}: its stock event sound\\{s.path} is missing", slot.key)
    pid = ctx.project.id
    wavs = [wav_path] if isinstance(wav_path, str) else list(wav_path)
    wave = f"mods\\{pid}\\{g.key}\\{slot.action}_{slot.entry}"
    waves = [wave] if len(wavs) == 1 else [f"{wave}_{n:02d}" for n in range(1, len(wavs) + 1)]
    event = f"mods\\{pid}\\{g.key}_{slot.action}_{slot.entry}"
    try:
        for path, name in zip(wavs, waves):
            with open(path, "rb") as f:
                wav = f.read()
            ctx.data["sound_high"][f"sound\\wav\\{name}.smf"] = audio_codec.smf_high(wav)
            ctx.data["sound_low"][f"sound\\wav\\{name}.smf"] = audio_codec.smf_low(wav)
        ctx.data["common"][f"sound\\{event}.bsc"] = soundevent.replace_waves(bsc, is_wave, waves)
    except ValueError as e:
        raise _err(g, f"{slot.key}: {e}", slot.key)
    if len(wavs) > 1:
        sizes = [len(w) for t, w in soundevent.layers(bsc, is_wave) if t in soundevent.RANDOM]
        ctx.report.append(f"  gun {g.key}: {slot.key} {len(wavs)} WAVs over random layers of "
                          f"{', '.join(map(str, sizes)) or 'none'} variations")
        if not sizes:
            ctx.report.append(f"warning: gun {g.key}: {slot.key}: its stock event {s.path} picks no random variation; "
                              f"only {os.path.basename(wavs[0])} plays")
        elif len(wavs) > max(sizes):
            unused = ", ".join(os.path.basename(w) for w in wavs[max(sizes):])
            ctx.report.append(f"warning: gun {g.key}: {slot.key}: its stock event holds at most {max(sizes)} "
                              f"variations per layer; {unused} never play")
    return event


def _gunmesh_rgm(g, ctx, stock, built):
    """(converted .rgm bytes, gunmesh, note) - each gunmesh is converted once per build (v4 spec 4.2)."""
    gm = next((m for m in ctx.project.gunmeshes if m.key.lower() == g.model.lower()), None)
    if gm is None:
        names = {m.key.lower() for m in ctx.project.gunmeshes}
        raise _err(g, f"no gunmesh '{g.model}'" + suggest(g.model.lower(), names), "model")
    try:
        gm_stock = find_gun(ctx.fs, gm.copy)
    except LookupError as e:
        raise RecipeError(f"[gunmesh.{gm.key}] {e}", gm.file, gm.line_of("copy"))
    # the gunmesh's own consistency first (Review Focus 4), then whether it fits this gun copy
    try:
        made_from = model_gltf.read_gltf(gm.mesh)[0]["model"]
    except (ValueError, KeyError, OSError) as e:
        raise RecipeError(f"[gunmesh.{gm.key}] {e}", gm.file, gm.line_of("mesh"))
    if made_from.lower() != (gm_stock + ".rgm").lower():
        raise RecipeError(f"[gunmesh.{gm.key}] {ntpath.basename(gm.mesh)} was made from "
                          f"{ntpath.basename(made_from)[:-4]}, but the gunmesh copies {gm.copy}",
                          gm.file, gm.line_of("copy"))
    if gm_stock.lower() != stock.lower():
        raise _err(g, f"{gm.key} is made from {ntpath.basename(gm_stock)}, but this gun copies "
                      f"{ntpath.basename(stock)}", "model")
    if gm.key in built:
        return built[gm.key]
    template = rc.ChunkyFile.parse(ctx.fs.read_group("art_high", stock + ".rgm"))
    # the Check rules are build errors too (v4 spec 4): the files may have changed after export
    rep = checks.check(ctx.fs, gm.mesh, os.path.dirname(gm.mesh))
    if rep.errors:
        raise RecipeError(f"[gunmesh.{gm.key}] {ntpath.basename(gm.mesh)}: "
                          + "; ".join(i.msg for i in rep.errors), gm.file, gm.line_of("mesh"))
    cf = rep.built                  # check converted it against this same stock .rgm (made_from == stock)
    moved =sum(a.raw != b.raw for a, b in zip(mrks.parse(mrks.chunk(template).data), mrks.parse(mrks.chunk(cf).data)))
    verts = sum(len(mm.vertices) for _, _, mm in model_gltf.merged_meshes(cf))
    built[gm.key] = (cf.to_bytes(), gm, f"{verts} vertices, {moved} markers moved")
    return built[gm.key]


def _own_dif(g, ctx, gm, stock, new_dir, cf):
    """Own texture per material diffuse whose PNG differs from the sha1 recorded at open (v4 spec 4.5):
    <g.key>_dif for the gun's own <stem>_dif, <g.key>_<name> for any other (mg42_light's shared tex_ax_mg42_dif,
    lee_enfield's rifle_grenade_launcher_dif - final review Important 2)."""
    stem = ntpath.basename(stock)
    own = "stock"
    for src in dict.fromkeys(t for t in model_gltf.mrgm_diffuse(cf) if t):
        dif = ntpath.basename(src)
        png = os.path.join(os.path.dirname(gm.mesh), dif + ".png")
        if dif not in gm.textures or not os.path.isfile(png) or checks.sha1(png) == gm.textures[dif]:
            continue
        dst = f"{new_dir}\\{g.key}_dif" if dif.lower() == f"{stem}_dif".lower() else f"{new_dir}\\{g.key}_{dif}"
        mats = [m for m, t in model_gltf.material_diffuse(cf).items() if t and t.lower() == src.lower()]
        if not rc.retexture(cf, src, dst, keep_foreign=True):
            raise _err(g, f"{stem}.rgm names no texture {dif}", "model")
        for m in mats:
            rc.rename_material(cf, m, _own_material(g, m))
        ctx.data["common"][dst + ".rgt"] = art._texture(png, ctx.fs.read_group("common", src + ".rgt"), dst + ".rgt")
        own = "own"
    return own


def _own_material(g, name):
    """Same length as the stock name (length-prefixed in the .rgm), own per gun copy: in game 2026-10-08 a copy
    keeping MTRL Shd_AX_MG42 (8 stock models) drew the stock texture, renamed it drew its own."""
    h = hashlib.sha1(f"{g.key}|{name}".encode()).hexdigest()
    return name[:-6] + h[:6] if len(name) > 6 else h[:len(name)]


def _gun(g, ctx, used, built):
    soldier = soldier_of(ctx.project, g.unit)
    if soldier is None or not soldier.parent.copy:
        raise _err(g, f"unit '{g.unit}' is not a new unit of this project with a soldier", "unit")
    try:
        stock = find_gun(ctx.fs, g.copy)
    except LookupError as e:
        raise _err(g, str(e), "copy")
    pair = (g.unit.lower(), stock.lower())
    if pair in used:
        raise _err(g, f"two gun copies of {ntpath.basename(stock)} for {g.unit} ({used[pair]} and {g.key})")
    used[pair] = g.key
    stock_rgo = {grp: ctx.fs.read_group(grp, stock + ".rgo") for grp in ("art_high", "art_low")}
    all_slots = gunmodel.slots(stock_rgo["art_high"])
    changes = {}
    for kind, table in (("sound", g.sounds), ("fx", g.fx)):
        for key, value in table.items():
            try:
                slot = gunmodel.resolve_slot(all_slots, key, kind)
            except ValueError as e:
                raise _err(g, str(e), key)
            if kind == "sound" and (isinstance(value, list) or value.lower().endswith(".wav")):
                changes[slot.key] = _own_wav(g, ctx, slot, value, stock_rgo["art_high"])
            elif kind == "sound":
                if not ctx.fs.has("data", f"sound\\{value}.bsc"):
                    raise _err(g, f"no sound event sound\\{value}", key)
                changes[slot.key] = value
            else:
                own = effects.by_key(ctx.project, value)
                if own is not None:                       # v5: a slot names an own effect copy
                    changes[slot.key] = effects.slot_path(ctx.project, own)
                elif "\\" not in value and not ctx.fs.has("data", f"art\\fx\\{value}.bfx"):
                    names = [e.key for e in ctx.project.effects]
                    raise _err(g, f"no own effect '{value}' ([effect.{value}]) and no stock effect art\\fx\\{value}"
                               + suggest(value, names), key)
                elif not ctx.fs.has("data", f"art\\fx\\{value}.bfx"):
                    raise _err(g, f"no effect art\\fx\\{value}", key)
                else:
                    changes[slot.key] = value
    stem = ntpath.basename(stock)
    new_dir = gun_dir(stock, g.key)
    for grp, data in stock_rgo.items():
        ctx.data[grp][f"{new_dir}\\{g.key}.rgo"] = gunmodel.rewrite(data, changes)
    folder = ntpath.dirname(stock)
    for grp in ("common", "art_high", "art_low"):
        for rel, archive in ctx.fs.names(grp, folder).items():
            name = ntpath.basename(rel)
            low = name.lower()
            if low.endswith(".rgo") or low.endswith(GUN_EXT_SKIP) or not low.startswith(stem.lower()):
                continue
            if g.model and low == f"{stem.lower()}.rgm":
                continue
            ctx.data[grp][f"{new_dir}\\{g.key}{name[len(stem):]}"] = ctx.fs.read(archive, rel)
    model_note = ""
    if g.model:
        data, gm, note = _gunmesh_rgm(g, ctx, stock, built)
        cf = rc.ChunkyFile.parse(data)
        tex = _own_dif(g, ctx, gm, stock, new_dir, cf)
        out = cf.to_bytes()
        for grp in ("art_high", "art_low"):
            ctx.data[grp][f"{new_dir}\\{g.key}.rgm"] = out
        model_note = f", model {gm.key} ({note}, texture {tex})"
    top = _animator_rel(ctx, soldier)
    chain = _gear_chain(ctx, top, stock)
    if not chain:
        raise _err(g, f"{stem} is not in the gear of {soldier.key}", "copy")
    last = chain[-1][1]
    if not last.lower().endswith(f"{stem}\\{stem}".lower()):
        raise _err(g, f"cannot rewrite the gear line {last}")
    gun_entry = last[: len(last) - len(stem) * 2 - 1] + f"{g.key}\\{g.key}"     # ..\stem\stem -> ..\key\key
    top_new = _rewrite_chain(ctx, g, chain, gun_entry)
    if top_new != top:
        paths.resolve(ctx.rgd(soldier).root, ANIMATOR).value = top_new[4:-4]
    ctx.report.append(f"  gun {g.key}: copy of {stem}, {len(changes)} slots{model_note}, soldier {soldier.key} -> {top_new}")


def _own_abp(ctx, rel, g):
    """The own copy of an .abp for owner g (anything with .key: a [gun.*], a soldier anims copy): rel itself if this
    build already made it (own art, an earlier copy in the chain), else <key>_<name> beside the stock one."""
    if rel in ctx.data["common"]:
        return rel
    return ntpath.join(ntpath.dirname(rel), f"{g.key}_{ntpath.basename(rel)}")


def _rewrite_chain(ctx, g, chain, new_gun_entry, err=None):
    """chain: [(abp rel, entry naming the next one)], last entry names the model to swap (a gun, a motion model).
    Copies each .abp (beside its stock one, so relative entries stay valid) and points each at the next copy.
    Returns the top copy's rel. g: any object with .key (names the copies); err(msg) -> the exception raised for a
    list that cannot be rewritten (default: the [gun.*] error of g)."""
    if err is None:
        err = lambda msg: _err(g, msg)       # noqa: E731
    child_new = None
    for rel, entry in reversed(chain):
        text = _abp_bytes(ctx, rel)
        if child_new is None:
            new_entry = new_gun_entry
        else:
            new_entry = ntpath.join(ntpath.dirname(entry), ntpath.basename(child_new))
        own = _own_abp(ctx, rel, g)
        try:
            ctx.data["common"][own] = abp.replace_entry(text, entry, new_entry)
        except ValueError as e:                      # e.g. the gun line twice in one list: a build error, not a crash
            raise err(f"cannot rewrite the gear list {rel}: {e}") from None
        child_new = own
    return child_new


def apply_all(proj, ctx):
    for r in proj.recipes:
        if r.look:
            try:
                _look(r, ctx)
            except RecipeError as e:
                ctx.errors.append(e)
    used, built = {}, {}
    for g in proj.guns:
        try:
            _gun(g, ctx, used, built)
        except RecipeError as e:
            ctx.errors.append(e)
    used_meshes = {g.model.lower() for g in proj.guns if g.model}
    for gm in proj.gunmeshes:
        if gm.key.lower() not in used_meshes:
            ctx.report.append(f"gunmesh {gm.key}: not used by any [gun.*] (not built)")
    if proj.guns:
        ctx.report.append(f"guns: {len(proj.guns)} own gun models")
