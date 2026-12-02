"""A unit's weapons: the weapon list and page, own weapon copies, save and back to the game's.
Moved out of api.py (improvement plan 2026-11-11 Task 5); Editor mixes it in."""
import ntpath

from .. import catalog, graph, paths
from ..errors import RecipeError
from ..parts.items import UPGRADE_NAME, UPGRADE_SLOT
from ..parts.stats import ITEM_WEAPON
from ..stock import kind_of
from . import fields, recipe_stats, routes, weapons
from .common import _checked, _etag, _is_stock, _sane


class WeaponEdit:
    @staticmethod
    def _chain(g):
        return {k.lower() for row in g["items"] for k in [row["upgrade_copy"], *row["item_copies"].values()] if k}

    def _chain_files(self, g):
        return {r.file for r in (self._recipe(k) for k in self._chain(g)) if r is not None}

    def _free(self, k):
        if k in self.bps.by_name or self._recipe(k) is not None:
            raise RecipeError(f"'{k}' is already used (stock or in this project); rename that one by hand")

    def _weapon_groups(self, key):
        """(unit, its soldier/vehicle part or None, weapon groups: hardpoints + item rows of soldier squads)."""
        u = self.unit(key)
        p = u["entity"]
        if p is None:
            return u, None, []
        proj = self._proj()
        links = {f["path"]: f["own"] for f in p["fields"] if f["own"] is not None}
        rows = []
        if self.by_squad.get(self._bare(u["squad"]["rel"]).lower(), {}).get("kind") == "soldier":
            sq = {f["path"]: f["own"] for f in u["squad"]["fields"] if f["own"] is not None}
            own = self._own(proj)
            stock = {f["path"]: self._bare(str(f["stock"] or "")).lower() for f in u["squad"]["fields"]}
            extra = {}                                         # M2: a stock upgrade linked by hand, or a copy of one
            for q, v in sq.items():
                o = own.get(str(v).lower())
                if not UPGRADE_SLOT.match(q) or o is not None and o["category"] != "upgrade":
                    continue
                name = o["source"] if o is not None else self._bare(str(v)).lower()
                if name and name != stock.get(q):
                    extra[q] = name
            srcs = weapons.item_sources(self.bps.load(u["squad"]["rel"]).root, self._stock_root, extra)
            rows = weapons.item_rows(srcs, sq, own)
        own = {r.key.lower() for r in proj.recipes}
        return u, p, weapons.groups(weapons.slots(self.bps.load(p["rel"]).root), links, own, rows)

    def _group(self, key, weapon):
        u, p, gs = self._weapon_groups(key)
        g = next((g for g in gs if g["weapon"].lower() == str(weapon).lower()), None)
        if g is None:
            raise RecipeError(f"{key} has no weapon slot with {weapon}")
        return u, p, g

    def _copy_users(self, p, r, skip=()):
        """Keys of other recipes that use copy r: link it in their set or copy it (p: this unit's soldier/vehicle;
        skip: lower keys of this weapon's own item/upgrade chain, which name the copy by design)."""
        mine = {p["key"].lower(), *skip}
        # an upgrade_name line is no use of the copy: _name_unfix takes it out with the copy (user 2026-10-09)
        return [x.key for x in self._proj().recipes
                if x is not r and x.key.lower() not in mine
                and (r.key.lower() in {str(v).lower() for q, v in x.set.items() if not UPGRADE_NAME.match(q)}
                     or str(x.copy or x.stock or "").lower() == r.key.lower())]

    @routes.get("weapons", "key")
    def weapons(self, key):
        if self.unit(key).get("kind") == "building":
            raise RecipeError(f"{key} is a map building: it has no weapons of its own")
        u, _, gs = self._weapon_groups(key)
        return {"key": key, "readonly": u["mode"] != "new", "weapons": [dict(g, shown=self._shown(g)) for g in gs]}

    def _title(self, kind, name):
        """In-game name of one stock blueprint ('' when none or ambiguous)."""
        root = self._stock_root(kind, name)
        if root is None or root is weapons.AMBIGUOUS:
            return ""
        if self._texts is None:
            self._texts = catalog.stock_texts(self.game)
        return graph.title_of(root, self._texts)

    def _shown(self, g):
        """Names for the page (UX audit #12): where the weapon comes from in the game's words, and the in-game name
        of the item that carries it (weapons carry no name of their own: 1020 of 1023 stock, 2026-10-25). The engine
        labels stay in "labels" (old page, recipe tools)."""
        src, title = [], ""
        if g["slots"]:
            src.append("carried from the start")
        for r in g["items"]:
            title = title or next((t for t in (self._title("slot_item", i) for i in r["items"]) if t), "")
            if r["upgrade"] is None:
                src.append("carried from the start")
            else:
                src.append("comes with upgrade " + (self._title("upgrade", r["upgrade"]) or r["upgrade"]))
        return {"title": title, "from": list(dict.fromkeys(src))}

    @routes.get("weapon", "key", "weapon")
    def weapon(self, key, weapon):
        u, p, g = self._group(key, weapon)
        wrel = self._pick(g["weapon"], "weapon")
        r = self._recipe(g["copy"]) if g["copy"] else None
        ck = r.key if r is not None else weapons.copy_key(key, g["weapon"])
        cat = self._category(r) if r is not None else "weapon"
        file = r.file if r is not None else p["file"]
        part = {"table": f"{cat}.{ck}", "key": ck, "rel": wrel, "file": file, "shared": False,
                "fields": fields.merge_own(self._stock_fields(wrel), r.set if r is not None else {})}
        users = self._copy_users(p, r, self._chain(g)) if r is not None else []
        files = {file, p["file"], u["squad"]["file"]} | self._chain_files(g)
        return {"key": key, "weapon": g["weapon"], "labels": g["labels"], "shown": self._shown(g), "copy": g["copy"],
                "linked": g["linked"],
                "shared_with": users, "items": g["items"],
                "readonly": u["mode"] != "new" or g["linked"] is not None or bool(users), "part": part,
                "etags": {f: recipe_stats.etag(f) for f in files}}

    @staticmethod
    def _now_stock(part, path):
        """[saved value, stock value] of one field of a part, or None when the part has no such field."""
        f = next((x for x in (part or {}).get("fields", []) if x["path"] == path), None)
        return None if f is None else [f["stock"] if f["own"] is None else f["own"], f["stock"]]

    @routes.post("save_weapon", "key", "weapon", "changes", "etags",
                 make_copy=lambda b: True if b.get("make_copy") else routes.OMIT,
                 record="Saved weapon {weapon} of {key}")
    def save_weapon(self, key, weapon, changes, etags, make_copy=False):
        """make_copy: make the unit's own copy even with no stat change (UX audit 2026-10-24: Sound & look needs the
        copy, and asking for a stat change first was a hidden step)."""
        u, p, g = self._group(key, weapon)
        if u["mode"] != "new":
            raise RecipeError("make a new unit to change its weapons (a stock weapon is shared by every unit "
                              "that uses it)")
        if g["linked"] is not None:
            raise RecipeError(f"{', '.join(g['labels'])} point at {g['linked']} by hand; change that in the "
                              "recipe file")
        w = self.weapon(key, weapon)
        if w["shared_with"]:
            raise RecipeError(f"{w['copy']} is also used by {', '.join(w['shared_with'])}; a change here would "
                              "change those too, so edit it in the recipe file")
        part = w["part"]
        rows = {r["path"]: r for r in part["fields"]}
        sets = {}
        for path, text in changes.items():
            row = rows.get(path)
            if row is None:
                raise RecipeError(f"no field '{path}' in {part['rel']}")
            v = None if text is None else _sane(row, _checked(row, fields.parse_value(row, text)))
            sets[path] = None if v is not None and _is_stock(row, v) else v
        if g["copy"] is not None:
            recipe_stats.save(part["file"], part["table"], sets=sets, expect=_etag(etags, part["file"]))
            return self.weapon(key, weapon)
        if not make_copy and not any(v is not None for v in sets.values()):
            return w                                           # nothing differs from stock: no copy yet
        ck = part["key"]
        self._free(ck)
        sq = u["squad"]
        saved = self._backup({part["file"], p["file"], sq["file"]} | self._chain_files(g) | self._recipe_files())
        tags = dict(etags or {})

        def put(file, table, top=None, sets=None):
            tags[file] = recipe_stats.save(file, table, top=top, sets=sets, expect=_etag(tags, file))
        try:
            put(part["file"], part["table"], top={"copy": self._ref(part["rel"])},
                sets={k: v for k, v in sets.items() if v is not None})
            if g["slots"]:
                put(p["file"], p["table"], sets={s: ck for s in g["slots"]})
            self._write_items(key, g, ck, sq, put)
            self._name_fix(key, tags)
            self._proj()                                       # the build must still read the project
        except Exception:
            self._restore(saved)                               # never leave a copy without its links
            raise
        return self.weapon(key, weapon)

    def _write_items(self, key, g, ck, sq, put):
        """First edit, item part (spec 4): item copies name weapon copy ck; spawn links and upgrade copy leaves name
        the item copies; the squad links the upgrade copy. A copy already there is reused, never made twice."""
        items, ups = {}, {}                                    # stock name (lower) -> copy key, this call
        for row in g["items"]:
            for i in row["items"]:
                if i.lower() in items:
                    continue
                ik = row["item_copies"][i]
                if ik is not None:                             # own item copy without this weapon: set its weapon
                    r = self._recipe(ik)
                    put(r.file, f"{self._category(r)}.{r.key}", sets={ITEM_WEAPON: ck})
                else:
                    ik = weapons.item_key(key, i)
                    self._free(ik)
                    put(sq["file"], f"slot_item.{ik}", top={"copy": self._ref(self._pick(i, "slot_item"))},
                        sets={ITEM_WEAPON: ck})
                items[i.lower()] = ik
            refs = {q: items[i.lower()] for q, i in row["refs"].items()}
            if row["upgrade"] is None:
                put(sq["file"], sq["table"], sets=refs)
                continue
            gk = row["upgrade_copy"] or ups.get(row["upgrade"].lower())
            if gk is None:
                gk = weapons.upgrade_key(key, row["upgrade"])
                self._free(gk)
                src = self._pick(row["upgrade"], "upgrade")
                # rules naming the upgrade itself (engineer_flamethrower_mp, review I1) name the copy
                selfs = {p: gk for p, e in paths.leaves(self.bps.load(src).root)
                         if UPGRADE_NAME.match(p) and self._bare(e.value).lower() == row["upgrade"].lower()}
                put(sq["file"], f"upgrade.{gk}", top={"copy": self._ref(src)}, sets=selfs or None)
                put(sq["file"], sq["table"], sets={row["path"]: gk})
            ups[row["upgrade"].lower()] = gk
            r = self._recipe(gk)
            put(r.file, f"{self._category(r)}.{r.key}", sets=refs)

    @routes.post("weapon_to_stock", "key", "weapon", "etags", record="Weapon {weapon} of {key} back to the game's")
    def weapon_to_stock(self, key, weapon, etags):
        u, p, g = self._group(key, weapon)
        if u["mode"] != "new":
            raise RecipeError("make a new unit to change its weapons")
        if g["copy"] is None:
            raise RecipeError(f"{key} has no own copy of {weapon}")
        r = self._recipe(g["copy"])
        chain = self._chain(g)
        users = self._copy_users(p, r, chain)
        if users:
            raise RecipeError(f"{r.key} is also used by {', '.join(users)}; change those links by hand first")
        for k in sorted(chain):
            c = self._recipe(k)
            us = self._copy_users(p, c, chain | {key.lower()})
            if us:
                raise RecipeError(f"{c.key} is also used by {', '.join(us)}; change those links by hand first")
        sq = u["squad"]
        saved = self._backup({r.file, p["file"], sq["file"]} | self._chain_files(g) | self._recipe_files())
        tags = dict(etags or {})

        def put(file, table, sets):
            tags[file] = recipe_stats.save(file, table, sets=sets, expect=_etag(tags, file))

        def drop(x):
            tags[x.file] = recipe_stats.drop_table(x.file, f"{self._category(x)}.{x.key}", expect=_etag(tags, x.file))
        try:
            if g["slots"]:
                put(p["file"], p["table"], {s: None for s in g["slots"]})
            gone, kept = set(), {}                             # kept: item copy key (lower) -> hand-edited recipe
            for row in g["items"]:
                mine = {i: c for i, c in row["item_copies"].items() if c}
                for c in mine.values():
                    if c.lower() not in kept and c.lower() not in gone and self._hand(self._recipe(c), {ITEM_WEAPON}):
                        kept[c.lower()] = self._recipe(c)
                drop_items = {i for i, c in mine.items() if c.lower() not in kept}
                unset = {q: None for q, i in row["refs"].items() if i in drop_items}
                if row["upgrade"] is None:
                    if unset:
                        put(sq["file"], sq["table"], unset)
                elif row["upgrade_copy"] and row["upgrade_copy"].lower() not in gone:
                    ur = self._recipe(row["upgrade_copy"])
                    # names of own copies (itself, or a sibling's copy from _name_fix) are not hand work
                    selfs = {q for q, v in ur.set.items()
                             if UPGRADE_NAME.match(q) and str(v).lower() not in self.bps.by_name}
                    if unset:
                        put(ur.file, f"{self._category(ur)}.{ur.key}", unset)
                    if not self._hand(self._recipe(ur.key), selfs):   # hand-added upgrade fields keep the copy
                        drop(ur)
                        put(sq["file"], sq["table"], {row["path"]: None})
                        gone.add(ur.key.lower())
                for c in mine.values():
                    if c.lower() not in gone and c.lower() not in kept:
                        drop(self._recipe(c))
                        gone.add(c.lower())
            for c in kept.values():                            # hand lines stay, the weapon goes back to stock
                put(c.file, f"{self._category(c)}.{c.key}", {ITEM_WEAPON: None})
            drop(r)
            self._name_unfix(key, tags)
            self._proj()
        except Exception:
            self._restore(saved)
            raise
        return self.weapon(key, weapon)

    def _hand(self, r, chain):
        """True when copy r holds more than the chain wrote: a top-level field beside copy/set, or a set line not in
        chain (review I3: Back to stock keeps such a copy)."""
        raw = self._raw(r.file, f"{self._category(r)}.{r.key}")
        low = {q.lower() for q in chain}
        return bool(set(raw) - {"copy", "set"}) or any(q.lower() not in low for q in raw.get("set", {}))

    # upgrade_name auto-fix (user 2026-10-09; sibling names: build\items\probe_upgrade_names.md) -------------
    def _recipe_files(self):
        return {r.file for r in self._proj().recipes}

    def _up_slots(self, key):
        """(squad part, [(slot path, own upgrade copy recipe or None, stock upgrade rel)]) of unit key: its upgrade
        slots whose upgrade is stock or a copy of one stock upgrade."""
        u = self.unit(key)
        proj = self._proj()
        own = {r.key.lower(): r for r in proj.recipes}
        unit_set = {q.lower(): v for q, v in (own[key.lower()].set if key.lower() in own else {}).items()}
        out = []
        for p, e in paths.leaves(self.bps.load(u["squad"]["rel"]).root):
            if not UPGRADE_SLOT.match(p) or not (unit_set.get(p.lower()) or e.value):
                continue
            name = self._bare(unit_set.get(p.lower()) or e.value).lower()
            ur = own.get(name)
            if ur is not None and (not ur.copy or self._category(ur) != "upgrade"):
                continue
            src = self._bare(ur.copy).lower() if ur is not None else name
            hits = [h for h in self.bps.by_name.get(src, []) if kind_of(h) == "upgrade"]
            if len(hits) == 1:
                out.append((p, ur, hits[0]))
        return u["squad"], out

    def _name_fix(self, key, tags):
        """An upgrade of unit key that names another of its upgrades (upgrade_name) names this mod's copy of it; a
        stock upgrade that has to becomes a copy holding just those lines. Repeats until nothing changes (a new copy
        is a new name to point at)."""
        def put(file, table, top=None, sets=None):
            tags[file] = recipe_stats.save(file, table, top=top, sets=sets,
                                           expect=tags.get(file) or recipe_stats.etag(file))
        for _ in range(64):
            sq, slots = self._up_slots(key)
            copies = {ntpath.basename(rel)[:-4].lower(): ur.key for _, ur, rel in slots if ur is not None}
            for path, ur, rel in slots:
                fixes = {}
                for q, e in paths.leaves(self.bps.load(rel).root):
                    if not UPGRADE_NAME.match(q) or not e.value:
                        continue
                    now = str(ur.set.get(q, e.value)) if ur is not None else str(e.value)
                    want = copies.get(self._bare(e.value).lower())
                    if want is not None and now.lower() != want.lower():
                        fixes[q] = want
                if not fixes:
                    continue
                if ur is not None:
                    put(ur.file, f"{self._category(ur)}.{ur.key}", sets=fixes)
                else:
                    k = weapons.upgrade_key(key, ntpath.basename(rel)[:-4])
                    self._free(k)
                    put(sq["file"], f"upgrade.{k}", top={"copy": self._ref(rel)}, sets=fixes)
                    put(sq["file"], sq["table"], sets={path: k})
                break
            else:
                return
        raise RecipeError(f"{key}: upgrade names did not settle")       # never seen; guards the loop

    def _name_unfix(self, key, tags):
        """Back to stock: lines naming an own copy come out of the squad's upgrade copies, a copy that held only such
        lines goes, then _name_fix writes what the copies left still need."""
        def put(file, table, sets):
            tags[file] = recipe_stats.save(file, table, sets=sets, expect=tags.get(file) or recipe_stats.etag(file))
        sq, slots = self._up_slots(key)
        for path, ur, rel in slots:
            if ur is None:
                continue
            lines = {q for q, v in ur.set.items() if UPGRADE_NAME.match(q) and str(v).lower() not in self.bps.by_name}
            if not lines:
                continue
            if self._hand(ur, lines):
                put(ur.file, f"{self._category(ur)}.{ur.key}", {q: None for q in lines})
            else:
                tags[ur.file] = recipe_stats.drop_table(ur.file, f"{self._category(ur)}.{ur.key}",
                                                        expect=tags.get(ur.file) or recipe_stats.etag(ur.file))
                put(sq["file"], sq["table"], {path: None})
        self._name_fix(key, tags)
