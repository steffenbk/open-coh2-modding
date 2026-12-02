"""Field rows of one stock blueprint for the editor page (spec section 4): path, type, stock value, own value,
help text and limits (Relic templates, optional), friendly label for the common fields."""
import math

from .. import _deps  # noqa: F401
from rgd_parser import TYPE_NAMES
from .. import paths
from ..errors import RecipeError

# Paths checked in the game dump 2026-10-05 (conscript_soldier_mp, conscript_squad_mp, t_34_76_mp).
COMMON = [
    ("squad_loadout_ext.unit_list[0].num", "Men per squad"),
    ("cost_ext.time_cost.cost.manpower", "Manpower (per soldier/vehicle)"),
    ("cost_ext.time_cost.cost.fuel", "Fuel (per soldier/vehicle)"),
    ("cost_ext.time_cost.cost.munition", "Munition (per soldier/vehicle)"),
    ("cost_ext.time_cost.cost.popcap", "Popcap (per soldier/vehicle)"),
    ("cost_ext.time_cost.time_seconds", "Build time, seconds (per soldier/vehicle)"),
    ("health_ext.hitpoints", "Hitpoints"),
    ("moving_ext.speed_max", "Top speed"),
]

# Map building fields (buildings plan task 8; paths from the multisub_3x3x2_01 ebps, 2026-10-22).
BUILDING_COMMON = [
    ("health_ext.hitpoints", "Hitpoints"),
    ("hold_ext.num_squad_slots", "Squads held"),
    ("hold_ext.num_slots", "Soldiers held"),
]
BUILT_COMMON = [            # a unit-built building (unit-built buildings spec 6)
    ("health_ext.hitpoints", "Hitpoints"),
    ("cost_ext.time_cost.cost.manpower", "Manpower"),
    ("cost_ext.time_cost.cost.munition", "Munition"),
    ("cost_ext.time_cost.cost.fuel", "Fuel"),
    ("cost_ext.time_cost.time_seconds", "Build time, seconds"),
]

# Weapon fields (paths from the dumps of mosin_nagant_rifle_conscript_mp and t34_76mm_mp, 2026-10-06). Near/far
# values are hash-only, so they get no label (spec 2).
WEAPON_COMMON = [
    ("weapon_bag.damage.min", "Damage min"),
    ("weapon_bag.damage.max", "Damage max"),
    ("weapon_bag.range.max", "Range max"),
    ("weapon_bag.accuracy.mid", "Accuracy (mid range)"),
    ("weapon_bag.penetration.mid", "Penetration (mid range)"),
    ("weapon_bag.cooldown.duration.min", "Cooldown min"),
    ("weapon_bag.cooldown.duration.max", "Cooldown max"),
    ("weapon_bag.reload.duration.min", "Reload min"),
    ("weapon_bag.reload.duration.max", "Reload max"),
]
# Relic template of a whole weapon blueprint: its first dump part (weapon_bag) is a child of templates\weapon.xml
# (spec section 10, measured 2026-10-06).
WEAPON_TEMPLATE = "weapon"


def refs_of(leaves):
    """{table path: $REF value} from paths.leaves output."""
    return {p[:-len(".$REF")]: e.value for p, e in leaves if p.endswith(".$REF")}


def blueprint_fields(root, schema=None, common=COMMON, template=None):
    """template: Relic root template of the whole blueprint (WEAPON_TEMPLATE for weapons), else None."""
    leaves = paths.leaves(root)
    refs = refs_of(leaves)
    labels = dict(common)
    rows = []
    for p, e in leaves:
        info = (schema.field(p, refs, template) if schema else None) or {}
        rows.append({"path": p, "type": TYPE_NAMES.get(e.type, str(e.type)), "stock": e.value, "own": None,
                     "help": info.get("description", ""), "min": info.get("min"), "max": info.get("max"),
                     "common": labels.get(p), "readonly": p.endswith("$REF")})
    order = {p: i for i, (p, _) in enumerate(common)}
    rows.sort(key=lambda r: order.get(r["path"], len(order)))      # common first, in list order; rest file order
    return rows


def merge_own(rows, own):
    low = {k.lower(): v for k, v in (own or {}).items()}
    return [dict(r, own=low.get(r["path"].lower())) for r in rows]


def parse_value(row, text):
    """Text typed in the page -> value of the field's type, inside the Relic limits when known."""
    if row["readonly"]:
        raise RecipeError(f"{row['path']} cannot be changed here")
    t, s = row["type"], str(text).strip()
    try:
        if t == "bool":
            if s.lower() not in ("true", "false"):
                raise ValueError
            return s.lower() == "true"
        if t == "float":
            v = float(s)
            if not math.isfinite(v):
                raise ValueError
        elif t == "int":
            v = int(s, 0)
        else:
            return str(text)
    except ValueError:
        raise RecipeError(f"{row['path']}: '{text}' is not a {t}") from None
    if row["min"] is not None and v < row["min"]:
        raise RecipeError(f"{row['path']}: must be at least {row['min']:g}")
    if row["max"] is not None and v > row["max"]:
        raise RecipeError(f"{row['path']}: must be at most {row['max']:g}")
    return v
