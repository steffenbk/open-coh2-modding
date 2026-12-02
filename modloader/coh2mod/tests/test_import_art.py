import json
import os
import tomllib

import pytest
from PIL import Image

from coh2mod import cli, importart, open_cmd
from coh2mod.build import build
from coh2mod.errors import CheckFailed
from coh2mod.tests.test_checks import poke


@pytest.fixture
def opened_project(make_project, fs, game, catalog_dir):
    from pathlib import Path
    root = Path(make_project("# empty\n"))
    work = root / "art" / "my_conscript"
    gltf = work / "my_conscript_stock.gltf"
    info = open_cmd.open_stock(fs, game, "conscript_squad_mp", str(gltf), cache_dir=catalog_dir)
    return root, work, gltf, info


def unit(info, **kw):
    return {"key": "my_conscripts_mp", "name": "My Conscripts", "cost": {"manpower": 45},
            "building": info["unit"]["building"], "slot": info["unit"]["free_slots"][0], **kw}


def test_import_then_build(opened_project, fs, game, tmp_path):
    root, work, gltf, info = opened_project
    poke(gltf, "Hat", "POSITION", 0, 1, 0.05)
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    assert os.path.isfile(work / "my_conscript.gltf") and os.path.isfile(work / "my_conscript.bin")
    g = json.loads((work / "my_conscript.gltf").read_text())
    assert g["buffers"][0]["uri"] == "my_conscript.bin"
    u = tomllib.loads(open(res["recipe"], encoding="utf-8").read())["unit"]["my_conscripts_mp"]
    assert u["copy"] == "conscript_squad_mp" and u["soldier"]["model"]["mesh"] == "art/my_conscript/my_conscript.gltf"
    assert u["soldier"]["cost"] == {"manpower": 45}
    out = build(str(root), game, out_root=str(tmp_path / "mods"), check_game=False)
    assert any("glTF my_conscript.gltf" in line for line in out.report)


def test_unedited_textures_are_not_in_the_recipe(opened_project, fs):
    # Review Focus 5
    root, work, gltf, info = opened_project
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    assert "textures" not in tomllib.loads(open(res["recipe"], encoding="utf-8").read())["unit"]["my_conscripts_mp"]["soldier"]["model"]


def test_edited_texture_goes_into_the_recipe(opened_project, fs):
    root, work, gltf, info = opened_project
    png = work / "conscript_dif.png"
    img = Image.open(png).convert("RGBA")
    img.paste((255, 0, 0, 255), (0, 0, 32, 32))
    img.save(png)
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    model = tomllib.loads(open(res["recipe"], encoding="utf-8").read())["unit"]["my_conscripts_mp"]["soldier"]["model"]
    assert model["textures"] == {"my_conscript_dif": "art/my_conscript/conscript_dif.png"}


def test_check_error_writes_nothing(opened_project, fs):
    root, work, gltf, info = opened_project
    g = json.loads(gltf.read_text())
    g["scenes"][0]["extras"]["coh2"]["mrgms"][0]["parts"] = ["nothing"]
    gltf.write_text(json.dumps(g))
    with pytest.raises(CheckFailed):
        importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    assert not (work / "my_conscript.gltf").exists() and not (root / "units" / "my_conscript.toml").exists()


def test_prop_is_refused(make_project, fs, game, tmp_path):
    from coh2mod.tests.test_model_gltf_a2 import SIGN, opened
    root = make_project("# empty\n")
    with pytest.raises(CheckFailed) as e:
        importart.import_art(root, str(opened(fs, tmp_path, SIGN)), fs, "my_sign", {"key": "x_mp"})
    assert any("soldiers and vehicles only" in i.msg for i in e.value.issues)


def test_reexport_keeps_hand_edits(opened_project, fs):
    root, work, gltf, info = opened_project
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    with open(res["recipe"], "a", encoding="utf-8") as f:
        f.write("\n# hand note\n[unit.my_conscripts_mp.soldier.set]\n\"health_ext.hitpoints\" = 120\n")
    importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info, name="New Name"), str(work))
    text = open(res["recipe"], encoding="utf-8").read()
    u = tomllib.loads(text)["unit"]["my_conscripts_mp"]
    assert "# hand note" in text and u["name"] == "New Name" and u["soldier"]["set"]["health_ext.hitpoints"] == 120


def test_cli_import_art_json(opened_project, game, capsys):
    root, work, gltf, info = opened_project
    rc_ = cli.main(["import-art", str(root), str(gltf), "--asset", "my_conscript", "--unit", "my_conscripts_mp",
                    "--name", "My Conscripts", "--cost", "manpower=45", "--textures", str(work), "--game", game, "--json"])
    assert rc_ == 0
    last = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert last["type"] == "result" and last["recipe"].endswith("my_conscript.toml")


def test_cli_check_failed_is_one_error_line_per_issue(opened_project, game, capsys):
    root, work, gltf, info = opened_project
    g = json.loads(gltf.read_text())
    g["scenes"][0]["extras"]["coh2"]["mrgms"][0]["parts"] = ["nothing"]
    gltf.write_text(json.dumps(g))
    rc_ = cli.main(["import-art", str(root), str(gltf), "--asset", "my_conscript", "--unit", "my_conscripts_mp",
                    "--textures", str(work), "--game", game, "--json"])
    assert rc_ == 1
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    errors = [x for x in lines if x["type"] == "error"]
    assert errors and errors[-1]["msg"].endswith("nothing written")
    assert len(errors) >= 2          # at least one issue line + the summary line
    assert not (work / "my_conscript.gltf").exists()


def test_reverted_texture_leaves_the_recipe(opened_project, fs):
    root, work, gltf, info = opened_project
    png = work / "conscript_dif.png"
    stock = png.read_bytes()
    img = Image.open(png).convert("RGBA")
    img.paste((255, 0, 0, 255), (0, 0, 32, 32))
    img.save(png)
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    text = open(res["recipe"], encoding="utf-8").read()
    assert "my_conscript_dif" in text
    png.write_bytes(stock)
    with open(res["recipe"], "a", encoding="utf-8") as f:
        f.write("\n# hand note\n")
    importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    text = open(res["recipe"], encoding="utf-8").read()
    model = tomllib.loads(text)["unit"]["my_conscripts_mp"]["soldier"]["model"]
    assert "textures" not in model and "my_conscript_dif" not in text and "# hand note" in text


def test_unsafe_recipe_leaves_project_files_unchanged(opened_project, fs):
    root, work, gltf, info = opened_project
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    before = {n: (work / n).read_bytes() for n in ("my_conscript.gltf", "my_conscript.bin")}
    rtext = open(res["recipe"], encoding="utf-8").read()
    bad = rtext.replace('name = "My Conscripts"', 'name = """My\nConscripts"""')
    assert bad != rtext
    open(res["recipe"], "w", encoding="utf-8", newline="\n").write(bad)
    poke(gltf, "Hat", "POSITION", 0, 1, 0.05)
    from coh2mod.errors import RecipeError
    with pytest.raises(RecipeError):
        importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    assert {n: (work / n).read_bytes() for n in before} == before
    assert open(res["recipe"], encoding="utf-8").read() == bad


def test_gltf_without_mesh_extra_is_a_plain_error(opened_project, fs):
    root, work, gltf, info = opened_project
    g = json.loads(gltf.read_text())
    del g["scenes"][0]["extras"]["coh2"]["mesh"]
    gltf.write_text(json.dumps(g))
    with pytest.raises(CheckFailed) as e:
        importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info), str(work))
    assert any("re-open the model" in i.msg for i in e.value.issues)
    assert not (work / "my_conscript.gltf").exists() and not (root / "units" / "my_conscript.toml").exists()


def test_import_without_cost_keeps_recipe_cost(opened_project, fs):
    # costs belong to the Mod Editor now (2026-10-06): an export without --cost keeps the recipe's cost
    root, work, gltf, info = opened_project
    res = importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info, cost={}), str(work))
    path = res["recipe"]
    text = open(path, encoding="utf-8").read()
    assert "cost =" not in text
    text = text.replace("[unit.my_conscripts_mp.soldier]\n", "[unit.my_conscripts_mp.soldier]\ncost = { manpower = 99 }\n")
    open(path, "w", encoding="utf-8").write(text)
    importart.import_art(str(root), str(gltf), fs, "my_conscript", unit(info, cost={}), str(work))
    u = tomllib.loads(open(path, encoding="utf-8").read())["unit"]["my_conscripts_mp"]
    assert u["soldier"]["cost"] == {"manpower": 99}
