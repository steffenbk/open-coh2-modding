"""The Mod Editor's calls (editor spec sections 3-5). No HTTP here: server.py maps /api/<name> to these methods
and pytest calls them directly. Problems raise RecipeError / BuildFailed / LookupError."""
import configparser
import datetime
import json
import ntpath
import os
import time
import tomllib

from .. import _deps  # noqa: F401
from .. import VERSION
from rgd_parser import DT_INTEGER
from .. import build as buildmod
from .. import blender_link, catalog, config, graph, paths, server_items
from .. import play as playmod
from .. import project as projectmod
from ..errors import RecipeError
from ..parts import build_menu, ui  # noqa: F401  build_menu: test_editor_api reads api.build_menu
from ..parts.stats import MAP_BUILDINGS, is_faction_building
from ..stock import Blueprints, StockFS, kind_of
from . import fields, recipe_stats, topics, weapons
from .relic_schema import Schema, default_tools_dir
from .commanders import Commanders
from .compare import Compare
from .history import History
from .packs import Packs
from .tech import Tech
from .abilities import Abilities
from .ingame import InGame
from . import routes
# Task 5 (improvement plan 2026-11-11): weapons, looks and build menus moved to their own mix-ins, the small shared
# helpers to common.py; the helpers stay importable from here (tests read api._is_stock).
from .build_menu_edit import BuildMenus
from .look_edit import LookEdit
from .weapon_edit import WeaponEdit
from .common import (COST, LOADOUT, _TYPE_CODE, _check_key_name, _checked, _etag, _gear,  # noqa: F401
                     _is_own_wav, _is_stock, _sane)


def _ini_get(key):
    cp = configparser.ConfigParser(interpolation=None)         # a '%' in a path must stay a '%'
    try:
        cp.read(config.INI)                                    # config.INI read at call time (tests patch it)
    except (configparser.Error, OSError, UnicodeError):
        return None                                            # a broken ini only loses the remembered values
    return cp.get("editor", key, fallback=None)


def _ini_set(key, val):
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(config.INI)
    if not cp.has_section("editor"):
        cp.add_section("editor")
    cp.set("editor", key, val)
    config._write(cp, config.INI)


def last_project():
    p = _ini_get("project")
    return p if p and os.path.isfile(os.path.join(p, "mod.toml")) else None


class Editor(BuildMenus, WeaponEdit, LookEdit, Tech, Abilities, Commanders, Packs, History, Compare, InGame):
    def __init__(self, game_dir, project_dir, tools_dir=None, cache_dir=None):
        self.game = game_dir
        self.fs = StockFS(game_dir)
        self.bps = Blueprints(self.fs)
        self.rows = catalog.load(game_dir, cache_dir=cache_dir, fs=self.fs)
        self.by_squad = catalog.by_squad(self.rows)
        self.warning = None
        self.schema = None
        if tools_dir:                                          # given with --relic-tools: a wrong one is an error
            try:
                self.schema = Schema(tools_dir)
            except OSError as e:
                raise RecipeError(f"--relic-tools {tools_dir}: {e}") from None
            _ini_set("relic_tools", tools_dir)
        elif tools_dir is None:                                # stored or default folder: the editor works without
            stored = _ini_get("relic_tools")
            for d in (stored, default_tools_dir(game_dir)):
                if not d:
                    continue
                try:
                    self.schema = Schema(d)
                    break
                except OSError:
                    if d == stored:
                        self.warning = (f"the stored Relic Tools folder {d} is not there any more; "
                                        "no help text (start once with --relic-tools <folder>)")
        self._rows_cache = {}
        self._roots = {}
        self._texts = None              # stock text id -> text, read on first use (weapon source names)
        self._proj_cache = (None, None)                        # (project files state, loaded project), M6
        self._sfx_idx = None
        self._graph = (None, None)                             # (project files state, (graph, owned, errors))
        self.cache_dir = cache_dir
        self.project_dir = None
        self.open_project(project_dir)

    # project -----------------------------------------------------------------
    @staticmethod
    def _folder(d, absolute_only):
        """A project folder as an absolute path. Blank is refused (it would mean the server's own cwd). From the
        page (absolute_only) a relative path is refused too: the server's cwd is not what the user sees."""
        if not isinstance(d, str) or not d.strip():
            raise RecipeError("give a project folder")
        d = d.strip()
        if absolute_only and not os.path.isabs(d):
            raise RecipeError(f"{d}: give the full folder path (like C:\\Mods\\my_mod)")
        return os.path.abspath(d)

    @routes.post("project", "dir", absolute_only=True, record=False)
    def open_project(self, d, absolute_only=False):
        d = self._folder(d, absolute_only)
        projectmod.load(d)                                     # BuildFailed with the reasons when broken
        try:
            _ini_set("project", d)                             # only a convenience (last project): never fatal
        except (OSError, configparser.Error):
            pass
        self.project_dir = d
        return self.state()

    @routes.post("new_project", "dir", "id", absolute_only=True, record=False)
    def new_project(self, d, mod_id, absolute_only=False):
        from ..cli import NEW_MOD, NEW_UNITS
        d = self._folder(d, absolute_only)
        if os.path.exists(d):
            raise RecipeError(f"{d} already exists")
        if not projectmod.MOD_ID.fullmatch(mod_id or ""):
            raise RecipeError(f"mod id '{mod_id}': use letters, digits, _ and - only")
        os.makedirs(os.path.join(d, "units"))
        os.makedirs(os.path.join(d, "art"))
        with open(os.path.join(d, "mod.toml"), "w", encoding="utf-8") as f:
            f.write(NEW_MOD.format(id=mod_id))
        with open(os.path.join(d, "units", "units.toml"), "w", encoding="utf-8") as f:
            f.write(NEW_UNITS)
        return self.open_project(d, absolute_only)

    @routes.get("state")
    def state(self):
        return {"project": self.project_dir, "mod_id": self._proj().id, "game": self.game,
                "version": VERSION, "help_text": self.schema is not None, "warning": self.warning,
                "factions": sorted({r["faction"] for r in self.rows if r["faction"]})}

    @routes.get("projects")
    def projects(self):
        """The mod projects beside the open one (folders with a readable mod.toml), for the page's project list."""
        folder = os.path.dirname(self.project_dir)
        out = []
        for name in sorted(os.listdir(folder), key=str.lower):
            d = os.path.join(folder, name)
            try:
                with open(os.path.join(d, "mod.toml"), "rb") as f:
                    mod_id = tomllib.load(f)["mod"]["id"]
            except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError):
                continue
            out.append({"dir": d, "id": str(mod_id), "open": os.path.normcase(d) == os.path.normcase(self.project_dir)})
        return {"folder": folder, "list": out}

    # unit state for the v3 page (editor expansion spec 9 step 3): in progress / finished, last test. Kept beside the
    # recipes in .coh2editor\state.json, not in them: project.FIELDS refuses unknown recipe keys, and _proj skips
    # dot folders, so a write here does not reload the project.
    def _state_file(self):
        return os.path.join(self.project_dir, ".coh2editor", "state.json")

    @routes.get("unit_states")
    def unit_states(self):
        """{key: {"state": "progress" | "finished", "tested": "YYYY-MM-DD HH:MM" or absent}}. A unit with no entry
        counts as finished (made before the steps existed, or by hand)."""
        try:
            with open(self._state_file(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        units = data.get("units") if isinstance(data, dict) else None
        return {str(k): v for k, v in units.items() if isinstance(v, dict)} if isinstance(units, dict) else {}

    @routes.post("unit_state", "key", ("state", None), lambda b: bool(b.get("tested")), record=False)
    def set_unit_state(self, key, state=None, tested=False):
        if state not in (None, "progress", "finished"):
            raise RecipeError(f"unit state is progress or finished, not {state}")
        r = next((x for x in self._proj().recipes if x.parent is None and x.key.lower() == str(key).lower()), None)
        if r is None:
            raise RecipeError(f"no unit '{key}' in this project")
        units = self.unit_states()
        cur = dict(units.get(r.key) or {})
        if state:
            cur["state"] = state
        if tested:
            cur["tested"] = time.strftime("%Y-%m-%d %H:%M")
        units[r.key] = cur
        path = self._state_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            json.dump({"units": units}, f, indent=1, sort_keys=True)
        return units

    def _proj(self):
        """projectmod.load, again only when a project file changed (review M6: one click loaded it several times).
        State: every file's path (load checks art files are there), .toml files by content (a same-size edit in
        the same clock tick still counts)."""
        state = [self.project_dir]
        for d, dirs, files in os.walk(self.project_dir):
            dirs[:] = sorted(x for x in dirs if not x.startswith("."))
            for f in sorted(files):
                full = os.path.join(d, f)
                if f.lower().endswith(".toml"):
                    state.append((full, recipe_stats.etag(full)))
                else:
                    st = os.stat(full)
                    state.append((full, st.st_size, st.st_mtime_ns))
        state = tuple(state)
        if self._proj_cache[0] != state:
            self._proj_cache = (state, projectmod.load(self.project_dir))
        return self._proj_cache[1]

    # stock names ---------------------------------------------------------------
    _WHAT = {"sbps": "squad", "ebps": "entity", "weapon": "weapon", "slot_item": "slot item", "upgrade": "upgrade",
             "abilities": "ability", "commander": "commander", "commander_ability": "commander ability"}

    def _pick(self, ref, kind):
        """Rel path of the stock blueprint of this kind ('sbps' squads, 'ebps' entities and buildings) named by
        ref (bare name or path form). A bare name that also names blueprints of other kinds is fine."""
        r = str(ref).replace("/", "\\").strip("\\")
        if r.lower().endswith(".rgd"):
            r = r[:-4]
        if "\\" in r:
            rel = self.bps.find(ref)
            if kind_of(rel) != kind:
                raise RecipeError(f"{ref} is not a {self._WHAT[kind]}")
            return rel
        hits = [h for h in self.bps.by_name.get(r.lower(), []) if kind_of(h) == kind]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise LookupError(f"no stock {self._WHAT[kind]} '{ref}'")
        raise RecipeError(f"not editable in the editor yet: '{ref}' names {len(hits)} stock {self._WHAT[kind]} "
                          "blueprints of the same kind")

    def _ref(self, rel):
        """What to write into a recipe for stock blueprint rel: the bare name, or the path form when the bare
        name is ambiguous (the build's find refuses an ambiguous bare name)."""
        name = ntpath.basename(rel)[:-4].lower()
        if len(self.bps.by_name.get(name, [])) == 1:
            return name
        return rel[len("attrib\\"):-4].replace("\\", "/")

    @staticmethod
    def _bare(ref):
        b = ntpath.basename(str(ref).replace("/", "\\"))
        return b[:-4] if b.lower().endswith(".rgd") else b

    def _loadout(self, squad_rel):
        """Bare name of the squad's first soldier/vehicle (bare name in the dump 2026-10-05, conscript_soldier_mp)."""
        ent = ntpath.basename(str(paths.resolve(self.bps.load(squad_rel).root, LOADOUT).value).replace("/", "\\"))
        return ent[:-4] if ent.lower().endswith((".lua", ".rgd")) else ent

    def _can_name(self, squad_rel):
        """False for the stock squads without a screen_name text field (68 of 474 sbps,
        probes/probe_nameless_squads.py 2026-10-06): the build cannot give them a name."""
        e = ui.find_leaf(ui.ui_table(self.bps.load(squad_rel), "sbps"), "screen_name")
        return e is not None and e.type == DT_INTEGER

    def _stock_fields(self, rel):
        if rel not in self._rows_cache:
            if kind_of(rel) == "weapon":
                rows = fields.blueprint_fields(self.bps.load(rel).root, self.schema, fields.WEAPON_COMMON,
                                               fields.WEAPON_TEMPLATE)
            elif rel.lower().startswith(MAP_BUILDINGS):
                rows = fields.blueprint_fields(self.bps.load(rel).root, self.schema, fields.BUILDING_COMMON)
            elif is_faction_building(rel):
                rows = fields.blueprint_fields(self.bps.load(rel).root, self.schema, fields.BUILT_COMMON)
            else:
                rows = fields.blueprint_fields(self.bps.load(rel).root, self.schema)
            self._rows_cache[rel] = rows
        return self._rows_cache[rel]

    # lists -------------------------------------------------------------------
    def _row(self, squad, mode, name=None):
        r = self.by_squad.get(squad.lower(), {})
        return {"squad": squad, "name": name or r.get("name", ""), "faction": r.get("faction", ""),
                "kind": r.get("kind", ""), "building": r.get("building"), "cost": r.get("cost", {}), "mode": mode}

    @routes.get("units", ("q", ""), ("faction", ""), ("kind", ""), lambda q: q.get("all") == "1")
    def units(self, q="", faction="", kind="", every=False):
        """every=False: stock list shows multiplayer squads (_mp) only; campaign, demo and other squads only on
        request (UX audit 2026-10-24: 103 of 325 stock rows were those, with look-alike names)."""
        t = (q or "").lower()
        mine, keys = [], set()
        for r in self._proj().recipes:
            if r.parent is not None:
                continue
            if r.category == "building":                       # a map or unit-built building of the mod
                mine.append({"squad": r.key, "name": r.text.get("screen_name") or r.key, "faction": "",
                             "kind": "building", "building": None, "cost": {}, "mode": "new",
                             "build_by": r.build_by, "pack": r.pack})
                keys.add(r.key.lower())
                continue
            src = self._bare(r.copy or r.stock or r.key)       # a path-form copy/stock lists like a bare one
            if src.lower() not in self.by_squad:
                continue                                       # stock entity tables show under their squad
            row = self._row(src, "new" if r.copy else "stock", r.text.get("screen_name"))
            row["squad"] = r.key
            row["pack"] = r.pack
            if r.build_at:
                row["building"] = self._bare(r.build_at["building"])
            mine.append(row)
            keys.add(r.key.lower())
        tops = {r.key.lower() for r in self._proj().recipes if r.parent is None}
        for x in self.rows:                                    # stock squad changed only through its entity table
            if x["squad"].lower() not in keys and str(x.get("entity", "")).lower() in tops:
                mine.append(self._row(x["squad"], "stock"))
                keys.add(x["squad"].lower())
        stock =[self._row(x["squad"], None) for x in self.rows
                 if x["squad"].lower() not in keys
                 and (every or x["squad"].lower().endswith("_mp"))
                 and (not t or t in (x.get("name") or "").lower() or t in x["squad"].lower())
                 and (not faction or x["faction"] == faction) and (not kind or x["kind"] == kind)]
        return {"mine": mine, "stock": stock[:300]}

    # one unit ----------------------------------------------------------------
    @staticmethod
    def _category(r):
        """Name of the top-level TOML table that holds recipe r ('unit' for what the editor writes)."""
        with open(r.file, "rb") as f:
            data = tomllib.load(f)
        return next((c for c, t in data.items() if isinstance(t, dict) and r.key in t), "unit")

    @routes.get("unit", "key")
    def unit(self, key):
        proj = self._proj()
        tops = {r.key.lower(): r for r in proj.recipes if r.parent is None}
        r = tops.get(key.lower())
        if r is not None and r.category == "building":
            return self._building(r)
        mode = "new" if r is not None and r.copy else "stock"
        src = self._pick(r.copy if mode == "new" else (r.stock if r is not None and r.stock else key), "sbps")
        cat = self._category(r) if r is not None else "unit"
        file = r.file if r is not None else os.path.join(self.project_dir, "units", f"{key}.toml")
        ent_stock = self._loadout(src)
        squad = {"table": f"{cat}.{key}", "key": key, "rel": src, "file": file, "shared": False,
                 "fields": fields.merge_own(self._stock_fields(src), r.set if r is not None else {})}
        entity, er = None, None
        if mode == "new":
            child = next((c for c in proj.recipes if c.parent is r), None)
            if child is not None:
                with open(r.file, "rb") as f:
                    body = tomllib.load(f)[cat][r.key]
                nested = next(n for n in projectmod.NESTED if n in body)
                erel = self._pick(child.copy or ent_stock, "ebps")
                entity = {"table": f"{cat}.{r.key}.{nested}", "key": child.key, "rel": erel, "file": r.file,
                          "shared": False, "fields": fields.merge_own(self._stock_fields(erel), child.set)}
        else:
            er = tops.get(str(ent_stock).lower())
            erel = self._pick(er.stock if er is not None and er.stock else ent_stock, "ebps")
            ecat = self._category(er) if er is not None else "unit"
            entity = {"table": f"{ecat}.{ent_stock}", "key": ent_stock, "rel": erel,
                      "file": er.file if er is not None else file, "shared": True,
                      "fields": fields.merge_own(self._stock_fields(erel), er.set if er is not None else {})}
        files = {squad["file"]} | ({entity["file"]} if entity else set())
        row = self.by_squad.get(self._bare(r.copy if mode == "new" else key).lower(), {})
        changed = r is not None or (entity is not None and entity["shared"] and er is not None)
        out = {"key": key, "mode": mode if changed else None,
                "name": (r.text.get("screen_name") if r is not None else None) or row.get("name", ""),
                "building": row.get("building"), "faction": row.get("faction", ""),
                "build_at": r.build_at if r is not None else None,
                "can_name": self._can_name(src), "squad": squad, "entity": entity,
                "blender_asset": blender_link.asset_of(self.project_dir, key)[0] if mode == "new" else None,
                "pack": r.pack if r is not None else None,
                "etags": {f: recipe_stats.etag(f) for f in files}}
        out["topics"] = topics.of(out)
        return out

    @routes.post("save", "key", "part", "changes", "etag", record="Saved {key}")
    def save(self, key, part, changes, etag):
        u = self.unit(key)
        p = u["squad"] if part == "squad" else u["entity"] if part == "entity" else None
        if p is None:
            raise RecipeError("nothing to save: this unit has no soldier/vehicle table")
        rows = {r["path"]: r for r in p["fields"]}
        raw_cost = None
        sets, top = {}, {}
        for path, text in changes.items():
            row = rows.get(path)
            if row is None:
                raise RecipeError(f"no field '{path}' in {p['rel']}")
            v = None if text is None else _sane(row, _checked(row, fields.parse_value(row, text)))
            if v is not None and _is_stock(row, v):
                v = None
            res = path[len(COST):] if path.startswith(COST) else None
            if res in projectmod.RESOURCES:
                if raw_cost is None:
                    raw_cost = dict(self._raw(p["file"], p["table"]).get("cost") or {})
                if v is None:
                    raw_cost.pop(res, None)
                else:
                    raw_cost[res] = v
                top["cost"] = raw_cost or None
                sets[path] = None                              # a stale set line would only repeat the cost key
            else:
                sets[path] = v
        if (p["shared"] or u["mode"] != "new") and (top or any(v is not None for v in sets.values())):
            raw = self._raw(p["file"], p["table"])
            ref = self._ref(p["rel"])
            if "/" in ref and not raw.get("stock") and not raw.get("copy"):
                top["stock"] = ref                             # the build cannot find an ambiguous bare name
        recipe_stats.save(p["file"], p["table"], top=top, sets=sets, expect=_etag({p["file"]: etag}, p["file"]))
        return self.unit(key)

    # weapons (v2) ------------------------------------------------------------
    def _stock_root(self, kind, name):
        """Root of the one stock blueprint of kind named name, weapons.AMBIGUOUS for 2+, else None
        (weapons.item_sources load; read only)."""
        k = (kind, str(name).lower())
        if k not in self._roots:
            hits = [h for h in self.bps.by_name.get(k[1], []) if kind_of(h) == kind]
            self._roots[k] = (self.bps.load(hits[0]).root if len(hits) == 1
                              else weapons.AMBIGUOUS if hits else None)
        return self._roots[k]

    def _own(self, proj):
        """{lower key: {key, category, source, set}} of the top-level recipes (weapons.item_rows)."""
        tops = [r for r in proj.recipes if r.parent is None]
        cats = {}
        for f in {r.file for r in tops}:
            with open(f, "rb") as fh:
                for c, t in tomllib.load(fh).items():
                    if isinstance(t, dict):
                        for k in t:
                            cats.setdefault((f, k), c)
        return {r.key.lower(): {"key": r.key, "category": cats.get((r.file, r.key), "unit"),
                                "source": self._bare(r.copy or r.stock or r.key).lower(), "set": r.set}
                for r in tops}

    def _recipe(self, k):
        return next((r for r in self._proj().recipes if r.key.lower() == str(k).lower()), None)

    # mod overview (v3 page): the table's numbers for every own unit in one call ------------------------------
    _OV = {"men": "squad_loadout_ext.unit_list[0].num", "mp": COST + "manpower", "fu": COST + "fuel",
           "hp": "health_ext.hitpoints", "speed": "moving_ext.speed_max"}

    @routes.get("overview")
    def overview(self):
        states = self.unit_states()
        out = []
        for m in self.units()["mine"]:
            key = m["squad"]
            row = {"key": key, "name": m["name"] or key, "faction": m["faction"], "kind": m["kind"], "mode": m["mode"],
                   "building": m.get("building"), "state": (states.get(key) or {}).get("state", "finished"),
                   "tested": (states.get(key) or {}).get("tested"), "pack": m.get("pack", "")}
            try:
                u = self.unit(key)
                row["faction"] = u["faction"] or row["faction"]
                sq, ent = u["squad"], u["entity"]
                body = ent or sq                                   # cost, health, speed: soldier/vehicle or building
                row.update({k: self._now_stock(sq if k == "men" else body, p) for k, p in self._OV.items()})
                parts = [sq] + ([ent] if ent else [])
                links = {r.key.lower() for r in self._proj().recipes}     # a link to an own copy is no stat change
                row["changed"] = row["stats_changed"] = sum(
                    f["own"] is not None and str(f["own"]).lower() not in links for p in parts for f in p["fields"])
                row["blender"] = bool(u.get("blender_asset"))
                row["copies"] = 0
                row["weapon"] = None
                if u.get("kind") != "building" and ent:
                    for i, g in enumerate(self._weapon_groups(key)[2]):
                        if i and not g["copy"]:
                            continue                               # only the first weapon and own copies are read
                        w = self.weapon(key, g["weapon"])
                        if i == 0:
                            row["weapon"] = {"name": g["weapon"], "copy": g["copy"],
                                             "dmg": self._now_stock(w["part"], "weapon_bag.damage.max"),
                                             "range": self._now_stock(w["part"], "weapon_bag.range.max")}
                        if g["copy"]:
                            row["copies"] += 1
                            row["changed"] += sum(f["own"] is not None for f in w["part"]["fields"])
            except (RecipeError, LookupError, OSError) as e:
                row["error"] = str(e)
            out.append(row)
        return out

    @staticmethod
    def _backup(files):
        out = {}
        for f in files:
            if os.path.isfile(f):
                with open(f, "rb") as fh:
                    out[f] = fh.read()
            else:
                out[f] = None
        return out

    @staticmethod
    def _restore(saved):
        for f, data in saved.items():
            if data is None:
                if os.path.exists(f):
                    os.remove(f)
            else:
                with open(f, "wb") as fh:
                    fh.write(data)

    @staticmethod
    def _raw(path, table):
        if not os.path.isfile(path):
            return {}
        with open(path, "rb") as f:
            d = tomllib.load(f)
        for part in table.split("."):
            d = d.get(part, {}) if isinstance(d, dict) else {}
        return d if isinstance(d, dict) else {}

    @routes.post("open_folder", ("path", ""), record=False)
    def open_folder(self, path, opener=None):
        """Show a project folder in Explorer (UX audit #21: where the repaint PNGs are, where own WAVs go). path is
        project-relative (a folder or a file in it); "sounds" is made when missing. Nothing outside the project."""
        root = os.path.normcase(os.path.abspath(self.project_dir))
        full = os.path.abspath(os.path.join(self.project_dir, str(path or "")))
        if not (os.path.normcase(full) + os.sep).startswith(root + os.sep):
            raise RecipeError("only folders inside the project can be opened")
        if os.path.normcase(full) == os.path.normcase(os.path.join(self.project_dir, "sounds")):
            os.makedirs(full, exist_ok=True)
        if os.path.isfile(full):
            full = os.path.dirname(full)
        if not os.path.isdir(full):
            raise RecipeError(f"{path} is not there (yet)")
        (opener or os.startfile)(full)
        return {"messages": [{"type": "result", "msg": "Opened " + (os.path.relpath(full, self.project_dir)
                                                                     if full != self.project_dir else "the project")}]}

    @routes.post("open_blender", ("key", None), record=False)
    def open_blender(self, key=None, **kw):
        """ "Open in Blender": the project, and the unit's asset + .blend when the add-on exported it (blender_link)."""
        r = blender_link.open_in_blender(self.project_dir, key or None, **kw)
        return {"messages": [{"type": "result", "msg": r["msg"]}]}

    # check mod: content graph + validation (editor expansion spec 5.2, Phase 1c) ---------------------------------
    def _content(self):
        """(graph, owned names, dry-build errors, dry-build warnings), again only when a project file changed. The first call per game
        version reads the stock links (minutes; cached in the config folder like the catalog)."""
        self._proj()
        state = self._proj_cache[0]
        if self._graph[0] != state:
            self._graph = (state, graph.for_project(self.project_dir, self.game, self.cache_dir, fs=self.fs,
                                                     bps=self.bps))
        return self._graph[1]

    @routes.get("check")
    def check(self):
        """Everything a build would refuse plus the content checks (nothing makes a unit, a requirement nothing
        hands out, requirement loops), and each own blueprint's links for the page."""
        g, owned, errors, warnings = self._content()
        issues = []
        for e in errors:
            where = os.path.relpath(e.file, self.project_dir) if e.file else ""
            issues.append({"level": "error", "name": "", "title": "", "msg": e.msg,
                           "where": f"{where}:{e.line}" if where and e.line else where})
        for r, msg in warnings:                        # odd values (sanity.py): built anyway
            where = os.path.relpath(r.file, self.project_dir) if r.file else ""
            issues.append({"level": "warning", "name": r.key.lower(), "title": g.label(r.key.lower()), "msg": msg,
                           "where": where})
        issues += graph.check(g, owned)
        order = {"new": 0, "changed": 1}
        objects = sorted((g.links(n) for n in owned), key=lambda o: (order.get(o["node"]["owner"], 2),
                                                                     o["node"]["kind"], o["node"]["name"]))
        return {"issues": issues, "objects": objects, "built": not errors}

    @routes.get("etags", lambda q: q.get("files", "").split("|"))
    def etags(self, files):
        """{file: version} of the project files the page holds (UX audit #11: the page notices a Blender export or a
        hand edit). Files outside the project are left out."""
        root = os.path.normcase(os.path.abspath(self.project_dir))
        out = {}
        for f in files:
            if f and os.path.normcase(os.path.abspath(f)).startswith(root + os.sep):
                out[f] = recipe_stats.etag(f)
        return out

    @routes.get("links", "name")
    def links(self, name):
        """One blueprint's links (stock or own): what it makes, needs and uses, and what makes, needs or uses it."""
        g = self._content()[0]
        if name.lower() not in g.nodes:
            raise RecipeError(f"no blueprint '{name}' in the game or this mod")
        return g.links(name)

    # build / play ------------------------------------------------------------
    # build / play: one plain headline first, the engine's report as folded "detail" lines (UX audit 2026-10-24:
    # a build answered with 60+ lines of blueprint ids and no "it worked")
    @staticmethod
    def _details(res):
        return [{"type": "detail", "msg": m} for m in res.report]

    @staticmethod
    def _warned(head, res):
        """The headline plus the build's odd-value warnings (sanity.py), which do not stop it."""
        w = list(res.warnings)
        if not w:
            return head
        return head + f" {len(w)} warning{'s' if len(w) > 1 else ''}: {w[0]}" + (" (and more in Check mod)" if len(w) > 1 else "")

    @routes.post("build", record=False)
    def build(self, out_root=None):
        t = time.monotonic()
        res = buildmod.build(self.project_dir, self.game, out_root=out_root, check_game=out_root is None)
        head = (f"Build OK in {time.monotonic() - t:.0f} s: mod '{os.path.basename(res.mod_dir)}' is ready. "
                "Test in game starts the game with it.")
        return {"messages": [{"type": "result", "msg": self._warned(head, res)}] + self._details(res)}

    @routes.get("settings")
    def settings(self):
        """The folders the editor uses (Settings dialog). The game folder comes from the start command or coh2mod.ini
        [game] and changes only with a restart; the play folders are the ones Test in game uses."""
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(config.INI)
        out = {"game": self.game, "ini": config.INI}
        for key, exe, label in config.PLAY:
            d = cp.get("play", key, fallback="")
            out[key] = {"dir": d, "label": label, "exe": exe, "ok": bool(d) and os.path.isfile(os.path.join(d, exe))}
        return out

    @routes.post("settings", ("server", ""), ("battleserver", ""), record=False)
    def save_settings(self, server, battleserver):
        dirs = {"server": (server or "").strip().strip('"'), "battleserver": (battleserver or "").strip().strip('"')}
        for key, exe, label in config.PLAY:
            if not dirs[key]:
                raise RecipeError(f"give the {label}")
            if not os.path.isfile(os.path.join(dirs[key], exe)):
                raise RecipeError(f"{dirs[key]}: no {exe} in this folder (the {label})")
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(config.INI)
        cp["play"] = dirs
        config._write(cp, config.INI)
        return self.settings()

    @routes.post("play", record=False)
    def play(self):
        try:
            server, bs = config.play_dirs(ini=config.INI, ask=None)
        except RecipeError as e:                               # the engine text names --server of "coh2mod play"
            if "not set" in str(e):
                raise RecipeError("Test in game needs the private server and BattleServer folders once: set them in "
                                  "Settings (top bar)") from None
            raise RecipeError(f"{e}: fix the folder in Settings (top bar)") from None
        t = time.monotonic()
        playmod.wait_for_exit("RelicCoH2.exe")                 # a just-closed game lingers a few seconds
        res = buildmod.build(self.project_dir, self.game)
        server_items.apply(res.mod_dir, server, self.game)     # own commanders; a mod without any gets the stock list
        mod_id = os.path.basename(res.mod_dir)
        since = datetime.datetime.now()
        playmod.play(self.game, mod_id, server, bs)
        self._watch_game(mod_id, [r.key for r in self._proj().recipes], since)    # game log once the game closes
        head = (f"Build OK in {time.monotonic() - t:.0f} s; Company of Heroes 2 is starting with mod '{mod_id}'. "
                "Your new units are in the build menus you picked. When you close the game, the editor reads its "
                "log (In-game checks).")
        return {"messages": [{"type": "result", "msg": self._warned(head, res)}] + self._details(res)}
