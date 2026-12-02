"""Unit ability lists (editor expansion spec 16.2): [ability.*] give_to / on and [unit.*] drop_abilities.

A squad lists its abilities by name in squad_ability_ext.abilities, its soldier / vehicle in ability_ext.abilities;
every entry is a string leaf 0x4168EAAA "ability" (conscript_squad_mp, conscript_soldier_mp, t_34_76_mp, 2026-11-03).
97 of 474 stock squads have no squad_ability_ext (probes\\editor_expand\\survey_ability_faction.txt). An ability's
folder does not tell its faction (117 of 1,068 stock squad list entries cross factions, same survey), so there is no
faction warning here; the editor's picker filters by faction."""
from .. import _deps  # noqa: F401
from rgd_parser import DT_STRING
from ..stock import kind_of
from .requires import find, _kid, _leaf

LISTS = {"squad": ("squad_ability_ext", 0x35EF6EC4), "soldier": ("ability_ext", 0x35EF6EC4)}
ENTRY = (0x4168EAAA, "ability")


def _list(rgd, on):
    ext_name, lh = LISTS[on]
    ext = _kid(rgd.root, name=ext_name)
    return _kid(ext, lh) if ext is not None else None


def _names(lst):
    return [str(c.value).lower() for c in lst.value if isinstance(c.value, str)]


def _own_children(recipes, ctx, squad_key):
    """Rels of the squad's own soldier / vehicle copies ([unit.<squad>.soldier] / .vehicle)."""
    return [ctx.made[c.key.lower()] for c in recipes
            if c.parent is not None and c.parent.key.lower() == squad_key and c.key.lower() in ctx.made]


def _own(recipes, key):
    """True when key is a [unit.*] of this mod with copy (a new blueprint), not a change of a stock one."""
    return any(r.parent is None and r.key.lower() == key and r.copy for r in recipes)


def _give(r, recipes, ctx):
    where = "soldier / vehicle" if r.on == "soldier" else "squad"
    for u in r.give_to:
        try:
            rel = find(ctx, u, "sbps")
        except LookupError as e:
            ctx.error(r, f"give_to {u}: {e}", "give_to")
            continue
        if kind_of(rel) != "sbps":
            ctx.error(r, f"give_to {u}: that is a {kind_of(rel)} blueprint, not a squad (name the [unit.*] key)",
                      "give_to")
            continue
        own = _own(recipes, u.lower())
        if r.on == "soldier":
            if not own:
                ctx.error(r, f"give_to {u}: on = \"soldier\" needs a unit of this mod with its own soldier / vehicle "
                             "copy; a stock unit's soldier is shared by the game (use on = \"squad\")", "on")
                continue
            targets = _own_children(recipes, ctx, u.lower())
            if not targets:
                ctx.error(r, f"give_to {u}: on = \"soldier\" needs [unit.{u}.soldier] (or .vehicle) with key = ... so "
                             "the soldier is this unit's own copy", "on")
                continue
        else:
            targets = [rel]
        for t in targets:
            rgd = ctx.attrib.get(t) or ctx.load(t)
            lst = _list(rgd, r.on)
            if lst is None:
                ext = LISTS[r.on][0]
                whose = "that squad" if kind_of(t) == "sbps" else "its soldier / vehicle"
                ctx.error(r, f"give_to {u}: {whose} has no ability list ({ext}.abilities); copy a unit that has abilities "
                             "(e.g. conscript_squad_mp)", "give_to")
                continue
            if r.key.lower() in _names(lst):
                continue
            lst.value.append(_leaf(*ENTRY, DT_STRING, r.key))
            ctx.attrib[t] = rgd
            ctx.report.append(f"{u}: {where} ability {r.key}")
        if not own:
            ctx.warn(r, f"give_to {u}: a stock unit, so every {u} in this mod gets {r.key}")


def _drop(r, recipes, ctx):
    key = r.key.lower()
    if not _own(recipes, key):
        ctx.error(r, "drop_abilities works on a unit of this mod (with copy); changing a stock unit's list would "
                     "change it for every one", "drop_abilities")
        return
    rels = [ctx.made[key]] + _own_children(recipes, ctx, key)
    for name in r.drop_abilities:
        hit = False
        for rel in rels:
            rgd = ctx.attrib[rel]
            lst = _list(rgd, "squad" if kind_of(rel) == "sbps" else "soldier")
            if lst is None:
                continue
            keep = [c for c in lst.value if not (isinstance(c.value, str) and c.value.lower() == name.lower())]
            if len(keep) != len(lst.value):
                lst.value = keep
                hit = True
        if hit:
            ctx.report.append(f"{r.key}: ability {name} dropped")
        else:
            ctx.error(r, f"drop_abilities {name}: not in the squad's ability list nor its own soldier / vehicle "
                         "copy's (a stock soldier's list cannot be changed per unit: add [unit."
                         f"{r.key}.soldier] with key = ...)", "drop_abilities")


def apply_all(recipes, ctx):
    """Drops first (on the copies as made), then gives: a name both dropped and given ends up in the list."""
    for r in recipes:
        if r.drop_abilities and r.key.lower() in ctx.made:
            _drop(r, recipes, ctx)
    for r in recipes:
        if r.give_to and r.key.lower() in ctx.made:
            _give(r, recipes, ctx)
