"""Tech pages of the Mod Editor (editor expansion spec 11.2, Phase 3e): requirement trees on units, buildings and
upgrades, and the Upgrades view. A mixin of api.Editor: it uses the Editor's project, stock and graph helpers."""
import collections
import os

from .. import graph, paths
from .. import project as projectmod
from ..errors import RecipeError
from ..parts import requires as reqmod
from ..recipe_edit import _section
from . import recipe_stats
from . import routes

UP = "upgrade_bag.time_cost."
UP_RESOURCES = ("manpower", "fuel", "munition", "command")
LEAF_OF = {t: k for k, t in reqmod.LEAF_TYPE.items()}
GROUP_OF = {t: k for k, t in reqmod.GROUP_TYPE.items()}
# recipe table -> blueprint kinds it may name ([unit.*] also changes stock buildings)
KINDS = {"unit": ("sbps", "ebps"), "building": ("ebps",), "upgrade": ("upgrade",), "ability": ("abilities",)}
WORD = {"upgrade": "player upgrade", "squad_upgrade": "squad upgrade", "entity_upgrade": "unit upgrade",
        "building": "building", "race": "faction", "veterancy": "veterancy rank"}
VALUE_FIELDS = ("upgrade_name", "structure_name", "race", "veterancy_rank")


def _kids(e):
    return {(c.name or "").lower(): c for c in e.value} if isinstance(e.value, list) else {}


def _num(v):
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def stock_text(e, names):
    """One stock requirement node as plain words; names gets the blueprints it names (for links)."""
    kids = _kids(e)
    ref = kids.get("$ref")
    typ = graph.bare(ref.value) if ref is not None else "?"
    if typ in GROUP_OF:
        lst = kids.get("requirements") or kids.get("requirement_table")
        parts = [stock_text(x, names) for x in (lst.value if lst is not None and isinstance(lst.value, list) else [])]
        g = GROUP_OF[typ]
        if g == "not":
            return "not " + (parts[0] if len(parts) == 1 else "(" + " and ".join(parts) + ")")
        if len(parts) == 1:
            return parts[0]
        return "(" + f" {'and' if g == 'all' else 'or'} ".join(parts) + ")"
    if typ in LEAF_OF:
        k = LEAF_OF[typ]
        v = next((kids[n].value for n in VALUE_FIELDS if n in kids), "")
        if isinstance(v, str):
            v = graph.bare(v)
            if k not in ("race",):
                names.append(v)
        present = kids.get("is_present")
        most = kids.get("max_completed")
        neg = (present is not None and present.value is False) or (most is not None and most.value == 0)
        count = kids.get("required_structure_count")
        n = f" x{count.value}" if count is not None and count.value not in (None, 1) else ""
        return ("not " if neg else "") + f"{WORD[k]} {_num(v)}{n}"
    return typ.replace("required_", "").replace("_", " ")          # resource, in territory, slot item, ...


TREE_DEPTH, TREE_ROWS = 4, 150         # tech tree: levels back, rows in all (a stock HQ chain stays far below)
GET_WORD = {"produces": "produced at", "builds": "built by", "researches": "researched at"}
GIVERS = ("abilities", "commander", "commander_ability", "upgrade")


def _tree_kind(g, n):
    kinds = g.nodes.get(n, {}).get("kinds", ())
    if "sbps" in kinds:
        return "squad"
    if "upgrade" in kinds:
        return "upgrade"
    if "ebps" in kinds and graph._is_building(g, n):
        return "building"
    return ""


def _get(g, n):
    """{produced at / built by / researched at: [refs], also from: [abilities, commanders, upgrades naming it]}."""
    out = collections.defaultdict(set)
    up = "upgrade" in g.nodes.get(n, {}).get("kinds", ())
    for how, src, _ in g.inc.get(n, []):
        if src == n:
            continue
        kinds = set(g.nodes.get(src, {}).get("kinds", ()))
        if how in GET_WORD:
            out[GET_WORD[how]].add(src)
        elif how == "uses" and kinds & set(GIVERS):
            out["also from"].add(src)
        elif how == "uses" and up and "sbps" in kinds:
            out["bought on"].add(src)                  # a squad upgrade: its button sits on the squad
    return {k: [g.ref(x) for x in sorted(v)] for k, v in sorted(out.items())}


def _needs(g, n):
    """[(target, requires | requires_any, negated)] of the gating links of one blueprint, each target once."""
    seen = {}
    for how, dst, neg in g.out.get(n, []):
        if how in ("requires", "requires_any") and dst != n and (dst, neg) not in seen:
            seen[(dst, neg)] = how
    return [(dst, how, neg) for (dst, neg), how in sorted(seen.items())]


def _flags(g, n, owned):
    """Plain problem tags of one tree row (the Check mod rules, graph.check)."""
    node = g.nodes.get(n)
    if node is None:
        return ["missing"]
    k = _tree_kind(g, n)
    if k == "upgrade" and not g.given(n):
        script = node["owner"] == "stock" and n not in owned and (node["faction"] in graph.SCRIPT_FOLDERS or any(
            how in ("requires", "requires_any") and src not in owned for how, src, _ in g.inc.get(n, [])))
        return ["script" if script else "not given"]
    if k in ("squad", "building") and not g.made_by(n):
        return ["not made"]
    return []


def _clean(req):
    """The page's requires dict in the order a modder reads it: the tree first, then show / keep_stock."""
    out = {k: v for k, v in req.items() if k not in ("show", "keep_stock")}
    if req.get("show", "greyed") != "greyed":
        out["show"] = req["show"]
    if req.get("keep_stock", True) is False:
        out["keep_stock"] = False
    return out


class Tech:
    # requirement trees ---------------------------------------------------------
    def _tech_target(self, key):
        """(recipe or None, table, file, stock rel, kind) of a unit / building / upgrade key."""
        r = next((x for x in self._proj().recipes if x.parent is None and x.key.lower() == (key or "").lower()), None)
        if r is not None:
            cat = self._category(r) if r.category != "building" else "building"
            if cat not in KINDS:
                raise RecipeError(f"{key} is a {cat}: requirements go on units, buildings, upgrades and abilities")
            src = r.copy or r.stock or r.key
            for kind in KINDS[cat]:
                try:
                    return r, f"{cat}.{r.key}", r.file, self._pick(src, kind), kind
                except (LookupError, RecipeError):
                    continue
            raise LookupError(f"no stock blueprint '{src}' for [{cat}.{r.key}]")
        for cat, kind in (("unit", "sbps"), ("upgrade", "upgrade")):
            try:
                rel = self._pick(key, kind)
            except (LookupError, RecipeError):
                continue
            return None, f"{cat}.{key}", os.path.join(self.project_dir, "units", f"{key}.toml"), rel, kind
        raise LookupError(f"no unit, building or upgrade '{key}' in the game or this mod")

    @routes.get("requires", "key")
    def requires(self, key):
        """{own: the recipe's requires (TOML form) or None, stock: the copied / stock gating list as words}."""
        r, table, file, rel, kind = self._tech_target(key)
        own = self._raw(file, table).get("requires") if r is not None else None
        lst = reqmod.holder(self.bps.load(rel), kind, add=False)
        stock = []
        for e in lst.value if lst is not None else []:
            names = []
            text = stock_text(e, names)
            reason = _kids(e).get("reason")
            stock.append({"text": text, "names": names,
                          "hidden": reason is not None and reason.value == "usage_and_display"})
        return {"key": key, "kind": kind, "table": table, "file": file, "own": own, "stock": stock,
                "etag": recipe_stats.etag(file)}

    @routes.post("save_requires", "key", ("requires", None), "etag", record="Requirements of {key}")
    def save_requires(self, key, req, etag):
        """Write requires = { ... } on the recipe's table (one line), or remove it (req None). A hand-written
        [<table>.requires] sub-table is replaced. Checked like the build checks it before anything is written."""
        r, table, file, rel, kind = self._tech_target(key)
        if req is not None:
            errs = []
            if projectmod._requires(req, lambda msg, where=None: errs.append(msg)) is None or errs:
                raise RecipeError("; ".join(errs) or "requires: nothing to write")
            req = _clean(req)
        elif r is None:
            return self.requires(key)                          # nothing written yet, nothing to remove
        old = None
        if os.path.isfile(file):
            with open(file, "rb") as f:
                old = f.read()
        try:
            expect = etag
            if old is not None and _section(old.decode("utf-8-sig").splitlines(), table + ".requires"):
                expect = recipe_stats.drop_table(file, table + ".requires", expect=expect)
            top = {"requires": req}
            if req is not None and (r is None or not (r.copy or r.stock)) and "/" in self._ref(rel):
                top["stock"] = self._ref(rel)                  # the build cannot find an ambiguous bare name
            recipe_stats.save(file, table, top=top, expect=expect)
            self._proj()
        except Exception:
            if old is not None and recipe_stats.etag(file) != etag:
                with open(file, "wb") as f:                    # never leave half a change (dropped sub-table)
                    f.write(old)
            raise
        return self.requires(key)

    @routes.get("tech_names")
    def tech_names(self):
        """Names for the requirement / research pickers: upgrades and buildings (game + this mod)."""
        g = self._content()[0]
        ups, blds = [], []
        for n, node in g.nodes.items():
            if "upgrade" in node["kinds"]:
                ups.append({"name": n, "title": node["title"], "faction": node["faction"], "owner": node["owner"]})
            elif "ebps" in node["kinds"] and any(how in ("produces", "researches") for how, _, _ in g.out.get(n, [])):
                blds.append({"name": n, "title": node["title"], "faction": node["faction"], "owner": node["owner"]})
        for r in self._own_buildings():
            if r.key.lower() not in {b["name"] for b in blds}:
                blds.append({"name": r.key.lower(), "title": r.text.get("screen_name", ""), "faction": "",
                             "owner": "new"})
        key = lambda x: (x["owner"] == "stock", not x["name"].endswith("_mp"), x["name"])     # noqa: E731
        return {"upgrades": sorted(ups, key=key), "buildings": sorted(blds, key=key)}

    @routes.get("upgrade_owners", lambda q: q.get("names", "").split("|"))
    def upgrade_owners(self, names):
        """{name: upgrade_bag.owner_type} (player / self / entity_in_squad; "" when unknown) for the requirement
        pickers: a player requirement only counts player upgrades, squad / unit ones only "self" upgrades, as the
        build warns (parts.requires._check)."""
        out = {}
        for n in names:
            n = (n or "").strip().lower()
            if not n or n in out:
                continue
            r = next((x for x in self._own_upgrades() if x.key.lower() == n), None)
            try:
                rel = self._pick(r.copy or r.stock or r.key, "upgrade") if r is not None else self._pick(n, "upgrade")
                out[n] = paths.resolve(self.bps.load(rel).root, "upgrade_bag.owner_type").value or ""
            except (LookupError, RecipeError, paths.PathError):
                out[n] = ""
        return out

    # tech tree view (spec 11.3) -------------------------------------------------
    @routes.get("tech_items")
    def tech_items(self):
        """Every squad, building and upgrade for the Tech tree list: own and changed first, then _mp ones."""
        g = self._content()[0]
        rows = []
        for n, node in g.nodes.items():
            k = _tree_kind(g, n)
            if k:
                rows.append({**g.ref(n), "kind": k, "mp": n.endswith("_mp")})
        rows.sort(key=lambda x: (x["owner"] == "stock", x["faction"], not x["mp"], x["name"]))
        return rows

    @routes.get("tech_tree", "name")
    def tech_tree(self, name):
        """How one squad / building / upgrade comes into a match and what it needs, going back (spec 11.3)."""
        g, owned = self._content()[:2]
        name = (name or "").lower()
        if name not in g.nodes:
            raise RecipeError(f"no unit, building or upgrade '{name}' in the game or this mod")
        budget = [TREE_ROWS]

        def step(n, path):
            budget[0] -= 1
            row = {"node": g.ref(n), "get": _get(g, n), "flags": _flags(g, n, owned), "needs": []}
            for dst, how, neg in _needs(g, n):
                if neg or not _tree_kind(g, dst):              # a lock-out, or a slot item / ability check:
                    row["needs"].append({"node": g.ref(dst), "how": how, "neg": neg, "cut": ""})   # not a path
                elif dst in path:
                    row["needs"].append({"node": g.ref(dst), "how": how, "neg": neg, "cut": "loop"})
                elif len(path) > TREE_DEPTH or budget[0] <= 0:
                    row["needs"].append({"node": g.ref(dst), "how": how, "neg": neg, "cut": "deep"})
                else:
                    row["needs"].append({**step(dst, path + [dst]), "how": how, "neg": False, "cut": ""})
            return row
        tree = step(name, [name])
        opens = collections.defaultdict(list)
        for how, src, neg in g.inc.get(name, []):
            if how in ("requires", "requires_any") and src != name:
                opens["locks out" if neg else "unlocks"].append(src)
        for how, dst, neg in g.out.get(name, []):
            if how in ("produces", "builds", "researches") and dst != name:
                opens[how].append(dst)
        tree["opens"] = {k: [g.ref(x) for x in sorted(set(v))] for k, v in sorted(opens.items())}
        tree["cut_rows"] = budget[0] <= 0
        return tree

    # upgrades ------------------------------------------------------------------
    def _own_upgrades(self):
        return [r for r in self._proj().recipes if r.parent is None and r.category == "upgrade"]

    @routes.get("upgrades")
    def upgrades(self):
        """{own: this mod's [upgrade.*] recipes, stock: every game upgrade} for the Upgrades view."""
        g = self._content()[0]
        own = [{"key": r.key, "name": r.text.get("screen_name") or g.label(r.key.lower()),
                "mode": "new" if r.copy else "stock", "copy": self._bare(r.copy) if r.copy else "",
                "faction": g.ref(r.key.lower())["faction"], "pack": r.pack} for r in self._own_upgrades()]
        keys = {r.key.lower() for r in self._own_upgrades()}
        stock = [{**g.ref(n), "mp": n.endswith("_mp")} for n, node in g.nodes.items()
                 if "upgrade" in node["kinds"] and node["owner"] == "stock" and n not in keys]
        stock.sort(key=lambda x: (x["faction"], not x["mp"], x["name"]))
        return {"own": own, "stock": stock}

    @routes.get("upgrade", "key")
    def upgrade(self, key):
        """One upgrade page: name, cost, research time, research_at (own) / researched at (as the game reads it with
        this mod), owner and requirements."""
        r = next((x for x in self._own_upgrades() if x.key.lower() == (key or "").lower()), None)
        rel = self._pick(r.copy or r.stock or r.key, "upgrade") if r is not None else self._pick(key, "upgrade")
        root = self.bps.load(rel).root

        def stock(p, default=None):
            try:
                return paths.resolve(root, p).value
            except paths.PathError:
                return default
        k = r.key if r is not None else key
        table = f"upgrade.{k}"
        file = r.file if r is not None else os.path.join(self.project_dir, "units", f"{k}.toml")
        raw = self._raw(file, table) if r is not None else {}
        g = self._content()[0]
        ra = raw.get("research_at") or []
        return {"key": k, "mode": ("new" if r.copy else "stock") if r is not None else None,
                "name": (r.text.get("screen_name") if r is not None else None) or g.label(k.lower()),
                "can_name": r is not None and bool(r.copy), "copy": self._bare(r.copy) if r is not None and r.copy else "",
                "rel": rel, "owner": stock("upgrade_bag.owner_type", ""),
                "faction": g.ref(k.lower())["faction"],
                "cost": {res: (raw.get("cost") or {}).get(res) for res in UP_RESOURCES},
                "cost_stock": {res: stock(UP + "cost." + res, 0.0) for res in UP_RESOURCES},
                "time": raw.get("time"), "time_stock": stock(UP + "time_seconds", 0.0),
                "research_at": [ra] if isinstance(ra, str) else list(ra),
                "researched_at": sorted((g.ref(s) for how, s, _ in g.inc.get(k.lower(), []) if how == "researches"),
                                        key=lambda x: x["name"]),
                "requires": self.requires(k), "table": table, "file": file, "etag": recipe_stats.etag(file)}

    @routes.post("new_upgrade", "copy", "key", ("name", ""), record="New upgrade {key}")
    def new_upgrade(self, copy, key, name):
        """Write units\\<key>.toml with [upgrade.<key>] copy + name: an own upgrade made from a game one."""
        from .api import _check_key_name
        _check_key_name(key, name)
        rel = self._pick(copy, "upgrade")
        if any(r.key.lower() == key for r in self._proj().recipes) or key in self.bps.by_name:
            raise RecipeError(f"'{key}' is already used (stock or in this project)")
        path = os.path.join(self.project_dir, "units", f"{key}.toml")
        if os.path.exists(path):
            raise RecipeError(f"{path} already exists")
        top = {"copy": self._ref(rel)}
        if name:
            top["name"] = name
        recipe_stats.save(path, f"upgrade.{key}", top=top, expect="")
        try:
            self._proj()
        except Exception:
            os.remove(path)                                    # never leave a recipe the build refuses
            raise
        return self.upgrade(key)

    @routes.post("save_upgrade", "key", "changes", "etag", record="Saved upgrade {key}")
    def save_upgrade(self, key, changes, etag):
        """changes: any of name, cost {resource: number or None}, time (seconds or None), research_at [buildings]."""
        u = self.upgrade(key)
        top = {}
        for k, v in changes.items():
            if k == "name":
                if not u["can_name"]:
                    raise RecipeError("only your own upgrades (copies) get a new name")
                if any(c in (v or "") for c in "\t\r\n"):
                    raise RecipeError("The in-game name cannot hold a tab or a line break")
                top["name"] = v or None
            elif k == "cost":
                cost = {}
                for res, x in (v or {}).items():
                    if res not in UP_RESOURCES:
                        raise RecipeError(f"unknown cost '{res}' (one of {', '.join(UP_RESOURCES)})")
                    if x is None:
                        continue
                    if not isinstance(x, (int, float)) or isinstance(x, bool) or x < 0:
                        raise RecipeError(f"{res} must be a number 0 or more")
                    if float(x) != float(u["cost_stock"][res] or 0):
                        cost[res] = x
                top["cost"] = cost or None
            elif k == "time":
                if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0):
                    raise RecipeError("research time must be seconds, 0 or more")
                top["time"] = None if v is None or float(v) == float(u["time_stock"] or 0) else v
            elif k == "research_at":
                v = [b for b in (v or []) if b]
                for b in v:
                    if self._own_building(b) is None:
                        self._pick(b, "ebps")                  # LookupError: no such building
                top["research_at"] = v or None
            else:
                raise RecipeError(f"cannot save '{k}' on an upgrade here")
        if u["mode"] is None and any(x is not None for x in top.values()) and "/" in self._ref(u["rel"]):
            top["stock"] = self._ref(u["rel"])
        recipe_stats.save(u["file"], u["table"], top=top, expect=etag)
        self._proj()
        return self.upgrade(u["key"])
