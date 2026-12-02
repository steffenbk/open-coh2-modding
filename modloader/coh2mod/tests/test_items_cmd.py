"""coh2mod items <mod_id>: the server-items step of play for an already-built mod, so the 'Play *.bat'
launchers can bring the server list / game cache / player file in line (2e deferred minor, 2026-10-09)."""
import os

import pytest

from coh2mod import cli, config, play, server_items


@pytest.fixture
def setup(tmp_path, monkeypatch):
    # a fake game folder: the conftest `game` fixture is the real install, never make mod folders there
    game = str(tmp_path / "game")
    os.makedirs(game)
    open(os.path.join(game, "RelicCoH2.exe"), "wb").close()
    s = tmp_path / "srv"
    b = tmp_path / "bs"
    s.mkdir()
    b.mkdir()
    (s / "server.exe").write_bytes(b"")
    (b / "BattleServer.exe").write_bytes(b"")
    monkeypatch.setattr(config, "INI", str(tmp_path / "c.ini"))
    config.game_dir(game, ini=config.INI)
    calls = []
    monkeypatch.setattr(play, "wait_for_exit", lambda exe, **k: calls.append(("wait", exe)) or True)
    monkeypatch.setattr(server_items, "apply",
                        lambda mod, srv, g, **k: calls.append(("items", mod, srv)) or ["server item list: stock"])
    return game, s, b, calls


def _run(*argv):
    return cli.main(["items", *argv, "--json"])


def test_items_applies_built_mod(setup, capsys):
    game, s, b, calls = setup
    mod = os.path.join(game, "ModLoader", "mods", "my_mod")
    os.makedirs(mod)
    assert _run("my_mod", "--server", str(s), "--battleserver", str(b)) == 0
    assert calls == [("wait", "RelicCoH2.exe"), ("items", mod, str(s))]
    assert "server item list: stock" in capsys.readouterr().out


def test_items_refuses_mod_not_built(setup, capsys):
    game, s, b, calls = setup
    assert _run("nope", "--server", str(s), "--battleserver", str(b)) == 1
    assert calls == []
    assert "no built mod 'nope'" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["..", "../x", "a\\b", "a/b", ""])
def test_items_refuses_path_like_id(setup, capsys, bad):
    game, s, b, calls = setup
    os.makedirs(os.path.join(game, "ModLoader", "mods", "x"), exist_ok=True)
    assert _run(bad, "--server", str(s), "--battleserver", str(b)) == 1
    assert calls == []
    assert "no built mod" in capsys.readouterr().out
