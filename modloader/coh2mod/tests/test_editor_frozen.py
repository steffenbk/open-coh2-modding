"""The frozen engine serves the editor page (static files are in the bundle)."""
import json
import os
import subprocess
import threading
import urllib.request

import pytest

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXE = os.path.join(MODLOADER, "build", "pyinstaller", "dist", "coh2mod", "coh2mod.exe")


def test_frozen_editor_serves_page(game, make_project, tmp_path):
    if not os.path.isfile(EXE):
        pytest.skip("frozen engine not built (python packaging\\freeze.py)")
    env = dict(os.environ, COH2MOD_HOME=str(tmp_path / "home"))
    env.pop("PYTHONPATH", None)
    p = subprocess.Popen([EXE, "editor", make_project(""), "--game", game, "--no-browser", "--json"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    watchdog = threading.Timer(180, p.kill)
    watchdog.start()
    try:
        msg = None
        while msg is None:
            line = p.stdout.readline()
            assert line, "engine timed out (killed after 180 s) or ended without a result line"
            try:
                cand = json.loads(line)
            except ValueError:
                continue
            if isinstance(cand, dict) and cand.get("type") in ("result", "error"):
                msg = cand
        assert msg["type"] == "result", msg
        with urllib.request.urlopen(msg["url"], timeout=30) as r:
            assert r.status == 200 and "CoH2 Mod Editor" in r.read().decode("utf-8")
        req = urllib.request.Request(msg["url"] + "api/bye", data=b"{}", method="POST", headers={"X-Coh2-Editor": "1"})
        urllib.request.urlopen(req, timeout=30).read()
        assert p.wait(timeout=30) == 0
    finally:
        watchdog.cancel()
        if p.poll() is None:
            p.kill()
