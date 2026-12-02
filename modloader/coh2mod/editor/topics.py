"""Veterancy, criticals and AI blocks of the unit page (editor expansion spec 15): which fields of the open unit belong to
each, with a label, grouped by rank / health band. Only picks fields; the page edits them like any other field and save()
writes them, so a build writes nothing new. Field paths as in compare.py (survey 2026-11-02)."""
from . import compare

_AI = next(rows for title, rows in compare.SECTIONS if title == "AI and behaviour")
USAGE = {"multiplication": "x", "addition": "+", "enable": "on / off"}


def _pretty(name):
    return str(name).replace("_", " ").strip().capitalize()


def _rows(part):
    """{path: field row} of the fields the page may change."""
    return {f["path"]: f for f in (part or {}).get("fields", []) if not f["readonly"]}


def _veterancy(squad, faction):
    vals = compare._values(squad)
    table, n = compare.vet_table(vals, faction)
    if table is None:
        return None
    edit = _rows(squad)
    ranks = {}
    for p, v in vals.items():
        m = compare._RANK.fullmatch(p)
        if not m or int(m.group(1)) != table:
            continue
        rank = ranks.setdefault(int(m.group(2)), {"rows": [], "also": []})
        if m.group(3) == "experience_value" and p in edit:
            rank["rows"].insert(0, {"part": "squad", "path": p, "label": "Experience needed", "unit": "xp", "hint": ""})
        mod = compare._MOD_REF.fullmatch(p)
        if mod:
            base = mod.group(1)
            if base + ".value" in edit:
                usage = str((vals.get(base + ".usage_type") or [""])[0])
                target = str((vals.get(base + ".target_type_name") or [""])[0])
                hint = " ".join(x for x in (USAGE.get(usage, usage), "on " + target if target else "") if x)
                rank["rows"].append({"part": "squad", "path": base + ".value", "label": _pretty(compare._bare_ref(v[0])),
                                     "unit": "", "hint": hint})
        elif compare._ACT_REF.fullmatch(m.group(3)) and compare._bare_ref(v[0]) not in compare.PLAIN_ACTIONS:
            rank["also"].append(_pretty(compare._bare_ref(v[0])))
    sections = [{"title": f"Rank {i + 1}", "rows": r["rows"], "note": ("Also gets: " + ", ".join(r["also"])) if r["also"] else ""}
                for i, r in ((i, ranks[i]) for i in sorted(ranks))]
    note = (f"This squad has {n} veterancy tables; these are the ones {faction or 'any faction'} uses." if n > 1 else "")
    return {"id": "veterancy", "title": "Veterancy", "sections": sections, "note": note}


def _criticals(body, pid):
    edit = _rows(body)
    vals = compare._values(body)
    bands = {}
    for p, v in vals.items():
        m = compare._BAND.fullmatch(p)
        if m:
            bands.setdefault(int(m.group(1)), {"health": None, "rows": {}, "names": {}})["health"] = p if p in edit else None
            continue
        m = compare._CRIT.fullmatch(p)
        if m:
            band = bands.setdefault(int(m.group(1)), {"health": None, "rows": {}, "names": {}})
            i = int(m.group(2))
            if m.group(3) == "weight" and p in edit:
                band["rows"][i] = p
            elif m.group(3) == "critical":
                band["names"][i] = v[0]
    sections = []
    for b, band in sorted(bands.items()):
        rows = ([{"part": pid, "path": band["health"], "label": "Band starts at health left", "unit": "",
                  "hint": "1 = full, 0 = destroyed (inference)"}] if band["health"] else [])
        rows += [{"part": pid, "path": band["rows"][i], "label": _pretty(compare._bare_ref(band["names"].get(i, "?"))),
                  "unit": "", "hint": "Weight: chance against the others in this band"} for i in sorted(band["rows"])]
        if rows:
            sections.append({"title": f"Band {b + 1}", "rows": rows, "note": ""})
    if not sections:
        return None
    return {"id": "criticals", "title": "Critical hits", "sections": sections,
            "note": "Which critical hit a shot can cause, per band of health left. Band health values are an inference."}


def _ai(squad):
    edit = _rows(squad)
    rows = [{"part": "squad", "path": path, "label": label, "unit": unit, "hint": ""}
            for _, label, unit, part, path in _AI if part == "squad" and path in edit]
    if not rows:
        return None
    return {"id": "behaviour", "title": "AI and suppression", "sections": [{"title": "", "rows": rows, "note": ""}],
            "note": "AI plans are the game's own .lua plan names."}


def of(unit):
    """[topic] for one Editor.unit() result: {id, title, note, sections: [{title, note, rows: [{part, path, label, unit,
    hint}]}]}; a topic the unit has no fields for is left out. Buildings get none."""
    if unit.get("kind") == "building":
        return []
    out = [_veterancy(unit["squad"], unit.get("faction", "")), _ai(unit["squad"])]
    if unit.get("entity"):
        out.insert(1, _criticals(unit["entity"], "entity"))
    return [t for t in out if t]
