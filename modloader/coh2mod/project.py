"""A mod project folder: mod.toml + recipe files (*.toml anywhere below it)."""
import os
import re
import tomllib
from dataclasses import dataclass, field

from .errors import RecipeError, BuildFailed
from .stock import suggest

MOD_ID = re.compile(r"[A-Za-z0-9_-]+")
KEY = re.compile(r"[a-z0-9_-]+")          # stock names use '-' too (t-70m_mp)
FIELDS = {"copy", "stock", "set", "name", "description", "text", "icon", "symbol", "portrait_w",
          "portrait_s", "icons", "model", "build_at", "cost", "look", "build_by", "requires", "research_at", "time",
          "give_to", "on", "drop_abilities", "cell"}
UPGRADE_ONLY = ("research_at", "time")     # [upgrade.*] (editor expansion spec 11, 3c)
ABILITY_ONLY = ("give_to", "on", "cell")   # [ability.*] (spec 16.2)
# [ability.*] cell = row*10 + col on the unit's ability card (proven in game 2026-11-18, gate_pack step 4)
ABILITY_CELL = "ability_bag.0xB72D3D3B"
ABILITY_CELLS = [r * 10 + c for r in (1, 2, 3) for c in (1, 2, 3, 4)]
UNIT_ONLY = ("drop_abilities",)            # top-level [unit.*] (spec 16.2)
ABILITY_ON = ("squad", "soldier")
# requires tree (spec 11, 3b): leaf key -> value type; groups all/any (lists) and not (one node)
REQ_LEAVES = {"upgrade": str, "squad_upgrade": str, "entity_upgrade": str, "building": str, "race": str,
              "veterancy": int}
REQ_GROUPS = ("all", "any", "not")
REQ_SHOW = {"greyed": "usage", "hidden": "usage_and_display"}
RACES = ("soviet", "german", "aef", "british", "west_german")
BUILD_BY_FIELDS = {"unit", "menu", "cell"}   # [building.*] build_by (unit-built buildings spec 4)
NESTED = ("soldier", "vehicle")           # the squad's loadout entity; always a new copy
NESTED_FIELDS = FIELDS | {"key", "entry", "anims"}
ANIMS_FIELDS = {"file", "scope"}          # [unit.<squad>.soldier.anims] (soldier anims spec, Recipe)
ANIMS_SCOPES = ("unit", "all")
ANIMS_PLACE = "anims belongs in [unit.<squad>.soldier.anims]"
ICON_SHORTCUTS = ("icon", "portrait_w", "portrait_s", "symbol")
MODEL_FIELDS = {"copy", "name", "character", "mesh_hook", "motion_tree", "textures", "mesh"}
RESOURCES = {"manpower", "fuel", "munition", "popcap", "command", "action"}   # cost_ext.time_cost.cost
# [sounds] / [fx]: stock file to replace (path under the prefix, no extension) = project file or "stock:<path>"
SWAPS = {"sounds": ("sound\\wav\\", ".smf"), "fx": ("art\\fx\\", ".bfx")}
STOCK = "stock:"
FORMAT = 2                # mod.toml format: 2 = [[depends]]


@dataclass
class Recipe:
    key: str
    file: str
    line: int
    lines: list = field(repr=False, default_factory=list)
    copy: str = None
    stock: str = None
    set: dict = field(default_factory=dict)
    text: dict = field(default_factory=dict)
    icons: dict = field(default_factory=dict)
    model: dict = None
    build_at: dict = None
    build_by: dict = None    # building only: {"unit", "menu" (None = the squad's only menu), "cell"}
    parent: "Recipe" = None
    entry: int = 0
    look: str = None
    slots: list = None
    commander: bool = False
    links: dict = None       # [commander_ability.*]: upgrade / ability names it hands out
    command_points: int = None   # [commander_ability.*]
    anims: dict = None       # nested soldier only: {"file": full glTF path, "scope": "unit" | "all"}
    category: str = "unit"   # the top table name: unit, weapon, building, ... (buildings spec 6.1)
    requires: dict = None    # {"tree": node, "reason": "usage" | "usage_and_display", "keep_stock": bool}
    research_at: list = None  # [upgrade.*]: buildings whose research list gets this upgrade
    give_to: list = None     # [ability.*]: units whose ability list gets this ability
    on: str = "squad"        # [ability.*]: which list give_to fills, "squad" or "soldier"
    drop_abilities: list = None  # [unit.*]: ability names taken off this own unit's lists
    pack: str = None         # id of the dependency pack it comes from (read-only in the editor)

    def line_of(self, needle):
        return _find(self.lines, str(needle), self.line)


@dataclass
class Swap:
    target: str      # e.g. weapons\m9130\fire\m9130_rifle_01 (under sound\wav\ or art\fx\)
    source: str      # full path of a project file, or "stock:<path>"
    file: str
    line: int
    pack: str = None


GUN_FIELDS = {"copy", "unit", "sounds", "fx", "model"}
GUNMESH_FIELDS = {"copy", "mesh", "textures"}


@dataclass
class Gun:
    key: str
    copy: str
    unit: str
    sounds: dict
    fx: dict
    file: str
    line: int
    lines: list = field(repr=False, default_factory=list)
    model: str = None        # [gunmesh.<name>] whose glTF replaces the gun copy's .rgm (v4)
    pack: str = None

    def line_of(self, needle):
        return _find(self.lines, str(needle), self.line)


@dataclass
class GunMesh:
    key: str
    copy: str
    mesh: str            # full path of the glTF
    textures: dict       # stem -> sha1 of the PNG when the gun was opened
    file: str
    line: int
    lines: list = field(repr=False, default_factory=list)
    pack: str = None

    def line_of(self, needle):
        return _find(self.lines, str(needle), self.line)


EFFECT_FIELDS = {"copy", "textures"}
EFFECT_KEY = re.compile(r"[a-z0-9_]+")       # no '/' and no '-': never looks like a stock path (v5 spec 3)


@dataclass
class Effect:
    key: str
    copy: str            # stock effect under art\fx\, backslashes, no extension
    textures: dict       # stock texture name -> full PNG path
    file: str
    line: int
    lines: list = field(repr=False, default_factory=list)
    pack: str = None

    def line_of(self, needle):
        return _find(self.lines, str(needle), self.line)


@dataclass
class Depend:
    id: str
    version: str
    pack: str            # the pack file, full path
    dir: str             # its unpacked copy under .packs
    manifest: dict = field(repr=False, default_factory=dict)


@dataclass
class Project:
    dir: str
    id: str
    name: str
    version: str
    author: str
    recipes: list
    sounds: list = field(default_factory=list)
    fx: list = field(default_factory=list)
    guns: list = field(default_factory=list)
    gunmeshes: list = field(default_factory=list)
    effects: list = field(default_factory=list)
    depends: list = field(default_factory=list)


def _find(lines, needle, start=1):
    for i in range(max(start, 1) - 1, len(lines)):
        if needle in lines[i]:
            return i + 1
    return start


def _toml(path, errors):
    try:
        with open(path, encoding="utf-8-sig") as f:   # -sig: PowerShell/editors may write a BOM
            return tomllib.loads(f.read())
    except UnicodeDecodeError as e:
        errors.append(RecipeError(f"not UTF-8 text: {e}", path))
    except tomllib.TOMLDecodeError as e:
        errors.append(RecipeError(f"TOML syntax: {e}", path, getattr(e, "lineno", None)))
    return None


def _recipe_files(root):
    found = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for f in files:
            full = os.path.join(d, f)
            if f.lower().endswith(".toml") and os.path.normcase(full) != os.path.normcase(os.path.join(root, "mod.toml")):
                found.append(full)
    return sorted(found, key=lambda p: os.path.relpath(p, root).lower())


def load(project_dir):
    project_dir = os.path.abspath(project_dir)
    errors = []
    mod_path = os.path.join(project_dir, "mod.toml")
    if not os.path.isfile(mod_path):
        raise BuildFailed([RecipeError("no mod.toml here (make a project with: coh2mod new)", mod_path)])
    mod_data = _toml(mod_path, errors) or {}
    meta = mod_data.get("mod")
    info = {}
    if not isinstance(meta, dict):
        errors.append(RecipeError("mod.toml needs a [mod] table with id, name, version, author", mod_path))
    else:
        for k in ("id", "name", "version", "author"):
            v = meta.get(k)
            if not isinstance(v, str) or not v:
                errors.append(RecipeError(f"[mod] {k} must be a text value", mod_path))
            info[k] = str(v)
        if isinstance(meta.get("id"), str) and not MOD_ID.fullmatch(meta["id"]):
            errors.append(RecipeError(f"mod id '{meta['id']}': use letters, digits, _ and - only", mod_path))
        if isinstance(meta.get("format", 1), int) and meta.get("format", 1) > FORMAT:
            errors.append(RecipeError(f"mod.toml is format {meta['format']}; this engine reads up to {FORMAT}: "
                                      "update the add-on", mod_path))
    recipes = []
    guns = []
    gunmeshes = []
    effects = []
    swaps = {k: [] for k in SWAPS}
    def read_files(root):
        for path in _recipe_files(root):
            data = _toml(path, errors)
            if data is None:
                continue
            with open(path, encoding="utf-8-sig") as f:
                lines = f.read().splitlines()
            for category, table in data.items():
                if category in SWAPS and isinstance(table, dict):
                    _swaps(category, table, path, lines, swaps[category], errors, root)
                    continue
                if category == "gun" and isinstance(table, dict):
                    for key, body in table.items():
                        _gun(key, body, path, lines, guns, errors, root)
                    continue
                if category == "gunmesh" and isinstance(table, dict):
                    for key, body in table.items():
                        _gunmesh(key, body, path, lines, gunmeshes, errors, root)
                    continue
                if category == "effect" and isinstance(table, dict):
                    for key, body in table.items():
                        _effect(key, body, path, lines, effects, errors, root)
                    continue
                if category == "commander" and isinstance(table, dict):
                    for key, body in table.items():
                        _commander(key, body, path, lines, recipes, errors)
                    continue
                if category == "commander_ability" and isinstance(table, dict):
                    for key, body in table.items():
                        _commander_ability(key, body, path, lines, recipes, errors)
                    continue
                if category == "page" and isinstance(table, dict):
                    for key, body in table.items():
                        _page(key, body, path, lines, recipes, errors)
                    continue
                if not isinstance(table, dict):
                    errors.append(RecipeError(f"'{category}' must be a table like [{category}.my_unit]", path,
                                              _find(lines, category)))
                    continue
                for key, body in table.items():
                    _recipe(key, body, path, lines, None, None, recipes, errors, root, category)

    depends = _depends(mod_data, project_dir, mod_path, errors)
    for d in depends:                          # first: a recipe's copy of an own blueprint needs its source built
        lists = (recipes, guns, gunmeshes, effects, swaps["sounds"], swaps["fx"])
        marks = [len(x) for x in lists]
        read_files(d.dir)
        for x, n in zip(lists, marks):
            for o in x[n:]:
                o.pack = d.id
    read_files(project_dir)
    _pack_override_clash(recipes, errors, mod_path)
    seen = {}
    for r in recipes:
        other = seen.get(r.key.lower())
        if other:
            errors.append(RecipeError(f"'{r.key}' is made twice (also at {other.file}:{other.line})", r.file, r.line))
        else:
            seen[r.key.lower()] = r
    seen = {}
    for g in guns:
        other = seen.get(g.key.lower())
        if other:
            errors.append(RecipeError(f"gun '{g.key}' is made twice (also at {other.file}:{other.line})", g.file, g.line))
        else:
            seen[g.key.lower()] = g
    seen = {}
    for m in gunmeshes:
        other = seen.get(m.key.lower())
        if other:
            errors.append(RecipeError(f"gunmesh '{m.key}' is made twice (also at {other.file}:{other.line})",
                                      m.file, m.line))
        else:
            seen[m.key.lower()] = m
    seen = {}
    for e in effects:
        other = seen.get(e.key.lower())
        if other:
            errors.append(RecipeError(f"effect '{e.key}' is made twice (also at {other.file}:{other.line})",
                                      e.file, e.line))
        else:
            seen[e.key.lower()] = e
    for category, found in swaps.items():
        seen = {}
        for s in found:
            other = seen.get(s.target.lower())
            if other:
                errors.append(RecipeError(f"[{category}] {s.target} is replaced twice (also at {other.file}:{other.line})",
                                          s.file, s.line))
            else:
                seen[s.target.lower()] = s
    if errors:
        raise BuildFailed(errors)
    return Project(project_dir, info["id"], info["name"], info["version"], info["author"], recipes,
                   swaps["sounds"], swaps["fx"], guns=guns, gunmeshes=gunmeshes, effects=effects, depends=depends)


def _depends(data, project_dir, mod_path, errors):
    """[[depends]] of mod.toml (editor expansion spec 13): each pack's unpacked copy."""
    from . import packs
    out, entries = [], data.get("depends", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        errors.append(RecipeError('depends: use [[depends]] tables with id, version and pack = "packs/<file>"', mod_path))
        return out
    for e in entries:
        pid, version, rel = e.get("id"), e.get("version"), e.get("pack")
        if not all(isinstance(x, str) and x for x in (pid, version, rel)):
            errors.append(RecipeError('[[depends]] needs id, version and pack = "packs/<file>"', mod_path))
            continue
        if any(d.id == pid for d in out):
            errors.append(RecipeError(f"pack {pid} is named twice in [[depends]]", mod_path))
            continue
        path = os.path.normpath(os.path.join(project_dir, rel))
        if not os.path.isfile(path):
            errors.append(RecipeError(f"depends {pid}: file not found: {rel}", mod_path))
            continue
        try:
            m, folder = packs.ensure_unpacked(project_dir, path, pid)
        except RecipeError as err:
            errors.append(err)
            continue
        if m["id"] != pid or m["version"] != version:
            errors.append(RecipeError(f"depends {pid} {version}: {rel} is pack {m['id']} {m['version']}", mod_path))
            continue
        out.append(Depend(pid, version, path, folder, m))
    have = {d.id for d in out}
    for d in out:
        for need in d.manifest["depends"]:
            if need["id"] not in have:
                errors.append(RecipeError(f"pack {d.id} needs pack {need['id']} {need['version']}: add it too", mod_path))
    return out


def _pack_override_clash(recipes, errors, mod_path):
    """Two sources changing one stock blueprint cannot be merged: when a pack is one of them, name both."""
    seen = {}
    for r in recipes:
        if r.parent is not None or r.copy or r.commander or r.category == "commander_ability":
            continue
        target = (r.stock or r.key).replace("\\", "/").rsplit("/", 1)[-1].lower()
        other = seen.setdefault(target, r)
        if other is not r and other.key.lower() != r.key.lower() and (other.pack or r.pack):
            where = lambda x: f"pack {x.pack}" if x.pack else os.path.basename(x.file)      # noqa: E731
            errors.append(RecipeError(f"{where(other)} and {where(r)} both change the game's {target}: "
                                      "remove one of the two", mod_path))


COMMANDER_FIELDS = {"copy", "name", "description", "slots"}


def _commander(key, body, path, lines, out, errors):
    """[commander.<key>]: copy of a stock commander (2e spec section 4)."""
    line = _find(lines, key)

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        return err(f"commander '{key}' must be a table")
    if not EFFECT_KEY.fullmatch(key):
        return err(f"commander '{key}': lower-case letters, digits and _ only")
    for u in sorted(set(body) - COMMANDER_FIELDS):
        err(f"unknown field '{u}'" + suggest(u, COMMANDER_FIELDS), u)
    copy = body.get("copy")
    if not isinstance(copy, str) or not copy:
        return err(f'commander {key} needs copy = "<stock commander name>"')
    r = Recipe(key=key, file=path, line=line, lines=lines, copy=copy, commander=True)
    for f in ("name", "description"):
        if f in body:
            s = body[f]
            if not isinstance(s, str) or "\t" in s or "\n" in s or "\r" in s:
                err(f"{f} must be one line of text", f)
            else:
                r.text[f] = s
    if "slots" in body:
        s = body["slots"]
        if not isinstance(s, list) or not all(isinstance(x, str) and x for x in s):
            err('slots must be a list of names: slots = ["kv1_unlock", ...]', "slots")
        elif not 1 <= len(s) <= 5:
            err(f"slots: give 1 to 5 commander abilities (got {len(s)})", "slots")
        else:
            r.slots = list(s)
    out.append(r)


COMMANDER_ABILITY_FIELDS = {"copy", "name", "description", "upgrade", "ability", "command_points"}


def _commander_ability(key, body, path, lines, out, errors):
    """[commander_ability.<key>]: copy of a stock commander ability (editor expansion spec 12)."""
    line = _find(lines, f"commander_ability.{key}")

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        return err(f"commander ability '{key}' must be a table")
    if not EFFECT_KEY.fullmatch(key):
        return err(f"commander ability '{key}': lower-case letters, digits and _ only")
    for u in sorted(set(body) - COMMANDER_ABILITY_FIELDS):
        err(f"unknown field '{u}'" + suggest(u, COMMANDER_ABILITY_FIELDS), u)
    copy = body.get("copy")
    if not isinstance(copy, str) or not copy:
        return err(f'commander ability {key} needs copy = "<stock commander ability name>"')
    r = Recipe(key=key, file=path, line=line, lines=lines, copy=copy, category="commander_ability", links={})
    for f in ("name", "description"):
        if f in body:
            s = body[f]
            if not isinstance(s, str) or "\t" in s or "\n" in s or "\r" in s:
                err(f"{f} must be one line of text", f)
            else:
                r.text[f] = s
    for f in ("upgrade", "ability"):
        if f in body:
            if isinstance(body[f], str):
                r.links[f] = body[f]
            else:
                err(f'{f} must be a name: {f} = "my_{f}" ("" for none)', f)
    if "command_points" in body:
        v = body["command_points"]
        if type(v) is not int or not 0 <= v <= 99:
            err(f"command_points must be a whole number 0 to 99 (got {v})", "command_points")
        else:
            r.command_points = v
    out.append(r)


PAGE_FIELDS = {"copy", "name", "description", "cell", "set"}
PAGE_CELL = "0x951B6087.0xB72D3D3B"      # a construction_menu's page button cell (facts doc, 2026-10-26)
PAGE_CELLS = [r * 10 + c for r in (1, 2, 3) for c in (1, 2, 3, 4)]


def _page(key, body, path, lines, out, errors):
    """[page.<key>]: own construction page, a copy of a stock one (gate G-C passed 2026-10-26, spec 10.2)."""
    line = _find(lines, f"page.{key}")

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        return err(f"page '{key}' must be a table")
    if not EFFECT_KEY.fullmatch(key):
        return err(f"page '{key}': lower-case letters, digits and _ only")
    for u in sorted(set(body) - PAGE_FIELDS):
        err(f"unknown field '{u}'" + suggest(u, PAGE_FIELDS), u)
    copy, cell = body.get("copy"), body.get("cell")
    if not isinstance(copy, str) or not copy:
        return err(f'{key} needs copy = "<stock page>": basic, advanced or basic_infantry')
    if copy.lower() == "back":
        return err("back is the page's back button, not a page: copy basic, advanced or basic_infantry", "copy")
    if not isinstance(cell, int) or isinstance(cell, bool) or cell not in PAGE_CELLS:
        return err(f"cell {cell} is not on the grid (row then column: 11-14, 21-24, 31-34): where the page "
                   "button sits on the builder's card", "cell")
    r = Recipe(key=key, file=path, line=line, lines=lines, category="page",
               copy=copy if "/" in copy or "\\" in copy else "construction_menu/" + copy)
    sets = body.get("set", {})
    if not isinstance(sets, dict):
        err('set must be a table: set = { "field.path" = value }', "set")
    else:
        r.set.update(sets)
    r.set[PAGE_CELL] = cell
    for f, t in (("name", "screen_name"), ("description", "help_text")):
        if f in body:
            s = body[f]
            if not isinstance(s, str) or "\t" in s or "\n" in s or "\r" in s:
                err(f"{f} must be one line of text", f)
            else:
                r.text[t] = s
    out.append(r)


def _swap_path(v, category):
    """'sound/wav/a/B.smf' or 'a/B' -> 'a\\B' (prefix and extension optional)."""
    prefix, ext = SWAPS[category]
    v = v.replace("/", "\\").strip("\\")
    if v.lower().startswith(prefix):
        v = v[len(prefix):]
    if v.lower().endswith(ext):
        v = v[:-len(ext)]
    return v


def _swaps(category, table, path, lines, out, errors, project_dir):
    head = _find(lines, f"[{category}]")
    for target, source in table.items():
        line = _find(lines, target, head)
        if not isinstance(source, str):
            errors.append(RecipeError(f'[{category}] "{target}" must be a text value: a file path or "stock:<path>"',
                                      path, line))
            continue
        if source.lower().startswith(STOCK):
            rest = _swap_path(source[len(STOCK):], category)
            if not rest:
                errors.append(RecipeError(f'[{category}] "{target}": "stock:" needs a path after it', path, line))
                continue
            source = STOCK + rest
        else:
            full = os.path.normpath(os.path.join(project_dir, source))
            if not os.path.isfile(full):
                errors.append(RecipeError(f"file not found: {source}", path, line))
                continue
            source = full
        out.append(Swap(_swap_path(target, category), source, path, line))


def _gun(key, body, path, lines, out, errors, project_dir):
    line = _find(lines, f"gun.{key}")

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        return err(f"gun '{key}' must be a table")
    if not KEY.fullmatch(key):
        return err(f"gun '{key}': lower-case letters, digits, _ and - only")
    for u in sorted(set(body) - GUN_FIELDS):
        err(f"unknown field '{u}'" + suggest(u, GUN_FIELDS), u)
    if not isinstance(body.get("copy"), str) or not isinstance(body.get("unit"), str):
        return err(f'gun {key} needs copy = "<stock gun model>" and unit = "<new unit key>"')
    g = Gun(key, body["copy"], body["unit"], {}, {}, path, line, lines)

    def _wav(v, slot):
        """The full path of a project WAV, or None after an error."""
        full = os.path.normpath(os.path.join(project_dir, v))
        base = os.path.normpath(os.path.join(project_dir, "sounds"))
        if not os.path.normcase(full).startswith(os.path.normcase(base) + os.sep):
            err(f"{v}: put the WAV in the project's sounds folder", slot)
            return None
        if not os.path.isfile(full):
            err(f"file not found: {v}", slot)
            return None
        return full
    if "model" in body:
        if not isinstance(body["model"], str) or not body["model"]:
            err('model must be a gunmesh name: model = "<name>"', "model")
        else:
            g.model = body["model"]
    for name in ("sounds", "fx"):
        t = body.get(name, {})
        if not isinstance(t, dict):
            err(f'{name} must be a table: {name} = {{ "<slot>" = "<path>" }}', name)
            continue
        for slot, v in t.items():
            if name == "sounds" and isinstance(v, list):          # step 7: several own WAVs for one slot
                if not v:
                    err(f'sounds "{slot}": give at least one WAV', slot)
                elif not all(isinstance(x, str) and x.lower().endswith(".wav") for x in v):
                    err(f'sounds "{slot}": a list holds WAVs only (sounds/<name>.wav)', slot)
                else:
                    full = [_wav(x, slot) for x in v]
                    if all(full):
                        g.sounds[slot] = full
                continue
            if not isinstance(v, str) or not v:
                err(f'{name} "{slot}" must be a text value', slot)
                continue
            if name == "sounds" and v.lower().endswith(".wav"):
                full = _wav(v, slot)
                if full:
                    g.sounds[slot] = full
            elif name == "fx" and "." in os.path.basename(v):
                err(f'fx takes a stock effect path under art\\fx (no extension): "{slot}" = "{v}"', slot)
            else:
                getattr(g, name)[slot] = v.replace("/", "\\").strip("\\")
    out.append(g)


def _gunmesh(key, body, path, lines, out, errors, project_dir):
    line = _find(lines, f"gunmesh.{key}")

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        return err(f"gunmesh '{key}' must be a table")
    if not KEY.fullmatch(key):
        return err(f"gunmesh '{key}': lower-case letters, digits, _ and - only")
    for u in sorted(set(body) - GUNMESH_FIELDS):
        err(f"unknown field '{u}'" + suggest(u, GUNMESH_FIELDS), u)
    if not isinstance(body.get("copy"), str) or not isinstance(body.get("mesh"), str):
        return err(f'gunmesh {key} needs copy = "<stock gun>" and mesh = "<glTF path>"')
    full = os.path.normpath(os.path.join(project_dir, body["mesh"]))
    if not os.path.isfile(full):
        return err(f"file not found: {body['mesh']}", "mesh")
    tex = body.get("textures", {})
    if not isinstance(tex, dict) or not all(isinstance(v, str) for v in tex.values()):
        return err('textures must be a table: textures = { <stem> = "<sha1>" } (written by Blender export)', "textures")
    out.append(GunMesh(key, body["copy"], full, dict(tex), path, line, lines))


def _effect(key, body, path, lines, out, errors, project_dir):
    line = _find(lines, f"effect.{key}")

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        return err(f"effect '{key}' must be a table")
    if not EFFECT_KEY.fullmatch(key):
        return err(f"effect '{key}': lower-case letters, digits and _ only")
    for u in sorted(set(body) - EFFECT_FIELDS):
        err(f"unknown field '{u}'" + suggest(u, EFFECT_FIELDS), u)
    copy = body.get("copy")
    if not isinstance(copy, str) or not copy:
        return err(f'effect {key} needs copy = "<stock effect path under art\\fx, no extension>"')
    if "." in os.path.basename(copy):
        return err(f'copy takes a stock effect path under art\\fx (no extension): "{copy}"', "copy")
    tex = body.get("textures", {})
    if not isinstance(tex, dict) or not all(isinstance(v, str) for v in tex.values()):
        return err('textures must be a table: [effect.<key>.textures] <stock texture> = "<PNG path>"', "textures")
    full = {}
    base = os.path.normcase(os.path.normpath(project_dir)) + os.sep
    for name, v in tex.items():
        p = os.path.normpath(os.path.join(project_dir, v))
        if not os.path.normcase(p).startswith(base):
            err(f"{v}: the PNG must be inside the project folder", name)
        elif not os.path.isfile(p):
            err(f"file not found: {v}", name)
        else:
            full[name] = p
    out.append(Effect(key, copy.replace("/", "\\").strip("\\"), full, path, line, lines))


BUILDING_REFUSED = {        # [building.*]: a map building has none of these (buildings spec 6.1)
    "build_at": "a map building has no build menu slot (place it on a map in WorldBuilder)",
    "cost": "a map building has no cost",
    "look": "a map building has no gun look",
    "soldier": "a map building holds no soldier of its own (soldiers garrison it in game)",
    "vehicle": "a map building holds no vehicle",
}


def _recipe(key, body, path, lines, parent, nested, out, errors, project_dir, category="unit"):
    """nested: 'soldier' / 'vehicle' for the squad's nested recipe, else None."""
    if parent is None:
        line = _find(lines, key)
    else:   # its own [unit.<squad>.soldier] header, or the squad's line for an inline table
        line = _find(lines, f".{nested}]", parent.line)

    def err(msg, needle=None):
        errors.append(RecipeError(msg, path, _find(lines, needle, line) if needle else line))

    if not isinstance(body, dict):
        err(f"'{key}' must be a table")
        return
    allowed = NESTED_FIELDS - {"requires"} if parent is not None else FIELDS | set(NESTED)
    if category != "upgrade":
        allowed = allowed - set(UPGRADE_ONLY)
    if category != "ability":
        allowed = allowed - set(ABILITY_ONLY)
    if category != "unit" or parent is not None:
        allowed = allowed - set(UNIT_ONLY)
    for u in sorted(set(body) - allowed - {"anims"}):
        if u in UPGRADE_ONLY and u in FIELDS:
            err(f"{u} belongs to an [upgrade.*]", u)
        elif u in ABILITY_ONLY:
            err(f"{u} belongs to an [ability.*]", u)
        elif u in UNIT_ONLY:
            err(f"{u} belongs on the squad ([unit.*])" if category == "unit" else f"{u} belongs to a [unit.*]", u)
        elif u == "requires" and parent is not None:
            err("requires belongs on the squad, not its soldier/vehicle", u)
        else:
            err(f"unknown field '{u}'" + suggest(u, allowed), u)
    if "anims" in body and nested != "soldier":
        err(ANIMS_PLACE, "anims")
    if parent is not None:
        key = body.get("key")
        if not isinstance(key, str):
            err(f'a nested soldier/vehicle needs key = "new_blueprint_name"')
            return
    if not KEY.fullmatch(key):
        err(f"'{key}': blueprint names use lower-case letters, digits, _ and - only")
        return
    if "build_by" in body and category != "building":
        err("build_by belongs to a [building.*]; a unit goes into a build menu with build_at", "build_by")
    if category == "building":
        # a unit-built building has a cost (build_by); a map building does not
        refused = [f for f in BUILDING_REFUSED if f in body and not (f == "cost" and "build_by" in body)]
        for f in refused:
            err(BUILDING_REFUSED[f], f)
        if isinstance(body.get("model"), dict) and {"character", "mesh_hook"} & set(body["model"]):
            err("a building model takes mesh only (no character or mesh_hook)",
                "character" if "character" in body["model"] else "mesh_hook")
        if refused:
            return
    r = Recipe(key=key, file=path, line=line, lines=lines, parent=parent, category=category)
    for k in ("copy", "stock"):
        if k in body and not isinstance(body[k], str):
            err(f"{k} must be a text value", k)
    r.copy, r.stock = body.get("copy"), body.get("stock")
    if r.copy and r.stock:
        err("use copy (make a new blueprint) or stock (change a stock one), not both", "stock")
    if "look" in body:
        if not isinstance(body["look"], str) or not body["look"]:
            err('look must be a stock weapon name: look = "conscript_ppsh-41_sub_machine_gun_mp"', "look")
        else:
            r.look = body["look"]
    if parent is not None:
        r.entry = body.get("entry", 0)
        if not isinstance(r.entry, int) or r.entry < 0:
            err("entry must be a number 0 or more", "entry")

    sets = body.get("set", {})
    if not isinstance(sets, dict):
        err('set must be a table: set = { "field.path" = value }', "set")
    else:
        r.set.update(sets)
    cost = body.get("cost", {})
    if not isinstance(cost, dict):
        err("cost must be a table like cost = { manpower = 300 }", "cost")
    else:
        for res, v in cost.items():
            if res not in RESOURCES:
                err(f"unknown cost '{res}'" + suggest(res, RESOURCES), "cost")
            else:
                r.set[f"{_cost_table(category)}.cost.{res}"] = v
    if "time" in body and category == "upgrade":
        t = body["time"]
        if not isinstance(t, (int, float)) or isinstance(t, bool) or t < 0:
            err("time must be the research time in seconds: time = 30", "time")
        else:
            r.set[f"{_cost_table(category)}.time_seconds"] = float(t)
    if "requires" in body and parent is None:
        r.requires = _requires(body["requires"], err)
    if "research_at" in body and category == "upgrade":
        v = body["research_at"]
        v = [v] if isinstance(v, str) else v
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
            err('research_at must name a building or a list of them: research_at = "my_tech_building"',
                "research_at")
        else:
            r.research_at = list(v)
    if "give_to" in body and category == "ability":
        v = body["give_to"]
        v = [v] if isinstance(v, str) else v
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
            err('give_to must name a unit or a list of them: give_to = ["my_conscripts"]', "give_to")
        else:
            r.give_to = list(v)
    if "on" in body and category == "ability":
        if body["on"] not in ABILITY_ON:
            err('on must be "squad" (the squad\'s ability list) or "soldier" (its soldier / vehicle\'s)', "on")
        elif "give_to" not in body:
            err("on says which list give_to fills: add give_to", "on")
        else:
            r.on = body["on"]
    if "cell" in body and category == "ability":
        c = body["cell"]
        if not isinstance(c, int) or isinstance(c, bool) or c not in ABILITY_CELLS:
            err("cell is where the button sits on the unit's ability card: row*10 + column, rows 1-3, columns 1-4 "
                "(cell = 31 is row 3, column 1)", "cell")
        else:
            r.set[ABILITY_CELL] = c
    if "drop_abilities" in body and category == "unit" and parent is None:
        v = body["drop_abilities"]
        v = [v] if isinstance(v, str) else v
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
            err('drop_abilities must name abilities: drop_abilities = ["conscript_oorah_mp"]', "drop_abilities")
        else:
            r.drop_abilities = list(v)

    texts = {}
    if "name" in body:
        texts["screen_name"] = body["name"]
    if "description" in body:
        texts["help_text"] = body["description"]
    extra = body.get("text", {})
    if not isinstance(extra, dict):
        err("text must be a table: text = { field = \"text\" }", "text")
    else:
        texts.update(extra)
    for f, s in texts.items():
        if not isinstance(s, str):
            err(f"text for {f} must be a text value", f)
        elif "\t" in s or "\n" in s or "\r" in s:
            err(f"text for {f} has a tab or line break (not allowed in .ucs)", f)
        else:
            r.text[f] = s

    def file_value(v, needle):
        if not isinstance(v, str):
            err(f"{needle} must be a file path", needle)
            return None
        full = os.path.normpath(os.path.join(project_dir, v))
        if not os.path.isfile(full):
            err(f"file not found: {v}", needle)
            return None
        return full

    for s in ICON_SHORTCUTS:
        if s in body:
            r.icons[s] = file_value(body[s], s)
    icons = body.get("icons", {})
    if not isinstance(icons, dict):
        err("icons must be a table: icons = { field = \"file.png\" }", "icons")
    else:
        for f, v in icons.items():
            r.icons[f] = file_value(v, f)

    if "model" in body:
        r.model = _model(body["model"], err, file_value)
    if "anims" in body and nested == "soldier":
        r.anims = _anims(body["anims"], err, file_value)
    if "build_at" in body:
        b = body["build_at"]
        if not isinstance(b, dict) or not isinstance(b.get("building"), str) or not isinstance(b.get("slot"), int):
            err("build_at needs building and slot: build_at = { building = \"hq_mp\", slot = 13 }", "build_at")
        else:
            r.build_at = {"building": b["building"], "slot": b["slot"]}
    if "build_by" in body and category == "building":
        r.build_by = _build_by(body["build_by"], err)

    out.append(r)
    if parent is None:
        for n in NESTED:
            if n in body:
                _recipe(None, body[n], path, lines, r, n, out, errors, project_dir)


def _cost_table(category):
    """Where cost / time live: an upgrade keeps them in upgrade_bag (stock dumps 2026-10-27), an ability in ability_bag
    (stock dump 2026-11-01), the rest in cost_ext."""
    return {"upgrade": "upgrade_bag.time_cost", "ability": "ability_bag"}.get(category, "cost_ext.time_cost")


REQ_SHAPE = ('requires: one of upgrade, squad_upgrade, entity_upgrade, building, race, veterancy, or a group '
             'all = [...], any = [...], not = {...}; e.g. [unit.x.requires] all = [{ upgrade = "my_tech" }, '
             '{ building = "my_depot" }]')


def _requires(b, err):
    """[<cat>.<key>.requires] -> {"tree", "reason", "keep_stock"}, or None after an error (spec 11, 3b)."""
    if not isinstance(b, dict):
        err(REQ_SHAPE, "requires")
        return None
    show = b.get("show", "greyed")
    keep = b.get("keep_stock", True)
    ok = True
    if show not in REQ_SHOW:
        err(f"requires show must be greyed or hidden (got {show!r})", "show")
        ok = False
    if not isinstance(keep, bool):
        err("requires keep_stock must be true or false", "keep_stock")
        ok = False
    tree = _req_node({k: v for k, v in b.items() if k not in ("show", "keep_stock")}, err)
    if tree is None or not ok:
        return None
    return {"tree": tree, "reason": REQ_SHOW[show], "keep_stock": keep}


def _req_node(n, err):
    """One requirement node -> ("all"|"any", [nodes]) / ("not", node) / (leaf, value, count) or None."""
    if not isinstance(n, dict) or not n:
        err(REQ_SHAPE, "requires")
        return None
    keys = set(n) - {"count"}
    if len(keys) != 1:
        err(f"requires: one key per node, got {', '.join(sorted(keys)) or 'none'} ({REQ_SHAPE})", "requires")
        return None
    (k,) = keys
    v = n[k]
    if "count" in n and k != "building":
        err("requires: count goes with building only", "count")
        return None
    if k in ("all", "any"):
        if not isinstance(v, list) or not v:
            err(f"requires {k} must be a list of nodes: {k} = [{{ upgrade = \"a\" }}, ...]", "requires")
            return None
        kids = [_req_node(x, err) for x in v]
        return None if None in kids else (k, kids)
    if k == "not":
        kid = _req_node(v, err)
        return None if kid is None else ("not", kid)
    if k not in REQ_LEAVES:
        err(f"requires: unknown key '{k}'" + suggest(k, list(REQ_LEAVES) + list(REQ_GROUPS)), "requires")
        return None
    want = REQ_LEAVES[k]
    if not isinstance(v, want) or isinstance(v, bool) or (want is str and not v):
        err(f"requires {k} must be {'a name' if want is str else 'a whole number'}", "requires")
        return None
    if k == "race" and v not in RACES:
        err(f"requires race must be one of {', '.join(RACES)} (got {v!r})", "requires")
        return None
    if k == "veterancy" and not 1 <= v <= 5:
        err(f"requires veterancy is a rank 1 to 5 (got {v})", "requires")
        return None
    count = n.get("count", 1)
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        err("requires count must be a whole number 1 or more", "count")
        return None
    return (k, v, count)


def _build_by(b, err):
    """[building.*] build_by = { unit = "<squad>", menu = "<menu name>", cell = 34 } (unit-built buildings spec 4)."""
    shape = 'build_by needs unit and cell: build_by = { unit = "pioneer_squad_mp", menu = "basic", cell = 34 }'
    if not isinstance(b, dict) or not isinstance(b.get("unit"), str) or not b["unit"] \
            or not isinstance(b.get("cell"), int) or isinstance(b.get("cell"), bool):
        err(shape, "build_by")
        return None
    bad = False
    for u in sorted(set(b) - BUILD_BY_FIELDS):
        err(f"unknown build_by field '{u}'" + suggest(u, BUILD_BY_FIELDS), "build_by")
        bad = True
    if "menu" in b and (not isinstance(b["menu"], str) or not b["menu"]):
        err('build_by menu must be a menu name like "basic"', "build_by")
        bad = True
    return None if bad else {"unit": b["unit"], "menu": b.get("menu"), "cell": b["cell"]}


def _anims(a, err, file_value):
    """[unit.<squad>.soldier.anims]: file = the anims glTF the add-on exports, scope = "unit" (default) | "all"."""
    if not isinstance(a, dict):
        err('anims must be a table: [unit.<squad>.soldier.anims] with file = "<anims glTF>"', "anims")
        return None
    for u in sorted(set(a) - ANIMS_FIELDS):
        err(f"unknown anims field '{u}'" + suggest(u, ANIMS_FIELDS), u)
    if "file" not in a:
        err('anims needs file = "<anims glTF>" (written by Export to mod in Blender)', "anims")
        return None
    scope = a.get("scope", "unit")
    if scope not in ANIMS_SCOPES:
        err('scope must be "unit" or "all"', "scope")
        return None
    full = file_value(a["file"], "file")
    return {"file": full, "scope": scope} if full else None


def _model(m, err, file_value):
    if not isinstance(m, dict):
        err("model must be a table", "model")
        return None
    for u in sorted(set(m) - MODEL_FIELDS):
        err(f"unknown model field '{u}'" + suggest(u, MODEL_FIELDS), u)
    if not isinstance(m.get("copy"), str) or not isinstance(m.get("name"), str):
        err('model needs copy = "<stock model path>" and name = "<new model name>"', "model")
        return None
    if not KEY.fullmatch(m["name"]):
        err(f"model name '{m['name']}': lower-case letters, digits, _ and - only", "name")
    if sum(k in m for k in ("mesh", "character", "mesh_hook")) > 1:
        err("model takes one of mesh, character or mesh_hook", "mesh" if "mesh" in m else "character")
    out = {"copy": m["copy"], "name": m["name"], "mesh_hook": m.get("mesh_hook"),
           "mesh": file_value(m["mesh"], "mesh") if "mesh" in m else None,
           "character": file_value(m["character"], "character") if "character" in m else None,
           "motion_tree": m.get("motion_tree", f"{m['name']}_newmotiontree"), "textures": {}}
    textures = m.get("textures", {})
    if not isinstance(textures, dict):
        err("textures must be a table", "textures")
        return out
    for k, spec in textures.items():
        key = k.replace("/", "\\").lower()
        if spec == "stock_median":
            out["textures"][key] = spec
        elif isinstance(spec, str):
            out["textures"][key] = file_value(spec, k)
        elif isinstance(spec, dict) and isinstance(spec.get("color"), list) and len(spec["color"]) == 3:
            out["textures"][key] = {"color": spec["color"], "noise": spec.get("noise", 0),
                                    "seed": spec.get("seed", 0), "size": spec.get("size", 512)}
        else:
            err(f'texture {k}: a .png path, "stock_median", or {{ color = [r, g, b], noise = 6, seed = 1 }}', k)
    return out
