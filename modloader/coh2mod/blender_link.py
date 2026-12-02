"""The Mod Editor's "Open in Blender" buttons (editor To-do "Open in Blender link", built 2026-10-24).
A Blender with the add-on's listener ticked is told to show the project (and the unit's asset); otherwise a new
Blender is started with the unit's .blend and the project on its command line (the add-on reads it at start).
The .blend a unit came from: %APPDATA%\\coh2mod\\blend_files.json, written by the add-on's Export (personal,
outside the project, so a shared project carries no paths of the author's PC). Same format as the add-on's
blend_index.py:
    {"<project folder, normcase>": {"<asset>": {"blend": "<.blend path>", "unit": "<unit key>"}}}"""
import configparser
import glob
import json
import os
import string

from . import config
from .errors import RecipeError

PORT = 9877
ARG_PROJECT, ARG_ASSET = "--coh2-project", "--coh2-asset"


def index_path():
    return os.environ.get("COH2_BLEND_INDEX") or os.path.join(os.environ.get("APPDATA", ""), "coh2mod", "blend_files.json")


def _index(path=None):
    try:
        with open(path or index_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def asset_of(project_dir, unit_key, index=None):
    """(asset, .blend path) of the Blender export that made unit_key in this project, or (None, None)."""
    assets = _index(index).get(os.path.normcase(os.path.abspath(project_dir)))
    if not isinstance(assets, dict):
        return None, None
    for asset, rec in assets.items():
        if isinstance(rec, dict) and str(rec.get("unit", "")).lower() == unit_key.lower():
            return asset, rec.get("blend") or None
    return None, None


def _candidates():
    for d in string.ascii_uppercase:
        yield f"{d}:\\SteamLibrary\\steamapps\\common\\Blender\\blender.exe"
    yield r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"
    yield from sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe"), reverse=True)


def find_exe(ini=None, exists=os.path.isfile, candidates=_candidates):
    """blender.exe: COH2_BLENDER, else [blender] exe in coh2mod.ini, else the usual Steam / installer folders
    (a found one is stored in the ini). None when there is none."""
    env = os.environ.get("COH2_BLENDER")
    if env:
        return env if exists(env) else None
    ini = ini or config.INI
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(ini, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        cp = configparser.ConfigParser(interpolation=None)
    stored = cp.get("blender", "exe", fallback="").strip()
    if stored and exists(stored):
        return stored
    hit = next((c for c in candidates() if exists(c)), None)
    if hit:
        try:
            if not cp.has_section("blender"):
                cp.add_section("blender")
            cp.set("blender", "exe", hit)
            config._write(cp, ini)
        except (OSError, configparser.Error):
            pass                                               # remembering is only a convenience
    return hit


def config_version():
    from . import VERSION
    return VERSION


def _same(a, b):
    return bool(a) and bool(b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def open_in_blender(project_dir, unit_key=None, index=None, ini=None, port=PORT, request=None, start=None, exe=None):
    """Show the project (and the unit's asset when the add-on exported it) in Blender. Returns {"how", "msg"}.
    request(cmd, params) talks to the listener (OSError: none); start(argv) starts a process."""
    from . import play
    request = request or (lambda cmd, params: _request(cmd, params, port))
    start = start or (lambda argv: play._start(argv, os.path.dirname(argv[0]), False))
    asset, blend = asset_of(project_dir, unit_key, index) if unit_key else (None, None)
    if blend and not os.path.isfile(blend):
        blend = None                                           # moved or deleted: open the project only
    try:
        st = request("status", {})
    except OSError:
        st = None
    if st is not None and st.get("ok") and not (blend and not _same(st["result"].get("file"), blend)):
        r = request("focus", {"project_dir": project_dir, "asset": asset or ""})
        if not r.get("ok"):
            if "unknown command 'focus'" in str(r.get("error")):     # add-on before 0.10.3 (seen live 2026-10-24)
                raise RecipeError("the CoH2 Tools add-on in the open Blender is older than this editor: install "
                                  f"coh2_tools {config_version()} or newer in Blender, then try again")
            raise RecipeError(f"Blender: {r.get('error')}")
        what = f"{asset} in project " if asset else "project "
        return {"how": "running", "msg": f"Blender shows {what}{os.path.basename(project_dir)}: switch to its window"}
    exe = exe or find_exe(ini)
    if not exe:
        raise RecipeError("no Blender found: add  [blender]  exe = <path to blender.exe>  to "
                          f"{ini or config.INI}, or set COH2_BLENDER")
    argv = [exe, *([blend] if blend else []), "--", ARG_PROJECT, os.path.abspath(project_dir),
            *([ARG_ASSET, asset] if asset else [])]
    start(argv)
    if blend:
        why = " (the open Blender has another file)" if st is not None and st.get("ok") else ""
        msg = f"Blender starts with {os.path.basename(blend)}{why}"
    else:
        msg = f"Blender starts on project {os.path.basename(project_dir)}" + (
            f" ({unit_key} was not exported from Blender on this PC)" if unit_key else "")
    return {"how": "started", "argv": argv, "msg": msg}


def _request(cmd, params, port):
    """One listener command (protocol of the add-on's listener_net: one JSON line each way)."""
    import socket
    with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
        s.settimeout(10)
        s.sendall((json.dumps({"cmd": cmd, "params": params}) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                raise ConnectionError("Blender closed the connection")
            buf += chunk
    return json.loads(buf.split(b"\n", 1)[0])
