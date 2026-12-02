import os
import shutil
import sys

ADDON = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "blender_addon", "coh2_tools"))
MODLOADER = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPTS = os.path.join(os.path.dirname(__file__), "blender_scripts")


def engine_env():
    return {"COH2MOD_ENGINE": f'"{sys.executable}" -m coh2mod', "PYTHONPATH": MODLOADER}


def addons_copy(tmp_path):
    d = tmp_path / "addons"
    shutil.copytree(ADDON, d / "coh2_tools", ignore=shutil.ignore_patterns("__pycache__"))
    return d


def test_start_from_stock_makes_a_marked_collection(run_blender, game, tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "addon_start.py"),
                [addons_copy(tmp_path), game, projects, "conscript_squad_mp"], tmp_path, engine_env())
    work = projects / "flowtest" / "art" / "my_conscript"
    assert (work / "my_conscript_stock.gltf").is_file() and (work / "conscript_dif.png").is_file()


def test_flow_conscripts_and_t34_in_one_file(run_blender, game, tmp_path):
    # Review Focus 3: both assets live in one .blend; each export carries its own CoH2 info
    projects, out = tmp_path / "projects", tmp_path / "mods"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "addon_flow.py"),
                [addons_copy(tmp_path), game, projects, "conscript_squad_mp,t_34_76_squad_mp", out],
                tmp_path, engine_env(), timeout=1800)
    proj = projects / "flowtest"
    assert (out / "flowtest" / "mod.ini").is_file()
    report = (proj / ".build" / "report.txt").read_text(encoding="utf-8")
    assert "glTF my_conscript.gltf" in report and "glTF my_t34_76.gltf" in report
    import json
    allowed = {"schema", "game_build", "model", "kind", "bones", "mrgms", "copy", "mesh", "textures", "unit"}
    for asset, model in (("my_conscript", "conscript.rgm"), ("my_t34_76", "t34_76.rgm")):
        g = json.loads((proj / "art" / asset / f"{asset}.gltf").read_text())
        info = g["scenes"][0]["extras"]["coh2"]
        assert info["model"].lower().endswith(model)
        assert set(info) <= allowed, set(info) - allowed       # no add-on fields (workdir, is_asset, manpower...)
        for sc in g["scenes"]:                                 # and no registered add-on group (stock list, issues)
            assert set(sc["extras"]) == {"coh2"}, set(sc["extras"])
        # only this asset's meshes: the mesh parts in the file are exactly the parts the model's info lists
        parts = [n["extras"]["coh2"]["part"] for n in g["nodes"] if "mesh" in n and "part" in n.get("extras", {}).get("coh2", {})]
        listed = {p for m in info["mrgms"] for p in m["parts"]}
        assert parts and set(parts) == listed and len(parts) == len(set(parts)), (len(parts), len(listed))
        assert f'mesh = "art/{asset}/{asset}.gltf"' in (proj / "units" / f"{asset}.toml").read_text()
