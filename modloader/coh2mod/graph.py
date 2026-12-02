"""Content graph (editor expansion spec 5.2): which blueprint produces, builds, researches, requires or uses which,
over stock + this project. Read-only. The stock part takes minutes to read (every squad, entity, upgrade, ability,
commander and slot item), so it is cached per game build like the catalog; the project part comes from a dry build
(build.prepare) laid over it.

Links are found by value: a text field whose value names a blueprint (bare or path form) links to it. The field's
place says how:
  produces    ebps spawner_ext (production menu)            -> sbps
  builds      sbps squad_engineer_ext (construction menu)  -> ebps
  researches  upgrade_ext.standard_upgrades                 -> upgrade
  requires    inside a requirements\\*.lua table of a GATES place -> anything (neg: inside required_not or
              is_present false); requires_any when inside required_any_in_list (one branch is enough)
  checks      inside a requirement table anywhere else (it guards one action, not the blueprint)
  limits      a required_squad table (a squad cap: at most N of it), never a lock
  uses       everything else (loadouts, weapons, abilities, commander slots, upgrade actions, ...)"""
import collections
import json
import ntpath
import os
import time

from . import _deps  # noqa: F401
from . import config, paths
from .stock import Blueprints, StockFS, game_build, kind_of, write_cache

VERSION = 5                    # bump when the cache layout or the link rules change
KINDS = ("sbps", "ebps", "upgrade", "abilities", "commander", "commander_ability", "slot_item", "weapon")
SCAN = ("sbps", "ebps", "upgrade", "abilities", "commander", "commander_ability", "slot_item")
GIVES = ("researches", "uses")  # links that can hand out an upgrade (requires never does)
MAKES = ("produces", "builds", "uses")
# A commander passive names the upgrade of its own name (commander_ability ...upgrade = mechanized_grenadier_group,
# stock 2026-10-25): these kinds keep links to their own name, and such a self link hands the upgrade out.
SELF_GIVERS = ("commander_ability", "commander")
# Stock upgrades kept under these folders are unlocks handed out by scripts (pm_*_unlock, campaign upgrades): no
# blueprint gives them (control 2026-10-25).
SCRIPT_FOLDERS = ("pm", "campaign")
TITLE_FIELDS = ("squad_ui_ext.", "ui_ext.screen_name", "upgrade_bag.ui_info.", "ability_bag.ui_info.",
                "slot_item_bag.ui_info.")
# Requirement tables that gate the blueprint itself (can it be built / researched / used). A requirement anywhere else
# guards one action (an on-spawn upgrade, a suppression reaction, ...): a "checks" link, never a lock (control
# 2026-10-25: most stock "needs upgrade nothing gives" alarms came from such action requirements).
GATES = ("squad_requirement_ext.requirement_table", "requirement_ext.requirement_table", "upgrade_bag.requirements",
         "ability_bag.requirements", "ui_ext")


def cache_path(game_dir, cache_dir=None):
    return os.path.join(cache_dir or config.HOME, f"graph-{game_build(game_dir)}-v{VERSION}.json")


def bare(v):
    b = ntpath.basename(str(v).replace("/", "\\")).lower()
    return b[:-4] if b.endswith((".rgd", ".lua")) else b


def faction_of(rel):
    parts = rel.lower().split("\\")
    if len(parts) > 4 and parts[2] == "races":
        return parts[3]
    return parts[2] if len(parts) > 3 else ""


def _how(path, reqs):
    """(link type, negated) of a name found at path; reqs = {table path: requirement lua} of the blueprint."""
    low = path.lower()
    if low.startswith("spawner_ext"):
        return "produces", False
    if low.startswith(("squad_engineer_ext", "0x9a77a86c")):
        return "builds", False
    if "standard_upgrades" in low:
        return "researches", False
    neg, inside, anyof = False, [], False
    for stem, lua in reqs.items():
        if low.startswith(stem + ".") or low.startswith(stem + "["):
            inside.append(stem)
            neg = neg or lua == "required_not"
            anyof = anyof or lua == "required_any_in_list"
    if not inside:
        return "uses", False
    if not min(inside, key=len).startswith(GATES):
        return "checks", neg
    return ("requires_any" if anyof else "requires"), neg


def links_of(root, names, self_name=""):
    """[(type, target name, negated, field path)] for one blueprint; names = the known blueprint names (lower)."""
    leaves = paths.leaves(root)
    reqs = {}
    fields = collections.defaultdict(dict)  # requirement table path -> {field: value}
    for p, e in leaves:
        if p.endswith("$REF") and isinstance(e.value, str) and e.value.lower().startswith("requirements\\"):
            reqs[p[:-len(".$REF")].lower()] = bare(e.value)
        stem, _, field = p.lower().rpartition(".")
        fields[stem][field] = e.value
    out = []
    for p, e in leaves:
        v = e.value
        if not isinstance(v, str) or not v or p.endswith("$REF"):
            continue
        name = bare(v)
        if name not in names or name == self_name:
            continue
        how, neg = _how(p, reqs)
        if how in ("requires", "requires_any", "checks"):
            stem = p.lower().rsplit(".", 1)[0]
            f, lua = fields.get(stem, {}), reqs.get(stem)
            if f.get("is_present") is False or _num(f.get("max_completed"), 1) < 1 or _num(f.get("max_owned"), 1) < 1:
                neg = not neg            # must NOT be there (slot items: max_owned 0, stock 2026-10-31)
            if lua == "required_squad":
                how = "limits"           # only max_squad_cap (stock 2026-10-25): a cap, never a lock
            elif _num(f.get("min_completed"), 1) < 1:
                how = "checks"           # zero is enough: no lock
        out.append((how, name, neg, p))
    return out


def _num(v, default):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def title_of(root, texts):
    """The in-game name: the first screen_name / name text id the game has a text for, from the blueprint's own UI
    table first (else a squad shows its veterancy or reinforce text, stock 2026-10-25)."""
    found = []
    for p, e in paths.leaves(root):
        if isinstance(e.value, int) and not isinstance(e.value, bool) and p.lower().endswith((".screen_name", ".name")):
            t = texts.get(str(e.value)) or texts.get(e.value)
            if t:
                if p.lower().startswith(TITLE_FIELDS):
                    return t
                found.append(t)
    return found[0] if found else ""


def scan(game_dir, fs=None, progress=None):
    """The stock graph: {"nodes": {name: [[kind, faction, rel, title]]}, "links": [[src, type, dst, neg]]}."""
    from .catalog import stock_texts
    fs = fs or StockFS(game_dir)
    bps = Blueprints(fs)
    texts = stock_texts(game_dir)
    names = {n for n, rels in bps.by_name.items() if any(kind_of(r) in KINDS for r in rels)}
    rels = sorted(r for rs in bps.by_name.values() for r in rs if kind_of(r) in KINDS)
    nodes, links = collections.defaultdict(list), []
    t = time.monotonic()
    for n, rel in enumerate(rels):
        kind, name = kind_of(rel), bare(rel)
        title = ""
        if kind in SCAN:
            root = bps.load(rel).root
            title = title_of(root, texts)
            for how, dst, neg, _ in links_of(root, names, "" if kind in SELF_GIVERS else name):
                links.append([name, how, dst, int(neg)])
        nodes[name].append([kind, faction_of(rel), rel, title])
        if progress and n % 2000 == 0:
            progress(f"reading game links {n}/{len(rels)} ({time.monotonic() - t:.0f} s)")
    return {"nodes": dict(nodes), "links": links}


def load_stock(game_dir, cache_dir=None, refresh=False, fs=None, progress=None):
    path = cache_path(game_dir, cache_dir)
    if not refresh and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data.get("nodes"), dict) and isinstance(data.get("links"), list):
                return data
        except (OSError, ValueError, AttributeError):
            pass
    if progress:
        progress("reading how the game's units, buildings and upgrades link (a few minutes, once per game version)")
    data = scan(game_dir, fs, progress)
    write_cache(path, dict(data, game_build=game_build(game_dir)))
    return data


class Graph:
    """Nodes by lower-case name: {"kinds", "faction", "title", "owner": stock | new | changed}. Links both ways."""

    def __init__(self, stock):
        self.nodes = {}
        for name, rows in stock["nodes"].items():
            self.nodes[name] = {"kinds": sorted({r[0] for r in rows}), "faction": rows[0][1], "title": rows[0][3],
                                "owner": "stock"}
        self.out = collections.defaultdict(list)
        for src, how, dst, neg in stock["links"]:
            self.out[src].append((how, dst, bool(neg)))
        self._inc = None

    def overlay(self, attrib, texts, made):
        """Lay a dry build over the stock graph: attrib = {rel: rgd} the mod writes, texts = text id -> text (stock +
        the mod's own), made = {key: rel} the mod made (not needed any more: every stock blueprint in attrib counts
        as changed)."""
        new_names = {bare(rel) for rel in attrib if bare(rel) not in self.nodes}
        for rel in attrib:
            name = bare(rel)
            if name not in self.nodes:
                self.nodes[name] = {"kinds": [kind_of(rel)], "faction": faction_of(rel), "title": "", "owner": "new"}
        names = set(self.nodes)
        for rel, rgd in attrib.items():
            if kind_of(rel) not in KINDS:
                continue
            name = bare(rel)
            node = self.nodes[name]
            if name not in new_names:
                node["owner"] = "changed"   # a stock blueprint the mod writes (own copy key or edited, e.g. a menu)
            node["title"] = title_of(rgd.root, texts) or node["title"]
            own = "" if kind_of(rel) in SELF_GIVERS else name
            self.out[name] = [(how, dst, neg) for how, dst, neg, _ in links_of(rgd.root, names, own)]
        self._inc = None

    @property
    def inc(self):
        if self._inc is None:
            self._inc = collections.defaultdict(list)
            for src, ls in self.out.items():
                for how, dst, neg in ls:
                    self._inc[dst].append((how, src, neg))
        return self._inc

    def label(self, name):
        n = self.nodes.get(name, {})
        return n.get("title") or name

    def ref(self, name):
        n = self.nodes.get(name, {"kinds": [], "faction": "", "title": "", "owner": "missing"})
        return {"name": name, "title": n["title"], "kind": n["kinds"][0] if n["kinds"] else "", "owner": n["owner"],
                "faction": n["faction"]}

    def links(self, name):
        """What one blueprint links to and what links to it, grouped for the page."""
        name = name.lower()
        out = collections.defaultdict(list)
        for how, dst, neg in self.out.get(name, []):
            out[("not " if neg else "") + how].append(dst)
        inc = collections.defaultdict(list)
        for how, src, neg in self.inc.get(name, []):
            inc[("not " if neg else "") + how].append(src)
        pack = lambda d: {k: [self.ref(x) for x in sorted(set(v))] for k, v in sorted(d.items())}
        return {"node": self.ref(name), "to": pack(out), "from": pack(inc)}

    # checks ---------------------------------------------------------------------------------------------------------
    def given(self, name):
        """Something hands this upgrade / item out: a building researches it, or an ability, commander or upgrade
        names it outside its requirements."""
        self_ok = bool(set(self.nodes.get(name, {}).get("kinds", ())) & set(SELF_GIVERS))
        return any(how in GIVES and (src != name or self_ok) for how, src, _ in self.inc.get(name, []))

    def made_by(self, name):
        """Who can bring this squad / building into a match: a production or construction menu, or a call-in
        ability, commander or upgrade that names it."""
        return sorted({src for how, src, _ in self.inc.get(name, []) if how in MAKES and src != name})

    def needs(self, name):
        """[(target, negated)] of the requirement links of one blueprint (each target once)."""
        seen = {}
        for how, dst, neg in self.out.get(name, []):
            if how == "requires" and dst != name:
                seen[dst] = seen.get(dst, True) and neg
        return sorted(seen.items())

    def cycles(self, starts):
        """Requirement loops (positive links only) through any of starts: [[a, b, ..., a]]."""
        found, seen = [], set()
        for s in starts:
            stack = [(s, [s])]
            while stack:
                cur, path = stack.pop()
                for dst, neg in self.needs(cur):
                    if neg:
                        continue
                    if dst == s:
                        loop = path + [s]
                        key = frozenset(loop)
                        if key not in seen:
                            seen.add(key)
                            found.append(loop)
                    elif dst not in path and len(path) < 8:
                        stack.append((dst, path + [dst]))
        return found


def check(g, owned):
    """Content problems of the mod's own blueprints (owned = lower-case names): [{level, msg, name}]."""
    issues = []

    def add(level, name, msg):
        issues.append({"level": level, "name": name, "title": g.label(name), "msg": msg})

    for name in sorted(owned):
        node = g.nodes.get(name)
        if node is None:
            continue
        kinds = node["kinds"]
        if "sbps" in kinds and node["owner"] == "new" and not g.made_by(name):
            add("warning", name, "nothing in the game makes this unit: no build menu, construction menu or call-in "
                                 "names it, so players cannot get it (give it a build menu place)")
        if "ebps" in kinds and node["owner"] == "new" and _is_building(g, name) and not g.made_by(name):
            add("warning", name, "no unit builds this building and no menu names it")
        for dst, neg in g.needs(name):
            if neg:
                continue
            target = g.nodes.get(dst)
            if target is None:
                add("error", name, f"needs '{dst}', which is not in the game or this mod")
                continue
            if "upgrade" in target["kinds"] and not g.given(dst):
                if target["owner"] == "stock" and dst not in owned and (target["faction"] in SCRIPT_FOLDERS or any(
                        how in ("requires", "requires_any") and src not in owned for how, src, _ in g.inc.get(dst, []))):
                    add("info", name, f"needs upgrade '{g.label(dst)}' ({dst}), which no blueprint hands out: a game "
                                      "mode or script gives it (the game's own units need it too, or it sits with "
                                      "the script-given unlocks). Check it is given in the mode you play")
                    continue
                add("warning", name, f"needs upgrade '{g.label(dst)}' ({dst}), but nothing hands it out (no building "
                                     "researches it, no ability or commander grants it): the button stays locked")
            elif "ebps" in target["kinds"] and target["kinds"] == ["ebps"] and not g.made_by(dst) \
                    and _is_building(g, dst):
                add("warning", name, f"needs building '{g.label(dst)}' ({dst}), but no unit builds it")
    for loop in g.cycles(sorted(owned)):
        add("error", loop[0], "requirement loop: " + " needs ".join(g.label(x) for x in loop)
            + " (none of them can ever be unlocked)")
    return issues


def _is_building(g, name):
    """A faction building: some squad's construction menu names it, or it has a production menu."""
    return any(how == "builds" for how, _, _ in g.inc.get(name, [])) or \
        any(how == "produces" for how, _, _ in g.out.get(name, []))


def for_project(project_dir, game_dir, cache_dir=None, fs=None, bps=None, progress=None):
    """(graph, owned names, dry-build errors, dry-build warnings [(recipe, msg)]) for one project."""
    from . import build as buildmod
    from .catalog import stock_texts
    stock = load_stock(game_dir, cache_dir, fs=fs, progress=progress)
    proj, ctx = buildmod.prepare(project_dir, game_dir, fs=fs, bps=bps)
    texts = dict(stock_texts(game_dir))
    texts.update({str(k): v for k, v in ctx.ucs.items()})
    g = Graph(stock)
    g.overlay(ctx.attrib, texts, ctx.made)
    owned = {bare(rel) for rel in ctx.attrib if kind_of(rel) in KINDS}
    g.attrib, g.made = ctx.attrib, ctx.made      # the dry build's blueprints: the Buildings view reads real menus
    return g, owned, ctx.errors, ctx.warnings
