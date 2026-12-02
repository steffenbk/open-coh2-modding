"""Sound events, effects and gun slots for the editor's browser (v3 spec 3, 4). Reading takes minutes (~22,900
events), so it is cached per game build like the catalog."""
import json
import ntpath
import os
import re

from . import _deps  # noqa: F401
from . import config, gunmodel, paths, soundevent
from .stock import GROUP_ARCHIVES, Blueprints, game_build, write_cache

VERSION = 1


def cache_path(game_dir, cache_dir=None):
    return os.path.join(cache_dir or config.HOME, f"soundfx-{game_build(game_dir)}-v{VERSION}.json")


_VISIBLE = re.compile(rb"[a-z0-9_]+_visible")


def _weapon_vis(bps):
    out = {}
    for name, rels in bps.by_name.items():
        rel = next((r for r in rels if r.lower().startswith("attrib\\weapon\\")), None)   # by_name: name -> [rels]
        if rel is None:
            continue
        try:
            v = paths.resolve(bps.load(rel).root, "weapon_bag.anim_table.visibility_name").value
        except paths.PathError:
            continue
        if v:
            out[name] = str(v)
    return out


def _build(fs):
    high = {low for a in GROUP_ARCHIVES["sound_high"] for low in fs.index(a)}
    is_wave = lambda t: f"sound\\wav\\{t}.smf".lower() in high   # noqa: E731
    events, effects, seen = [], [], set()
    for a in reversed(GROUP_ARCHIVES["data"]):       # a later archive wins in the game
        for low, (rel, _) in fs.index(a).items():
            if low in seen:
                continue
            if low.startswith("sound\\") and low.endswith(".bsc"):
                seen.add(low)
                events.append({"path": rel[6:-4], "waves": len(soundevent.waves(fs.read(a, rel), is_wave))})
            elif low.startswith("art\\fx\\") and low.endswith(".bfx"):
                seen.add(low)
                effects.append({"path": rel[7:-4]})
    guns, used, gun_vis = {}, {}, {}
    for a in reversed(GROUP_ARCHIVES["art_high"]):
        for low, (rel, _) in fs.index(a).items():
            if not (low.endswith(".rgo") and "\\weapons\\" in low) or low[:-4] in guns:
                continue
            slots = [{"key": s.key, "kind": s.kind, "path": s.path, "marker": s.marker}
                     for s in gunmodel.slots(fs.read(a, rel))]
            data = fs.read(a, rel)
            guns[low[:-4]] = {"path": rel[:-4], "slots": slots}
            gun_vis[low[:-4]] = sorted({m.decode() for m in _VISIBLE.findall(data)})
            for s in slots:
                used.setdefault(s["path"].lower(), []).append(ntpath.basename(rel)[:-4])
    events.sort(key=lambda e: e["path"].lower())
    effects.sort(key=lambda e: e["path"].lower())
    return {"events": events, "effects": effects, "guns": guns,
            "used_by": {k: sorted(set(v)) for k, v in used.items()},
            "gun_vis": gun_vis, "weapon_vis": _weapon_vis(Blueprints(fs))}


def load(fs, game_dir, cache_dir=None):
    p = cache_path(game_dir, cache_dir)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    idx = _build(fs)
    write_cache(p, idx)
    return idx


def search(rows, q, folder="", limit=200):
    words = [w for w in q.lower().split() if w]
    f = folder.lower().replace("/", "\\").strip("\\")
    out = []
    for r in rows:
        low = r["path"].lower()
        if f and not low.startswith(f + "\\") and low != f:
            continue
        if all(w in low for w in words):
            out.append(r)
            if len(out) >= limit:
                break
    return out
