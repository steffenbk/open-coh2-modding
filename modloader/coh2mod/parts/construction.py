"""Put a [building.*] into a builder squad's construction menu (squad_engineer_ext; unit-built buildings spec 2, 4).

The tree, the same in all 73 stock sbps that have it (probe_unit_built3.md):
squad_engineer_ext . menus -> menu {name, construction_type, entries -> entry {ebps, cell}}."""
import ntpath
import re

from .. import paths
from ..project import PAGE_CELL
from ..stock import kind_of
from . import build_menu
from .build_menu import _clone

ENGINEER_EXT = 0x9A77A86C   # squad_engineer_ext
MENUS = 0xB8B7E5D7          # its menus (one table per menu, each named MENU)
MENU = 0x5319C6EE
MENU_NAME = 0x60FF127D      # "basic", "advanced", "basic_infantry"
ENTRIES = 0xF60FE1E9        # a menu's buttons (each named ENTRY)
ENTRY = 0x42DB4B72
EBPS = 0x2F0167EC           # the building's ebps name
CELL = 0xB72D3D3B           # grid cell row*10+column (the build-menu UI position hash)
CELLS = [r * 10 + c for r in (1, 2, 3) for c in (1, 2, 3, 4)]
NEEDS = re.compile(r"(^|\.)(structure_name|entity_blueprint_name)$")   # requirement leaves (probe_unit_built.md)


def _kid(t, h):
    return next((c for c in t.value if c.hash == h), None)


def _menus(rgd):
    """The menu tables of a squad, or [] when it has no construction menu."""
    ext = _kid(rgd.root, ENGINEER_EXT)
    ms = _kid(ext, MENUS) if ext is not None else None
    return [m for m in ms.value if m.hash == MENU] if ms is not None else []


def _name(m):
    n = _kid(m, MENU_NAME)
    return n.value if n is not None else ""


def _entries(m):
    es = _kid(m, ENTRIES)
    return [e for e in es.value if e.hash == ENTRY] if es is not None else []


def _buttons(m):
    return [(_kid(e, EBPS).value, _kid(e, CELL).value) for e in _entries(m)]


def menus(rgd):
    """[(menu name, [(ebps, cell)])] of a squad blueprint."""
    return [(_name(m), _buttons(m)) for m in _menus(rgd)]


def _bare(v):
    b = ntpath.basename(str(v).replace("/", "\\")).lower()
    return b[:-4] if b.endswith(".rgd") else b


def _warn_needs(r, ctx, builder_menus):
    """Warn when a building in the builder's menus or a squad of the copy's production menu needs the stock building
    the recipe copies: a copy does not count for that rule (spec 5)."""
    stock = _bare(r.copy)
    near = [ebp for m in builder_menus for ebp, _ in _buttons(m)] + [sq for _, sq in _production(ctx.rgd(r))]
    seen = set()
    for name in near:
        if not name or name.lower() in seen or name.lower() == r.key.lower():
            continue
        seen.add(name.lower())
        try:
            rel = ctx.find(name)
        except LookupError:
            continue
        rgd = ctx.attrib.get(rel) or ctx.bps.load(rel)
        for p, e in paths.leaves(rgd.root):
            if NEEDS.search(p) and isinstance(e.value, str) and _bare(e.value) == stock:
                ctx.report.append(f"warning: {r.key}: {name} needs {e.value} ({p}); this mod's {r.key} does not count")


def _production(rgd):
    try:
        return build_menu.menu(rgd)
    except AttributeError:          # a spawner entry without squad / position fields
        return []


def _page_cell(ctx, name):
    """The page button cell of a page (own [page.*] or stock construction_menu), or None."""
    try:
        rel = ctx.made.get(name.lower()) or ctx.bps.find("construction_menu/" + name)
        return paths.resolve((ctx.attrib.get(rel) or ctx.load(rel)).root, PAGE_CELL).value
    except (LookupError, paths.PathError):
        return None


def _add_page(page, ctx, unit, ms):
    """A new menu table on the builder for own page `page` (gate G-C, spec 10.2): a copy of its table for the page's
    source page (else its first), named after the page, emptied. (table, layout entry), or None after an error."""
    cell = _page_cell(ctx, page.key)
    taken = {_page_cell(ctx, _name(m)): _name(m) for m in ms}
    if cell in taken:
        free = [c for c in CELLS if c not in taken]
        ctx.error(page, f"page button cell {cell} of {page.key} is taken by {taken[cell]} on {unit}; free: {free}",
                  "cell")
        return None
    src = ntpath.basename(page.copy.replace("/", "\\")).lower()
    m = _clone(next((x for x in ms if _name(x).lower() == src), ms[0]))
    _kid(m, MENU_NAME).value = page.key
    ents = _kid(m, ENTRIES)
    layout = next((e for x in ms for e in _entries(x)), None)
    ents.value = [e for e in ents.value if e.hash != ENTRY]
    return m, layout


def apply_all(recipes, ctx):
    pages = {r.key.lower(): r for r in recipes if r.category == "page"}
    for r in recipes:
        if not r.build_by or r.key.lower() not in ctx.made:
            continue
        unit, want, cell = r.build_by["unit"], r.build_by["menu"], r.build_by["cell"]
        try:
            urel = ctx.find(unit)
        except LookupError as e:
            ctx.error(r, str(e), "build_by")
            continue
        if kind_of(urel) != "sbps":
            ctx.error(r, f"{unit} is not a squad (build_by names the squad that builds it)", "build_by")
            continue
        urgd = ctx.attrib.get(urel) or ctx.load(urel)
        ms = _menus(urgd)
        if not ms:
            ctx.error(r, f"{unit} has no construction menu (squad_engineer_ext)", "build_by")
            continue
        names = ", ".join(_name(m) for m in ms)
        if want is None:
            if len(ms) > 1:
                ctx.error(r, f'{unit} has {len(ms)} construction menus; pick one with menu = "...": {names}',
                          "build_by")
                continue
            m = ms[0]
        layout = None      # set when m is a new page table, not yet on the builder
        if want is not None:
            m = next((x for x in ms if _name(x).lower() == want.lower()), None)
            page = pages.get(want.lower())
            if m is None and page is not None:
                if want.lower() not in ctx.made:
                    ctx.error(r, f"skipped: its page {page.key} could not be built (see the error above)", "build_by")
                    continue
                added = _add_page(page, ctx, unit, ms)
                if added is None:
                    continue
                m, layout = added
            if m is None:
                own = f"; own pages: {', '.join(p.key for p in pages.values())}" if pages else ""
                ctx.error(r, f"{unit} has no construction menu '{want}'; its menus: {names}{own}", "build_by")
                continue
        used = {}
        for ebp, c in _buttons(m):
            used.setdefault(c, ebp)
        free = [c for c in CELLS if c not in used]
        if cell not in CELLS:
            ctx.error(r, f"cell {cell} is not on the grid (row then column: 11-14, 21-24, 31-34); free: {free}",
                      "build_by")
            continue
        if cell in used:
            ctx.error(r, f"cell {cell} of {unit} menu {_name(m)} is taken by {used[cell]}; free: {free}", "build_by")
            continue
        ents = _entries(m) or ([layout] if layout is not None else [])
        if not ents:
            ctx.error(r, f"{unit} menu {_name(m)} is empty (no entry to copy the layout from)", "build_by")
            continue
        entry = _clone(ents[0])
        _kid(entry, EBPS).value = r.key
        _kid(entry, CELL).value = cell
        _kid(m, ENTRIES).value.append(entry)
        if layout is not None:
            _kid(_kid(urgd.root, ENGINEER_EXT), MENUS).value.append(m)
            ctx.report.append(f"{unit}: new page {_name(m)} (button cell {_page_cell(ctx, _name(m))})")
        ctx.attrib[urel] = urgd
        note = "" if unit.lower() in ctx.made else " (stock squad: every one in this mod gets the button)"
        ctx.report.append(f"{unit}: construction menu {_name(m)} cell {cell} -> {r.key}{note}")
        if r.copy:
            _warn_needs(r, ctx, ms)
    used = {(r.build_by["menu"] or "").lower() for r in recipes if r.build_by}
    for k, p in pages.items():
        if k in ctx.made and k not in used:
            ctx.warn(p, f"no building puts itself on page {p.key} (build_by menu = \"{p.key}\"), so no builder shows it")
