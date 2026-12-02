"""Abilities in the editor (editor expansion spec 16.3): the ability page (own copies of game abilities: cost, timers,
range, name, description, icon, who gets it) and the unit page's Abilities block (squad list and soldier / vehicle
list as the game reads them with this mod; add, remove, make own copy). Writes go through give_to / on on [ability.*]
and drop_abilities on [unit.*] (parts\\abilities.py); ability_bag paths from molotov_grenade_mp (2026-11-03)."""
import ntpath
import os

from .. import graph, paths
from .. import project as projectmod
from ..errors import RecipeError
from ..parts.abilities import LISTS
from ..stock import kind_of
from . import recipe_stats
from . import routes

AB = "ability_bag."
AB_RESOURCES = ("manpower", "fuel", "munition", "command")
# page field -> ability_bag path (written as set lines; cost goes through cost = { ... })
AB_STATS = {"recharge": "recharge_time", "duration": "duration_time", "delay": "initial_delay_time", "range": "range"}
LOADOUT = "squad_loadout_ext.unit_list[0].type"


def _val(root, p, default=None):
    try:
        return paths.resolve(root, p).value
    except paths.PathError:
        return default


def _names(root, on):
    try:
        lst = paths.resolve(root, LISTS[on][0] + ".abilities")
    except paths.PathError:
        return None
    return [str(c.value).lower() for c in lst.value if isinstance(c.value, str)]


def _num(v, what):
    if v is None:
        return None
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        raise RecipeError(f"{what} must be a number")
    return v


class Abilities:
    def _own_abilities(self):
        return [r for r in self._proj().recipes if r.parent is None and r.category == "ability"]

    def _ability_recipe(self, name):
        n = (name or "").lower()
        return next((r for r in self._own_abilities() if r.key.lower() == n), None)

    def _ability_rel(self, name):
        """(recipe or None, stock rel) of an own or game ability."""
        r = self._ability_recipe(name)
        return r, self._pick(r.copy or r.stock or r.key, "abilities") if r is not None else self._pick(name, "abilities")

    # lists -----------------------------------------------------------------------------------------
    def _ability_users(self, g, name):
        """Squads / soldiers that list this ability as the game reads it with this mod, and their factions."""
        users = sorted({src for how, src, _ in g.inc.get(name, []) if how == "uses"
                        and set(g.nodes.get(src, {}).get("kinds", ())) & {"sbps", "ebps"}})
        return users, sorted({g.nodes[u]["faction"] for u in users if g.nodes[u]["faction"]})

    @routes.get("abilities")
    def abilities(self):
        """{own: this mod's [ability.*] recipes, stock: every game ability with the factions whose units have it}."""
        g = self._content()[0]
        own = []
        for r in self._own_abilities():
            users, facs = self._ability_users(g, r.key.lower())
            own.append({"key": r.key, "name": r.text.get("screen_name") or g.label(r.key.lower()),
                        "mode": "new" if r.copy else "stock", "copy": self._bare(r.copy) if r.copy else "",
                        "faction": g.ref(r.key.lower())["faction"], "factions": facs, "users": len(users),
                        "pack": r.pack})
        keys = {r.key.lower() for r in self._own_abilities()}
        stock = []
        for n, node in g.nodes.items():
            if "abilities" in node["kinds"] and node["owner"] == "stock" and n not in keys:
                users, facs = self._ability_users(g, n)
                stock.append({**g.ref(n), "mp": n.endswith("_mp"), "factions": facs, "users": len(users)})
        stock.sort(key=lambda x: (not x["users"], x["faction"], not x["mp"], x["name"]))
        return {"own": own, "stock": stock}

    # one ability -----------------------------------------------------------------------------------
    @routes.get("ability", "key")
    def ability(self, key):
        """One ability page: name, description, hotkey, icon, activation, cost, timers, range, who gets it
        (give_to of the recipe and every unit that lists it with this mod) and requirements."""
        r, rel = self._ability_rel(key)
        root = self.bps.load(rel).root
        k = r.key if r is not None else self._bare(rel)
        table = f"ability.{k}"
        file = r.file if r is not None else os.path.join(self.project_dir, "units", f"{k}.toml")
        raw = self._raw(file, table) if r is not None else {}
        sets = {q.lower(): v for q, v in (raw.get("set") or {}).items()}
        g = self._content()[0]
        users, facs = self._ability_users(g, k.lower())
        give = raw.get("give_to") or []
        if self._texts is None:
            from .. import catalog
            self._texts = catalog.stock_texts(self.game)
        tid = _val(root, AB + "ui_info.help_text")
        return {"key": k, "mode": ("new" if r.copy else "stock") if r is not None else None,
                "can_edit": r is not None and bool(r.copy), "copy": self._bare(r.copy) if r is not None and r.copy else "",
                "rel": rel, "faction": g.ref(k.lower())["faction"], "factions": facs,
                "name": (r.text.get("screen_name") if r is not None else None) or g.label(k.lower()),
                "name_own": r.text.get("screen_name") if r is not None else None,
                "description": (r.text.get("help_text") if r is not None else None)
                or self._texts.get(str(tid)) or self._texts.get(tid) or "",
                "description_own": r.text.get("help_text") if r is not None else None,
                "hotkey": _val(root, AB + "ui_info.hotkey_name", ""),
                "icon_stock": _val(root, AB + "ui_info.icon_name", ""), "icon_own": raw.get("icon"),
                "activation": _val(root, AB + "activation", ""),
                "cost": {res: (raw.get("cost") or {}).get(res) for res in AB_RESOURCES},
                "cost_stock": {res: _val(root, AB + "cost." + res, 0.0) for res in AB_RESOURCES},
                "stats": {f: sets.get((AB + p).lower()) for f, p in AB_STATS.items()},
                "stats_stock": {f: _val(root, AB + p, 0.0) for f, p in AB_STATS.items()},
                "give_to": [give] if isinstance(give, str) else list(give), "on": raw.get("on", "squad"),
                "cell": raw.get("cell", sets.get(projectmod.ABILITY_CELL.lower())), "cell_stock": _val(root, projectmod.ABILITY_CELL),
                "cells": projectmod.ABILITY_CELLS, "cells_taken": self._cells_taken(k, raw),
                "users": [g.ref(u) for u in users],
                "requires": self.requires(k) if r is not None else None,
                "table": table, "file": file, "etag": recipe_stats.etag(file)}

    @routes.post("new_ability", "copy", "key", ("name", ""), record="New ability {key}")
    def new_ability(self, copy, key, name):
        """Write units\\<key>.toml with [ability.<key>] copy + name: an own ability made from a game one."""
        from .api import _check_key_name
        _check_key_name(key, name)
        rel = self._pick(copy, "abilities")
        if any(r.key.lower() == key for r in self._proj().recipes) or key in self.bps.by_name:
            raise RecipeError(f"'{key}' is already used (stock or in this project)")
        path = os.path.join(self.project_dir, "units", f"{key}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        top = {"copy": self._ref(rel)}
        if name:
            top["name"] = name
        recipe_stats.save(path, f"ability.{key}", top=top, expect="")
        try:
            self._proj()
        except Exception:
            os.remove(path)                                    # never leave a recipe the build refuses
            raise
        return self.ability(key)

    @routes.post("save_ability", "key", "changes", "etag", record="Saved ability {key}")
    def save_ability(self, key, changes, etag):
        """changes: any of name, description, cost {resource: number or None}, stats {recharge, duration, delay, range:
        number or None}, give_to [unit keys], on. Only own copies change their values; give_to works on any."""
        a = self.ability(key)
        top, sets = {}, {}
        for k, v in changes.items():
            if k in ("name", "description", "cost", "stats") and not a["can_edit"]:
                raise RecipeError("this is a game ability: make a new one from it to change it")
            if k in ("name", "description"):
                if any(c in (v or "") for c in "\t\r\n"):
                    raise RecipeError(f"The {'in-game name' if k == 'name' else 'description'} cannot hold a tab or "
                                      "a line break")
                top[k] = v or None
            elif k == "cost":
                cost = {}
                for res, x in (v or {}).items():
                    if res not in AB_RESOURCES:
                        raise RecipeError(f"unknown cost '{res}' (one of {', '.join(AB_RESOURCES)})")
                    x = _num(x, res)
                    if x is None:
                        continue
                    if x < 0:
                        raise RecipeError(f"{res} must be a number 0 or more")
                    if float(x) != float(a["cost_stock"][res] or 0):
                        cost[res] = x
                top["cost"] = cost or None
            elif k == "stats":
                for f, x in (v or {}).items():
                    if f not in AB_STATS:
                        raise RecipeError(f"unknown ability value '{f}' (one of {', '.join(AB_STATS)})")
                    x = _num(x, f)
                    stock = a["stats_stock"][f]
                    sets[AB + AB_STATS[f]] = None if x is None or float(x) == float(stock or 0) else float(x)
            elif k == "give_to":
                v = [u for u in (v or []) if u]
                for u in v:
                    self._ability_target(u)
                top["give_to"] = v or None
                if not v:
                    top["on"] = None
            elif k == "on":
                if v not in projectmod.ABILITY_ON:
                    raise RecipeError('on is "squad" or "soldier"')
                top["on"] = None if v == "squad" else v
            elif k == "cell":
                if not a["can_edit"]:
                    raise RecipeError("this is a game ability: make a new one from it to change it")
                if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v not in projectmod.ABILITY_CELLS):
                    raise RecipeError("the card spot is row*10 + column, rows 1-3, columns 1-4")
                top["cell"] = None if v is None or v == a["cell_stock"] else v
                for q in self._raw(a["file"], a["table"]).get("set") or {}:
                    if q.lower() == projectmod.ABILITY_CELL.lower():
                        sets[q] = None                         # a hand-written set line would hide the choice
            else:
                raise RecipeError(f"cannot save '{k}' on an ability here")
        if a["mode"] is None and "/" in self._ref(a["rel"]):
            top["stock"] = self._ref(a["rel"])                 # the build cannot find an ambiguous bare name
        new_etag = recipe_stats.save(a["file"], a["table"], top=top, sets=sets, expect=etag)
        if not a["can_edit"]:
            self._drop_if_empty(a["file"], a["table"], new_etag)
        self._proj()
        return self.ability(a["key"])

    def _drop_if_empty(self, file, table, etag):
        """A game ability's [ability.<name>] left with nothing to do (no give_to) is removed, so the build does not
        copy that ability into the mod unchanged; a file left with only the editor's header line goes too."""
        raw = self._raw(file, table)
        if any(v not in (None, {}, [], "") for k, v in raw.items() if k != "stock"):
            return
        recipe_stats.drop_table(file, table, expect=etag)
        with open(file, encoding="utf-8") as f:
            left = f.read().replace(recipe_stats.HEADER, "", 1).strip()
        if not left:
            os.remove(file)

    def _cells_taken(self, key, raw):
        """{cell: [in-game names]} of the other buttons on the lists this ability is given to (as this mod builds
        them), so the page can show which card spots are in use."""
        give = raw.get("give_to") or []
        on = raw.get("on", "squad")
        out = {}
        for u in [give] if isinstance(give, str) else give:
            try:
                rows = self.unit_abilities(u).get(on) or []
            except (LookupError, RecipeError):
                continue
            for row in rows:
                if row["name"] != key.lower() and row.get("cell") in projectmod.ABILITY_CELLS:
                    t = out.setdefault(row["cell"], [])
                    if (row["title"] or row["name"]) not in t:
                        t.append(row["title"] or row["name"])
        return out

    def _ability_target(self, u):
        """LookupError / RecipeError unless u is a squad of this mod or the game."""
        own = next((r for r in self._proj().recipes if r.parent is None and r.key.lower() == u.lower()), None)
        if own is not None:
            if self._category(own) != "unit":
                raise RecipeError(f"{u} is not a unit")
            return own
        self._pick(u, "sbps")
        return None

    # the unit page's Abilities block ---------------------------------------------------------------
    def _list_row(self, g, name):
        """One list line: in-game name, activation, cost, recharge, own copy or not (values as this mod builds them)."""
        n = name.lower()
        r = self._ability_recipe(n)
        if n in g.made and g.made[n] in g.attrib:
            root = g.attrib[g.made[n]].root
        else:
            try:
                root = self.bps.load(self._pick(n, "abilities")).root
            except (LookupError, RecipeError):
                return {"name": n, "title": "", "missing": True, "own": False, "activation": "", "cost": {},
                        "recharge": None, "cell": None}
        cost = {res: _val(root, AB + "cost." + res, 0.0) for res in AB_RESOURCES}
        return {"name": n, "title": g.label(n), "own": r is not None and bool(r.copy), "missing": False,
                "activation": _val(root, AB + "activation", ""), "cost": {k: v for k, v in cost.items() if v},
                "recharge": _val(root, AB + "recharge_time"), "cell": _val(root, projectmod.ABILITY_CELL)}

    @routes.get("unit_abilities", "key")
    def unit_abilities(self, key):
        """{squad: [rows], soldier: [rows], ...} of one unit as the game reads them with this mod (the dry build), each
        row marked game / own copy / added by you; own units say what can be removed."""
        g = self._content()[0]
        name = (key or "").lower()
        r = next((x for x in self._proj().recipes if x.parent is None and x.key.lower() == name), None)
        own = r is not None and bool(r.copy)
        rel = g.made.get(name) if r is not None else None
        if rel is None:
            rel = self._pick(key, "sbps")
        sq = g.attrib.get(rel) or self.bps.load(rel)
        ent = ntpath.basename(str(_val(sq.root, LOADOUT, "")).replace("/", "\\"))
        ent = ent[:-4] if ent.lower().endswith((".lua", ".rgd")) else ent
        child = next((c for c in self._proj().recipes if c.parent is not None and r is not None
                      and c.parent.key.lower() == name), None)
        erel = g.made.get(ent.lower()) or (self.bps.find(ent) if ent else None)
        er = (g.attrib.get(erel) or self.bps.load(erel)) if erel else None

        def given(on):
            return {a.key.lower() for a in self._own_abilities() if a.give_to and a.on == on
                    and name in [u.lower() for u in a.give_to]}

        out = {"key": key, "own": own, "soldier_own": child is not None, "soldier_bp": ent,
               "drops": [x.lower() for x in (r.drop_abilities or [])] if r is not None else []}
        for on, root in (("squad", sq.root), ("soldier", er.root if er is not None else None)):
            names = _names(root, on) if root is not None else None
            add = given(on)
            out[on] = None if names is None else [
                {**self._list_row(g, n), "added": n in add} for n in names]
            out[on + "_given"] = sorted(add)
        return out

    @routes.post("give_ability", "unit", "ability", ("on", "squad"), "etag", record="Ability {ability} given to {unit}")
    def give_ability(self, unit, ability, on, etag):
        """Put an ability on a unit's list: undo a drop of it, else add the unit to the ability's give_to (a game
        ability gets an [ability.<name>] recipe with only give_to)."""
        u = self._ability_target(unit)
        if on not in projectmod.ABILITY_ON:
            raise RecipeError('on is "squad" or "soldier"')
        if u is not None and ability.lower() in [x.lower() for x in (u.drop_abilities or [])]:
            left = [x for x in u.drop_abilities if x.lower() != ability.lower()]
            recipe_stats.save(u.file, f"unit.{u.key}", top={"drop_abilities": left or None}, expect=etag)
            self._proj()
            return self.unit_abilities(unit)
        a = self.ability(ability)
        if a["give_to"] and a["on"] != on:
            raise RecipeError(f"{a['key']} already goes on the {a['on']} list of {', '.join(a['give_to'])}; one "
                              "ability fills one kind of list (make an own copy for the other)")
        if unit.lower() not in [x.lower() for x in a["give_to"]]:
            self.save_ability(a["key"], {"give_to": a["give_to"] + [unit], "on": on}, a["etag"])
        return self.unit_abilities(unit)

    @routes.post("drop_ability", "unit", "ability", "etag", record="Ability {ability} taken off {unit}")
    def drop_ability(self, unit, ability, etag):
        """Take an ability off an own unit: out of the ability's give_to when it was added, else drop_abilities."""
        u = self._ability_target(unit)
        if u is None or not u.copy:
            raise RecipeError("this is a game unit: make a new unit from it to change its abilities")
        a_r = self._ability_recipe(ability)
        if a_r is not None and a_r.give_to and unit.lower() in [x.lower() for x in a_r.give_to]:
            a = self.ability(ability)
            self.save_ability(a["key"], {"give_to": [x for x in a["give_to"] if x.lower() != unit.lower()]}, a["etag"])
            return self.unit_abilities(unit)
        have = self.unit_abilities(unit)
        if ability.lower() not in [x["name"] for x in (have["squad"] or []) + (have["soldier"] or [])]:
            raise RecipeError(f"{unit} has no ability {ability}")
        if not have["soldier_own"] and ability.lower() not in [x["name"] for x in have["squad"] or []]:
            raise RecipeError(f"{ability} sits on the game's soldier / vehicle, which other units share: give this unit "
                              "its own soldier copy first")
        drops = list(u.drop_abilities or []) + [ability]
        recipe_stats.save(u.file, f"unit.{u.key}", top={"drop_abilities": drops}, expect=etag)
        self._proj()
        return self.unit_abilities(unit)

    @routes.post("own_unit_ability", "unit", "ability", "key", ("name", ""), "etag",
                 record="Own copy {key} of {ability} for {unit}")
    def own_unit_ability(self, unit, ability, key, name, etag):
        """Make own copy for one unit in one step: [ability.<key>] copy of ability, give_to this unit on the list it
        sat on, and drop the game one from the unit."""
        u = self._ability_target(unit)
        if u is None or not u.copy:
            raise RecipeError("this is a game unit: make a new unit from it to change its abilities")
        have = self.unit_abilities(unit)
        on = "squad" if ability.lower() in [x["name"] for x in have["squad"] or []] else "soldier"
        if on == "soldier" and not have["soldier_own"]:
            raise RecipeError(f"{ability} sits on the game's soldier / vehicle, which other units share: give this unit "
                              "its own soldier copy first")
        with open(u.file, "rb") as f:
            before = f.read()
        made = self.new_ability(ability, key, name)
        try:
            self.drop_ability(unit, ability, etag)
            self.save_ability(key, {"give_to": [unit], "on": on}, made["etag"])
        except Exception:
            os.remove(made["file"])                            # never leave half of it
            if recipe_stats.etag(u.file) != etag:
                with open(u.file, "wb") as f:
                    f.write(before)
            raise
        return self.unit_abilities(unit)
