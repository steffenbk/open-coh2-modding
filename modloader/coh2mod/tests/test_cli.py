import os

from coh2mod import cli, config


def test_new_then_build(tmp_path, game, capsys):
    d = str(tmp_path / "MyMod")
    assert cli.main(["new", d, "mymod"]) == 0
    assert os.path.isfile(os.path.join(d, "mod.toml"))
    assert cli.main(["new", d, "mymod"]) == 1          # refuses an existing folder
    out = str(tmp_path / "mods")
    assert cli.main(["build", d, "--game", game, "--out", out]) == 0
    assert os.path.isfile(os.path.join(out, "mymod", "mod.ini"))


def test_dump_prints_settable_paths(game, capsys):
    assert cli.main(["dump", "conscript_squad_mp", "--game", game]) == 0
    text = capsys.readouterr().out
    assert '"squad_loadout_ext.unit_list[0].num" = 6.0' in text
    assert '"squad_loadout_ext.unit_list[0].type" = "conscript_soldier_mp"' in text


def test_build_errors_return_1_with_location(make_project, game, tmp_path, capsys):
    d = make_project('[unit.a_squad_mp]\ncopy = "conscript_sqad_mp"\n')
    assert cli.main(["build", d, "--game", game, "--out", str(tmp_path / "mods")]) == 1
    err = capsys.readouterr().err
    assert "units.toml:2:" in err and "did you mean conscript_squad_mp" in err and "nothing written" in err


def test_game_dir_asks_once_and_stores(tmp_path, game):
    ini = str(tmp_path / "coh2mod.ini")
    asked = []
    assert config.game_dir(ini=ini, ask=lambda q: asked.append(q) or game) == game
    assert config.game_dir(ini=ini, ask=lambda q: 1 / 0) == game
    assert len(asked) == 1
