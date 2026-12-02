from coh2mod import cli, config, play, server_items


def test_cli_play_applies_server_items_before_launch(make_project, game, tmp_path, monkeypatch):
    s, b = tmp_path / "srv", tmp_path / "bs"
    s.mkdir()
    b.mkdir()
    (s / "server.exe").write_bytes(b"")
    (b / "BattleServer.exe").write_bytes(b"")
    monkeypatch.setattr(config, "INI", str(tmp_path / "c.ini"))
    config.game_dir(game, ini=config.INI)
    order = []
    monkeypatch.setattr(server_items, "apply", lambda mod, srv, g, **k: order.append(("items", srv)) or ["x"])
    monkeypatch.setattr(play, "play", lambda g, m, sd, bd, **k: order.append(("play", m)) or [["x"]])
    d = make_project('[commander.my_cmdr]\ncopy = "conscripts_support_tactics"\n')
    assert cli.main(["play", d, "--server", str(s), "--battleserver", str(b), "--out", str(tmp_path / "mods"),
                     "--json"]) == 0
    assert order == [("items", str(s)), ("play", "testmod")]


def test_wait_for_exit_returns_when_process_gone():
    # the game process lingers a few seconds after the window closes (user 2026-10-09)
    states = iter([True, True, False])
    waits, said = [], []
    assert play.wait_for_exit("RelicCoH2.exe", is_running=lambda e: next(states), wait=waits.append, say=said.append)
    assert waits == [1, 1] and len(said) == 1 and "closing" in said[0]


def test_wait_for_exit_gives_up_after_timeout():
    waits = []
    assert not play.wait_for_exit("RelicCoH2.exe", is_running=lambda e: True, wait=waits.append, seconds=10)
    assert sum(waits) == 10


def test_wait_for_exit_quiet_when_not_running():
    waits, said = [], []
    assert play.wait_for_exit("RelicCoH2.exe", is_running=lambda e: False, wait=waits.append, say=said.append)
    assert waits == [] and said == []


def test_cli_play_waits_for_game_before_build(make_project, game, tmp_path, monkeypatch):
    s, b = tmp_path / "srv", tmp_path / "bs"
    s.mkdir()
    b.mkdir()
    (s / "server.exe").write_bytes(b"")
    (b / "BattleServer.exe").write_bytes(b"")
    monkeypatch.setattr(config, "INI", str(tmp_path / "c.ini"))
    config.game_dir(game, ini=config.INI)
    order = []
    monkeypatch.setattr(play, "wait_for_exit", lambda exe, **k: order.append(("wait", exe)) or True)
    monkeypatch.setattr(cli, "build", lambda *a, **k: order.append(("build",)) or (_ for _ in ()).throw(
        cli.BuildFailed([])))
    d = make_project('[commander.my_cmdr]\ncopy = "conscripts_support_tactics"\n')
    cli.main(["play", d, "--server", str(s), "--battleserver", str(b), "--out", str(tmp_path / "mods"), "--json"])
    assert order == [("wait", "RelicCoH2.exe"), ("build",)]
