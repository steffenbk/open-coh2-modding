"""A3 Task 9: MCP server coh2-blender. hands.py has no mcp import (host pytest); server.py is smoke-tested
over stdio with the MCP venv's Python (skips when the venv is missing)."""
import importlib.util
import json
import os
import queue
import socket
import subprocess
import sys
import threading

import pytest

from coh2mod.tests.test_addon_engine import fake
from coh2mod.tests.test_a3_listener_net import free_port, load_net

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MCP = os.path.join(MODLOADER, "mcp")
VENV_PY = os.path.join(MCP, ".venv", "Scripts", "python.exe")
SERVER = os.path.join(MCP, "coh2_blender", "server.py")
TOOLS = {"engine_catalog", "engine_dump", "engine_new_project", "engine_open", "engine_check", "engine_import_art",
         "engine_build", "engine_preview", "engine_play", "blender_status", "blender_scene", "blender_set_fields",
         "blender_load_catalog", "blender_start_from_stock", "blender_check", "blender_export", "blender_build",
         "blender_play", "blender_screenshot"}


def load_hands():
    spec = importlib.util.spec_from_file_location("coh2_hands", os.path.join(MCP, "coh2_blender", "hands.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ROWS = [{"squad": "conscript_squad_mp", "name": "Conscript Infantry Squad", "faction": "soviet", "kind": "soldier",
         "model": "m", "building": "hq_mp", "free_slots": [10], "cost": {"manpower": 40.0}, "entity": "e",
         "mesh": "conscript", "rgm": "r"},
        {"squad": "t_34_76_squad_mp", "name": "T-34/76 Medium Tank", "faction": "soviet", "kind": "vehicle",
         "model": "m", "building": "tank_depot_mp", "free_slots": [], "cost": {}, "entity": "e", "mesh": "t34_76",
         "rgm": "r"}]


def test_catalog_filters_and_trims(tmp_path, monkeypatch):
    hands = load_hands()
    body = f'import json\nprint(json.dumps({{"type":"result","msg":"2","where":None,"rows":{json.dumps(ROWS)}}}))\n'
    body = body.replace("null", "None")
    monkeypatch.setenv("COH2MOD_ENGINE", fake(tmp_path, body))
    out = hands.catalog(search="t-34")
    assert out["ok"] and out["result"]["count"] == 1
    row = out["result"]["rows"][0]
    assert row["squad"] == "t_34_76_squad_mp" and "rgm" not in row and "entity" not in row
    assert hands.catalog(kind="soldier")["result"]["rows"][0]["squad"] == "conscript_squad_mp"


def test_engine_errors_come_back_plain(tmp_path, monkeypatch):
    hands = load_hands()
    monkeypatch.setenv("COH2MOD_ENGINE", fake(tmp_path, 'import json,sys\n'
        'print(json.dumps({"type":"error","msg":"no mod.toml here","where":None}))\nsys.exit(1)\n'))
    out = hands.run_engine(["build", "x"])
    assert out["ok"] is False and out["code"] == 1 and out["errors"][0]["msg"] == "no mod.toml here"


def test_no_engine_says_how_to_make_one(monkeypatch, tmp_path):
    hands = load_hands()
    monkeypatch.delenv("COH2MOD_ENGINE", raising=False)
    monkeypatch.setattr(hands, "FROZEN", str(tmp_path / "none.exe"))
    with pytest.raises(RuntimeError) as e:
        hands.engine_cmd()
    assert "freeze.py" in str(e.value)


def test_blender_hand_talks_to_the_listener(monkeypatch):
    hands, net = load_hands(), load_net()
    port = free_port()
    srv = net.Server(port, lambda req, reply: reply({"ok": True, "result": req}))
    srv.start()
    try:
        monkeypatch.setenv("COH2_LISTENER_PORT", str(port))
        assert hands.blender("check", asset="my_conscript") == {
            "ok": True, "result": {"cmd": "check", "params": {"asset": "my_conscript"}}}
    finally:
        srv.stop()


def test_blender_not_listening_is_a_plain_error(monkeypatch):
    hands = load_hands()
    monkeypatch.setenv("COH2_LISTENER_PORT", str(free_port()))
    out = hands.blender("status")
    assert out["ok"] is False and "MCP listener" in out["error"] and "not listening" in out["error"]


def _rpc(p, q, msg, want_id=None, timeout=60):
    p.stdin.write(json.dumps(msg) + "\n")
    p.stdin.flush()
    while want_id is not None:
        line = q.get(timeout=timeout)
        if line is None:
            raise AssertionError("server stopped: " + p.stderr.read())
        m = json.loads(line)
        if m.get("id") == want_id:
            return m


def test_server_lists_the_tools_and_answers(tmp_path):
    if not os.path.isfile(VENV_PY):
        pytest.skip("MCP venv not made (modloader\\mcp\\.venv)")
    env = dict(os.environ, COH2_LISTENER_PORT=str(free_port()))
    p = subprocess.Popen([VENV_PY, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", env=env)
    q = queue.Queue()
    threading.Thread(target=lambda: [q.put(x) for x in iter(p.stdout.readline, "")] + [q.put(None)],
                     daemon=True).start()
    try:
        init = _rpc(p, q, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "0"}}}, 1)
        assert init["result"]["serverInfo"]["name"] == "coh2-blender"
        _rpc(p, q, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        names = {t["name"] for t in _rpc(p, q, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, 2)["result"]["tools"]}
        call = _rpc(p, q, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                           "params": {"name": "blender_status", "arguments": {}}}, 3)
    finally:
        p.kill()
    assert names == TOOLS
    assert not [n for n in names if any(w in n for w in ("code", "exec", "python", "script"))]   # spec section 4
    assert "not listening" in json.dumps(call["result"])
