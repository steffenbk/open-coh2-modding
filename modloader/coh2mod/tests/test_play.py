import os

import pytest

from coh2mod import cli, config, play
from coh2mod.errors import RecipeError


def dirs(tmp_path):
    s, b = tmp_path / "srv", tmp_path / "bs"
    s.mkdir()
    b.mkdir()
    (s / "server.exe").write_bytes(b"")
    (b / "BattleServer.exe").write_bytes(b"")
    return str(s), str(b)


def test_play_starts_servers_then_game(tmp_path):
    s, b = dirs(tmp_path)
    runs, waits = [], []
    started = play.play("G", "mymod", s, b, run=lambda a, cwd, minimized: runs.append((a, cwd, minimized)),
                        is_running=lambda exe: False, wait=waits.append, steam="steam.exe")
    assert [r[0][0] for r in runs] == [os.path.join(s, "server.exe"), os.path.join(b, "BattleServer.exe"), "steam.exe"]
    assert runs[1][0][-4:] == ["-sslCert", os.path.join(s, "resources", "certificates", "selfsigned_cert.pem"),
                               "-sslKey", os.path.join(s, "resources", "certificates", "selfsigned_key.pem")]
    assert runs[2][0] == ["steam.exe", "-applaunch", "231430", "-usemod", "mymod", "-window"]
    assert waits == [3] and started == [r[0] for r in runs]


def test_play_skips_running_servers(tmp_path):
    s, b = dirs(tmp_path)
    runs, waits = [], []
    play.play("G", "m", s, b, run=lambda a, cwd, minimized: runs.append(a), is_running=lambda exe: True,
              wait=waits.append, steam="steam.exe")
    assert len(runs) == 1 and waits == []


def test_play_dirs_stored_and_never_prompt_in_json(tmp_path):
    s, b = dirs(tmp_path)
    ini = str(tmp_path / "c.ini")
    with pytest.raises(RecipeError, match="not set"):
        config.play_dirs(ini=ini, ask=None)
    assert config.play_dirs(s, b, ini=ini, ask=None) == (s, b)
    assert config.play_dirs(ini=ini, ask=None) == (s, b)
    with pytest.raises(RecipeError, match="no server.exe"):
        config.play_dirs(str(tmp_path), b, ini=str(tmp_path / "d.ini"), ask=None)


def test_cli_play_builds_then_plays(make_project, game, tmp_path, monkeypatch):
    s, b = dirs(tmp_path)
    monkeypatch.setattr(config, "INI", str(tmp_path / "c.ini"))
    config.game_dir(game, ini=config.INI)
    calls = []
    monkeypatch.setattr(play, "play", lambda g, m, sd, bd, **k: calls.append((m, sd, bd)) or [["x"]])
    d = make_project('[unit.conscript_soldier_mp]\ncost = { manpower = 20 }\n')
    assert cli.main(["play", d, "--server", s, "--battleserver", b, "--out", str(tmp_path / "mods"), "--json"]) == 0
    assert calls == [("testmod", s, b)]
    assert config.play_dirs(ini=config.INI, ask=None) == (s, b)     # stored in the patched ini, not the real one
