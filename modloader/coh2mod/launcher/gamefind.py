"""Find the CoH2 folder from Steam: registry SteamPath + steamapps\\libraryfolders.vdf + appmanifest_231430.acf."""
import hashlib
import os
import re

APP_ID = "231430"


def _reg_steam_path():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return winreg.QueryValueEx(k, "SteamPath")[0]
    except OSError:
        return None


def library_folders(vdf_text):
    return [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', vdf_text)]


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def find(steam_path=None, read_reg=None):
    """Game folder (has RelicCoH2.exe) or None."""
    steam = steam_path or (read_reg or _reg_steam_path)()
    if not steam:
        return None
    steam = os.path.normpath(steam.replace("/", "\\"))
    libs = [steam] + library_folders(_read(os.path.join(steam, "steamapps", "libraryfolders.vdf")) or "")
    for lib in libs:
        apps = os.path.join(lib, "steamapps")
        acf = _read(os.path.join(apps, f"appmanifest_{APP_ID}.acf"))
        if acf is None:
            continue
        m = re.search(r'"installdir"\s+"([^"]+)"', acf)
        game = os.path.join(apps, "common", m.group(1) if m else "Company of Heroes 2")
        if os.path.isfile(os.path.join(game, "RelicCoH2.exe")):
            return game
    return None


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def loader_state(game, want_sha=None):
    """Is our loader (version.dll) in the game folder; same as want_sha (a package's) when given."""
    dll = os.path.join(game, "version.dll")
    if not os.path.isfile(dll):
        return {"installed": False, "sha256": None, "same": None}
    s = sha256(dll)
    return {"installed": True, "sha256": s, "same": None if want_sha is None else s == want_sha}
