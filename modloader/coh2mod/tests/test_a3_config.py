"""A3 Task 1: the engine's config folder (ini, log, catalog cache) lives outside the add-on when frozen."""
import json
import os
import subprocess
import sys

from coh2mod import _deps, config
from coh2mod.jsonout import Out, engine_bug

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_home_env_wins(tmp_path):
    assert config.home(env={"COH2MOD_HOME": str(tmp_path)}, frozen=True) == str(tmp_path)


def test_home_frozen_is_appdata(tmp_path):
    assert config.home(env={"APPDATA": str(tmp_path)}, frozen=True) == os.path.join(str(tmp_path), "coh2mod")


def test_home_source_run_is_the_package_folder():
    pkg = os.path.dirname(os.path.abspath(config.__file__))
    assert config.home(env={}, frozen=False) == pkg
    assert config.INI == os.path.join(config.HOME, "coh2mod.ini") and config.LOG == os.path.join(config.HOME, "engine.log")


def test_ini_folder_is_made(tmp_path, game):
    # Review Focus 3: first run, the config folder does not exist yet
    ini = str(tmp_path / "new" / "sub" / "coh2mod.ini")
    assert config.game_dir(game, ini=ini) == game and os.path.isfile(ini)
    srv, bs = tmp_path / "srv", tmp_path / "bs"
    srv.mkdir(); bs.mkdir()
    (srv / "server.exe").write_bytes(b""); (bs / "BattleServer.exe").write_bytes(b"")
    ini2 = str(tmp_path / "other" / "coh2mod.ini")
    assert config.play_dirs(str(srv), str(bs), ini=ini2, ask=None) == (str(srv), str(bs))
    assert os.path.isfile(ini2)


def test_engine_bug_log_folder_is_made(tmp_path, capsys):
    log = tmp_path / "missing" / "engine.log"
    try:
        raise ValueError("boom")
    except ValueError:
        assert engine_bug(Out(True), str(log)) == 2
    assert "ValueError: boom" in log.read_text(encoding="utf-8")
    line = json.loads(capsys.readouterr().out.strip())
    assert line["type"] == "error" and "engine bug" in line["msg"]


def test_env_moves_the_ini_of_a_real_run(tmp_path):
    env = dict(os.environ, COH2MOD_HOME=str(tmp_path / "home"), PYTHONPATH=MODLOADER)
    out = subprocess.run([sys.executable, "-c", "from coh2mod import config; print(config.INI)"],
                         capture_output=True, text=True, env=env, cwd=MODLOADER).stdout.strip()
    assert out == os.path.join(str(tmp_path / "home"), "coh2mod.ini")


def test_bundle_dictionary_path(tmp_path):
    assert _deps.bundle_dictionary(str(tmp_path)) == os.path.join(str(tmp_path), "dictionaries", "RGD_DIC.TXT")
