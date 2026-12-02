"""Mod Editor "Open in Blender" (editor To-do, built 2026-10-24): coh2mod.blender_link finds a listening Blender or
starts one; the add-on's blend_index remembers which .blend each exported asset came from. No bpy, no game here."""
import importlib.util
import json
import os

import pytest

from coh2mod import blender_link
from coh2mod.errors import RecipeError

ADDON = os.path.join(os.path.dirname(__file__), "..", "..", "blender_addon", "coh2_tools")


def addon(name):
    spec = importlib.util.spec_from_file_location(f"coh2_{name}", os.path.join(ADDON, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def proj(tmp_path):
    d = tmp_path / "projects" / "mymod"
    d.mkdir(parents=True)
    return str(d)


@pytest.fixture
def blend(tmp_path):
    b = tmp_path / "work" / "my.blend"
    b.parent.mkdir()
    b.write_bytes(b"BLENDER")
    return str(b)


class Fake:
    """Listener stand-in: status -> {file}, focus -> ok/error; None = nobody listening."""
    def __init__(self, file=None, listening=True, focus_error=None):
        self.file, self.listening, self.focus_error, self.calls, self.started = file, listening, focus_error, [], []

    def request(self, cmd, params):
        if not self.listening:
            raise ConnectionRefusedError("no listener")
        self.calls.append((cmd, params))
        if cmd == "status":
            return {"ok": True, "result": {"file": self.file}}
        if self.focus_error:
            return {"ok": False, "error": self.focus_error}
        return {"ok": True, "result": {}}

    def start(self, argv):
        self.started.append(argv)


def go(proj, key=None, fake=None, exe="C:\\B\\blender.exe"):
    return blender_link.open_in_blender(proj, key, request=fake.request, start=fake.start, exe=exe)


# --- the index: add-on writes, engine reads ------------------------------------------------------------------

def test_index_roundtrip_addon_writes_engine_reads(proj, blend):
    bi = addon("blend_index")
    bi.remember(proj, "my_conscript", "my_conscripts_mp", blend)
    bi.remember(proj, "red_mosin", "", blend)                       # a gun: no unit
    assert blender_link.asset_of(proj, "MY_CONSCRIPTS_MP") == ("my_conscript", os.path.abspath(blend))
    assert blender_link.asset_of(proj, "other_unit") == (None, None)
    assert blender_link.asset_of(proj + "x", "my_conscripts_mp") == (None, None)
    data = json.load(open(os.environ["COH2_BLEND_INDEX"], encoding="utf-8"))
    assert set(data[os.path.normcase(os.path.abspath(proj))]) == {"my_conscript", "red_mosin"}


def test_index_broken_file_is_started_over_and_reads_as_empty(proj, blend):
    path = os.environ["COH2_BLEND_INDEX"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("not json [")
    assert blender_link.asset_of(proj, "u") == (None, None)
    addon("blend_index").remember(proj, "a", "u", blend)
    assert blender_link.asset_of(proj, "u") == ("a", os.path.abspath(blend))


def test_index_default_path_is_appdata(monkeypatch, tmp_path):
    monkeypatch.delenv("COH2_BLEND_INDEX")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    want = os.path.join(str(tmp_path), "coh2mod", "blend_files.json")
    assert blender_link.index_path() == want and addon("blend_index").path() == want


def test_from_argv():
    bi = addon("blend_index")
    assert bi.from_argv(["blender.exe", "x.blend"]) == (None, None)
    assert bi.from_argv(["blender.exe", "--", "--coh2-project", "C:\\p\\m"]) == ("C:\\p\\m", None)
    assert bi.from_argv(["b", "x.blend", "--", "--coh2-project", "C:\\p", "--coh2-asset", "a"]) == ("C:\\p", "a")
    assert bi.from_argv(["b", "--", "--coh2-asset"]) == (None, None)


# --- open_in_blender ------------------------------------------------------------------------------------------

def test_running_blender_with_same_file_gets_focus(proj, blend):
    addon("blend_index").remember(proj, "my_conscript", "u_mp", blend)
    f = Fake(file=blend)
    r = go(proj, "u_mp", f)
    assert r["how"] == "running" and not f.started
    assert f.calls[-1] == ("focus", {"project_dir": proj, "asset": "my_conscript"})


def test_running_blender_project_only(proj):
    f = Fake(file="C:\\other.blend")
    r = go(proj, None, f)
    assert r["how"] == "running" and f.calls[-1] == ("focus", {"project_dir": proj, "asset": ""})


def test_running_blender_with_other_file_starts_a_second_one(proj, blend):
    addon("blend_index").remember(proj, "my_conscript", "u_mp", blend)
    f = Fake(file="C:\\other.blend")
    r = go(proj, "u_mp", f)
    assert r["how"] == "started" and [c for c, _ in f.calls] == ["status"]     # the open file is never touched
    assert f.started == [["C:\\B\\blender.exe", os.path.abspath(blend), "--", "--coh2-project", proj,
                          "--coh2-asset", "my_conscript"]]
    assert "another file" in r["msg"]


def test_no_blender_running_starts_one_on_the_project(proj):
    f = Fake(listening=False)
    r = go(proj, None, f)
    assert f.started == [["C:\\B\\blender.exe", "--", "--coh2-project", proj]] and r["how"] == "started"


def test_unit_not_from_blender_opens_the_project_and_says_so(proj):
    f = Fake(listening=False)
    r = go(proj, "stock_copy_mp", f)
    assert f.started == [["C:\\B\\blender.exe", "--", "--coh2-project", proj]]
    assert "stock_copy_mp was not exported from Blender" in r["msg"]


def test_moved_blend_opens_the_project_only(proj, blend):
    addon("blend_index").remember(proj, "my_conscript", "u_mp", blend)
    os.remove(blend)
    f = Fake(listening=False)
    go(proj, "u_mp", f)
    assert f.started == [["C:\\B\\blender.exe", "--", "--coh2-project", proj, "--coh2-asset", "my_conscript"]]


def test_focus_refused_is_a_recipe_error(proj):
    f = Fake(file=None, focus_error="not in the add-on's mod projects folder")
    with pytest.raises(RecipeError, match="mod projects folder"):
        go(proj, None, f)


def test_old_addon_without_focus_says_update(proj):
    f = Fake(file=None, focus_error="unknown command 'focus' (known: status, scene)")
    with pytest.raises(RecipeError, match="older than this editor"):
        go(proj, None, f)


def test_no_blender_exe_is_a_recipe_error(proj, monkeypatch):
    monkeypatch.delenv("COH2_BLENDER", raising=False)
    monkeypatch.setattr(blender_link, "find_exe", lambda ini=None: None)
    f = Fake(listening=False)
    with pytest.raises(RecipeError, match="no Blender found"):
        go(proj, None, f, exe=None)


# --- find_exe -------------------------------------------------------------------------------------------------

def test_find_exe_env_then_ini_then_candidates_stored(tmp_path, monkeypatch):
    ini = str(tmp_path / "c.ini")
    real = {"E:\\env\\blender.exe", "F:\\ini\\blender.exe", "G:\\cand\\blender.exe"}
    exists = real.__contains__
    monkeypatch.setenv("COH2_BLENDER", "E:\\env\\blender.exe")
    assert blender_link.find_exe(ini, exists, lambda: []) == "E:\\env\\blender.exe"
    monkeypatch.delenv("COH2_BLENDER")
    assert blender_link.find_exe(ini, exists, lambda: ["X:\\no.exe", "G:\\cand\\blender.exe"]) == "G:\\cand\\blender.exe"
    assert "G:\\cand\\blender.exe" in open(ini, encoding="utf-8").read()            # remembered
    assert blender_link.find_exe(ini, exists, lambda: []) == "G:\\cand\\blender.exe"
    with open(ini, "w", encoding="utf-8") as f:
        f.write("[blender]\nexe = F:\\ini\\blender.exe\n")
    assert blender_link.find_exe(ini, exists, lambda: ["G:\\cand\\blender.exe"]) == "F:\\ini\\blender.exe"
    assert blender_link.find_exe(ini, lambda p: False, lambda: ["G:\\cand\\blender.exe"]) is None


def test_candidates_include_this_pcs_steam_blender():
    assert "F:\\SteamLibrary\\steamapps\\common\\Blender\\blender.exe" in list(blender_link._candidates())


# --- the wire: engine client against the add-on's real socket server -------------------------------------------

def test_request_talks_the_listener_protocol():
    net = addon("listener_net")
    seen = []

    def submit(req, reply):
        seen.append(req)
        reply({"ok": True, "result": {"file": "C:\\x.blend"}})
    srv = net.Server(0, submit)
    srv.start()
    try:
        port = srv.address[1]
        r = blender_link._request("status", {}, port)
    finally:
        srv.stop()
    assert r == {"ok": True, "result": {"file": "C:\\x.blend"}} and seen == [{"cmd": "status", "params": {}}]


def test_request_nobody_listening_is_oserror():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(OSError):
        blender_link._request("status", {}, port)
