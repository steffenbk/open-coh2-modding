"""coh2mod import-art: check a modder's glTF (full conversion in memory), then copy it and its
changed PNG textures into <project>\\art\\<asset>\\ and write units\\<asset>.toml (spec section 2).
Nothing is written when the check finds an error. Unchanged textures are not listed (no re-encode)."""
import json
import os
import shutil
import tomllib

from . import checks, model_gltf, recipe_edit
from .errors import CheckFailed, RecipeError
from .project import KEY

KINDS = ("soldier", "vehicle")


def _copy_gltf(src, dst):
    with open(src, encoding="utf-8") as f:
        g = json.load(f)
    if len(g.get("buffers", [])) != 1:
        raise RecipeError(f"{src}: expected one .bin buffer, found {len(g.get('buffers', []))}")
    bin_src = os.path.join(os.path.dirname(os.path.abspath(src)), g["buffers"][0]["uri"])
    name = os.path.splitext(os.path.basename(dst))[0] + ".bin"
    if os.path.normcase(os.path.abspath(bin_src)) != os.path.normcase(os.path.join(os.path.dirname(dst), name)):
        shutil.copyfile(bin_src, os.path.join(os.path.dirname(dst), name))
    g["buffers"][0]["uri"] = name
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(g, f)


def _anims_gltf(path):
    """Refuse an anims glTF the soldier anims build could not use (one plain sentence)."""
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as f:
            g = json.load(f)
        coh2 = g["scenes"][g.get("scene", 0)]["extras"]["coh2"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise RecipeError(f"{name}: not a soldier animations glTF (export it again from Blender)") from None
    if not isinstance(coh2, dict) or not coh2.get("soldier_anims") or not coh2.get("rig"):
        raise RecipeError(f"{name} holds no soldier animations (export it again from Blender)")


def import_art(project_dir, gltf_path, fs, asset, unit, textures_dir=None, anims=None, keep_editor_fields=False):
    """anims: the soldier animations glTF the add-on exported (soldier anims spec, Add-on): copied to
    art/<asset>/<asset>_anims.gltf, and [unit.<key>.soldier.anims] file points at it. keep_editor_fields: an existing
    unit keeps its name, build menu place and cost (recipe_edit.EDITOR_OWNED, the add-on passes it)."""
    try:
        kind = model_gltf.read_gltf(gltf_path)[0].get("kind")
    except (ValueError, KeyError, OSError):
        kind = None                        # check() reports the real problem below
    if kind == "gun":
        return import_gun(project_dir, gltf_path, fs, asset, textures_dir)
    if kind == "building":
        return import_building(project_dir, gltf_path, fs, asset, unit, textures_dir)
    project_dir = os.path.abspath(project_dir)
    if not os.path.isfile(os.path.join(project_dir, "mod.toml")):
        raise RecipeError(f"{project_dir}: no mod.toml here (make a project first)")
    if not KEY.fullmatch(asset):
        raise RecipeError(f"model name '{asset}': use lower-case letters, digits, _ and - only")
    rep = checks.check(fs, gltf_path, textures_dir)
    ex = rep.extras or {}
    if rep.extras is not None:
        if ex.get("kind") not in KINDS:
            rep.add("error", f"a {ex.get('kind')} cannot go into a mod yet (soldiers and vehicles only; "
                             "props and team weapons come later)")
        else:
            missing = [k for k in ("mesh", "copy", "unit") if not ex.get(k)]
            if missing:
                rep.add("error", f"{os.path.basename(gltf_path)} was not made by Start from stock / open "
                                 f"(it lacks {', '.join(missing)}); re-open the model")
            elif not ex["unit"].get("squad"):
                rep.add("error", "this model was not opened from a stock squad; start from a squad in the list")
        key = (unit or {}).get("key")
        if not key:
            rep.add("error", "a unit key is needed (--unit)")
        elif not KEY.fullmatch(key):
            rep.add("error", f"unit key '{key}': use lower-case letters, digits, _ and - only")
        if anims and ex.get("kind") != "soldier":
            rep.add("error", "only a soldier has soldier animations")
    if rep.errors:
        raise CheckFailed(rep.issues)
    if anims:
        _anims_gltf(anims)
    dst = os.path.join(project_dir, "art", asset)
    target = os.path.join(dst, asset + ".gltf")
    # no textures folder: nothing is known about the PNGs, so the recipe's textures table stays (M5)
    mesh, textures, issues, copies = ex["mesh"], ({} if textures_dir else None), list(rep.issues), []
    for stem in rep.changed_textures:
        if not stem.lower().startswith(mesh.lower()):
            issues.append(checks.Issue("warning", f"texture {stem}.png is not named after {mesh}; skipped", stem))
            continue
        copies.append((os.path.join(textures_dir, stem + ".png"), os.path.join(dst, stem + ".png")))
        textures[(asset + stem[len(mesh):]).lower()] = f"art/{asset}/{stem}.png"
    row = ex["unit"]
    recipe = os.path.join(project_dir, "units", asset + ".toml")
    # the recipe text is built and verified first: an unsafe hand-edited recipe stops everything
    # before any file is copied
    text = recipe_edit.render_unit(recipe, {
        "key": unit["key"], "kind": ex["kind"], "copy": row["squad"],
        "name": unit.get("name") or row.get("name") or unit["key"],
        "building": unit.get("building"), "slot": unit.get("slot", 0),
        "entity_key": f"{unit['key']}_{ex['kind']}", "cost": unit.get("cost") or {},
        "model_copy": ex["copy"], "model_name": asset, "mesh": f"art/{asset}/{asset}.gltf",
        "textures": textures, "anims": f"art/{asset}/{asset}_anims.gltf" if anims else None},
        keep_editor_fields=keep_editor_fields)
    os.makedirs(dst, exist_ok=True)
    _copy_gltf(gltf_path, target)
    if anims:
        _copy_gltf(anims, os.path.join(dst, asset + "_anims.gltf"))
    for src, to in copies:
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(to)):
            shutil.copyfile(src, to)
    os.makedirs(os.path.dirname(recipe), exist_ok=True)
    with open(recipe, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return {"issues": issues, "recipe": recipe, "gltf": target, "textures": textures,
            "anims": os.path.join(dst, asset + "_anims.gltf") if anims else None}


def import_building(project_dir, gltf_path, fs, asset, unit, textures_dir=None):
    r"""A map building glTF (Start from a map building) -> art\<asset>\ (+ repainted shared PNGs) and
    units\<asset>.toml holding [building.<key>] (buildings spec 3 step 4). Any texture the building names may be
    repainted: the build makes an own copy of that shared atlas for this building only."""
    project_dir = os.path.abspath(project_dir)
    if not os.path.isfile(os.path.join(project_dir, "mod.toml")):
        raise RecipeError(f"{project_dir}: no mod.toml here (make a project first)")
    if not KEY.fullmatch(asset):
        raise RecipeError(f"model name '{asset}': use lower-case letters, digits, _ and - only")
    rep = checks.check(fs, gltf_path, textures_dir)
    ex = rep.extras or {}
    if rep.extras is not None and not ex.get("building"):
        rep.add("error", f"{os.path.basename(gltf_path)} was not opened from the building list; start from a map "
                         "building in the list")
    key = (unit or {}).get("key")
    if not key:
        rep.add("error", "a building key is needed (--unit)")
    elif not KEY.fullmatch(key):
        rep.add("error", f"building key '{key}': use lower-case letters, digits, _ and - only")
    if rep.errors:
        raise CheckFailed(rep.issues)
    dst = os.path.join(project_dir, "art", asset)
    textures = None if not textures_dir else {
        stem.lower(): f"art/{asset}/{stem}.png" for stem in rep.changed_textures}
    copies = [(os.path.join(textures_dir, stem + ".png"), os.path.join(dst, stem + ".png"))
              for stem in rep.changed_textures] if textures_dir else []
    recipe = os.path.join(project_dir, "units", asset + ".toml")
    text = recipe_edit.render_building(recipe, {
        # no name: none of the 350 map buildings has a screen_name field (measured 2026-10-22, facts doc)
        "key": key, "copy": ex["building"], "model_copy": ex["copy"],
        "model_name": asset, "mesh": f"art/{asset}/{asset}.gltf", "textures": textures})
    os.makedirs(dst, exist_ok=True)
    _copy_gltf(gltf_path, os.path.join(dst, asset + ".gltf"))
    for src, to in copies:
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(to)):
            shutil.copyfile(src, to)
    os.makedirs(os.path.dirname(recipe), exist_ok=True)
    with open(recipe, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return {"issues": list(rep.issues), "recipe": recipe, "gltf": os.path.join(dst, asset + ".gltf"),
            "textures": textures, "anims": None}


TEX_OWNED = ("_dif",)     # v4 spec 1: own diffuse only; the normal map stays stock


def import_gun(project_dir, gltf_path, fs, name, textures_dir=None):
    r"""A gun glTF (Start from stock gun) -> art\guns\<name>\<name>.gltf (+ .bin, changed _dif PNG) and
    guns\<name>.toml holding [gunmesh.<name>] (v4 spec 3/4)."""
    project_dir = os.path.abspath(project_dir)
    if not os.path.isfile(os.path.join(project_dir, "mod.toml")):
        raise RecipeError(f"{project_dir}: no mod.toml here (make a project first)")
    if not KEY.fullmatch(name):
        raise RecipeError(f"gun name '{name}': use lower-case letters, digits, _ and - only")
    rep = checks.check(fs, gltf_path, textures_dir)
    if rep.errors:
        raise CheckFailed(rep.issues)
    ex = rep.extras
    dst = os.path.join(project_dir, "art", "guns", name)
    issues, copies = list(rep.issues), []
    for stem in rep.changed_textures:
        if not stem.lower().endswith(TEX_OWNED):
            issues.append(checks.Issue("warning", f"only the diffuse texture can change; {stem} stays stock", stem))
            continue
        copies.append((os.path.join(textures_dir, stem + ".png"), os.path.join(dst, stem + ".png")))
    recipe = os.path.join(project_dir, "guns", name + ".toml")
    # a gun name already made from another stock gun is refused: export would overwrite that gun's mesh
    if os.path.isfile(recipe):
        try:
            with open(recipe, "rb") as f:
                old = tomllib.load(f).get("gunmesh", {}).get(name, {}).get("copy")
        except tomllib.TOMLDecodeError:
            old = None              # render_gunmesh below names the broken hand edit
        if isinstance(old, str) and old.lower() != ex["copy"].lower():
            raise RecipeError(f"gun name '{name}': {name} is already made from {old}; pick another gun name",
                              recipe)
    # an owned texture back at its stock pixels: the old project copy goes, else the build keeps using it
    stale = [os.path.join(dst, stem + ".png") for stem in ex.get("textures", {})
             if stem.lower().endswith(TEX_OWNED) and stem not in rep.changed_textures]
    # the recipe text is built and verified first: an unsafe hand edit stops everything before any copy
    text = recipe_edit.render_gunmesh(recipe, name, ex["copy"], f"art/guns/{name}/{name}.gltf",
                                      dict(sorted(ex.get("textures", {}).items())))
    os.makedirs(dst, exist_ok=True)
    _copy_gltf(gltf_path, os.path.join(dst, name + ".gltf"))
    for src, to in copies:
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(to)):
            shutil.copyfile(src, to)
    for png in stale:
        if os.path.isfile(png):
            os.remove(png)
    os.makedirs(os.path.dirname(recipe), exist_ok=True)
    with open(recipe, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return {"issues": issues, "recipe": recipe, "gltf": os.path.join(dst, name + ".gltf"),
            "textures": [s for s in rep.changed_textures if s.lower().endswith(TEX_OWNED)]}
