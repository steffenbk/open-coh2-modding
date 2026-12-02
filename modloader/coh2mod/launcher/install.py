"""Install from an unzipped player package (spec section 5). Every check runs before the first write."""
import datetime
import json
import os
import re
import shutil

from .. import fingerprint
from ..errors import RecipeError
from . import gamefind, loaderini, mods

_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
_KEYS = ("mod", "fingerprint", "version_dll_sha256")


class NeedsConfirm(RecipeError):
    """The same mod id is installed with other files: the page asks, then calls again with replace=True."""


def read_package(here):
    p = os.path.join(here, "package.json")
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _put(src, dst, copy):
    """copy src to dst through <dst>.part (file) or as dst itself (folder copy target that must not exist yet): a
    failed copy leaves no half version.dll and no half mod folder behind."""
    part = dst + ".part" if copy is shutil.copyfile else dst
    try:
        copy(src, part)
        if part != dst:
            os.replace(part, dst)
    except BaseException:
        if os.path.isdir(part):
            shutil.rmtree(part, ignore_errors=True)
        elif os.path.exists(part):
            os.remove(part)
        raise


def install(here, game, replace=False, running=None, today=None):
    pkg = read_package(here)
    if pkg is None:
        raise RecipeError(f"no package.json in {here} - Install works from the unzipped package folder")
    if not isinstance(pkg, dict) or not all(isinstance(pkg.get(k), str) for k in _KEYS):
        raise RecipeError("package.json is damaged - unzip the package again")
    mod_id = pkg.get("mod") or ""
    if not _ID.match(mod_id):
        raise RecipeError(f"package.json: bad mod id {mod_id!r}")
    if not os.path.isfile(os.path.join(game, "RelicCoH2.exe")):
        raise RecipeError(f"{game}: no RelicCoH2.exe here - not the Company of Heroes 2 folder")
    if (running or mods.game_running)():
        raise RecipeError("close the game first (it locks version.dll and the mod files)")
    src = os.path.join(here, "mods", mod_id)
    if not os.path.isdir(src) or fingerprint.folder(src)[0] != pkg["fingerprint"]:
        raise RecipeError(f"package mod {mod_id}: fingerprint differs from package.json - the zip is damaged, "
                          "unzip it again")
    loader = os.path.join(here, "loader", "version.dll")
    if not os.path.isfile(loader) or gamefind.sha256(loader) != pkg["version_dll_sha256"]:
        raise RecipeError("package loader\\version.dll differs from package.json - the zip is damaged, unzip it again")
    dst = os.path.join(game, "ModLoader", "mods", mod_id)
    same = os.path.isdir(dst) and fingerprint.folder(dst) == fingerprint.folder(src)
    if os.path.isdir(dst) and not same and not replace:
        raise NeedsConfirm(f"mod {mod_id} is already installed with other files - replace it?")

    dll, backup = os.path.join(game, "version.dll"), None
    if os.path.isfile(dll) and gamefind.sha256(dll) != pkg["version_dll_sha256"]:
        stem = f"version.dll.bak-{today or datetime.date.today().strftime('%Y%m%d')}"
        backup, n = stem, 1
        while os.path.exists(os.path.join(game, backup)):
            n += 1
            backup = f"{stem}-{n}"
        os.replace(dll, os.path.join(game, backup))
    if not os.path.isfile(dll):
        _put(loader, dll, shutil.copyfile)
    ml = os.path.join(game, "ModLoader")
    for sub in ("trusted", "mods"):
        os.makedirs(os.path.join(ml, sub), exist_ok=True)
    ini, created = os.path.join(ml, "modloader.ini"), False
    if not os.path.isfile(ini):
        with open(ini, "wb") as f:
            f.write(loaderini.FRESH.encode())
        created = True
    replaced = False
    if not same:
        if os.path.isdir(dst):
            new, old = dst + ".new", dst + ".old"
            for left in (new, old):                     # left over from a failed earlier run
                if os.path.isdir(left):
                    shutil.rmtree(left)
            _put(src, new, shutil.copytree)             # the old mod stays until the new copy is complete
            os.replace(dst, old)
            os.replace(new, dst)
            shutil.rmtree(old)
            replaced = True
        else:
            shutil.copytree(src, dst)
    if fingerprint.folder(dst)[0] != pkg["fingerprint"]:
        raise RecipeError(f"installed mod {mod_id}: fingerprint differs from package.json after copying")
    return {"mod": mod_id, "backup": backup, "created_ini": created, "replaced": replaced}
