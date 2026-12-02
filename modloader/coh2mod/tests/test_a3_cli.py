"""A3 Task 2: deferred A2 minors M4 (argparse exit 2 under --json) and M5 (import-art w/o --textures)."""
import json
import tomllib

import pytest

from coh2mod import cli, importart, recipe_edit
from coh2mod.tests.test_import_art import opened_project, unit  # noqa: F401  (fixture + helper)
from coh2mod.tests.test_recipe_edit import UNIT


def json_lines(text):
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def test_missing_argument_is_one_json_error(capsys):
    assert cli.main(["build", "--json"]) == 1
    lines = json_lines(capsys.readouterr().out)
    assert len(lines) == 1 and lines[0]["type"] == "error" and "project" in lines[0]["msg"]


def test_unknown_command_is_one_json_error(capsys):
    assert cli.main(["nope", "--json"]) == 1
    lines = json_lines(capsys.readouterr().out)
    assert len(lines) == 1 and lines[0]["type"] == "error" and "nope" in lines[0]["msg"]


def test_text_mode_keeps_argparse(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["build"])
    assert e.value.code == 2
    assert capsys.readouterr().out == ""


def test_json_flag_does_not_stick_between_calls(capsys):
    assert cli.main(["nope", "--json"]) == 1
    capsys.readouterr()
    with pytest.raises(SystemExit):
        cli.main(["nope"])


def test_none_textures_keeps_the_table(tmp_path):
    p = tmp_path / "units" / "my_conscript.toml"
    recipe_edit.write_unit(str(p), UNIT)
    recipe_edit.write_unit(str(p), {**UNIT, "textures": None})
    model = tomllib.loads(p.read_text(encoding="utf-8"))["unit"]["my_conscripts_mp"]["soldier"]["model"]
    assert model["textures"] == UNIT["textures"]
    recipe_edit.write_unit(str(p), {**UNIT, "textures": {}})          # {} still means "no edited textures"
    model = tomllib.loads(p.read_text(encoding="utf-8"))["unit"]["my_conscripts_mp"]["soldier"]["model"]
    assert "textures" not in model


def test_import_without_textures_keeps_the_table(opened_project, fs):  # noqa: F811
    from PIL import Image
    root, work, gltf, info = opened_project
    png = work / "conscript_dif.png"
    img = Image.open(png).convert("RGBA")
    img.paste((255, 0, 0, 255), (0, 0, 32, 32))
    img.save(png)
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    res2 = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info))   # no textures folder
    assert res2["textures"] is None
    model = tomllib.loads(open(res["recipe"], encoding="utf-8").read())["unit"]["my_conscripts_mp"]["soldier"]["model"]
    assert model["textures"] == {"my_conscript_dif": "art/my_conscript/conscript_dif.png"}
