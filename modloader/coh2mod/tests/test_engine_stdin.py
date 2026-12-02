"""The coh2-blender MCP server, driven over stdio like Claude Code does, must answer engine_* calls.
Found 2026-10-05: engine_new_project hung 30 min because the frozen engine inherited the server's stdin
(which the server keeps reading). engine.run now gives the engine no stdin. A plain python stand-in
engine does not show the hang, so this test runs the real frozen engine through the real server."""
import json
import os
import subprocess
import threading
import time

import pytest

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXE = os.path.join(MODLOADER, "build", "pyinstaller", "dist", "coh2mod", "coh2mod.exe")
PY = os.path.join(MODLOADER, "mcp", ".venv", "Scripts", "python.exe")
SERVER = os.path.join(MODLOADER, "mcp", "coh2_blender", "server.py")


def test_mcp_engine_new_project_answers(tmp_path):
    if not os.path.isfile(EXE):
        pytest.skip("frozen engine not built (python packaging\\freeze.py)")
    if not os.path.isfile(PY):
        pytest.skip("mcp venv not made (modloader\\mcp\\.venv)")
    env = dict(os.environ)
    env.pop("COH2MOD_ENGINE", None)            # use the frozen engine, as the registered server does
    p = subprocess.Popen([PY, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, env=env)
    got = {}

    def reader():
        for line in p.stdout:
            m = json.loads(line)
            if "id" in m:
                got[m["id"]] = m

    threading.Thread(target=reader, daemon=True).start()

    def send(m):
        p.stdin.write((json.dumps(m) + "\n").encode())
        p.stdin.flush()

    def wait(i, t):
        end = time.time() + t
        while time.time() < end and i not in got:
            time.sleep(0.1)
        return got.get(i)

    target = tmp_path / "proj"
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}})
        assert wait(1, 30), "server did not answer initialize"
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "engine_new_project", "arguments": {"path": str(target), "mod_id": "proj"}}})
        r = wait(2, 30)
        assert r, "engine_new_project hung: the engine inherited the server's stdin"
        assert '\\"ok\\": true' in json.dumps(r), r
        assert (target / "mod.toml").is_file()
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
