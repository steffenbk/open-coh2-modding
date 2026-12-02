"""Find and change fields of a blueprint's UI table (texts, icons)."""
import re

from .. import _deps  # noqa: F401
from rgd_parser import DT_TABLE, DT_TABLE_INT

UI_TABLE = {"sbps": "squad_ui_ext", "ebps": "ui_ext"}
_HASH = re.compile(r"0x[0-9A-Fa-f]{8}")


def ui_table(rgd, kind):
    name = UI_TABLE.get(kind)
    hit = rgd.root.get(name) if name else None
    return hit if hit is not None else rgd.root


def _walk(table):
    for c in table.value:
        if c.type in (DT_TABLE, DT_TABLE_INT):
            yield from _walk(c)
        else:
            yield c


def find_leaf(table, field):
    if _HASH.fullmatch(field):
        h = int(field, 16)
        return next((c for c in _walk(table) if c.hash == h), None)
    f = field.lower()
    return next((c for c in _walk(table) if (c.name or "").lower() == f), None)


def leaf_names(table, type_id):
    return sorted({c.name for c in _walk(table) if c.type == type_id and c.name})


def retarget(table, entry, type_id, new):
    """Point every field holding entry's stock value at new (Relic repeats texts and icons in
    several ui entries). An empty stock value (0 / "") changes only entry itself."""
    old = entry.value
    if old in (0, ""):
        entry.value = new
        return 1
    n = 0
    for c in _walk(table):
        if c.type == type_id and c.value == old:
            c.value = new
            n += 1
    return n
