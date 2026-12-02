"""Personal preference defaults (user 2026-10-09): %APPDATA%\\coh2mod\\blender_prefs.ini lives outside the add-on, so
a reinstall does not lose it. At Blender start it fills preference fields that are empty and can tick the MCP
listener. No file: nothing changes. No bpy (plain pytest tests it).
    [prefs]
    game_dir = ...            projects_dir, server_dir, battleserver_dir the same way
    listener = yes"""
import configparser
import os

FOLDERS = ("game_dir", "projects_dir", "server_dir", "battleserver_dir")


def path():
    return os.path.join(os.environ.get("APPDATA", ""), "coh2mod", "blender_prefs.ini")


def apply(p, ini=None):
    """Fill p's empty folder fields from ini (default path()); tick p.listener when ini says yes. Bad file: ignored."""
    cp = configparser.ConfigParser(interpolation=None)
    try:
        if not cp.read(ini or path(), encoding="utf-8") or not cp.has_section("prefs"):
            return
        s = cp["prefs"]
        for k in FOLDERS:
            v = s.get(k, "").strip()
            if v and not getattr(p, k).strip():
                setattr(p, k, v)
        if s.getboolean("listener", fallback=False) and not p.listener:
            p.listener = True
    except (configparser.Error, OSError, ValueError, UnicodeDecodeError):
        return
