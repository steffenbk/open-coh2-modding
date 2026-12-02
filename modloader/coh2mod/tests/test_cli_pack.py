"""coh2mod pack export | import | show (editor expansion spec 13)."""
import json
import os

from coh2mod import cli, project

PLAIN = '[unit.pk_unit_mp]\ncopy = "conscript_squad_mp"\nname = "Pack Unit"\n'


def _new(tmp_path, name, recipe="# nothing\n"):
    d = str(tmp_path / name)
    assert cli.main(["new", d, name]) == 0
    with open(os.path.join(d, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write(recipe)
    return d


def test_export_show_import(game, tmp_path, capsys):
    src, dst = _new(tmp_path, "src", PLAIN), _new(tmp_path, "dst", PLAIN)
    assert cli.main(["pack", "export", src, "--game", game]) == 0
    pack = os.path.join(src, "exports", "src-1.0.0.coh2pack")
    assert os.path.isfile(pack)
    assert cli.main(["pack", "export", src, "--game", game]) == 1      # no overwrite without being told
    assert cli.main(["pack", "export", src, "--game", game, "--overwrite"]) == 0
    capsys.readouterr()
    assert cli.main(["pack", "show", dst, pack, "--game", game, "--json"]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert lines[0]["type"] == "warning" and "pk_unit_mp" in lines[0]["msg"]
    assert lines[-1]["preview"]["clashes"][0]["object"] == "unit.pk_unit_mp"
    assert cli.main(["pack", "import", dst, pack, "--game", game]) == 1            # the clash is still open
    assert cli.main(["pack", "import", dst, pack, "--game", game, "--rename", "nope"]) == 1
    assert cli.main(["pack", "import", dst, pack, "--game", game, "--rename", "pk_unit_mp=pk_unit_two"]) == 0
    assert {r.key for r in project.load(dst).recipes} == {"pk_unit_mp", "pk_unit_two"}


def test_export_picked_to_a_named_file(game, tmp_path, capsys):
    src = _new(tmp_path, "src", PLAIN + '\n[upgrade.pk_up]\ncopy = "mobilize_reserves_mp"\n')
    out = str(tmp_path / "x.coh2pack")
    assert cli.main(["pack", "export", src, "--game", game, "--out", out, "--pick", "upgrade.pk_up", "--json"]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["objects"] == ["upgrade.pk_up"]
