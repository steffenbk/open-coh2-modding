"""Personal add-on defaults (user 2026-10-09): %APPDATA%\\coh2mod\\blender_prefs.ini fills empty preference fields and
can tick the MCP listener at Blender start. No file (every other user): nothing changes. No bpy here."""
import importlib.util
import os
from types import SimpleNamespace

ADDON = os.path.join(os.path.dirname(__file__), "..", "..", "blender_addon", "coh2_tools")


def load():
    spec = importlib.util.spec_from_file_location("coh2_my_defaults", os.path.join(ADDON, "my_defaults.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _prefs(**kw):
    p = dict(game_dir="", projects_dir="", server_dir="", battleserver_dir="", listener=False)
    p.update(kw)
    return SimpleNamespace(**p)


def test_fills_empty_fields_and_ticks_listener(tmp_path):
    ini = tmp_path / "blender_prefs.ini"
    ini.write_text("[prefs]\ngame_dir = G:\\Games\\CoH2\nprojects_dir = C:\\mods\\projects\\\n"
                   "server_dir = C:\\srv\nbattleserver_dir = G:\\AoM\nlistener = yes\n", encoding="utf-8")
    p = _prefs(projects_dir="D:\\mine")
    load().apply(p, str(ini))
    assert p.game_dir == "G:\\Games\\CoH2" and p.server_dir == "C:\\srv" and p.battleserver_dir == "G:\\AoM"
    assert p.projects_dir == "D:\\mine"                                 # a field already set is kept
    assert p.listener is True


def test_no_file_changes_nothing(tmp_path):
    p = _prefs()
    load().apply(p, str(tmp_path / "none.ini"))
    assert p == _prefs()


def test_unknown_keys_and_bad_file_ignored(tmp_path):
    ini = tmp_path / "blender_prefs.ini"
    ini.write_text("[prefs]\nengine = evil.exe\nlistener_port = 1\ngame_dir = G:\\x\n", encoding="utf-8")
    p = _prefs(engine="")
    load().apply(p, str(ini))
    assert p.engine == "" and p.game_dir == "G:\\x" and p.listener is False
    ini.write_text("not an ini [[[", encoding="utf-8")
    p = _prefs()
    load().apply(p, str(ini))
    assert p == _prefs()


def test_default_path_is_appdata_coh2mod(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert load().path() == os.path.join(str(tmp_path), "coh2mod", "blender_prefs.ini")
