import io
import json

import pytest

from coh2mod import cli, config, jsonout, stock
from coh2mod.errors import RecipeError


def lines(text):
    return [json.loads(l) for l in text.splitlines() if l.strip()]


def test_out_json_lines():
    s = io.StringIO()
    out = jsonout.Out(True, stream=s)
    out.progress("reading")
    out.warning("too big", where="Hat")
    out.result("done", rows=[1])
    got = lines(s.getvalue())
    assert got == [{"type": "progress", "msg": "reading", "where": None},
                   {"type": "warning", "msg": "too big", "where": "Hat"},
                   {"type": "result", "msg": "done", "where": None, "rows": [1]}]


def test_out_text_mode_errors_go_to_stderr():
    s, e = io.StringIO(), io.StringIO()
    out = jsonout.Out(False, stream=s, err=e)
    out.progress("hello")
    out.error("bad thing", where="Hat")
    assert s.getvalue() == "hello\n" and "bad thing" in e.getvalue() and "Hat" in e.getvalue()


def test_json_build_error_is_one_json_line_each(make_project, game, tmp_path, capsys):
    d = make_project('[unit.a_squad_mp]\ncopy = "conscript_sqad_mp"\n')
    assert cli.main(["build", d, "--game", game, "--out", str(tmp_path / "mods"), "--json"]) == 1
    got = lines(capsys.readouterr().out)
    assert all(l["type"] in ("progress", "error", "warning", "result") for l in got)
    assert any(l["type"] == "error" and "did you mean conscript_squad_mp" in l["msg"] for l in got)


def test_engine_bug_exit_2_log_and_no_traceback_on_stdout(make_project, game, tmp_path, monkeypatch, capsys):
    # Review Focus 4
    log = tmp_path / "engine.log"
    monkeypatch.setattr(config, "LOG", str(log))
    monkeypatch.setattr(cli, "build", lambda *a, **k: 1 / 0)
    d = make_project('[unit.conscript_soldier_mp]\ncost = { manpower = 20 }\n')
    assert cli.main(["build", d, "--game", game, "--out", str(tmp_path / "mods"), "--json"]) == 2
    out = capsys.readouterr().out
    got = lines(out)
    assert got[-1]["type"] == "error" and "engine bug" in got[-1]["msg"] and str(log) in got[-1]["msg"]
    assert "Traceback" not in out and "ZeroDivisionError" in log.read_text(encoding="utf-8")


def test_game_dir_never_prompts_when_ask_is_none(tmp_path):
    # Review Focus 4: the add-on runs the engine with no console; a prompt would hang it
    with pytest.raises(RecipeError, match="Game folder not set"):
        config.game_dir(ini=str(tmp_path / "x.ini"), ask=None)


def test_json_mode_without_game_folder_is_an_error_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "INI", str(tmp_path / "x.ini"))
    assert cli.main(["dump", "conscript_squad_mp", "--json"]) == 1
    got = lines(capsys.readouterr().out)
    assert got[-1]["type"] == "error" and "Game folder not set" in got[-1]["msg"]


def test_game_build(game):
    assert stock.game_build(game) == "4.0.24336.0"
