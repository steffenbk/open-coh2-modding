"""Requirement trees and research lists (editor expansion spec 11, 3b + 3c).

A requirement is a list entry table whose hash names its type, with a $REF child "requirements\\<type>.lua" and
typed fields. Layouts and defaults measured over 6,441 stock blueprints (probes\\editor_expand\\survey_requires.py,
build\\editor_expand\\survey_requires.txt, 2026-10-27); stock tables keep their fields sorted by hash."""
from .. import _deps  # noqa: F401
from rgd_parser import RgdEntry, DT_FLOAT, DT_INTEGER, DT_BOOL, DT_STRING, DT_TABLE, DT_TABLE_INT
from .. import paths
from ..stock import kind_of

REF = (0x49D60FAE, "$REF")
REASON = (0x843E4137, "reason")
# type -> (list entry hash, [(field hash, name, type, default)]); None default = filled from the recipe
TYPES = {
    "required_player_upgrade": (0x5B88AC87, [(0x65030988, "max_completed", DT_FLOAT, 100.0),
                                             (0x956721AE, "upgrade_name", DT_STRING, None),
                                             (0xC4CC042E, "is_present", DT_BOOL, True),
                                             (0xD063FECA, "min_completed", DT_FLOAT, 1.0)]),
    "required_squad_upgrade": (0x48174D37, [(0x5D87277B, "include_queued", DT_BOOL, False),
                                            (0x956721AE, "upgrade_name", DT_STRING, None),
                                            (0xC4CC042E, "is_present", DT_BOOL, True)]),
    "required_entity_upgrade": (0xD2DE37AD, [(0x5D87277B, "include_queued", DT_BOOL, False),
                                             (0x956721AE, "upgrade_name", DT_STRING, None),
                                             (0xC4CC042E, "is_present", DT_BOOL, True)]),
    # 0x32B06ED6 True in 124 of 134 stock uses, 0xD008E13B False in all 134 (names unknown)
    "required_structure": (0xFF047CE1, [(0x2182799D, "required_structure_count", DT_INTEGER, None),
                                        (0x32B06ED6, None, DT_BOOL, True),
                                        (0x77F45B50, "structure_name", DT_STRING, None),
                                        (0xD008E13B, None, DT_BOOL, False)]),
    "required_race": (0x27093CBD, [(0x07966CDD, "race", DT_STRING, None)]),
    "required_squad_veterancy": (0x3A1D9A27, [(0xC41EBE40, "veterancy_rank", DT_FLOAT, None)]),
    "required_all_in_list": (0x6F9C2E70, [(0xE925FAF8, "requirements", DT_TABLE_INT, None)]),
    "required_any_in_list": (0x9958CD00, [(0xE925FAF8, "requirements", DT_TABLE_INT, None)]),
    "required_not": (0x62E6EC82, [(0xCE05C636, "requirement_table", DT_TABLE_INT, None)]),
}
LEAF_TYPE = {"upgrade": "required_player_upgrade", "squad_upgrade": "required_squad_upgrade",
             "entity_upgrade": "required_entity_upgrade", "building": "required_structure",
             "race": "required_race", "veterancy": "required_squad_veterancy"}
GROUP_TYPE = {"all": "required_all_in_list", "any": "required_any_in_list", "not": "required_not"}
# kind -> (ext hash, ext name, ext $REF or None when every stock blueprint has it, list hash, list name)
HOLDERS = {
    "sbps": (0x0D7E048C, "squad_requirement_ext", "sbpextensions\\squad_requirement_ext.lua",
             0xCE05C636, "requirement_table"),
    "ebps": (0x79443116, "requirement_ext", "ebpextensions\\requirement_ext.lua", 0xCE05C636, "requirement_table"),
    "upgrade": (0xC0050D93, "upgrade_bag", None, 0xE925FAF8, "requirements"),
    "abilities": (None, "ability_bag", None, 0xE925FAF8, "requirements"),
}
# upgrade_bag.owner_type over 1,377 stock upgrades (2026-10-27): player 1,033, self 341, entity_in_squad 3. A player
# requirement counts player upgrades; squad / entity requirements count the unit's own ("self") upgrades.
UPGRADE_EXT, STANDARD_UPGRADES, UPGRADE_ENTRY = "upgrade_ext", 0x6105E97F, (0xB7A6A35E, "upgrade")


def _leaf(h, name, t, v):
    return RgdEntry(hash_val=h, type_id=t, value=v, name=name or f"0x{h:08X}")


def _table(h, name, kids, t=DT_TABLE):
    return RgdEntry(hash_val=h, type_id=t, value=sorted(kids, key=lambda c: c.hash), name=name)


def node(tree, reason):
    """A requirement table for one recipe node (see project._req_node)."""
    kind = tree[0]
    if kind in GROUP_TYPE:
        typ = GROUP_TYPE[kind]
        kids = [node(x, reason) for x in (tree[1] if kind != "not" else [tree[1]])]
    else:
        typ = LEAF_TYPE[kind]
        value, count = tree[1], tree[2]
        fill = {"upgrade_name": value, "structure_name": value, "race": value,
                "required_structure_count": count, "veterancy_rank": float(value) if kind == "veterancy" else None}
    h, fields = TYPES[typ]
    out = [_leaf(*REF, DT_STRING, f"requirements\\{typ}.lua"), _leaf(*REASON, DT_STRING, reason)]
    for fh, fname, ft, default in fields:
        if ft == DT_TABLE_INT:
            out.append(_table(fh, fname, [], DT_TABLE_INT))
            out[-1].value = kids          # list order matters, never sorted
        else:
            out.append(_leaf(fh, fname, ft, default if default is not None else fill[fname]))
    return _table(h, f"0x{h:08X}", out)


def _kid(t, h=None, name=None):
    return next((c for c in t.value if (h is not None and c.hash == h) or
                 (name is not None and (c.name or "").lower() == name)), None)


def holder(rgd, kind, add=True):
    """The list that gates a blueprint (graph.GATES), made when an sbps / ebps has none and add is set."""
    eh, ename, eref, lh, lname = HOLDERS[kind]
    ext = _kid(rgd.root, eh, ename)
    if ext is None:
        if eref is None or not add:
            return None
        ext = _table(eh, ename, [_leaf(*REF, DT_STRING, eref), _table(lh, lname, [], DT_TABLE_INT)])
        rgd.root.value.append(ext)
    lst = _kid(ext, lh, lname)
    if lst is None and add:
        lst = _table(lh, lname, [], DT_TABLE_INT)
        ext.value.append(lst)
    return lst


def _leaves(tree):
    if tree[0] in ("all", "any"):
        for x in tree[1]:
            yield from _leaves(x)
    elif tree[0] == "not":
        yield from _leaves(tree[1])
    else:
        yield tree


def _owner_type(ctx, rel):
    try:
        return paths.resolve((ctx.attrib.get(rel) or ctx.load(rel)).root, "upgrade_bag.owner_type").value
    except paths.PathError:
        return None


def find(ctx, name, kind):
    """Rel of an own key or a stock blueprint of that kind; a bare stock name may also name other kinds
    (t34_85_unlock is an upgrade and a commander_ability)."""
    own = ctx.made.get(name.lower())
    if own:
        return own
    hits = [x for x in ctx.bps.by_name.get(name.lower(), []) if kind_of(x) == kind]
    return hits[0] if len(hits) == 1 else ctx.bps.find(name)


def _check(r, ctx):
    """Errors for names the game will not know; warnings for an upgrade of the wrong owner. True when ok."""
    ok = True
    for leaf in _leaves(r.requires["tree"]):
        k, v = leaf[0], leaf[1]
        if k in ("race", "veterancy"):
            continue
        want = "ebps" if k == "building" else "upgrade"
        try:
            rel = find(ctx, v, want)
        except LookupError as e:
            ctx.error(r, f"requires {k} {v}: {e}", "requires")
            ok = False
            continue
        if kind_of(rel) != want:
            ctx.error(r, f"requires {k} {v}: that is a {kind_of(rel)} blueprint, not {'a building' if want == 'ebps' else 'an upgrade'}",
                      "requires")
            ok = False
            continue
        owner = _owner_type(ctx, rel) if want == "upgrade" else None
        if owner and (owner == "player") != (k == "upgrade"):
            mine = "the player" if owner == "player" else "a unit"
            fix = "upgrade" if owner == "player" else "squad_upgrade"
            ctx.warn(r, f"requires {k} {v}: that upgrade belongs to {mine} (owner {owner}), so this check never "
                        f"sees it (use {fix} = \"{v}\")")
    return ok


def _apply_requires(r, ctx):
    rel = ctx.made[r.key.lower()]
    kind = kind_of(rel)
    if kind not in HOLDERS:
        ctx.error(r, f"requires works on units, buildings, upgrades and abilities, not a {kind} blueprint", "requires")
        return
    if not _check(r, ctx):
        return
    rgd = ctx.attrib[rel]
    had = holder(rgd, kind, add=False) is not None
    lst = holder(rgd, kind)
    if lst is None:
        ctx.error(r, f"{kind} blueprint without {HOLDERS[kind][1]}: requires cannot be written", "requires")
        return
    if not r.requires["keep_stock"]:
        lst.value = []
    tree, reason = r.requires["tree"], r.requires["reason"]
    tops = tree[1] if tree[0] == "all" else [tree]        # the gating list itself is AND
    lst.value.extend(node(t, reason) for t in tops)
    ctx.report.append(f"{r.key}: requires {_text(tree)} ({'hidden' if reason != 'usage' else 'greyed'} until met"
                      f"{'' if had else ', new ' + HOLDERS[kind][1]}{'' if r.requires['keep_stock'] else ', stock requirements dropped'})")


def _text(tree):
    if tree[0] in ("all", "any"):
        return "(" + f" {'and' if tree[0] == 'all' else 'or'} ".join(_text(x) for x in tree[1]) + ")"
    if tree[0] == "not":
        return "not " + _text(tree[1])
    return f"{tree[0]} {tree[1]}" + (f" x{tree[2]}" if tree[0] == "building" and tree[2] != 1 else "")


def _apply_research(r, ctx):
    for b in r.research_at:
        try:
            rel = find(ctx, b, "ebps")
        except LookupError as e:
            ctx.error(r, f"research_at {b}: {e}", "research_at")
            continue
        if kind_of(rel) != "ebps":
            ctx.error(r, f"research_at {b}: that is a {kind_of(rel)} blueprint, not a building", "research_at")
            continue
        rgd = ctx.attrib.get(rel) or ctx.load(rel)
        ext = _kid(rgd.root, name=UPGRADE_EXT)
        lst = _kid(ext, STANDARD_UPGRADES) if ext is not None else None
        if lst is None:
            ctx.error(r, f"research_at {b}: that building has no research list (upgrade_ext.standard_upgrades); "
                         "copy a building that researches something", "research_at")
            continue
        if any(isinstance(c.value, str) and c.value.lower() == r.key.lower() for c in lst.value):
            continue
        lst.value.append(_leaf(*UPGRADE_ENTRY, DT_STRING, r.key))
        ctx.attrib[rel] = rgd
        note = "" if b.lower() in ctx.made else " (stock building: every one in this mod gets the button)"
        ctx.report.append(f"{b}: research {r.key}{note}")
        owner = _owner_type(ctx, ctx.made[r.key.lower()])
        if owner and owner != "player":
            ctx.warn(r, f"research_at {b}: {r.key} belongs to a unit (owner {owner}); stock building research is "
                        "player upgrades (copy one of those)")


def apply_all(recipes, ctx):
    for r in recipes:
        if r.key.lower() not in ctx.made:
            continue
        if r.requires:
            _apply_requires(r, ctx)
        if r.research_at:
            _apply_research(r, ctx)
