"""Commanders view of the Mod Editor (editor expansion spec 12, Phase 4): own commanders and commander abilities from
stock ones. A mixin of api.Editor: it uses the Editor's project and stock helpers."""
import os

from .. import catalog, graph, paths
from .. import project as projectmod
from ..errors import RecipeError
from ..parts import commanders as cmd
from ..stock import kind_of
from . import recipe_stats
from . import routes

ABILITY = "0xA8D17EF3."
COMMANDER = "0xC687A189."
FULL_SLOTS = 5                         # 77 of 80 stock commanders; the other 3 are not picked in a match
# what a modder may type as a game name per field: the blueprint kind
LINK_KIND = cmd.LINK_KIND


def _val(root, p, default=None):
    try:
        return paths.resolve(root, p).value
    except paths.PathError:
        return default


def _faction(rel):
    return rel.split("\\")[2].lower()


class Commanders:
    # stock tables, read once per editor ------------------------------------------
    def _cmd_stock(self):
        if getattr(self, "_cmd_cache", None) is None:
            texts = catalog.stock_texts(self.game)
            title = lambda i: texts.get(str(i)) or texts.get(i) or ""     # noqa: E731
            cs, abs_ = {}, {}
            for name, rels in self.bps.by_name.items():
                for rel in rels:
                    k = kind_of(rel)
                    if k == "commander":
                        root = self.bps.load(rel).root
                        slots = _val(root, cmd.SLOTS_PATH) or []
                        cs[name] = {"name": name, "rel": rel, "title": title(_val(root, COMMANDER + "name")),
                                    "description": title(_val(root, COMMANDER + "description")),
                                    "faction": _faction(rel), "archetype": _val(root, COMMANDER + "0x50B9D9FF", ""),
                                    "slots": [s.value.lower() for s in slots]}
                    elif k == "commander_ability":
                        rgd = self.bps.load(rel)
                        abs_[name] = {"name": name, "rel": rel, "title": title(_val(rgd.root, ABILITY + "name")),
                                      "description": title(_val(rgd.root, ABILITY + "description")),
                                      "faction": _faction(rel),
                                      "upgrade": graph.bare(_val(rgd.root, ABILITY + "upgrade", "")),
                                      "ability": graph.bare(_val(rgd.root, ABILITY + "ability", ""))}
            used = {s for c in cs.values() for s in c["slots"]}
            for a in abs_.values():
                a["used"] = a["name"] in used
            self._cmd_cache = (cs, abs_)
        return self._cmd_cache

    def _own_commanders(self):
        return [r for r in self._proj().recipes if r.commander]

    def _own_cmd_abilities(self):
        return [r for r in self._proj().recipes if r.category == "commander_ability"]

    def _recipe_of(self, name, category):
        return next((r for r in self._proj().recipes if r.parent is None and r.category == category
                     and r.key.lower() == (name or "").lower()), None)

    def _points_of(self, upgrade):
        """Command points an upgrade asks for as the game reads it: own copy -> its source's; None = no step."""
        if not upgrade:
            return None
        r = self._recipe_of(upgrade, "upgrade")
        try:
            rel = self._pick(r.copy or r.stock or r.key, "upgrade") if r is not None else self._pick(upgrade, "upgrade")
        except (LookupError, RecipeError):
            return None
        return cmd.command_points(self.bps.load(rel), "upgrade")

    def _ability_row(self, name):
        """One line of a slot list / picker. Own abilities read their recipe over the copied stock one."""
        n = (name or "").lower()
        cs, abs_ = self._cmd_stock()
        r = next((x for x in self._own_cmd_abilities() if x.key.lower() == n), None)
        if r is None:
            a = abs_.get(n)
            if a is None:
                return {"name": n, "title": "", "description": "", "faction": "", "missing": True, "own": False,
                        "points": None, "upgrade": "", "ability": "", "active": False}
            pts = self._points_of(a["upgrade"])
            return {"name": n, "title": a["title"], "description": a["description"], "faction": a["faction"],
                    "own": False, "points": pts, "upgrade": a["upgrade"], "ability": a["ability"],
                    "active": bool(a["ability"])}
        src = abs_.get(self._bare(r.copy).lower(), {})
        up = (r.links.get("upgrade", src.get("upgrade", "")) or "").lower()
        ab = (r.links.get("ability", src.get("ability", "")) or "").lower()
        return {"name": r.key, "title": r.text.get("name") or src.get("title", ""),
                "description": r.text.get("description") or src.get("description", ""),
                "faction": src.get("faction", ""), "own": True, "copy": src.get("name", ""),
                "points": r.command_points if r.command_points is not None else self._points_of(up),
                "upgrade": up, "ability": ab, "active": bool(ab)}

    # lists -------------------------------------------------------------------------
    @routes.get("commanders")
    def commanders(self):
        """{own, stock: the commanders a match offers, abilities: every pickable ability}."""
        cs, abs_ = self._cmd_stock()
        own = []
        for r in self._own_commanders():
            src = cs.get(self._bare(r.copy).lower(), {})
            own.append({"key": r.key, "name": r.text.get("name") or src.get("title", ""), "copy": src.get("name", ""),
                        "faction": src.get("faction", ""), "pack": r.pack})
        keys = {r.key.lower() for r in self._own_cmd_abilities()}
        stock = [{k: c[k] for k in ("name", "title", "faction", "archetype")} for c in cs.values()
                 if len(c["slots"]) == FULL_SLOTS]
        stock.sort(key=lambda x: (x["faction"], x["title"] or x["name"]))
        rows = [self._ability_row(a["name"]) for a in abs_.values() if a["used"]]
        rows.sort(key=lambda x: (x["faction"], x["points"] is None, x["points"] or 0, x["title"] or x["name"]))
        return {"own": own, "stock": stock, "abilities": rows,
                "own_abilities": [{**self._ability_row(k), "pack": self._recipe_of(k, "commander_ability").pack}
                                  for k in sorted(keys)]}

    # one commander -----------------------------------------------------------------
    @routes.get("commander", "key")
    def commander(self, key):
        cs = self._cmd_stock()[0]
        r = next((x for x in self._own_commanders() if x.key.lower() == (key or "").lower()), None)
        if r is None:
            c = cs.get((key or "").lower())
            if c is None:
                raise LookupError(f"no commander '{key}' in the game or this mod")
            return {"key": c["name"], "mode": None, "name": c["title"], "description": c["description"], "copy": "",
                    "faction": c["faction"], "archetype": c["archetype"],
                    "slots": [self._ability_row(s) for s in c["slots"]], "file": "", "table": "", "etag": ""}
        src = cs[self._bare(r.copy).lower()]
        table = f"commander.{r.key}"
        return {"key": r.key, "mode": "new", "name": r.text.get("name") or src["title"],
                "description": r.text.get("description") or src["description"], "copy": src["name"],
                "faction": src["faction"], "archetype": src["archetype"],
                "slots": [self._ability_row(s) for s in (r.slots if r.slots is not None else src["slots"])],
                "file": r.file, "table": table, "etag": recipe_stats.etag(r.file)}

    def _new_recipe(self, table, key, top):
        path = os.path.join(self.project_dir, "units", f"{key}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        recipe_stats.save(path, f"{table}.{key}", top=top, expect="")
        try:
            self._proj()
        except Exception:
            os.remove(path)                                    # never leave a recipe the build refuses
            raise

    def _check_new(self, key, name):
        from .api import _check_key_name
        _check_key_name(key, name)
        if not projectmod.EFFECT_KEY.fullmatch(key):
            raise RecipeError(f"The key '{key}' may only hold lower-case letters, digits and _, like my_commander")
        if any(r.key.lower() == key for r in self._proj().recipes) or key in self.bps.by_name:
            raise RecipeError(f"'{key}' is already used (stock or in this project)")

    @routes.post("new_commander", "copy", "key", ("name", ""), record="New commander {key}")
    def new_commander(self, copy, key, name):
        """units\\<key>.toml with [commander.<key>] copy + name: an own commander from a game one."""
        self._check_new(key, name)
        rel = self._pick(copy, "commander")
        top = {"copy": self._ref(rel)}
        if name:
            top["name"] = name
        self._new_recipe("commander", key, top)
        return self.commander(key)

    def _one_line(self, what, v):
        if any(c in (v or "") for c in "\t\r\n"):
            raise RecipeError(f"The {what} cannot hold a tab or a line break")
        return v or None

    @routes.post("save_commander", "key", "changes", "etag", record="Saved commander {key}")
    def save_commander(self, key, changes, etag):
        """changes: any of name, description, slots [1 to 5 ability names]."""
        c = self.commander(key)
        if c["mode"] is None:
            raise RecipeError("this is a game commander: make a new one from it to change it")
        top = {}
        for k, v in changes.items():
            if k in ("name", "description"):
                top[k] = self._one_line("in-game name" if k == "name" else "description", v)
            elif k == "slots":
                v = [s for s in (v or []) if s]
                if not 1 <= len(v) <= FULL_SLOTS:
                    raise RecipeError(f"A commander has 1 to {FULL_SLOTS} abilities (got {len(v)})")
                bad = [s for s in v if self._ability_row(s).get("missing")]
                if bad:
                    raise RecipeError(f"{', '.join(bad)}: no commander ability of that name in the game or this mod")
                top["slots"] = v
            else:
                raise RecipeError(f"cannot save '{k}' on a commander here")
        recipe_stats.save(c["file"], c["table"], top=top, expect=etag)
        self._proj()
        return self.commander(c["key"])

    # one commander ability ------------------------------------------------------------
    @routes.get("commander_ability", "key")
    def commander_ability(self, key):
        row = self._ability_row(key)
        if row.get("missing"):
            raise LookupError(f"no commander ability '{key}' in the game or this mod")
        r = next((x for x in self._own_cmd_abilities() if x.key.lower() == (key or "").lower()), None)
        cs = self._cmd_stock()[0]
        users = [{"key": c["name"], "name": c["title"]} for c in cs.values() if row["name"].lower() in c["slots"]]
        users += [{"key": x["key"], "name": x["name"]} for x in
                  ({"key": o.key, "name": o.text.get("name") or o.key} for o in self._own_commanders()
                   if row["name"].lower() in [s.lower() for s in o.slots or []])]
        out = {**row, "key": row["name"], "mode": "new" if r is not None else None, "users": users,
               "upgrade_own": self._recipe_of(row["upgrade"], "upgrade") is not None,
               "ability_own": self._recipe_of(row["ability"], "ability") is not None,
               "points_game": self._points_of(row["upgrade"]), "file": r.file if r is not None else "",
               "table": f"commander_ability.{r.key}" if r is not None else "",
               "etag": recipe_stats.etag(r.file) if r is not None else ""}
        out["points_own"] = r.command_points if r is not None else None
        return out

    @routes.post("new_commander_ability", "copy", "key", ("name", ""), record="New commander ability {key}")
    def new_commander_ability(self, copy, key, name):
        """units\\<key>.toml with [commander_ability.<key>] copy + name: same effect as the game one until changed."""
        self._check_new(key, name)
        rel = self._pick(copy, "commander_ability")
        top = {"copy": self._ref(rel)}
        if name:
            top["name"] = name
        self._new_recipe("commander_ability", key, top)
        return self.commander_ability(key)

    def _check_link(self, field, name):
        if not name:
            return
        if self._recipe_of(name, field) is None:
            self._pick(name, LINK_KIND[field])                 # LookupError: no such blueprint

    @routes.post("save_commander_ability", "key", "changes", "etag", record="Saved commander ability {key}")
    def save_commander_ability(self, key, changes, etag):
        """changes: any of name, description, command_points (whole number or None), upgrade, ability."""
        a = self.commander_ability(key)
        if a["mode"] is None:
            raise RecipeError("this is a game commander ability: make a new one from it to change it")
        top = {}
        for k, v in changes.items():
            if k in ("name", "description"):
                top[k] = self._one_line("in-game name" if k == "name" else "description", v)
            elif k == "command_points":
                if v is not None and (type(v) is not int or not 0 <= v <= 99):
                    raise RecipeError("Command points are a whole number, 0 to 99")
                top[k] = v
            elif k in ("upgrade", "ability"):
                v = (v or "").strip().lower()
                self._check_link(k, v)
                top[k] = v
            else:
                raise RecipeError(f"cannot save '{k}' on a commander ability here")
        recipe_stats.save(a["file"], a["table"], top=top, expect=etag)
        self._proj()
        return self.commander_ability(a["key"])

    @routes.post("own_ability_part", "key", "field", "etag", record="Own copy of {field} for {key}")
    def own_ability_part(self, key, field, etag):
        """Give an own commander ability its own copy of the game upgrade / ability it names (field)."""
        a = self.commander_ability(key)
        if a["mode"] is None:
            raise RecipeError("this is a game commander ability: make a new one from it first")
        if field not in LINK_KIND:
            raise RecipeError(f"cannot copy '{field}'")
        name = a[field]
        if not name:
            raise RecipeError(f"this ability has no {field} to copy")
        if a[f"{field}_own"]:
            raise RecipeError(f"{name} is already your own")
        new = f"{a['key']}_{field}"
        if any(r.key.lower() == new for r in self._proj().recipes) or new in self.bps.by_name:
            raise RecipeError(f"'{new}' is already used (stock or in this project)")
        path = os.path.join(self.project_dir, "units", f"{new}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        recipe_stats.save(path, f"{field}.{new}", top={"copy": self._ref(self._pick(name, LINK_KIND[field]))}, expect="")
        try:
            recipe_stats.save(a["file"], a["table"], top={field: new}, expect=etag)
            self._proj()
        except Exception:
            os.remove(path)
            raise
        return self.commander_ability(a["key"])
