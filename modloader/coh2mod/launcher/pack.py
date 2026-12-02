"""Pack: one player zip with the launcher, the loader and one mod (spec section 5)."""
import json
import os
import sys
import zipfile

from .. import VERSION, config, fingerprint
from ..errors import RecipeError
from . import gamefind, mods

ROOT = "CoH2 Mod Launcher"
MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
README = """CoH2 Mod Launcher - {mod} {version}

1. Unzip this whole folder anywhere (Desktop is fine).
2. Close Company of Heroes 2.
3. Open "CoH2 Mod Launcher\\coh2mod\\coh2mod.exe" and press "Install from this package".
4. To play: type the host's IP and press Join.

Mod fingerprint {fingerprint} - it must match the host's.
"""


def launcher_dir(frozen=None, exe=None, modloader=MODLOADER):
    """Folder with coh2mod.exe + _internal: the running frozen exe's own, or (source run) the frozen build."""
    frozen = config.FROZEN if frozen is None else frozen
    if frozen:
        return os.path.dirname(os.path.abspath(exe or sys.executable))
    return os.path.join(modloader, "build", "pyinstaller", "dist", "coh2mod")


def _running():
    if mods.game_running():
        return "the game"
    if mods.wb_running():
        return "WorldBuilder"
    return None


def _inside(path, folder):
    path, folder = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(folder))
    return path == folder or path.startswith(folder + os.sep)


def pack(game, mod_id, out_dir, launcher_dir, running=None):
    who = (running or _running)()
    if who:
        raise RecipeError(f"close {who} first (it locks the mod files)")
    mod = os.path.join(game, "ModLoader", "mods", mod_id)
    if not os.path.isfile(os.path.join(mod, "mod.ini")):
        raise RecipeError(f"no mod {mod_id!r} in {os.path.join(game, 'ModLoader', 'mods')}")
    if not os.path.isfile(os.path.join(launcher_dir, "coh2mod.exe")):
        raise RecipeError(f"no coh2mod.exe in {launcher_dir} - freeze the engine first (python packaging\\freeze.py)")
    if _inside(out_dir, launcher_dir) or _inside(out_dir, mod):
        raise RecipeError(f"{out_dir}: pick another folder, not the launcher folder or the mod folder")
    dll = os.path.join(game, "version.dll")
    if not os.path.isfile(dll):
        raise RecipeError(f"no version.dll in {game} - the mod loader is not installed here")
    info = mods.read_mod_ini(os.path.join(mod, "mod.ini"))
    fp, n = fingerprint.folder(mod)
    package = {"format": 1, "mod": mod_id, "version": info["version"], "fingerprint": fp, "files": n,
               "version_dll_sha256": gamefind.sha256(dll), "launcher_version": VERSION}
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{mod_id}-{info['version'] or '0'}-player.zip")
    tmp = path + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for src, dst in ((launcher_dir, f"{ROOT}/coh2mod"), (mod, f"{ROOT}/mods/{mod_id}")):
                for d, _, fs in os.walk(src):
                    for f in fs:
                        full = os.path.join(d, f)
                        z.write(full, dst + "/" + os.path.relpath(full, src).replace("\\", "/"))
            z.write(dll, f"{ROOT}/loader/version.dll")
            z.writestr(f"{ROOT}/package.json", json.dumps(package, indent=2))
            z.writestr(f"{ROOT}/README.txt", README.format(mod=mod_id, version=package["version"], fingerprint=fp))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"zip": path, "package": package}
