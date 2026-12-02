"""[commander.<key>]: copy of a stock commander with its own server item id, slots and text (2e spec 4-5).
[commander_ability.<key>]: copy of a stock commander ability: own text, upgrade, ability, command points (editor
expansion spec 12; layouts: build\\editor_expand\\survey_commanders.txt)."""
import copy as copymod
import ntpath

from .. import _deps  # noqa: F401
from rgd_parser import DT_FLOAT, DT_STRING, DT_TABLE
from .. import paths
from ..stock import kind_of
from . import requires

SERVER_ID_PATH = "0xC687A189.0x07045D76.0xC72B5316"
STEM_PATH = "0xC687A189.0x776902BE"
SLOTS_PATH = "0xC687A189.0x829C471D"
RACE_PATH = "0xC687A189.0x07045D76.0x2CDE9309.race"
ABILITY_SERVER_ID_PATH = "0xA8D17EF3.0x07045D76.0xC72B5316"
ABILITY_RACE_PATH = "0xA8D17EF3.0x07045D76.0x2CDE9309.race"
ABILITY_LINK = {"upgrade": "0xA8D17EF3.upgrade", "ability": "0xA8D17EF3.ability"}
LINK_KIND = {"upgrade": "upgrade", "ability": "abilities"}
COPY_KIND = {"commander_ability": "commander_ability", "upgrade": "upgrade", "ability": "abilities"}
# required_resource in a gating list (166 stock commander upgrades, 2026-11-01): the command-point step
RESOURCE_ENTRY, RESOURCE_TABLE, COMMAND = 0x619ABF28, 0xA02560BF, 0x7EFC4031
RESOURCE_FIELDS = ((0x0985BB4D, None), (0x30D314CC, "popcap"), (0x477F46C8, "action"), (0x6394C6BC, "fuel"),
                   (COMMAND, "command"), (0x9F8EFA37, None), (0xC1A4CE60, "munition"), (0xCBDEC7F1, "manpower"))


def resolve_copies(proj, ctx):
    """A bare commander name names 2 blueprints (commander + thq_store twin), a commander ability's usually also an
    upgrade: point copy at the blueprint of the recipe's kind."""
    for r in proj.recipes:
        if not r.copy or "\\" in r.copy or "/" in r.copy:
            continue
        hits = ctx.bps.by_name.get(r.copy.lower(), [])
        if r.commander:
            hits = [h for h in hits if kind_of(h) == "commander"]
            if len(hits) == 1:
                r.copy = hits[0][:-4]
            else:
                ctx.error(r, f"'{r.copy}' is not a stock commander", "copy")
        elif r.category in COPY_KIND:
            same = [h for h in hits if kind_of(h) == COPY_KIND[r.category]]
            if len(same) == 1:
                r.copy = same[0][:-4]
            elif r.category == "commander_ability":
                ctx.error(r, f"'{r.copy}' is not a stock commander ability", "copy")


def _is_resource(e):
    ref = requires._kid(e, *requires.REF[:1])
    return ref is not None and isinstance(ref.value, str) and ref.value.lower().endswith("required_resource.lua")


def _command_entries(rgd, kind):
    lst = requires.holder(rgd, kind, add=False)
    return [e for e in (lst.value if lst is not None else []) if isinstance(e.value, list) and _is_resource(e)
            and requires._kid(e, RESOURCE_TABLE) is not None]


def command_points(rgd, kind):
    """The command-point step of an upgrade or ability blueprint, None when it has none."""
    vals = [requires._kid(requires._kid(e, RESOURCE_TABLE), COMMAND) for e in _command_entries(rgd, kind)]
    vals = [c.value for c in vals if c is not None]
    return max(vals) if vals else None


def _resource_node(n):
    table = [requires._leaf(*requires.REF, DT_STRING, "tables\\resource_table.lua")]
    for h, name in RESOURCE_FIELDS:
        table.append(requires._leaf(h, name, DT_FLOAT, float(n) if h == COMMAND else 0.0))
    return requires._table(RESOURCE_ENTRY, f"0x{RESOURCE_ENTRY:08X}",
                           [requires._leaf(*requires.REF, DT_STRING, "requirements\\required_resource.lua"),
                            requires._leaf(*requires.REASON, DT_STRING, "usage"),
                            requires._table(RESOURCE_TABLE, f"0x{RESOURCE_TABLE:08X}", table, DT_TABLE)])


def _set_points(r, ctx, rgd, kind, add):
    """Write r.command_points; the visible text ("5 Command Points") follows. False when there is nothing to change."""
    n = r.command_points
    entries = _command_entries(rgd, kind)
    if not entries:
        if not add:
            return False
        requires.holder(rgd, kind).value.insert(0, _resource_node(n))
        return True
    tables = [requires._kid(e, RESOURCE_TABLE) for e in entries]
    hits = [e for e, t in zip(entries, tables) if requires._kid(t, COMMAND) is not None and requires._kid(t, COMMAND).value]
    for e in hits or entries[:1]:
        requires._kid(requires._kid(e, RESOURCE_TABLE), COMMAND).value = float(n)
        ui = requires._kid(e, name="ui_name")
        if ui is not None:
            tid = ctx.lock.text_id(f"{r.key.lower()}:command_points")
            ctx.ucs[tid] = "1 Command Point" if n == 1 else f"{n} Command Points"
            ui.value = tid
    return True


def _names_upgrade(e, old):
    """Requirement leaves under e (a gating list) whose upgrade_name is old."""
    for c in e.value:
        if isinstance(c.value, list):
            yield from _names_upgrade(c, old)
        elif (c.name or "").lower() == "upgrade_name" and isinstance(c.value, str) and c.value.lower() == old:
            yield c


def _bare(v):
    b = ntpath.basename(str(v or "").replace("/", "\\")).lower()
    return b[:-4] if b.endswith((".rgd", ".lua")) else b


def _link_rel(r, ctx, field, name):
    """Rel of the upgrade / ability a recipe names, None after an error."""
    want = LINK_KIND[field]
    a = "an upgrade" if field == "upgrade" else "an ability"
    hits = ctx.bps.by_name.get(name.lower(), [])
    if name.lower() not in ctx.made and hits and not any(kind_of(h) == want for h in hits):
        ctx.error(r, f"{field} {name}: that is a {kind_of(hits[0])} blueprint, not {a}", field)
        return None
    try:
        rel = requires.find(ctx, name, want)
    except LookupError as e:
        ctx.error(r, f"{field} {name}: {e}", field)
        return None
    if kind_of(rel) != want:
        ctx.error(r, f"{field} {name}: that is a {kind_of(rel)} blueprint, not {a}", field)
        return None
    return rel


def _nothing_checks(ctx, name, rel):
    """True when an own upgrade has no actions and no blueprint of this mod names it (so buying it does nothing)."""
    if any(".actions" in p.lower() for p, _ in paths.leaves(ctx.attrib[rel].root)):
        return False
    for other, rgd in ctx.attrib.items():
        if other == rel or kind_of(other) in ("commander", "commander_ability"):
            continue
        if any(isinstance(e.value, str) and _bare(e.value) == name for _, e in paths.leaves(rgd.root)):
            return False
    return True


def _apply_ability(r, ctx, stock_ids):
    rgd = ctx.rgd(r)
    try:
        paths.resolve(rgd.root, ABILITY_SERVER_ID_PATH).value = ctx.lock.server_item(r.key.lower(), taken=stock_ids)
    except paths.PathError:
        ctx.error(r, f"{r.copy} has no server item id", "copy")
        return
    now = {f: _bare(paths.resolve(rgd.root, p).value) for f, p in ABILITY_LINK.items()}
    old_up = now["upgrade"]
    rels = {}
    for f, name in r.links.items():
        rels[f] = _link_rel(r, ctx, f, name) if name else None
        if name and rels[f] is None:
            return
        paths.resolve(rgd.root, ABILITY_LINK[f]).value = name
        now[f] = name.lower()
    for f, name in now.items():
        if name and f not in rels:
            rels[f] = _link_rel(r, ctx, f, name)
            if rels[f] is None:
                return
    if now["upgrade"] != old_up and old_up and rels.get("ability"):
        ab = rels["ability"]
        own = ctx.made.get(now["ability"]) == ab
        lst = requires.holder(ctx.attrib[ab] if own else ctx.bps.load(ab), "abilities", add=False)
        leaves = [x for e in (lst.value if lst is not None else []) for x in _names_upgrade(e, old_up)]
        if own:
            for x in leaves:
                x.value = r.links["upgrade"]
            if leaves:
                ctx.report.append(f"  {now['ability']}: checks {r.links['upgrade']} instead of {old_up}")
        elif leaves:
            ctx.warn(r, f"game ability {now['ability']} still checks upgrade {old_up}, so {r.links['upgrade']} does not "
                        "unlock it (use an own copy of the ability)")
    if r.command_points is not None:
        if not rels.get("upgrade"):
            ctx.error(r, "command_points needs an upgrade: this ability has none", "command_points")
            return
        for f, kind in LINK_KIND.items():
            rel = rels.get(f)
            if not rel:
                continue
            target = ctx.attrib.get(rel) or ctx.load(rel)
            if _set_points(r, ctx, target, kind, add=f == "upgrade"):
                ctx.attrib[rel] = target
                note = "" if ctx.made.get(now[f]) == rel else " (game blueprint: every commander with it in this mod)"
                ctx.report.append(f"  {now[f]}: command points {r.command_points}{note}")
    up = now["upgrade"]
    if up and not now["ability"] and ctx.made.get(up) == rels.get("upgrade") and _nothing_checks(ctx, up, rels["upgrade"]):
        ctx.warn(r, f"nothing checks upgrade {up}: buying this ability does nothing yet (make a unit's requires name it)")
    ctx.report.append(f"commander ability {r.key}: copy of {_bare(r.copy)}, upgrade {up or '-'}, ability {now['ability'] or '-'}")


def _bad_slot(s, ctx):
    own = ctx.made.get(s.lower())
    return not (own and kind_of(own) == "commander_ability") and not any(
        kind_of(h) == "commander_ability" for h in ctx.bps.by_name.get(s.lower(), []))


def _slot_race(s, ctx):
    rel = ctx.made.get(s.lower())
    if rel and kind_of(rel) == "commander_ability":
        rgd = ctx.attrib[rel]
    else:
        rgd = ctx.bps.load(next(h for h in ctx.bps.by_name[s.lower()] if kind_of(h) == "commander_ability"))
    try:
        return paths.resolve(rgd.root, ABILITY_RACE_PATH).value
    except paths.PathError:
        return ""


def apply_all(proj, ctx):
    stock_ids = None
    for r in proj.recipes:
        if (r.commander or r.category == "commander_ability") and r.key.lower() in ctx.made:
            if stock_ids is None:
                stock_ids = _stock_ids(ctx)
            if not r.commander:
                _apply_ability(r, ctx, stock_ids)
    for r in proj.recipes:
        if not r.commander or r.key.lower() not in ctx.made:
            continue
        src = ctx.bps.find(r.copy)
        rgd = ctx.rgd(r)
        try:
            copy_of = paths.resolve(rgd.root, SERVER_ID_PATH).value
        except paths.PathError:
            ctx.error(r, f"{r.copy} has no server item id", "copy")
            continue
        sid = ctx.lock.server_item(r.key.lower(), taken=stock_ids)
        paths.resolve(rgd.root, SERVER_ID_PATH).value = sid
        paths.resolve(rgd.root, STEM_PATH).value = r.key
        slots = paths.resolve(rgd.root, SLOTS_PATH)
        if r.slots is not None:
            bad = [s for s in r.slots if _bad_slot(s, ctx)]
            if bad:
                ctx.error(r, f"slots: {', '.join(bad)} is not a commander ability", "slots")
                continue
            if not slots.value:
                ctx.error(r, f"{r.copy} has no slot list to copy", "slots")
                continue
            tpl = slots.value[0]
            new = []
            for s in r.slots:
                e = copymod.copy(tpl)            # RgdEntry has no parent link: a leaf copy is independent
                e.value = s
                new.append(e)
            slots.value = new
            try:
                race = paths.resolve(rgd.root, RACE_PATH).value
            except paths.PathError:
                race = ""
            for s in r.slots:
                other = _slot_race(s, ctx)
                if race and other and other != race:
                    ctx.warn(r, f"slots: {s} is a {other} ability on a {race} commander")
        ctx.server_items.append({"id": sid, "name": r.key, "copy_of": copy_of})
        ctx.report.append(f"commander {r.key}: id {sid}, copy of {ntpath.basename(src)[:-4]}, "
                          f"{len(slots.value)} slots")


def _stock_ids(ctx):
    """Every stock commander's server id (the server list is not part of the game files; mods must also avoid
    the list's other ids - server_items.apply refuses a clash at play time)."""
    ids = set()
    for rels in ctx.bps.by_name.values():
        for h in rels:
            if kind_of(h) == "commander":
                try:
                    ids.add(paths.resolve(ctx.bps.load(h).root, SERVER_ID_PATH).value)
                except paths.PathError:
                    pass
    return ids
