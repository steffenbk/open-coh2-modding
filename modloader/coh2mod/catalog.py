"""coh2mod catalog: stock squads a modder can start from, with in-game name, faction, kind, model
and build-menu place (spec section 2). Reading takes ~30 s (474 squads, 2026-10-04), so the result
is cached per game build in the config folder."""
import collections
import json
import ntpath
import os

from . import _deps  # noqa: F401
from . import config, paths
from .parts import build_menu, ui
from .parts.art import main_mesh
from .stock import Blueprints, StockFS, game_build, write_cache

UCS = os.path.join("CoH2", "Locale", "English", "RelicCoH2.English.ucs")
KINDS = {"soldiers": "soldier", "vehicles": "vehicle", "team_weapons": "team weapon"}
COSTS = ("manpower", "fuel", "munition")
VERSION = 2          # bump when the row layout or values change (old caches are then ignored); 2 = free_slots are cells


def stock_texts(game_dir):
    """{text id: text} from the English .ucs (UTF-16, 'id<TAB>text' lines)."""
    with open(os.path.join(game_dir, UCS), encoding="utf-16") as f:
        return dict(line.split("\t", 1) for line in f.read().splitlines() if "\t" in line)


def cache_path(game_dir, cache_dir=None):
    return os.path.join(cache_dir or config.HOME, f"catalog-{game_build(game_dir)}-v{VERSION}.json")


def by_squad(rows):
    return {r["squad"].lower(): r for r in rows}


def _value(rgd, path):
    try:
        return paths.resolve(rgd.root, path).value
    except paths.PathError:
        return None


def build_menus(bps):
    """({squad: [(building, slot)]}, {building: used slots}) from every stock building's menu."""
    squads, used = collections.defaultdict(list), {}
    for rels in bps.by_name.values():
        for rel in rels:
            low = rel.lower()
            if not low.startswith("attrib\\ebps\\races\\") or "\\buildings\\" not in low:
                continue
            menu = build_menu.menu(bps.load(rel))
            name = ntpath.basename(low)[:-4]
            used[name] = {slot for slot, _ in menu}
            for slot, squad in menu:
                squads[squad.lower()].append((name, slot))
    return squads, used


def scan(game_dir, fs=None):
    """(rows, Counter of skip reasons). Every sbps is either a row or one skip reason."""
    fs = fs or StockFS(game_dir)
    bps = Blueprints(fs)
    texts = stock_texts(game_dir)
    menus, used = build_menus(bps)
    rows, skipped = [], collections.Counter()
    sbps = sorted(r for rs in bps.by_name.values() for r in rs if r.lower().split("\\")[1] == "sbps")
    for rel in sbps:
        rgd = bps.load(rel)
        entity = _value(rgd, "squad_loadout_ext.unit_list[0].type")
        if not entity:
            skipped["no loadout"] += 1
            continue
        try:
            erg = bps.load(bps.find(entity))
        except LookupError:
            skipped["entity not found"] += 1
            continue
        model = _value(erg, "entity_blueprint_ext.animator")
        if not model:
            skipped["no model"] += 1
            continue
        try:
            mesh = main_mesh(fs.read_group("common", f"art\\{model}.abp"))
        except KeyError:
            skipped["no .abp"] += 1
            continue
        except ValueError:
            skipped["several main meshes"] += 1
            continue
        rgm = f"art\\{ntpath.dirname(model)}\\{mesh}.rgm"
        if not fs.has("art_high", rgm):
            skipped["no .rgm"] += 1
            continue
        parts = rel.split("\\")
        squad = ntpath.basename(rel)[:-4]
        leaf = ui.find_leaf(ui.ui_table(rgd, "sbps"), "screen_name")
        cost = {c: float(v) for c in COSTS
                if (v := _value(erg, f"cost_ext.time_cost.cost.{c}")) not in (None, 0, 0.0)}
        entries = menus.get(squad.lower(), [])
        building = next((b for b, _ in entries if b.endswith("_mp")), entries[0][0] if entries else None)
        rows.append({
            "squad": squad, "name": texts.get(str(leaf.value), "") if leaf is not None else "",
            "faction": parts[3].lower() if len(parts) > 4 else "",
            "kind": KINDS.get(parts[4].lower(), "other") if len(parts) > 5 else "other",
            "entity": entity, "model": model, "mesh": mesh, "rgm": rgm, "cost": cost,
            "building": building,
            "free_slots": [s for s in build_menu.CELLS if s not in used.get(building, set())] if building else []})
    return rows, skipped


MAP_BUILDINGS = "attrib\\ebps\\environment\\art_ambient\\buildings\\"
BUILDINGS_VERSION = 1


def buildings_cache_path(game_dir, cache_dir=None):
    return os.path.join(cache_dir or config.HOME, f"buildings-{game_build(game_dir)}-v{BUILDINGS_VERSION}.json")


def scan_buildings(game_dir, fs=None):
    """(rows, Counter of skip reasons) for the map buildings a modder can reshape (buildings spec 6.4). Their
    blueprints name the model folder directly (no .abp). Every map-building ebps is a row or one skip reason."""
    fs = fs or StockFS(game_dir)
    bps = Blueprints(fs)
    rows, skipped = [], collections.Counter()
    rels = sorted(r for rs in bps.by_name.values() for r in rs if r.lower().startswith(MAP_BUILDINGS))
    for rel in rels:
        model = _value(bps.load(rel), "entity_blueprint_ext.animator")
        if not model:
            skipped["no model"] += 1
            continue
        rgm = f"art\\{model}.rgm"
        if not fs.has("art_high", rgm):
            skipped["no .rgm"] += 1
            continue
        rows.append({"building": ntpath.basename(rel)[:-4], "set": rel.split("\\")[5].lower(),
                     "model": model, "rgm": rgm, "ebps": rel})
    return rows, skipped


def load_buildings(game_dir, cache_dir=None, refresh=False, fs=None):
    path = buildings_cache_path(game_dir, cache_dir)
    if not refresh and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                rows = json.load(f)["rows"]
            if isinstance(rows, list):
                return rows
        except (OSError, ValueError, KeyError, TypeError):
            pass
    rows, skipped = scan_buildings(game_dir, fs)
    write_cache(path, {"game_build": game_build(game_dir), "skipped": dict(skipped), "rows": rows})
    return rows


CONSTRUCTION_VERSION = 1


def construction_cache_path(game_dir, cache_dir=None):
    return os.path.join(cache_dir or config.HOME, f"construction-{game_build(game_dir)}-v{CONSTRUCTION_VERSION}.json")


def scan_construction(game_dir, fs=None):
    """{"builders": [...], "buildings": [...]} for unit-built buildings (unit-built buildings spec 6): every stock
    squad with a construction menu (name, faction, menus with their (ebps, cell) buttons) and every faction building
    that some menu names (name, faction, hitpoints, cost, build time)."""
    from .parts import construction
    from .parts.stats import is_faction_building
    fs = fs or StockFS(game_dir)
    bps = Blueprints(fs)
    texts = stock_texts(game_dir)

    def text(rgd, kind):
        leaf = ui.find_leaf(ui.ui_table(rgd, kind), "screen_name")
        return texts.get(str(leaf.value), "") if leaf is not None else ""

    builders, named = [], set()
    for rel in sorted(r for rs in bps.by_name.values() for r in rs if r.lower().split("\\")[1] == "sbps"):
        rgd = bps.load(rel)
        ms = construction.menus(rgd)
        if not ms:
            continue
        parts = rel.split("\\")
        builders.append({"squad": ntpath.basename(rel)[:-4], "name": text(rgd, "sbps"),
                         "faction": parts[3].lower() if len(parts) > 4 else "",
                         "menus": [{"name": n, "buttons": [[e, c] for e, c in b]} for n, b in ms]})
        named.update(e.lower() for _, b in ms for e, _ in b if e)
    buildings = []
    for n in sorted(named):
        rels = [r for r in bps.by_name.get(n, []) if is_faction_building(r)]
        if len(rels) != 1:
            continue
        rgd = bps.load(rels[0])
        buildings.append({"building": ntpath.basename(rels[0])[:-4], "name": text(rgd, "ebps"),
                          "faction": rels[0].split("\\")[3].lower(), "ebps": rels[0],
                          "hitpoints": _value(rgd, "health_ext.hitpoints"),
                          "cost": {c: float(v) for c in COSTS
                                   if (v := _value(rgd, f"cost_ext.time_cost.cost.{c}")) not in (None, 0, 0.0)},
                          "time": _value(rgd, "cost_ext.time_cost.time_seconds")})
    return {"builders": builders, "buildings": buildings}


def load_construction(game_dir, cache_dir=None, refresh=False, fs=None):
    path = construction_cache_path(game_dir, cache_dir)
    if not refresh and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data.get("builders"), list) and isinstance(data.get("buildings"), list):
                return data
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    data = scan_construction(game_dir, fs)
    write_cache(path, dict(data, game_build=game_build(game_dir)))
    return data


def load(game_dir, cache_dir=None, refresh=False, fs=None, progress=None):
    path = cache_path(game_dir, cache_dir)
    if not refresh and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                rows = json.load(f)["rows"]
            if isinstance(rows, list):
                return rows
        except (OSError, ValueError, KeyError, TypeError):
            pass                  # unreadable or half-written cache: read the game again
    if progress:
        progress("reading the stock squads (about 30 s, once per game version)")
    rows, skipped = scan(game_dir, fs)
    write_cache(path, {"game_build": game_build(game_dir), "skipped": dict(skipped), "rows": rows})
    return rows
