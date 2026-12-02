"""Compare view of the Mod Editor (editor expansion spec 14): units side by side with what the game data says about their
cost, survival, weapons, veterancy, criticals and AI files, and everything this mod changes against the game. Read-only:
the unit page edits veterancy, criticals and AI (editor\topics.py). Fields as read 2026-11-02 (probes\\editor_expand\\survey_phase7.py); values shown as stored,
no made-up sums such as damage per second."""
import re

from ..errors import RecipeError
from . import routes

MAX_UNITS = 4
MAX_WEAPONS = 8
COST = "cost_ext.time_cost."
MEN = "squad_loadout_ext.unit_list[0].num"
AI = "squad_combat_behaviour_ext."
SUPPRESSION = AI + "suppression."
# (section, [(row id, label, unit, part, path)]); part "squad" or "body" (the soldier / vehicle, or the building itself)
SECTIONS = [
    ("Squad and cost", [
        ("men", "Men per squad", "", "squad", MEN),
        ("mp", "Manpower per soldier / vehicle", "MP", "body", COST + "cost.manpower"),
        ("fu", "Fuel per soldier / vehicle", "FU", "body", COST + "cost.fuel"),
        ("mu", "Munitions per soldier / vehicle", "MU", "body", COST + "cost.munition"),
        ("pop", "Popcap per soldier / vehicle", "pop", "body", COST + "cost.popcap"),
        ("time", "Build time", "s", "body", COST + "time_seconds"),
    ]),
    ("Survival", [
        ("hp", "Hitpoints", "HP", "body", "health_ext.hitpoints"),
        ("armor", "Armour", "", "body", "health_ext.armor"),
        ("rear", "Takes rear damage", "", "body", "health_ext.rear_damage_enabled"),
        ("regen", "Regeneration", "", "body", "health_ext.regeneration"),
        ("repair", "Can be repaired", "", "body", "health_ext.can_repair"),
    ]),
    ("Movement and sight", [
        ("speed", "Top speed", "m/s", "body", "moving_ext.speed_max"),
        ("accel", "Acceleration", "", "body", "moving_ext.acceleration"),
        ("turn", "Rotation rate", "", "body", "moving_ext.rotation_rate"),
        ("sight", "Sight radius", "m", "body", "sight_ext.sight_package.outer_radius"),
    ]),
    ("AI and behaviour", [
        ("ai", "Squad AI plan", "", "squad", AI + "squad_ai_file"),
        ("reaction", "Reaction plan", "", "squad", AI + "squad_ai_reaction_file"),
        ("retaliation", "Retaliation plan", "", "squad", AI + "squad_ai_retaliation_file"),
        ("pinned", "Pinned plan", "", "squad", AI + "squad_ai_pinned_file"),
        ("delay", "Reaction delay", "s", "squad", AI + "reaction_delay_seconds"),
        ("stance", "Default stance", "", "squad", "squad_combat_stance_ext.default_stance_name"),
        ("can_supp", "Can be suppressed", "", "squad", SUPPRESSION + "can_be_suppressed"),
        ("supp", "Suppressed from", "", "squad", SUPPRESSION + "suppressed_activate_threshold"),
        ("pin", "Pinned from", "", "squad", SUPPRESSION + "pin_down_activate_threshold"),
        ("recover", "Suppression recovery rate", "", "squad", SUPPRESSION + "recover_rate"),
    ]),
]
WEAPON_ROWS = [
    ("dmg_min", "Damage min", "", "weapon_bag.damage.min"),
    ("dmg_max", "Damage max", "", "weapon_bag.damage.max"),
    ("range", "Max range", "m", "weapon_bag.range.max"),
    ("acc", "Accuracy (mid range)", "", "weapon_bag.accuracy.mid"),
    ("pen", "Penetration (mid range)", "", "weapon_bag.penetration.mid"),
    ("cool_min", "Cooldown min", "s", "weapon_bag.cooldown.duration.min"),
    ("cool_max", "Cooldown max", "s", "weapon_bag.cooldown.duration.max"),
    ("reload_min", "Reload min", "s", "weapon_bag.reload.duration.min"),
    ("reload_max", "Reload max", "s", "weapon_bag.reload.duration.max"),
]
_VET = "squad_veterancy_ext.0xDC7AA21E"
_RANK = re.compile(re.escape(_VET) + r"\[(\d+)\]\.0x3B625A4C\.veterancy_rank_info\[(\d+)\]\.(.+)")
_RACE = re.compile(re.escape(_VET) + r"\[(\d+)\]\.0xA10CEDB8")         # race the table is for, "" = any (inference: same
#                                                                        hash holds aef, german, ... in squad_ui_ext)
_MOD_REF = re.compile(r"(.*\.modifiers\[\d+\])\.\$REF")
_ACT_REF = re.compile(r"(squad_actions|0xC4DDB307)\[\d+\](\.\w+\[\d+\])*\.\$REF")
_BAND = re.compile(r"health_ext\.criticals\[(\d+)\]\.0xEE60F868")
_CRIT = re.compile(r"health_ext\.criticals\[(\d+)\]\.0x7E94553A\[(\d+)\]\.(critical|weight)")
PLAIN_ACTIONS = {"apply_modifiers_action", "change_target_action"}     # shown through their modifiers


def _tidy(v):
    return round(v, 4) if isinstance(v, float) else v


def _bare_ref(v):
    b = str(v).replace("/", "\\").split("\\")[-1]
    return b[:-4] if b.lower().endswith(".lua") else b


def _values(part):
    """{path: [saved value, stock value]}."""
    return {f["path"]: [_tidy(f["stock"] if f["own"] is None else f["own"]), _tidy(f["stock"])]
            for f in (part or {}).get("fields", [])}


def vet_table(vals, faction):
    """(index of the veterancy table the faction uses, number of tables), (None, 0) when the squad has none."""
    races = {int(m.group(1)): vals[p][0] for p in vals for m in [_RACE.fullmatch(p)] if m}
    tables = sorted({int(m.group(1)) for p in vals for m in [_RANK.fullmatch(p)] if m})
    if not tables:
        return None, 0
    table = next((t for t in tables if races.get(t) == faction), None)
    if table is None:
        table = next((t for t in tables if not races.get(t)), tables[0])
    return table, len(tables)


def _veterancy(vals, faction):
    table, n = vet_table(vals, faction)
    if table is None:
        return None
    ranks = {}
    for p, v in vals.items():
        m = _RANK.fullmatch(p)
        if not m or int(m.group(1)) != table:
            continue
        rank = ranks.setdefault(int(m.group(2)), {"xp": None, "effects": [], "actions": []})
        rest = m.group(3)
        if rest == "experience_value":
            rank["xp"] = v
        mod = _MOD_REF.fullmatch(p)
        if mod:
            base = mod.group(1)
            rank["effects"].append({"what": _bare_ref(v[0]), "value": vals.get(base + ".value"),
                                    "usage": (vals.get(base + ".usage_type") or [""])[0],
                                    "target": (vals.get(base + ".target_type_name") or [""])[0]})
        elif _ACT_REF.fullmatch(rest) and _bare_ref(v[0]) not in PLAIN_ACTIONS:
            rank["actions"].append(_bare_ref(v[0]))
    return {"tables": n, "ranks": [ranks[i] for i in sorted(ranks)]}


def _criticals(vals):
    bands = {}
    for p, v in vals.items():
        m = _BAND.fullmatch(p)
        if m:
            bands.setdefault(int(m.group(1)), {"rows": {}})["health"] = v[0]
            continue
        m = _CRIT.fullmatch(p)
        if m:
            band = bands.setdefault(int(m.group(1)), {"rows": {}})
            band["rows"].setdefault(int(m.group(2)), {})[m.group(3)] = v[0]
    return [{"health": b.get("health"), "rows": [b["rows"][i] for i in sorted(b["rows"])]}
            for _, b in sorted(bands.items())]


class Compare:
    def _column(self, key):
        u = self.unit(key)
        sq, body = u["squad"], u["entity"] or u["squad"]
        vals = {"squad": _values(sq), "body": _values(body)}
        stats = {row: vals[part].get(path) for _, rows in SECTIONS for row, _, _, part, path in rows}
        row = self.by_squad.get(self._bare(sq["rel"]).lower(), {})
        col = {"key": u["key"], "name": u["name"] or u["key"], "faction": u["faction"],
               "kind": u.get("kind") or row.get("kind", ""), "mode": u["mode"], "pack": u.get("pack") or "",
               "copy_of": self._bare(sq["rel"]) if u["mode"] == "new" else "", "stats": stats,
               "weapons": [], "veterancy": _veterancy(vals["squad"], u["faction"]), "criticals": _criticals(vals["body"])}
        men, mp, fu = stats["men"], stats["mp"], stats["fu"]
        one_kind = not any(p.startswith("squad_loadout_ext.unit_list[1].") for p in vals["squad"])
        if men and one_kind and u["entity"]:                    # a squad of two kinds of soldier: the second's cost is elsewhere
            stats["squad_mp"] = [men[i] * mp[i] for i in (0, 1)] if mp else None
            stats["squad_fu"] = [men[i] * fu[i] for i in (0, 1)] if fu else None
        if u.get("kind") != "building" and u["entity"]:
            for g in self._weapon_groups(key)[2][:MAX_WEAPONS]:
                col["weapons"].append(self._weapon_column(key, g))
        return col

    def _weapon_column(self, key, g):
        out = {"weapon": g["weapon"], "copy": g["copy"], "labels": g["labels"], "stats": {}}
        try:
            w = self.weapon(key, g["weapon"])
        except (RecipeError, LookupError) as e:
            out["error"] = str(e)
            return out
        out["shown"] = w["shown"]
        vals = _values(w["part"])
        out["stats"] = {row: vals.get(path) for row, _, _, path in WEAPON_ROWS}
        return out

    @routes.get("compare", lambda q: q.get("keys", "").split("|"))
    def compare(self, keys):
        wanted, seen = [], set()
        for k in keys:
            if k and k.lower() not in seen:
                seen.add(k.lower())
                wanted.append(k)
        columns = []
        for k in wanted[:MAX_UNITS]:
            try:
                columns.append(self._column(k))
            except (RecipeError, LookupError) as e:
                columns.append({"key": k, "name": k, "error": str(e)})
        rows = [{"section": s, "rows": [{"id": r, "label": lb, "unit": un} for r, lb, un, _, _ in rs]} for s, rs in SECTIONS]
        rows[0]["rows"][1:1] = [{"id": "squad_mp", "label": "Squad manpower (men x cost)", "unit": "MP"},
                                {"id": "squad_fu", "label": "Squad fuel (men x cost)", "unit": "FU"}]
        return {"max": MAX_UNITS, "columns": columns, "sections": rows,
                "weapon_rows": [{"id": r, "label": lb, "unit": un} for r, lb, un, _ in WEAPON_ROWS]}

    @routes.get("balance")
    def balance(self):
        """Every value this mod changes on its units and their weapon copies, against the game's."""
        links = {r.key.lower() for r in self._proj().recipes}
        out, seen, problems = [], set(), []

        def add(m, part, where):
            for f in part["fields"]:
                if f["own"] is None or str(f["own"]).lower() in links or (part["table"], f["path"]) in seen:
                    continue
                seen.add((part["table"], f["path"]))
                own, stock = _tidy(f["own"]), _tidy(f["stock"])
                numbers = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (own, stock))
                out.append({"unit": m["squad"], "name": m["name"] or m["squad"], "pack": m.get("pack", ""), "where": where,
                            "path": f["path"], "label": f["common"] or f["path"], "own": own, "stock": stock,
                            "pct": round((own - stock) * 100 / stock, 1) if numbers and stock else None})
        for m in self.units()["mine"]:
            key = m["squad"]
            try:
                u = self.unit(key)
                add(m, u["squad"], "Building" if u.get("kind") == "building" else "Squad")
                if u["entity"]:
                    add(m, u["entity"], "Soldier / vehicle")
                    for g in self._weapon_groups(key)[2]:
                        if g["copy"]:
                            add(m, self.weapon(key, g["weapon"])["part"], "Weapon " + g["weapon"])
            except (RecipeError, LookupError, OSError) as e:
                problems.append({"unit": key, "msg": str(e)})
        return {"rows": out, "problems": problems}
