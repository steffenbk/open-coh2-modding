"""Add squads to a building's build menu (spawner_ext)."""
from .. import _deps  # noqa: F401
from rgd_parser import RgdEntry
from ..stock import kind_of

SPAWN_ITEMS_HASH = 0xFD9A8BD0    # spawner_ext list of build-menu entries
UI_POSITION_HASH = 0xB72D3D3B    # build-menu grid cell of an entry
CELLS = tuple(r * 10 + c for r in (1, 2, 3) for c in (1, 2, 3, 4))   # row*10+column, 3 x 4 (gate G-A 2026-10-25)
OLD_SLOTS = range(11)            # values 0-10 built before gate G-A: the game shows them at no proven cell


def _items(rgd):
    spawner = rgd.root.get("spawner_ext")
    if spawner is None:
        return None
    return next((c for c in spawner.value if c.hash == SPAWN_ITEMS_HASH), None)


def _field(entry, name=None, h=None):
    return next((f for f in entry.value if (h is not None and f.hash == h) or (name and f.name == name)), None)


def menu(rgd):
    items = _items(rgd)
    return [(_field(i, h=UI_POSITION_HASH).value, _field(i, "squad").value) for i in items.value] if items else []


def _clone(e):
    new = RgdEntry(hash_val=e.hash, type_id=e.type, value=e.value, name=e.name, ref=e.ref)
    if isinstance(e.value, list):
        new.value = [_clone(c) for c in e.value]
    return new


def apply_all(recipes, ctx):
    for r in recipes:
        if not r.build_at or r.key.lower() not in ctx.made:
            continue
        if kind_of(ctx.made[r.key.lower()]) != "sbps":
            ctx.error(r, "build_at works on squads (sbps) only", "build_at")
            continue
        building, slot = r.build_at["building"], r.build_at["slot"]
        try:
            brel = ctx.find(building)
        except LookupError as e:
            ctx.error(r, str(e), "build_at")
            continue
        brgd = ctx.attrib.get(brel) or ctx.load(brel)
        items = _items(brgd)
        if items is None or not items.value:
            ctx.error(r, f"{building} has no build menu (spawner_ext)", "build_at")
            continue
        used = dict(menu(brgd))
        free = [s for s in CELLS if s not in used]
        if slot not in CELLS and slot not in OLD_SLOTS:
            ctx.error(r, f"slot {slot} is not a build-menu cell (row*10+column: 11-14, 21-24, 31-34); "
                         f"free: {free}", "build_at")
            continue
        if slot in used:
            ctx.error(r, f"slot {slot} of {building} is taken by {used[slot]}; free: {free}", "build_at")
            continue
        if slot in OLD_SLOTS:
            ctx.warn(r, f"build_at slot {slot} is an old value with no known place in the game's build menu; "
                        f"use a cell (row*10+column), free on {building}: {free}")
        elif slot == 34:
            ctx.warn(r, f"build_at cell 34 can sit under the rally flag button (seen on hq_mp); free: {free}")
        template = next((i for i in items.value if _field(i, "spawn_at_map_entry_point") is not None
                         and not _field(i, "spawn_at_map_entry_point").value), items.value[0])
        entry = _clone(template)
        _field(entry, "squad").value = r.key
        _field(entry, h=UI_POSITION_HASH).value = slot
        items.value.append(entry)
        ctx.attrib[brel] = brgd
        ctx.report.append(f"{building}: build menu slot {slot} -> {r.key}")
