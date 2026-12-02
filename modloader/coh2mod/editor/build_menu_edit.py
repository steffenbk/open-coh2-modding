"""Buildings, build-menu slots and pages, new units and buildings, production.
Moved out of api.py (improvement plan 2026-11-11 Task 5); Editor mixes it in."""
import ntpath
import os

from .. import catalog, graph, paths
from .. import project as projectmod
from ..errors import RecipeError
from ..parts import build_menu, construction
from ..parts.stats import is_faction_building
from . import fields, recipe_stats, routes
from .common import _check_key_name


class BuildMenus:
    @routes.get("buildings", ("faction", ""))
    def buildings(self, faction=""):
        """Buildings that build stock squads (catalog), multiplayer ones (_mp) first: the new-unit box's list."""
        count = {}
        for r in self.rows:
            if r.get("building") and (not faction or r["faction"] == faction):
                k = (r["faction"], r["building"])
                count[k] = count.get(k, 0) + 1
        rows = [{"building": b, "faction": f, "units": n} for (f, b), n in count.items()]
        rows.sort(key=lambda x: (x["faction"], not x["building"].endswith("_mp"), x["building"]))
        own = []
        for r in self._own_buildings():
            if not r.copy:
                continue
            rel = self._pick(r.copy, "ebps")
            f = rel.split("\\")[3].lower() if is_faction_building(rel) else ""
            if build_menu._items(self.bps.load(rel)) is not None and (not faction or f == faction):
                own.append({"building": r.key, "faction": f, "units": 0, "own": True})
        return own + rows

    def _own_buildings(self):
        return [r for r in self._proj().recipes if r.parent is None and r.category == "building"]

    def _own_building(self, ref):
        """The project's [building.<key>] recipe named by ref, or None (a stock building)."""
        k = self._bare(ref).lower()
        return next((r for r in self._own_buildings() if r.key.lower() == k), None)

    @routes.get("slots", "building")
    def slots(self, building):
        """The 12 cells of a production menu: [{slot, stock, mine}]. An own building copy starts with its source's
        menu (stock = what the copy brings along)."""
        own = self._own_building(building)
        rel = self._pick(own.copy or own.stock, "ebps") if own is not None else self._pick(building, "ebps")
        rgd = self.bps.load(rel)
        if build_menu._items(rgd) is None:
            raise RecipeError(f"{building} has no build menu")
        stock = {int(s): ntpath.basename(str(q).replace("/", "\\")) for s, q in build_menu.menu(rgd)}
        target = own.key if own is not None else rel
        mine = {r.build_at["slot"]: r.key for r in self._proj().recipes
                if r.build_at and self._same_building(r.build_at["building"], target)}
        return [{"slot": s, "stock": stock.get(s), "mine": mine.get(s)} for s in build_menu.CELLS]

    def _same_building(self, ref, target):
        """target = a stock rel path, or an own building's key."""
        if "\\" not in target:
            return self._bare(ref).lower() == target.lower()
        try:
            return self._pick(ref, "ebps") == target
        except (LookupError, RecipeError):
            return False

    def _building(self, r):
        """A [building.<key>] recipe as one part (in "squad", which the page and save() edit): the building's own
        ebps copy. No soldier/vehicle, no build menu. A map building has no name (no screen_name, 2026-10-22); a
        unit-built one has its name and build_by (unit-built buildings spec 6)."""
        rel = self._pick(r.copy or r.stock, "ebps")
        built = is_faction_building(rel)
        part = {"table": f"building.{r.key}", "key": r.key, "rel": rel, "file": r.file, "shared": False,
                "fields": fields.merge_own(self._stock_fields(rel), r.set)}     # r.set holds cost = {...} too
        return {"key": r.key, "mode": "new" if r.copy else "stock", "kind": "building",
                "name": (r.text.get("screen_name") or r.key) if built else r.key,
                "building": None, "faction": rel.split("\\")[3].lower() if built else "", "build_at": None,
                "build_by": r.build_by, "can_name": False, "squad": part, "entity": None,
                "pack": r.pack, "topics": [],
                "etags": {r.file: recipe_stats.etag(r.file)}}

    # unit-built buildings (unit-built buildings spec 6) ---------------------
    def _construction(self):
        if getattr(self, "_built_cache", None) is None:
            self._built_cache = catalog.load_construction(self.game, cache_dir=self.cache_dir, fs=self.fs)
        return self._built_cache

    @routes.get("built_buildings", ("faction", ""))
    def built_buildings(self, faction=""):
        """Stock faction buildings that some builder's construction menu names: the new-building box's list."""
        return [b for b in self._construction()["buildings"] if not faction or b["faction"] == faction]

    @routes.get("builders", ("faction", ""))
    def builders(self, faction=""):
        """Stock squads with a construction menu: [{squad, name, faction, menus: [names]}], multiplayer (_mp) first."""
        rows = [{"squad": b["squad"], "name": b["name"], "faction": b["faction"],
                 "menus": [m["name"] for m in b["menus"]]}
                for b in self._construction()["builders"] if not faction or b["faction"] == faction]
        rows.sort(key=lambda x: (not x["squad"].endswith("_mp"), x["squad"]))
        return rows

    @routes.get("cells", "unit", ("menu", ""))
    def cells(self, unit, menu=""):
        """The 3 x 4 grid of a builder's menu: [{cell, stock, mine}] (stock = the stock building there)."""
        b = next((x for x in self._construction()["builders"] if x["squad"].lower() == (unit or "").lower()), None)
        if b is None:
            raise RecipeError(f"{unit} has no construction menu")
        ms = b["menus"]
        m = next((x for x in ms if x["name"].lower() == (menu or "").lower()), ms[0] if len(ms) == 1 else None)
        if (menu or "").lower() in self._own_pages():
            m = {"name": self._own_pages()[menu.lower()].key, "buttons": []}     # an own page starts empty
        if m is None:
            raise RecipeError(f"{unit} has menus {', '.join(x['name'] for x in ms)}: pick one")
        stock = {}
        for e, c in m["buttons"]:
            stock.setdefault(c, e)
        mine = {r.build_by["cell"]: r.key for r in self._proj().recipes
                if r.build_by and r.build_by["unit"].lower() == b["squad"].lower()
                and (r.build_by["menu"] or m["name"]).lower() == m["name"].lower()}
        return [{"cell": c, "stock": stock.get(c), "mine": mine.get(c)} for c in construction.CELLS]

    # own construction pages (gate G-C passed 2026-10-26, spec 10.2) ---------
    def _own_pages(self):
        return {r.key.lower(): r for r in self._proj().recipes if r.category == "page"}

    def _page_cell(self, name):
        """Page button cell of an own page or a stock construction_menu page, or None."""
        own = self._own_pages().get(name.lower())
        if own is not None:
            return own.set.get(projectmod.PAGE_CELL)
        try:
            return paths.resolve(self.bps.load(self.bps.find("construction_menu/" + name)).root,
                                 projectmod.PAGE_CELL).value
        except (LookupError, paths.PathError):
            return None

    @routes.get("pages", ("unit", ""))
    def pages(self, unit=""):
        """Own pages [{key, name, copy, cell, on}] (on = unit has it through a building's build_by) and the page
        button cells taken on unit's card [{cell, page}]: its stock pages and the own pages it has."""
        proj = self._proj()
        b = next((x for x in self._construction()["builders"] if x["squad"].lower() == (unit or "").lower()), None)
        on = {(r.build_by["menu"] or "").lower() for r in proj.recipes
              if r.build_by and b is not None and r.build_by["unit"].lower() == b["squad"].lower()}
        own = [{"key": r.key, "name": r.text.get("screen_name", ""), "copy": ntpath.basename(r.copy.replace("/", "\\")),
                "cell": r.set.get(projectmod.PAGE_CELL), "on": r.key.lower() in on}
               for r in self._own_pages().values()]
        names = ([m["name"] for m in b["menus"]] if b is not None else []) + [p["key"] for p in own if p["on"]]
        return {"own": own, "taken": [{"cell": self._page_cell(n), "page": n} for n in names]}

    @routes.post("new_page", "key", ("name", ""), "copy", lambda b: int(b["cell"]), ("unit", ""),
                 record="New build menu page {key}")
    def new_page(self, key, name, copy, cell, unit=""):
        """Write units\\<key>.toml with [page.<key>] copy + name + cell. unit: refuse a cell taken on its card."""
        _check_key_name(key, name)
        if any(r.key.lower() == key for r in self._proj().recipes) or key in self.bps.by_name:
            raise RecipeError(f"'{key}' is already used (stock or in this project)")
        taken = {t["cell"]: t["page"] for t in self.pages(unit)["taken"]}
        if int(cell) in taken:
            raise RecipeError(f"page button cell {cell} is taken by {taken[int(cell)]}")
        path = os.path.join(self.project_dir, "units", f"{key}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        top = {"copy": copy, "cell": int(cell)}
        if name:
            top["name"] = name
        recipe_stats.save(path, f"page.{key}", top=top, expect="")
        try:
            self._proj()
        except Exception:
            os.remove(path)                                    # never leave a recipe the build refuses
            raise
        return self.pages(unit)

    @routes.post("new_building", "building", "key", ("name", ""), "unit", ("menu", ""), lambda b: int(b["cell"]),
                 record="New building {key}")
    def new_building(self, building, key, name, unit, menu, cell):
        """Write units\\<key>.toml with [building.<key>] copy + name + build_by (spec 6)."""
        _check_key_name(key, name)
        b = next((x for x in self.built_buildings() if x["building"].lower() == (building or "").lower()), None)
        if b is None:
            raise LookupError(f"no stock unit-built building '{building}'")
        if any(r.key.lower() == key for r in self._proj().recipes) or key in self.bps.by_name:
            raise RecipeError(f"'{key}' is already used (stock or in this project)")
        builder = next((x for x in self.builders() if x["squad"].lower() == (unit or "").lower()), None)
        if builder is None:
            raise RecipeError(f"{unit} has no construction menu")
        menu = menu or (builder["menus"][0] if len(builder["menus"]) == 1 else "")
        spot = next((c for c in self.cells(unit, menu) if c["cell"] == int(cell)), None)
        if spot is None or spot["stock"] or spot["mine"]:
            raise RecipeError(f"{unit} menu {menu} cell {cell} is taken or not on the grid")
        path = os.path.join(self.project_dir, "units", f"{key}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        by = {"unit": builder["squad"], "cell": int(cell)}
        if len(builder["menus"]) > 1 or menu.lower() in self._own_pages():
            by["menu"] = menu
        top = {"copy": b["building"], "build_by": by}
        if name:
            top["name"] = name
        recipe_stats.save(path, f"building.{key}", top=top, expect="")
        try:
            self._proj()
        except Exception:
            os.remove(path)                                    # never leave a recipe the build refuses
            raise
        return self.unit(key)

    @routes.post("new", "squad", "key", "name", "building", lambda b: int(b["slot"]), record="New unit {key}")
    def new_unit(self, squad, key, name, building, slot):
        _check_key_name(key, name)
        row = self.by_squad.get((squad or "").lower())
        if row is None:
            raise LookupError(f"no stock squad '{squad}'")
        proj = self._proj()
        nested = "vehicle" if row["kind"] == "vehicle" else "soldier"
        ent_key = f"{key}_{nested}"
        for k in (key, ent_key):
            if any(r.key.lower() == k for r in proj.recipes) or k in self.bps.by_name:
                raise RecipeError(f"'{k}' is already used (stock or in this project)")
        srel = self._pick(row["squad"], "sbps")
        own = self._own_building(building)
        bref = own.key if own is not None else self._ref(self._pick(building, "ebps"))
        erel = self._pick(self._loadout(srel), "ebps")         # fail now, not at the build
        cell = next((s for s in self.slots(building) if s["slot"] == int(slot)), None)
        if cell is None or cell["stock"] or cell["mine"]:
            raise RecipeError(f"{building} slot {slot} is taken or does not exist")
        path = os.path.join(self.project_dir, "units", f"{key}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        top = {"copy": self._ref(srel), "build_at": {"building": bref, "slot": int(slot)}}
        note = None
        if name and self._can_name(srel):
            top["name"] = name
        elif name:
            note = f"{row['squad']} has no in-game name field in stock, so the new unit gets no in-game name"
        tag = recipe_stats.save(path, f"unit.{key}", top=top, expect="")
        try:
            child = {"key": ent_key}
            if "/" in self._ref(erel):
                child["copy"] = self._ref(erel)                # the loadout's bare name is ambiguous
            recipe_stats.save(path, f"unit.{key}.{nested}", top=child, expect=tag)
            self._proj()
        except Exception:
            os.remove(path)                                    # never leave a recipe the build refuses
            raise
        u = self.unit(key)
        if note:
            u["note"] = note
        return u

    # buildings view (editor expansion spec 10) ------------------------------
    @routes.get("production_buildings")
    def production_buildings(self):
        """Every building with a production menu (stock + this mod's), from the content graph: [{name, title, faction,
        owner, kind, mp, units}], own and changed ones first, then _mp ones."""
        g = self._content()[0]
        rows = []
        for name, node in g.nodes.items():
            n = sum(1 for how, _, _ in g.out.get(name, []) if how == "produces")
            if n and "ebps" in node["kinds"]:
                rows.append({**g.ref(name), "mp": name.endswith("_mp"), "units": n})
        rows.sort(key=lambda x: (x["owner"] == "stock", x["faction"], not x["mp"], x["name"]))
        return rows

    @routes.get("production", "building")
    def production(self, building):
        """One building's production grid as the game reads it after this mod's build: 12 cells, each with every unit
        there (several = variants, each shown by its own unlock), the upgrades each needs, units off the grid
        (value 0 in stock HQs, old slots 0-10), the research list and who builds it."""
        g = self._content()[0]
        own = self._own_building(building)
        if own is not None:
            rel = g.made.get(own.key.lower())
            if rel is None:
                raise RecipeError(f"{own.key} does not build yet: see Check mod")
        else:
            rel = self._pick(building, "ebps")
        rgd = g.attrib.get(rel) or self.bps.load(rel)
        name = graph.bare(rel)

        def unit(n, cell):
            n = graph.bare(n)
            ups = [(u, neg) for u, neg in g.needs(n) if "upgrade" in g.nodes.get(u, {}).get("kinds", ())]
            return {**g.ref(n), "cell": cell, "needs": [g.ref(u) for u, neg in ups if not neg],
                    "needs_not": [g.ref(u) for u, neg in ups if neg]}

        has_menu = build_menu._items(rgd) is not None
        cells = {c: [] for c in build_menu.CELLS}
        off = []
        for c, sq in build_menu.menu(rgd) if has_menu else []:
            (cells[c] if c in cells else off).append(unit(sq, c))
        return {"building": {**g.ref(name), "key": own.key if own is not None else name, "own": own is not None},
                "has_menu": has_menu,
                "cells": [{"cell": c, "units": u} for c, u in cells.items()], "off_grid": off,
                "research": [g.ref(d) for how, d, _ in g.out.get(name, []) if how == "researches"],
                "built_by": sorted((g.ref(s) for how, s, _ in g.inc.get(name, []) if how == "builds"),
                                   key=lambda x: x["name"])}
