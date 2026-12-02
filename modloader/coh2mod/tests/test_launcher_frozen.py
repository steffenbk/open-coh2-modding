"""The frozen engine: no command opens the launcher page; a player zip packed from the frozen build installs from its
own unzipped folder (spec section 7). Skipped when the exe is not built."""
import json
import os
import subprocess
import threading
import urllib.request
import zipfile

import pytest

from coh2mod import VERSION, fingerprint
from coh2mod.launcher import gamefind, pack

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIST = os.path.join(MODLOADER, "build", "pyinstaller", "dist", "coh2mod")
EXE = os.path.join(DIST, "coh2mod.exe")


def _need_exe():
    if not os.path.isfile(EXE):
        pytest.skip("frozen engine not built (python packaging\\freeze.py)")


def _start(argv, env):
    """Start the frozen launcher, return (process, url) from its --json result line."""
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env=env)
    watchdog = threading.Timer(180, p.kill)
    watchdog.start()
    try:
        while True:
            line = p.stdout.readline()
            assert line, "launcher timed out (killed after 180 s) or ended without a result line"
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("type") in ("result", "error"):
                assert msg["type"] == "result", msg
                return p, msg["url"]
    finally:
        watchdog.cancel()


def _post(url, name, body):
    req = urllib.request.Request(url + "api/" + name, data=json.dumps(body).encode(), method="POST",
                                 headers={"X-Coh2-Editor": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def _stop(p, url):
    try:
        _post(url, "bye", {})
        assert p.wait(timeout=30) == 0
    finally:
        if p.poll() is None:
            p.kill()


def _env(tmp_path, **extra):
    env = dict(os.environ, COH2MOD_HOME=str(tmp_path / "home"), **extra)
    env.pop("PYTHONPATH", None)
    return env


def test_frozen_no_arg_opens_launcher(tmp_path):
    _need_exe()
    p, url = _start([EXE, "--json"], _env(tmp_path, COH2MOD_NO_BROWSER="1"))
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            assert r.status == 200 and "CoH2 Mod Launcher" in r.read().decode("utf-8")
        with urllib.request.urlopen(url + "api/state", timeout=60) as r:
            assert json.loads(r.read())["result"]["version"] == VERSION
    finally:
        _stop(p, url)


def _game(root, with_mod):
    g = root / "Company of Heroes 2"
    g.mkdir(parents=True)
    (g / "RelicCoH2.exe").write_bytes(b"MZ")
    if with_mod:
        (g / "version.dll").write_bytes(b"loader under test")
        mod = g / "ModLoader" / "mods" / "cheap"
        (mod / "Archives").mkdir(parents=True)
        (mod / "mod.ini").write_text("[mod]\nid = cheap\nname = Cheap\nversion = 3\n")
        (mod / "Archives" / "Cheap.sga").write_bytes(b"\x00sga bytes" * 100)
    return g


def test_frozen_player_zip_installs(tmp_path):
    _need_exe()
    pc1 = _game(tmp_path / "pc1", with_mod=True)
    res = pack.pack(str(pc1), "cheap", str(tmp_path / "out"), DIST, running=lambda: None)
    desktop = tmp_path / "pc2" / "Desktop"
    with zipfile.ZipFile(res["zip"]) as z:
        z.extractall(desktop)
    pc2 = _game(tmp_path / "pc2", with_mod=False)
    exe = desktop / pack.ROOT / "coh2mod" / "coh2mod.exe"
    p, url = _start([str(exe), "launcher", "--no-browser", "--json"], _env(tmp_path))
    try:
        st = _post(url, "set_game", {"dir": str(pc2)})
        assert st["ok"], st
        assert st["result"]["package"]["mod"] == "cheap"
        inst = _post(url, "install", {"replace": False})
        assert inst["ok"] and inst["result"]["mod"] == "cheap" and inst["result"]["created_ini"] is True, inst
    finally:
        _stop(p, url)
    assert (pc2 / "version.dll").read_bytes() == b"loader under test"
    assert gamefind.loader_state(str(pc2), res["package"]["version_dll_sha256"])["same"] is True
    assert fingerprint.folder(str(pc2 / "ModLoader" / "mods" / "cheap")) == fingerprint.folder(
        str(pc1 / "ModLoader" / "mods" / "cheap"))
    assert (pc2 / "ModLoader" / "trusted").is_dir() and (pc2 / "ModLoader" / "modloader.ini").is_file()
