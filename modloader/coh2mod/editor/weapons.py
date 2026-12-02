"""A unit's weapon slots and its own weapon copies (editor v2 spec sections 4-5). Reads only; no HTTP, no writes."""
import re

from .. import paths
from ..errors import RecipeError
from ..parts.items import SPAWN_ITEM, UPGRADE_ITEM, UPGRADE_SLOT, gives
from ..parts.stats import ITEM_WEAPON, WEAPON_SLOT


def slots(root):
    """[(slot path, stock weapon)] in file order; empty weapon values are not slots."""
    return [(p, str(e.value)) for p, e in paths.leaves(root) if WEAPON_SLOT.match(p) and e.value]


def label(path):
    h, t = WEAPON_SLOT.match(path).groups()
    return f"hardpoint {h}" + (f" table {t}" if t != "0" else "")


def copy_key(unit_key, stock_weapon):
    """<unit>_<stock weapon>, lower case; characters a recipe key cannot hold (19 stock slot values have a space
    or '&', e.g. 'shock troops_ppsh-41_sub_machine_gun_mp') become '_'."""
    return re.sub(r"[^a-z0-9_-]", "_", f"{unit_key}_{stock_weapon}".lower())


def item_key(unit_key, item):
    """Own slot item copy. '_item' keeps it apart from an upgrade of the same name (grenadier_mg42_lmg_mp is both)."""
    return copy_key(unit_key, item + "_item")


def upgrade_key(unit_key, upgrade):
    return copy_key(unit_key, upgrade + "_upgrade")


def item_label(source, items):
    what = f"item {items[0]}" if len(items) == 1 else f"items {', '.join(items)}"
    return f"at spawn ({what})" if source["upgrade"] is None else f"upgrade {source['upgrade']} ({what})"


def item_weapon(root):
    try:
        v = paths.resolve(root, ITEM_WEAPON).value
    except paths.PathError:
        return None
    return str(v) if v else None


AMBIGUOUS = object()                                       # load(): 2+ stock blueprints of that kind have the name
_KIND = {"slot_item": "slot item", "upgrade": "upgrade"}


def item_sources(squad_root, load, extra=None):
    """Weapons squad_root hands out through slot items, at spawn or through its own upgrades (item-weapons spec 3).
    load(kind, name) -> stock root, None, or AMBIGUOUS (an error naming the leaf, review M3); kind 'slot_item' /
    'upgrade' (names clash across kinds). extra: {squad leaf: stock upgrade} the recipe links there by hand (M2),
    listed after the stock sources.
    [{"path": squad leaf, "upgrade": name or None, "items": {item: weapon}, "refs": {leaf: item}}] in file order.
    Spawn refs are squad leaves, upgrade refs leaves of the upgrade; both include requirement leaves."""
    def get(kind, name, where):
        r = load(kind, name)
        if r is AMBIGUOUS:
            raise RecipeError(f"{where} names '{name}', but more than one stock {_KIND[kind]} has that name; "
                              "the editor cannot tell which one the game uses")
        return r

    def weapon(item, where):
        r = get("slot_item", item, where)
        return item_weapon(r) if r is not None else None

    leaves = [(p, str(e.value)) for p, e in paths.leaves(squad_root) if e.value]
    out, spawn = [], {}
    for p, v in leaves + list((extra or {}).items()):
        if SPAWN_ITEM.match(p) and gives(p) and v.lower() not in spawn:
            w = weapon(v, p)
            if w:
                spawn[v.lower()] = s = {"path": p, "upgrade": None, "items": {v: w}, "refs": {}}
                out.append(s)
        elif UPGRADE_SLOT.match(p):
            u = get("upgrade", v, p)
            if u is None:
                continue
            uls = [(q, str(f.value)) for q, f in paths.leaves(u) if UPGRADE_ITEM.match(q) and f.value]
            items = {}
            for q, i in uls:
                if gives(q) and i not in items:
                    w = weapon(i, f"{v} {q}")
                    if w:
                        items[i] = w
            if items:
                low = {i.lower(): i for i in items}
                out.append({"path": p, "upgrade": v, "items": items,
                            "refs": {q: low[i.lower()] for q, i in uls if i.lower() in low}})
    for p, v in leaves:
        s = spawn.get(v.lower()) if SPAWN_ITEM.match(p) else None
        if s is not None:
            s["refs"][p] = next(iter(s["items"]))
    return out


def item_rows(sources, links, own):
    """One row per (source, stock weapon) with the unit's chain state (spec 4). links: {squad leaf: value the
    squad recipe sets}; own: {lower key: {"key", "category", "source" (lower bare stock name it copies), "set"}}
    for the project's top-level recipes. An item/upgrade copy counts as own only with the right category and source;
    a weapon copy is any own key (v2 rule)."""
    def mine(v, category, stock):
        o = own.get(str(v).lower())
        return o if o and o["category"] == category and o["source"] == stock.lower() else None

    links, out = _low(links), []                               # set paths match in any case, as in the build (M4)
    for s in sources:
        by_w = {}
        for i, w in s["items"].items():
            by_w.setdefault(w.lower(), (w, []))[1].append(i)
        for w, items in by_w.values():
            row = {"weapon": w, "label": item_label(s, items), "path": s["path"], "upgrade": s["upgrade"],
                   "items": items, "refs": {q: i for q, i in s["refs"].items() if i in items},
                   "upgrade_copy": None, "item_copies": {i: None for i in items}, "copy": None, "linked": None}
            out.append(row)
            at = links
            if s["upgrade"] is not None:
                v = links.get(s["path"].lower())
                if v is None or str(v).lower() == s["upgrade"].lower():
                    continue                                   # stock upgrade: its items are stock
                u = mine(v, "upgrade", s["upgrade"])
                if u is None:
                    row["linked"] = str(v)
                    continue
                row["upgrade_copy"], at = u["key"], _low(u["set"])
            for q, i in row["refs"].items():
                v = at.get(q.lower())
                if v is None or str(v).lower() == i.lower():
                    continue
                c = mine(v, "slot_item", i)
                if c is None:
                    row["linked"] = str(v)
                    break
                row["item_copies"][i] = c["key"]
                wv = _low(c["set"]).get(ITEM_WEAPON.lower())
                if wv is None or str(wv).lower() == w.lower():
                    continue
                o = own.get(str(wv).lower())
                if o is None:
                    row["linked"] = str(wv)
                    break
                if row["copy"] is not None and row["copy"].lower() != o["key"].lower():
                    row["linked"] = f"{row['copy']}, {o['key']}"
                    break
                row["copy"] = o["key"]
    return out


def _low(d):
    return {str(k).lower(): v for k, v in d.items()}


def groups(stock_slots, links, own_keys, rows=()):
    """One row per stock weapon: hardpoint slots in file order, then item rows. links: {slot path: value the recipe
    sets}; own_keys: lower-case recipe keys of the project. copy = the one own copy every link agrees on;
    linked = any other link, or the list when links name different own copies (read-only, v2 rule)."""
    out, links = {}, _low(links)

    def group(w):
        return out.setdefault(w.lower(), {"weapon": w, "slots": [], "labels": [], "items": [], "copy": None,
                                          "linked": None, "_copies": []})
    for path, w in stock_slots:
        g = group(w)
        g["slots"].append(path)
        g["labels"].append(label(path))
        v = links.get(path.lower())
        if v is not None and str(v).lower() != w.lower():
            if str(v).lower() in own_keys:
                g["_copies"].append(str(v))
            else:
                g["linked"] = str(v)
    for r in rows:
        g = group(r["weapon"])
        g["items"].append(r)
        g["labels"].append(r["label"])
        if r["linked"] is not None:
            g["linked"] = r["linked"]
        elif r["copy"] is not None:
            g["_copies"].append(r["copy"])
    for g in out.values():
        cs = list({c.lower(): c for c in g.pop("_copies")}.values())
        if len(cs) == 1:
            g["copy"] = cs[0]
        elif len(cs) > 1 and g["linked"] is None:
            g["linked"] = ", ".join(cs)
    return list(out.values())
