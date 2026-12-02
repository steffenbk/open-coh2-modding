"""Mods installed in <game>\\ModLoader\\mods: id (= folder name, what -usemod takes), name and version from mod.ini
[mod], and the fingerprint the loader reports."""
import configparser
import os

from .. import fingerprint, preview, writer


def read_mod_ini(path):
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.read(path, encoding="utf-8-sig")
    mid = cp.get("mod", "id", fallback=os.path.basename(os.path.dirname(path)))
    return {"id": mid, "name": cp.get("mod", "name", fallback=mid), "version": cp.get("mod", "version", fallback="")}


def list_mods(game):
    root = os.path.join(game, "ModLoader", "mods")
    rows = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        ini = os.path.join(root, name, "mod.ini")
        if not os.path.isfile(ini):
            continue
        info = read_mod_ini(ini)
        fp, n = fingerprint.folder(os.path.join(root, name))
        rows.append({"id": name, "name": info["name"], "version": info["version"], "fingerprint": fp, "files": n})
    return rows


def game_running():
    return bool(writer.game_running())


def wb_running():
    return bool(preview.wb_running())
