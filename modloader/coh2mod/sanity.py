"""Value sense checks for stat fields (UX audit #9): the editor refuses a save that breaks a hard rule, the build and
Check mod warn about hand-edited ones.

Rules come from a stock control (2026-10-25, every sbps / ebps / weapon blueprint): no stock value is negative on the
NOT_NEGATIVE fields and no squad has fewer than 1 man (hard rules). Stock has 4 invulnerable bridges with 0 hitpoints
and 7 weapons with a min above its max (reload, cooldown, frequency), so those are only warnings; accuracy goes above
1 in 1163 weapons, so it has no rule."""
import re

NOT_NEGATIVE = re.compile(r"(cost\.(manpower|fuel|munition|popcap|command)|time_seconds|speed_max|damage\.(min|max)"
                          r"|range\.(min|max)|duration\.(min|max)|penetration\.(near|mid|far)|hitpoints)$")
MEN = re.compile(r"unit_list\[\d+\]\.num$")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def hard(path, v):
    """Why a value can never be right (str), else None."""
    low = path.lower()
    if not _num(v):
        return None
    if NOT_NEGATIVE.search(low) and v < 0:
        return f"{path}: {v:g} is below 0 (the game never uses a negative value here)"
    if MEN.search(low) and v < 1:
        return f"{path}: {v:g} men - a squad needs at least 1"
    return None


def soft(values, current):
    """Warnings for min above max: values = {path: value} the mod sets, current(path) = the value the field will have
    (own or stock), None when unknown. Only pairs where the mod sets one side."""
    out, seen = [], set()
    for path, v in values.items():
        low = path.lower()
        if not _num(v) or not low.endswith((".min", ".max")) or low[:-4] in seen:
            continue
        stem = path[:-4]
        lo = values.get(stem + ".min", current(stem + ".min"))
        hi = values.get(stem + ".max", current(stem + ".max"))
        if _num(lo) and _num(hi) and lo > hi:
            seen.add(low[:-4])
            out.append(f"{stem}: min {lo:g} is above max {hi:g} (the game picks a value between them; check the two)")
    if any(p.lower().endswith("hitpoints") and _num(v) and v == 0 for p, v in values.items()):
        out.append("hitpoints 0: only invulnerable map objects use that in the game")
    return out
