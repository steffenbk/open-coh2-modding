"""Unit names and tooltips: mod string ids (20,000,001+) in a .ucs file."""
from .. import _deps  # noqa: F401
from rgd_parser import DT_INTEGER
from ..stock import kind_of, suggest
from . import ui


def apply(r, ctx):
    if not r.text:
        return
    rel = ctx.made[r.key.lower()]
    table = ui.ui_table(ctx.attrib[rel], kind_of(rel))
    given = set()
    for field, s in r.text.items():
        e = ui.find_leaf(table, field)
        if (e is None or e.type != DT_INTEGER) and field.lower() == "screen_name":
            # 68 of 474 stock squads have none (probes/probe_nameless_squads.py, 2026-10-06)
            ctx.error(r, f"this stock blueprint has no in-game name field ({table.name} has no screen_name); "
                         "leave out name", field)
            continue
        if e is None or e.type != DT_INTEGER:
            ctx.error(r, f"no text field '{field}' in {table.name}"
                      + suggest(field, ui.leaf_names(table, DT_INTEGER)), field)
            continue
        if e.value in given:
            ctx.error(r, f"text field '{field}' shares its stock text with another field you set; "
                         "set only one of them", field)
            continue
        tid = ctx.lock.text_id(f"{r.key.lower()}:{field.lower()}")
        n = ui.retarget(table, e, DT_INTEGER, tid)
        given.add(tid)
        ctx.ucs[tid] = s
        ctx.report.append(f"  text {field}: {n} field(s) -> {tid} \"{s}\"")
