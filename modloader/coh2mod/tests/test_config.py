import os

import pytest

from coh2mod import config
from coh2mod.errors import RecipeError


def test_no_stdin_gives_plain_message(tmp_path):
    # Review Focus 3: first build from a .bat/GUI with no console input
    def no_stdin(q):
        raise EOFError
    with pytest.raises(RecipeError) as e:
        config.game_dir(ini=str(tmp_path / "c.ini"), ask=no_stdin)
    assert "--game" in str(e.value)


def test_game_option_is_stored_when_none_yet(tmp_path, game):
    ini = str(tmp_path / "c.ini")
    assert config.game_dir(game, ini=ini) == game
    assert config.game_dir(ini=ini, ask=lambda q: 1 / 0) == game


def test_game_option_does_not_replace_stored(tmp_path, game):
    ini = str(tmp_path / "c.ini")
    with open(ini, "w") as f:
        f.write(f"[game]\ndir = {game}\n")
    other = tmp_path / "other"
    other.mkdir()
    (other / "RelicCoH2.exe").write_bytes(b"")
    assert config.game_dir(str(other), ini=ini) == str(other)
    assert config.game_dir(ini=ini) == game


def test_game_dir_uses_patched_ini(tmp_path, game, monkeypatch):
    # like play_dirs: config.INI is read at call time (roundtrip.py calls game_dir without ini=)
    from coh2mod import config
    ini = str(tmp_path / "coh2mod.ini")
    monkeypatch.setattr(config, "INI", ini)
    assert config.game_dir(game) == game and os.path.isfile(ini)
