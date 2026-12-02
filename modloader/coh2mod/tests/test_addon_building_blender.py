"""Buildings spec 7 in background Blender (COH2_BLENDER_TESTS=1): start from a map building, push a wall, export,
then the engine builds the project."""
import glob
import os
import shutil
import tomllib

from test_addon_blender import SCRIPTS, addons_copy, engine_env

HOUSE = "multisub_3x3x2_01"


def test_building_flow(run_blender, fs, game, engine_home, catalog_dir, tmp_path):
    from coh2mod import build, catalog
    for f in glob.glob(os.path.join(catalog_dir, "catalog-*.json")):
        shutil.copy(f, engine_home)
    catalog.load_buildings(game, cache_dir=engine_home, fs=fs)
    projects = tmp_path / "projects"
    projects.mkdir()
    out = run_blender(os.path.join(SCRIPTS, "building_flow.py"),
                      [addons_copy(tmp_path), game, projects, HOUSE], tmp_path, engine_env(), timeout=1800)
    print("\n".join(x for x in out.splitlines() if x.startswith("COH2-INFO")))
    proj = projects / "flowtest"
    t = tomllib.loads((proj / "units" / "my_house.toml").read_text(encoding="utf-8"))["building"]["my_house"]
    assert t["copy"] == HOUSE
    assert t["model"]["mesh"] == "art/my_house/my_house.gltf"
    build.build(str(proj), game, out_root=str(tmp_path / "mods"), check_game=False)
    from test_build import sga_files
    arts = tmp_path / "mods" / "flowtest" / "Archives"
    names = [n for a in ("ArtHigh.sga", "ArtLow.sga") for n in sga_files(str(arts / a))]
    assert any(n.lower().endswith(r"\my_house\my_house.rgm") for n in names), names
