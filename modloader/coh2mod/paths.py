"""Field paths into a blueprint: 'squad_loadout_ext.unit_list[0].num', '0x3251A3EE'."""
import json
import re

from . import _deps  # noqa: F401
from rgd_parser import (DT_FLOAT, DT_INTEGER, DT_BOOL, DT_STRING, DT_WSTRING, DT_TABLE, DT_TABLE_INT,
                        TYPE_NAMES)
from .stock import suggest

TABLES = (DT_TABLE, DT_TABLE_INT)
_PART = re.compile(r"([^.\[\]]*)((?:\[\d+\])*)")   # name may be empty: "[3]" at the root
_HASH = re.compile(r"0x[0-9A-Fa-f]{8}")


class PathError(ValueError):
    pass


def _parse(path):
    steps = []
    for raw in path.split("."):
        m = _PART.fullmatch(raw.strip())
        if not m or not (m.group(1) or m.group(2)):
            raise PathError(f"bad path part '{raw}' in '{path}'")
        if m.group(1):
            steps.append(("key", m.group(1)))
        steps += [("index", int(n)) for n in re.findall(r"\[(\d+)\]", m.group(2))]
    return steps


def _child(table, key):
    if _HASH.fullmatch(key):
        h = int(key, 16)
        return next((c for c in table.value if c.hash == h), None)
    k = key.lower()
    return next((c for c in table.value if (c.name or "").lower() == k), None)


def resolve(root, path):
    entry, shown = root, ""
    for kind, v in _parse(path):
        if entry.type not in TABLES:
            raise PathError(f"'{shown}' is a value, not a table (in '{path}')")
        if kind == "index":
            if v >= len(entry.value):
                raise PathError(f"'{shown}' has {len(entry.value)} entries; [{v}] does not exist")
            entry, shown = entry.value[v], f"{shown}[{v}]"
            continue
        hit = _child(entry, v)
        if hit is None:
            names = [c.name or "" for c in entry.value]
            where = f"'{shown}'" if shown else "the blueprint"
            raise PathError(f"no field '{v}' in {where}" + suggest(v, names))
        entry, shown = hit, f"{shown}.{v}" if shown else v
    return entry


def coerce(entry, value, path):
    t = entry.type
    if t in TABLES:
        raise PathError(f"'{path}' is a table ({len(entry.value)} fields); set one of its fields")
    ok = None
    if t == DT_BOOL and isinstance(value, bool):
        ok = value
    elif t == DT_FLOAT and isinstance(value, (int, float)) and not isinstance(value, bool):
        ok = float(value)
    elif t == DT_INTEGER and isinstance(value, int) and not isinstance(value, bool) \
            and -0x80000000 <= value <= 0xFFFFFFFF:
        ok = value & 0xFFFFFFFF
    elif t == DT_STRING and isinstance(value, str) and value.isascii():
        ok = value
    elif t == DT_WSTRING and isinstance(value, str):
        ok = value
    if ok is None:
        raise PathError(f"'{path}' is {TYPE_NAMES.get(t, t)} (stock value {entry.value!r}); got {value!r}")
    return ok


def leaves(root):
    """[(path, entry)] for every value in the blueprint, in file order."""
    out = []

    def walk(table, prefix):
        counts = {}
        for c in table.value:
            k = (c.name or "").lower()
            counts[k] = counts.get(k, 0) + 1
        for i, c in enumerate(table.value):
            if table.type == DT_TABLE_INT or counts[(c.name or "").lower()] > 1:
                p = f"{prefix}[{i}]"
            else:
                p = f"{prefix}.{c.name}" if prefix else c.name
            if c.type in TABLES:
                walk(c, p)
            else:
                out.append((p, c))
    walk(root, "")
    return out


def toml_value(entry):
    v = entry.value
    if entry.type == DT_BOOL:
        return "true" if v else "false"
    if entry.type == DT_FLOAT:
        s = f"{v:.9g}"
        return s if any(ch in s for ch in ".en") else s + ".0"
    if entry.type == DT_INTEGER:
        return str(v)
    return json.dumps(v, ensure_ascii=False)
