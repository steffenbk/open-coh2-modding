"""Stock soldier guns a modder can start from (v4 spec 3): reached from a catalog soldier's gear, not under
art\\armies\\common\\, skinned merged mesh, and the round trip (open -> glTF -> .rgm) is identical/same-data.
Reading takes a minute or two (one round trip per gun), so it is cached per game build like the catalog."""
import json
import ntpath
import os
import tempfile

from . import _deps  # noqa: F401
from . import abp, catalog, config, model_gltf, paths, roundtrip, soundfx_index
from .stock import GROUP_ARCHIVES, Blueprints, game_build
import relic_chunky as rc

VERSION = 2          # 2: team-weapon models dropped (v4 final run)
SHARED = "art\\armies\\common\\"
LOADOUT = "squad_loadout_ext.unit_list[0].type"      # same as editor.api.LOADOUT (not imported: no editor import)


def cache_path(game_dir, cache_dir=None):
    return os.path.join(cache_dir or config.HOME, f"guns-{game_build(game_dir)}-v{VERSION}.json")


def _find_kind(bps, name, kind):
    """Same rule as probes\\probe_gunfx.py find_kind: a bare name several blueprint kinds share picks this kind."""
    hits = [r for r in bps.by_name.get(name.lower(), []) if r.lower().split("\\")[1] == kind]
    return hits[0] if len(hits) == 1 else bps.find(name)


def _loadout(bps, squad):
    """Same rule as probes\\probe_gunfx.py loadout: bare name of the squad's first soldier."""
    ent = ntpath.basename(str(paths.resolve(bps.load(_find_kind(bps, squad, "sbps")).root, LOADOUT).value)
                          .replace("/", "\\"))
    return ent[:-4] if ent.lower().endswith((".lua", ".rgd")) else ent


def _gear_guns(fs, game_dir, cache_dir):
    """Lower-case gun paths reached from any catalog soldier's gear: the same set as probes\\probe_gunmesh.py
    gear_guns (86 on build 4.0.24336.0)."""
    bps = Blueprints(fs)
    read = lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None   # noqa: E731
    out = set()
    for r in catalog.load(game_dir, cache_dir, fs=fs):
        if r.get("kind") != "soldier":
            continue
        try:
            ent = bps.load(_find_kind(bps, _loadout(bps, r["squad"]), "ebps"))
            anim = "art\\" + str(paths.resolve(ent.root, "entity_blueprint_ext.animator").value).replace("/", "\\") + ".abp"
            guns = abp.guns_in(read, anim, lambda p: fs.has("art_high", p + ".rgo"))
        except (KeyError, LookupError, paths.PathError):
            continue                                  # same skips as probe_gunfx (no animator .abp)
        out |= {g.lower() for g in guns}
    return out


def _build(fs, game_dir, cache_dir):
    gear = _gear_guns(fs, game_dir, cache_dir)
    # a gun that is also a squad's own model is a team weapon (hmg_maxim, hmg_dshk38, granatwerfer_34 on
    # 4.0.24336.0, build\gunmesh\guns_vs_squads.md): out of v4 scope (spec 1)
    squad_models = {r["rgm"].lower() for r in catalog.load(game_dir, cache_dir, fs=fs) if r.get("rgm")}
    idx = soundfx_index.load(fs, game_dir, cache_dir)
    rows = []
    latest = {}
    for a in GROUP_ARCHIVES["art_high"]:
        for low, (rel, _) in fs.index(a).items():
            latest[low] = (rel, a)
    with tempfile.TemporaryDirectory(prefix="coh2_guns_") as tmp:
        for gun in sorted(gear):
            if gun.startswith(SHARED) or gun + ".rgm" not in latest or gun + ".rgm" in squad_models:
                continue
            rel, a = latest[gun + ".rgm"]
            cf = rc.ChunkyFile.parse(fs.read(a, rel))
            if model_gltf.model_kind(rel, cf) != ("gun", "locked"):
                continue
            if roundtrip.check_one(fs, a, rel, tmp)["result"] not in ("identical", "same-data"):
                continue
            vis = set(idx["gun_vis"].get(gun, []))
            rows.append({"name": ntpath.basename(rel)[:-4], "rgm": rel,
                         "used_by": sorted(w for w, v in idx["weapon_vis"].items() if v.lower() in vis),
                         "verts": sum(len(mm.vertices) for _, _, mm in model_gltf.merged_meshes(cf))})
    return sorted(rows, key=lambda r: r["name"].lower())


def load(fs, game_dir, cache_dir=None, refresh=False):
    p = cache_path(game_dir, cache_dir)
    if os.path.isfile(p) and not refresh:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    rows = _build(fs, game_dir, cache_dir)
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rows, f)
    os.replace(p + ".tmp", p)
    return rows
