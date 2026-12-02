"""coh2mod gate-pack: several gate projects in one mod, so one game launch checks them all (improvement plan
2026-11-11, Task 6 step 1). The loader runs one mod per launch, so the merge happens before the build: each project is
exported as a content pack and imported into a generated project, through the same code as `coh2mod pack`. Nothing is
renamed or moved: a menu cell two projects both use, or a name both make, stops the merge with a list of every clash."""
import os
import shutil
import tempfile

from . import packs
from . import project as projectmod
from .errors import RecipeError

MARK = ".gate-pack"            # in the generated project: the folder may be wiped and written again


def _cells(proj):
    """{(where, cell): unit key} of one project: build menu cells (build_at) and construction menu cells (build_by)."""
    out = {}
    for r in proj.recipes:
        if r.build_at:
            out[(f"{packs._bare(r.build_at['building'])} build menu", r.build_at["slot"])] = r.key
        if r.build_by:
            menu = r.build_by.get("menu") or "only menu"
            out[(f"{r.build_by['unit'].lower()} {menu} construction menu", r.build_by["cell"])] = r.key
    return out


def cell_clashes(projs):
    """['hq_mp build menu cell 13: gate_conscripts (editor_ability_gate), drill_conscripts (editor_upgrade_gate)']"""
    seen = {}
    for p in projs:
        for place, key in _cells(p).items():
            seen.setdefault(place, []).append(f"{key} ({p.id})")
    return [f"{where} cell {cell}: {', '.join(who)}" for (where, cell), who in sorted(seen.items(), key=str)
            if len(who) > 1]


def _check_target(target, sources):
    full = os.path.abspath(target)
    for s in sources:
        if os.path.normcase(full) == os.path.normcase(os.path.abspath(s)):
            raise RecipeError(f"{target} is one of the gate projects; give another --into folder")
    if os.path.exists(full):
        if not os.path.isfile(os.path.join(full, MARK)):
            raise RecipeError(f"{target} exists and was not made by gate-pack; give another --into folder")
        shutil.rmtree(full)


def merge(sources, target, mod_id, build_id):
    """Write the generated project `target` from the gate projects `sources`; returns a report. Refuses before writing
    when a project does not load, has pack dependencies, or two projects clash (menu cell, name, model)."""
    if len(sources) < 2:
        raise RecipeError("gate-pack needs two or more projects")
    if not projectmod.MOD_ID.fullmatch(mod_id):
        raise RecipeError(f"mod id '{mod_id}': use letters, digits, _ and - only")
    projs = [projectmod.load(s) for s in sources]
    ids = [p.id for p in projs]
    if len(set(ids)) != len(ids):
        raise RecipeError(f"the same project twice: {', '.join(ids)}")
    for p in projs:
        if p.depends:
            raise RecipeError(f"{p.id} depends on pack(s) {', '.join(d.id for d in p.depends)}: gate-pack takes "
                              "projects without pack dependencies (test that one on its own)")
    clash = cell_clashes(projs)
    if clash:
        raise RecipeError("menu cells used twice, nothing written (move one unit in its project): " + "; ".join(clash))
    _check_target(target, sources)
    target = os.path.abspath(target)
    os.makedirs(target)
    with open(os.path.join(target, MARK), "w", encoding="utf-8", newline="\n") as f:
        f.write("Made by coh2mod gate-pack from:\n" + "".join(os.path.abspath(s) + "\n" for s in sources))
    with open(os.path.join(target, "mod.toml"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f'# Made by coh2mod gate-pack from {", ".join(ids)}. Written again by every gate-pack run: edit the '
                f'gate projects, not this folder.\n[mod]\nid = "{mod_id}"\nname = "{mod_id}"\nversion = "1.0.0"\n'
                f'author = "gate-pack"\n')
    report = {"mod_id": mod_id, "project": target, "projects": []}
    work = tempfile.mkdtemp(prefix="coh2_gatepack_")
    try:
        for src, p in zip(sources, projs):
            pack = os.path.join(work, packs.default_name(p.id, p.version))
            m = packs.export(src, pack, build_id)
            try:
                rep = packs.import_pack(target, pack, build_id)
            except RecipeError as e:
                raise RecipeError(f"{p.id} clashes with an earlier gate project, nothing kept: {e}") from None
            report["projects"].append({"id": p.id, "dir": os.path.abspath(src), "objects": rep["objects"],
                                       "files": len(m["files"])})
        projectmod.load(target)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return report
