"""Slot item and upgrade copies (item-weapons spec 5). Leaf forms measured in build\\items\\probe_item_weapons.md
(spawn 5 forms / 98 leaves, upgrade 12 forms / 343 leaves, 2026-10-08)."""
import ntpath
import re

from .. import paths
from ..stock import kind_of

SPAWN_ITEM = re.compile(r"^squad_action_apply_ext\.actions\[\d+\](?:\.\w+\[\d+\])*\.slot_item$", re.I)
UPGRADE_SLOT = re.compile(r"^squad_upgrade_ext\.upgrades\[\d+\]$", re.I)
UPGRADE_ITEM = re.compile(r"^upgrade_bag\.(?:actions|requirements)\[\d+\](?:\.\w+\[\d+\])*\.slot_item$", re.I)
# an upgrade naming another upgrade by name, e.g. grenadier_veteran_squad_leader_mp requirements[3] (review I1)
UPGRADE_NAME = re.compile(r"^upgrade_bag\..*\.upgrade_name$", re.I)


def gives(path):
    """An action leaf hands the item out; a leaf under a requirement only checks for it."""
    return "requirement" not in path.lower()


def _bare(ref):
    return ntpath.basename(str(ref).replace("/", "\\")).lower()


def apply_all(proj, ctx):
    """Report what each upgrade copy hands out; warn when an upgrade of the same squad (stock, or this mod's copy as
    built) checks for a stock item or names a stock upgrade this mod replaced by a copy (spec 5: that rule still sees
    the stock one)."""
    tops = {r.key.lower(): r for r in proj.recipes if r.parent is None and r.key.lower() in ctx.made}
    kind = {k: kind_of(ctx.made[k]) for k in tops}
    copied = {k: _bare(r.copy) for k, r in tops.items() if kind[k] == "slot_item" and r.copy}   # key -> stock item
    copied_ups = {k: _bare(r.copy) for k, r in tops.items() if kind[k] == "upgrade" and r.copy}
    for k, r in tops.items():
        if kind[k] == "upgrade":
            got = sorted({str(v) for p, v in r.set.items() if UPGRADE_ITEM.match(p) and str(v).lower() in copied})
            if got:
                ctx.report.append(f"{r.key}: hands out {', '.join(got)}")
    for k, r in tops.items():
        if kind[k] != "sbps":
            continue
        leaves = [(p, str(e.value)) for p, e in paths.leaves(ctx.rgd(r).root) if e.value]
        ups = [v for p, v in leaves if UPGRADE_SLOT.match(p)]
        replaced = {copied[v.lower()]: v for p, v in leaves if SPAWN_ITEM.match(p) and v.lower() in copied}
        for u in ups:
            if kind.get(u.lower()) == "upgrade":
                replaced.update({copied[str(v).lower()]: str(v) for p, v in tops[u.lower()].set.items()
                                 if UPGRADE_ITEM.match(p) and str(v).lower() in copied})
        replaced_ups = {copied_ups[u.lower()]: u for u in ups if u.lower() in copied_ups}   # stock upgrade -> copy
        if not replaced and not replaced_ups:
            continue
        for u in ups:
            if u.lower() in tops:
                if kind.get(u.lower()) != "upgrade":
                    continue
                # own copy as built: its own leaves name copy keys now, a stock name left over is the other source's
                root, what = ctx.rgd(tops[u.lower()]).root, f"upgrade copy {u}"
            else:
                hits = [h for h in ctx.bps.by_name.get(u.lower(), []) if kind_of(h) == "upgrade"]
                if len(hits) != 1:
                    continue
                root, what = ctx.bps.load(hits[0]).root, f"stock upgrade {u}"
            leaves = [(p, e.value, _bare(e.value)) for p, e in paths.leaves(root)]
            for p, val, v in leaves:                       # item warnings first, then upgrade names
                if UPGRADE_ITEM.match(p) and not gives(p) and v in replaced:
                    ctx.report.append(f"warning: {r.key}: {what} checks for {val} ({p}), "
                                      f"not for this mod's copy {replaced[v]}")
            for p, val, v in leaves:
                if UPGRADE_NAME.match(p) and v in replaced_ups:
                    ctx.report.append(f"warning: {r.key}: {what} names upgrade {val} ({p}), "
                                      f"not this mod's copy {replaced_ups[v]}")
