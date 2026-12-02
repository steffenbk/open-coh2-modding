"""Blueprint copies, in-place changes and field edits."""
import ntpath
import re

from .. import _deps  # noqa: F401
from rgd_parser import DT_INTEGER
from .. import paths, sanity
from ..errors import RecipeError
from ..ids import ACTION_BLOCK
from ..stock import kind_of, suggest

PBGID_HASH = 0x913614F7        # "pbgid"
ACTION_ID_HASH = 0x3251A3EE    # "id" of an action table. The action loader keeps one
                               # action per (type, id) and deletes the old one on a repeat -> a copy
                               # with stock ids frees the stock unit's actions -> crash.

# weapon links (editor v2 spec 6; path measured on 283 catalog entities 2026-10-06)
WEAPON_SLOT = re.compile(r"^combat_ext\.hardpoints\[(\d+)\]\.weapon_table\[(\d+)\]\.weapon$")
ITEM_WEAPON = "slot_item_bag.weapon.weapon"    # a slot item's weapon (item-weapons spec 2; 270 values, all bare)
MAP_BUILDINGS = "attrib\\ebps\\environment\\art_ambient\\buildings\\"   # [building.*] copies (buildings spec 4)
FACTION_EBPS = "attrib\\ebps\\races\\"         # + <race>\buildings\...: 266 unit-built buildings (unit-built spec 2)


def _find(ctx, ref, category):
    """ctx.find, but an [ability.*] picks the abilities blueprint when an ai_ability one has the same name
    (conscript_molotov_cocktail_mp is both, stock 2026-11-03)."""
    hit = ctx.made.get(ref.lower())
    if hit or category != "ability":
        return hit or ctx.find(ref)
    hits = [x for x in ctx.bps.by_name.get(ref.lower(), []) if kind_of(x) == "abilities"]
    return hits[0] if len(hits) == 1 else ctx.find(ref)


def _check_ability(r, rel):
    if r.category == "ability" and kind_of(rel) != "abilities":
        raise RecipeError(f"{ntpath.basename(rel)[:-4]} is a {kind_of(rel)} blueprint, not an ability", r.file,
                          r.line_of("copy") if r.copy else r.line)


def is_faction_building(rel):
    low = rel.lower()
    return low.startswith(FACTION_EBPS) and low.split("\\")[4:5] == ["buildings"]


def _weapon_keys(ctx):
    """Keys of this project's recipes that make a weapon blueprint (what their copy/stock name resolves to,
    following copies of other project keys)."""
    top = {x.key.lower(): x for x in ctx.project.recipes if x.parent is None}   # not nested soldier/vehicle

    def kind(x, seen):
        src = (x.copy or x.stock or x.key).lower()
        if src in top and src != x.key.lower():
            return None if src in seen else kind(top[src], seen | {src})
        try:
            return kind_of(ctx.bps.find(src))
        except LookupError:
            return None                            # the recipe's own error is reported where it is built
    return [x.key for k, x in top.items() if kind(x, {k}) == "weapon"]


def _unknown_weapon(name, ctx):
    """Error text when name is neither a stock weapon nor a [weapon] key of this project, else None."""
    n = name.lower()
    if "/" in n or "\\" in n:                   # path form (hand-written): any stock weapon blueprint path
        try:
            if kind_of(ctx.bps.find(n)) == "weapon":
                return None
        except LookupError:
            pass
    own = _weapon_keys(ctx)
    if ctx.bps.exists("weapon", n) or any(k.lower() == n for k in own):
        return None
    names = [k for k, rels in ctx.bps.by_name.items() if any(kind_of(r) == "weapon" for r in rels)]
    names += own
    return (f"no weapon '{name}' (not a stock weapon, not a [weapon] key in this project)"
            + suggest(name, names))


def new_rel(src_rel, key):
    """attrib\\sbps\\races\\soviet\\soldiers\\conscript_squad\\conscript_squad_mp.rgd + my_squad_mp
    -> attrib\\sbps\\races\\soviet\\soldiers\\my_squad\\my_squad_mp.rgd. A commander stays in its race folder
    (attrib\\commander\\soviet\\<key>.rgd, 2e spec fact C), a commander ability in the copied one's folder, and so does
    a blueprint straight in its kind folder (attrib\\construction_menu\\<key>.rgd, gate G-C 2026-10-26)."""
    if kind_of(src_rel) in ("commander", "commander_ability") or src_rel.count("\\") == 2:
        return ntpath.join(ntpath.dirname(src_rel), key + ".rgd")
    folder = key[:-3] if key.endswith("_mp") else key
    return ntpath.join(ntpath.dirname(ntpath.dirname(src_rel)), folder, key + ".rgd")


def renumber_action_ids(root, first):
    n = 0

    def walk(e):
        nonlocal n
        for c in e.value:
            if isinstance(c.value, list):
                walk(c)
            elif c.hash == ACTION_ID_HASH and c.type == DT_INTEGER:
                c.value = first + n
                n += 1
    walk(root)
    return n


def _link_soldier(r, ctx):
    """Nested soldier/vehicle: copy what the squad's loadout entry names, then point it at the copy."""
    link = f"squad_loadout_ext.unit_list[{r.entry}].type"
    if r.parent.key.lower() not in ctx.made:
        raise RecipeError(f"skipped: its squad {r.parent.key} could not be built (see the error above)",
                          r.file, r.line)
    parent = ctx.rgd(r.parent)
    try:
        slot = paths.resolve(parent.root, link)
    except paths.PathError as e:
        raise RecipeError(f"{r.parent.key}: {e}", r.file, r.line)
    if r.copy is None:
        r.copy = slot.value
    slot.value = r.key
    ctx.report.append(f"{r.parent.key}: {link} -> {r.key}")


def apply(r, ctx):
    if r.parent is not None:
        _link_soldier(r, ctx)
    if r.copy:
        try:
            src = _find(ctx, r.copy, r.category)
        except LookupError as e:
            raise RecipeError(str(e), r.file, r.line_of("copy"))
        kind = kind_of(src)
        _check_ability(r, src)
        if r.category == "page" and kind != "construction_menu":
            raise RecipeError(f"{r.copy} is not a construction page (copy basic, advanced or basic_infantry)",
                              r.file, r.line_of("copy"))
        if r.category == "building":
            if src.lower().startswith(MAP_BUILDINGS):
                if r.build_by:
                    raise RecipeError(f"{r.copy} is a map building: it is placed in WorldBuilder, not built by a unit "
                                      f"(drop build_by, or copy a building under races\\<race>\\buildings)",
                                      r.file, r.line_of("build_by"))
            elif not is_faction_building(src):
                raise RecipeError(f"{r.copy} is not a map building or a unit-built building (copy one of the "
                                  f"buildings under environment\\art_ambient\\buildings or races\\<race>\\buildings)",
                                  r.file, r.line_of("copy"))
        if ctx.bps.exists(kind, r.key):
            raise RecipeError(f"'{r.key}' is already a stock {kind} blueprint; pick a new name "
                              "(or drop copy to change the stock one)", r.file, r.line)
        rgd = ctx.load(src)
        rel = new_rel(src, r.key)
        pbgid = None
        for e in rgd.root.value:
            if e.hash == PBGID_HASH:
                e.value = pbgid = ctx.lock.pbgid(r.key)
        first = ctx.lock.action_base(r.key)
        n = renumber_action_ids(rgd.root, first)
        if n > ACTION_BLOCK:
            raise RecipeError(f"{n} actions; at most {ACTION_BLOCK} per blueprint", r.file, r.line)
        ctx.report.append(f"{r.key}: new {kind} blueprint, copy of {ntpath.basename(src)[:-4]}, "
                          f"pbgid {pbgid}, {n} action ids from {first:#x}")
    else:
        try:
            rel = _find(ctx, r.stock or r.key, r.category)
        except LookupError as e:
            raise RecipeError(f"{e} (a recipe without copy changes the stock blueprint of that name)",
                              r.file, r.line)
        _check_ability(r, rel)
        rgd = ctx.attrib.get(rel) or ctx.load(rel)
        ctx.report.append(f"{r.key}: changes stock {kind_of(rel)} blueprint")
    ctx.attrib[rel] = rgd
    ctx.made[r.key.lower()] = rel
    for path, value in r.set.items():
        if (WEAPON_SLOT.match(path) or path.lower() == ITEM_WEAPON) and isinstance(value, str) and value:
            msg = _unknown_weapon(value, ctx)
            if msg:
                ctx.error(r, f"{path}: {msg}", path)
                continue
        try:
            e = paths.resolve(rgd.root, path)
            old = e.value
            e.value = paths.coerce(e, value, path)
            ctx.report.append(f"  {path}: {old!r} -> {e.value!r}")
        except paths.PathError as err:
            ctx.error(r, str(err), path)
            continue
        bad = sanity.hard(path, value)
        if bad:
            ctx.warn(r, bad)
    for msg in sanity.soft(r.set, lambda p: _value(rgd.root, p)):
        ctx.warn(r, msg)


def _value(root, path):
    try:
        return paths.resolve(root, path).value
    except paths.PathError:
        return None
