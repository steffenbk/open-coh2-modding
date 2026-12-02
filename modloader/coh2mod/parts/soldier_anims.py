"""[unit.<squad>.soldier.anims]: soldier anims edited in Blender, merged into the shared motion .rga files (spec
docs\\superpowers\\specs\\2026-10-21-coh2-soldier-animations-design.md, Build steps 1-5). Runs after guns.apply_all,
so gun copies and their own .abp chains exist.

Order: every scope "all" edit first (merged onto stock, written at the stock rel, and into every gun copy or soldier
model copy of that file the build made), then the scope "unit" edits, each from the build's current version of the
file (the unit's gun or model copy, edited in place; else the "all" version, else stock). Scope "unit" writes an own copy <soldier model name or key>_<stem> and
points the soldier at it through own copies of its .abp chain (proven in game, gate G1 2026-10-21)."""
import json
import ntpath
import os
import types
from dataclasses import dataclass, field

from .. import _deps  # noqa: F401
import relic_chunky as rc
from .. import anim_gltf, open_cmd, paths, rga
from .. import soldier_anims as sa
from ..errors import RecipeError
from . import guns
from .art import main_mesh

RIG_CHANGED = "the animation rig changed since import (soldier model or gear changed): import the animations again"
NEW_NOTE = "new names play only once a blueprint or event names them"
SIZE_NOTE = "+18 MB per edited file in the player zip"
ALL_TAIL = "(replaces the stock file for every soldier)"
SKIP_EXT = (".rgt",)            # textures stay stock (as gun copies)
LOADOUT = "squad_loadout_ext.unit_list[0].type"      # the soldier catalog.scan (and so the import) takes


@dataclass
class _Unit:
    soldier: object             # the nested soldier Recipe
    key: str                    # the squad key (report and error texts)
    scope: str
    prefix: str                 # <soldier model name or soldier key>
    bones: list
    files: list                 # motion files (stock rels) the stock soldier reaches, tree order
    edits: dict = field(default_factory=dict)       # stock rel -> [(anim name, rga.Anim)]

    def err(self, msg):
        return _err(self.soldier, msg)


def _err(s, msg):
    return RecipeError(msg, s.file, s.line_of("anims"))


# ---- step 1-2: read the glTF, check the rig, invert the anims ---------------------------------------------------
def _stock_soldier(ctx, ref):
    """(soldier .rgm rel, animator .abp rel) of the stock source ref: a model path, or a stock squad whose loadout
    soldier's animator names the model (as catalog.scan, which the import used)."""
    s = ref.replace("/", "\\").strip("\\")
    if "\\" in s:
        rel, model, _, _ = open_cmd.resolve(s, ctx.fs, None)
        if model is None:
            raise LookupError(f"'{ref}' is not a soldier model")
        return rel, "art\\" + model.replace("/", "\\") + ".abp"
    squad = ctx.bps.load(ctx.bps.find(s))
    entity = str(paths.resolve(squad.root, LOADOUT).value)
    model = str(paths.resolve(ctx.bps.load(ctx.bps.find(entity)).root, guns.ANIMATOR).value).replace("/", "\\")
    mesh = main_mesh(ctx.fs.read_group("common", f"art\\{model}.abp"))
    return f"art\\{ntpath.dirname(model)}\\{mesh}.rgm", f"art\\{model}.abp"


def _read(s, ctx):
    path = s.anims["file"]
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as f:
            g = json.load(f)
        coh2 = g["scenes"][g.get("scene", 0)].get("extras", {}).get("coh2") or {}
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise _err(s, f"{name}: not a readable glTF ({e})") from None
    mapping = coh2.get("soldier_anims")
    if not isinstance(mapping, dict) or not mapping:
        raise _err(s, f"{name} holds no soldier animations (Export to mod in Blender writes them)")
    for n, v in mapping.items():
        if (not isinstance(v, dict) or not isinstance(v.get("file"), str) or not isinstance(v.get("anim"), str)
                or not isinstance(v.get("bones"), list) or not all(isinstance(b, str) for b in v["bones"])):
            raise _err(s, f"{name}: animation {n} lacks its file, anim or bones (export it again)")
    try:
        rgm, animator = _stock_soldier(ctx, sa.stock_ref(ctx.project, s.parent.key))
        files = sa.unit_files(ctx.fs, animator)
    except (LookupError, ValueError, paths.PathError) as e:
        raise _err(s, f"cannot find the stock soldier of {s.parent.key}: {e}") from None
    canon = {f.lower(): f for f in files}
    picks, seen = [], set()
    for n, v in mapping.items():
        c = canon.get(v["file"].replace("/", "\\").lower())
        if c is None:
            raise _err(s, f"{v['file']}: this soldier does not reach that animation file")
        if (c.lower(), v["anim"].lower()) in seen:
            raise _err(s, f'"{v["anim"]}" from {c} is exported twice')
        seen.add((c.lower(), v["anim"].lower()))
        picks.append((n, c, v["anim"]))
    # the rig depends on the picked files: extras.coh2.rig_files (the import's list, in order) when the glTF has it,
    # else the map's files in first appearance (a pick dropped at import can take a file out of the map)
    rig_files = coh2.get("rig_files")
    if isinstance(rig_files, list) and rig_files and all(isinstance(f, str) for f in rig_files):
        order = [canon.get(f.replace("/", "\\").lower(), f) for f in rig_files]
    else:
        order = list(dict.fromkeys(c for _, c, _ in picks))
    try:
        bones = sa.rig(sa.rig_sources(ctx.fs, sa._read_abp(ctx.fs), rgm, animator, order))
    except (ValueError, KeyError) as e:
        raise _err(s, f"the animation rig: {e}") from None
    if not sa.rig_matches(bones, coh2.get("rig")):
        raise _err(s, RIG_CHANGED)
    try:
        anims = anim_gltf.from_gltf_b(bones, path, {n: v["bones"] for n, v in mapping.items()})
    except ValueError as e:
        raise _err(s, f"{name}: {e}") from None
    by = {a.name: a for a in anims}
    u = _Unit(s, s.parent.key, s.anims["scope"], s.model["name"] if s.model else s.key, bones, files)
    for n, c, real in picks:
        a = by.get(n)
        if a is not None:            # no channel on a listed bone: nothing to build
            u.edits.setdefault(c, []).append((real, rga.Anim(real, a.length, a.channels)))
    return u


# ---- step 3: merge ----------------------------------------------------------------------------------------------
@dataclass
class _Merged:
    high: bytes
    low: bytes
    edited: list
    added: list
    low_missing: list


def _merge(bones, high, low, picks):
    """Merge picks [(anim name, new Anim)] into the high and low .rga bytes. None when nothing changes. An edited
    anim: sa.merge_channels on high; the channels it replaced or added go into the low anim of the same name (its
    other channels stay). A new name is appended to high only."""
    hcf, lcf = rc.ChunkyFile.parse(high), rc.ChunkyFile.parse(low)
    hs, ls = rga.read(hcf), rga.read(lcf)
    hi, lo = {}, {}
    for i, a in enumerate(hs):
        hi.setdefault(a.name.lower(), i)
    for i, a in enumerate(ls):
        lo.setdefault(a.name.lower(), i)
    edited, added, low_missing, low_changed = [], [], [], False
    for name, new in picks:
        i = hi.get(name.lower())
        if i is None:
            hs.append(new)
            hi[name.lower()] = len(hs) - 1
            added.append(name)
            if name.lower() not in lo:
                low_missing.append(name)
            continue
        m = sa.merge_channels(bones, hs[i], new)
        if m is hs[i]:
            continue
        kept = {id(c) for c in hs[i].channels}
        changed = {c.name.lower(): c for c in m.channels if id(c) not in kept}
        hs[i] = m
        edited.append(m.name)
        j = lo.get(name.lower())
        if j is None:
            low_missing.append(m.name)
            continue
        la = ls[j]
        chans = [changed.get(c.name.lower(), c) for c in la.channels]
        have = {c.name.lower() for c in la.channels}
        chans += [c for k, c in changed.items() if k not in have]
        ls[j] = rga.Anim(la.name, m.length, chans, la.info, la.info_version)
        low_changed = True
    if not edited and not added:
        return None
    rga.write(hcf, hs)
    if low_changed:
        rga.write(lcf, ls)
    return _Merged(hcf.to_bytes(), lcf.to_bytes() if low_changed else low, edited, added, low_missing)


# ---- helpers ----------------------------------------------------------------------------------------------------
def _key(ctx, group, rel):
    """This build's key for rel in ctx.data[group] (any case), or None."""
    low = rel.lower()
    return next((k for k in ctx.data[group] if k.lower() == low), None)


def _current(ctx, group, rel):
    k = _key(ctx, group, rel)
    return ctx.data[group][k] if k is not None else ctx.fs.read_group(group, rel)


def _put(ctx, group, rel, data):
    ctx.data[group][_key(ctx, group, rel) or rel] = data


def _copies(ctx, file, unit=None, soldier=None):
    """[(label, copy rel without extension)] of the copies of file this build made: [gun.*] copies (for unit only
    when given) and [...model] copies of the 5 soldiers whose main mesh has its own .rga (parts/art copies
    <mesh>.rga to <name>.rga; for soldier only when given). label: "gun copy <key>" / "model copy <name>"."""
    out = []
    for g in ctx.project.guns:
        if unit is not None and g.unit.lower() != unit.lower():
            continue
        try:
            stock = guns.find_gun(ctx.fs, g.copy)
        except LookupError:
            continue
        rel = f"{guns.gun_dir(stock, g.key)}\\{g.key}"
        if stock.lower() == file.lower() and _key(ctx, "art_high", rel + ".rga") is not None:
            out.append((f"gun copy {g.key}", rel))
    for r in ctx.project.recipes:
        if not r.model or (soldier is not None and r is not soldier):
            continue
        ref = r.model["copy"].replace("/", "\\").strip("\\")
        if ref.lower().startswith("art\\"):
            ref = ref[4:]
        src_dir = "art\\" + ntpath.dirname(ref)
        try:
            mesh = main_mesh(ctx.fs.read_group("common", f"art\\{ref}.abp"))
        except (KeyError, ValueError):
            continue                 # parts/art reported it
        rel = ntpath.join(ntpath.dirname(src_dir), r.model["name"], r.model["name"])
        if f"{src_dir}\\{mesh}".lower() == file.lower() and _key(ctx, "art_high", rel + ".rga") is not None:
            out.append((f"model copy {r.model['name']}", rel))
    return out


def _names(ctx, file):
    """Lower-case anim names of a stock motion file (art_high), read once per build."""
    k = ("soldier_anim_names", file.lower())
    if k not in ctx.cache:
        cf = rc.ChunkyFile.parse(ctx.fs.read_group("art_high", file + ".rga"))
        ctx.cache[k] = {c.name.rstrip(b"\0").decode("latin-1").lower()
                        for c in rga._modl(cf).children if c.tag == b"ANIM"}
    return ctx.cache[k]


def _report(ctx, u, file, res, tail, extra=()):
    parts = [f"soldier anims {u.key}: {ntpath.basename(file)} {len(res.edited)} edited, {len(res.added)} new {tail}"]
    if res.added:
        parts.append(NEW_NOTE)
    for name in res.edited + res.added:
        others = [ntpath.basename(f) for f in u.files if f.lower() != file.lower() and name.lower() in _names(ctx, f)]
        if others:
            parts.append(f'"{name}" is also in {", ".join(others)} on this unit '
                         '(only the copy in the file of the gun the soldier holds plays)')
    parts += [f'art_low has no "{n}": not added there' for n in res.low_missing]
    parts += list(extra)
    ctx.report.append("; ".join(parts))


def _unchanged(ctx, u, file):
    ctx.report.append(f"soldier anims {u.key}: {ntpath.basename(file)} unchanged (stock kept)")


# ---- step 4: write ----------------------------------------------------------------------------------------------
def _all(ctx, u, file, picks):
    res = _merge(u.bones, _current(ctx, "art_high", file + ".rga"), _current(ctx, "art_low", file + ".rga"), picks)
    if res is None:
        return _unchanged(ctx, u, file)
    _put(ctx, "art_high", file + ".rga", res.high)
    _put(ctx, "art_low", file + ".rga", res.low)
    extra = []
    for label, rel in _copies(ctx, file):
        g = _merge(u.bones, _current(ctx, "art_high", rel + ".rga"), _current(ctx, "art_low", rel + ".rga"), picks)
        if g is not None:
            _put(ctx, "art_high", rel + ".rga", g.high)
            _put(ctx, "art_low", rel + ".rga", g.low)
            extra.append(f"also in {label}")
    _report(ctx, u, file, res, ALL_TAIL, extra)


def _unit(ctx, u, file, picks):
    copies = _copies(ctx, file, u.key, u.soldier)
    src = copies[0][1] if copies else file
    res = _merge(u.bones, _current(ctx, "art_high", src + ".rga"), _current(ctx, "art_low", src + ".rga"), picks)
    if res is None:
        return _unchanged(ctx, u, file)
    if copies:                  # the unit's gun / model copy of this file already sits in its .abp chain: edit it
        _put(ctx, "art_high", src + ".rga", res.high)
        _put(ctx, "art_low", src + ".rga", res.low)
        return _report(ctx, u, file, res, f"(own copy {copies[0][0].split()[-1]})")
    stem = ntpath.basename(file)
    new_stem = f"{u.prefix}_{stem}"
    new_dir = guns.gun_dir(file, new_stem)
    soldier = u.soldier
    top = guns._animator_rel(ctx, soldier)
    chain = guns._gear_chain(ctx, top, file)
    if not chain:
        raise u.err(f"{stem} is not in the animation lists of {soldier.key} ({top})")
    last = chain[-1][1]
    if not last.lower().endswith(f"{stem}\\{stem}".lower()):
        raise u.err(f"cannot point the line {last} of {chain[-1][0]} at an own copy")
    for grp in ("common", "art_high", "art_low"):
        for rel, archive in ctx.fs.names(grp, ntpath.dirname(file)).items():
            name = ntpath.basename(rel)
            low = name.lower()
            if not low.startswith(stem.lower()) or low.endswith(SKIP_EXT):
                continue
            data = ctx.fs.read(archive, rel)
            if low == stem.lower() + ".rga" and grp != "common":
                data = res.high if grp == "art_high" else res.low
            ctx.data[grp][f"{new_dir}\\{new_stem}{name[len(stem):]}"] = data
    entry = last[: len(last) - len(stem) * 2 - 1] + f"{new_stem}\\{new_stem}"
    top_new = guns._rewrite_chain(ctx, types.SimpleNamespace(key=u.prefix), chain, entry, err=u.err)
    if top_new != top:
        paths.resolve(ctx.rgd(soldier).root, guns.ANIMATOR).value = top_new[4:-4]
    _report(ctx, u, file, res, f"(own copy {new_stem})", [SIZE_NOTE])


def apply_all(proj, ctx):
    units = []
    for s in proj.recipes:
        if s.parent is None or not s.anims or s.key.lower() not in ctx.made:
            continue                 # a soldier that could not be built has its error already
        try:
            units.append(_read(s, ctx))
        except RecipeError as e:
            ctx.errors.append(e)
    owner = {}
    for u in units:
        if u.scope != "all":
            continue
        for file in list(u.edits):
            other = owner.get(file.lower())
            if other is not None:
                ctx.errors.append(u.err(f"{ntpath.basename(file)} is edited for every soldier by both {other.key} "
                                        f"and {u.key}"))
                del u.edits[file]
            else:
                owner[file.lower()] = u
    for scope, step in (("all", _all), ("unit", _unit)):
        for u in units:
            if u.scope != scope:
                continue
            for file, picks in u.edits.items():
                try:
                    step(ctx, u, file, picks)
                except RecipeError as e:
                    ctx.errors.append(e)
                except (ValueError, KeyError) as e:          # an odd stock file: a build error, not a crash
                    ctx.errors.append(u.err(f"{ntpath.basename(file)}: the game file could not be read for editing "
                                            f"({type(e).__name__} {e})"))
