"""v4 spec 3 in background Blender (COH2_BLENDER_TESTS=1)."""
import glob
import os
import shutil
import tomllib

from test_addon_blender import SCRIPTS, addons_copy, engine_env


def _seed_guns(fs, game, engine_home, catalog_dir):
    """The engine in Blender reads COH2MOD_HOME: give it the catalog, the user's sound index (minutes to read) and
    the guns list, so `guns` answers from the cache (same seeding as test_gunlist)."""
    from coh2mod import config, gunlist
    for f in glob.glob(os.path.join(catalog_dir, "catalog-*.json")):
        shutil.copy(f, engine_home)
    for home in (config.HOME, os.path.join(os.environ.get("APPDATA", ""), "coh2mod")):
        for f in glob.glob(os.path.join(home, "soundfx-*.json")):
            shutil.copy(f, engine_home)
    gunlist.load(fs, game, cache_dir=engine_home)


def test_gun_flow(run_blender, fs, game, engine_home, catalog_dir, tmp_path):
    _seed_guns(fs, game, engine_home, catalog_dir)
    projects = tmp_path / "projects"
    projects.mkdir()
    out = run_blender(os.path.join(SCRIPTS, "gun_flow.py"),
                      [addons_copy(tmp_path), game, projects, "rifle_mosin_nagant"], tmp_path, engine_env(),
                      timeout=1800)
    print("\n".join(x for x in out.splitlines() if x.startswith("COH2-INFO")))
    proj = projects / "flowtest"
    t = tomllib.loads((proj / "guns" / "long_mosin.toml").read_text(encoding="utf-8"))["gunmesh"]["long_mosin"]
    assert t["copy"] == "rifle_mosin_nagant"
    from coh2mod import model_gltf
    m = model_gltf.read_markers(str(proj / "art" / "guns" / "long_mosin" / "long_mosin.gltf"))
    assert m["marker_mosin_nagant_sniper_muzzle"]["M"][0, 3] < -1.3      # moved forward by the script (game -x)
