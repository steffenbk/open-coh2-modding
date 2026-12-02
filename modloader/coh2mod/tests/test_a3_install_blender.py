"""A3 Task 8 / spec Done when item 2: a factory Blender 4.2 with only the zip installed takes
Conscripts and a T-34 through the whole flow (COH2_BLENDER_TESTS=1, needs the frozen engine)."""
import os

import pytest

from coh2mod.tests.test_a3_frozen import EXE
from coh2mod.tests.test_a3_zip import load_make_zip
from coh2mod.tests.test_addon_blender import SCRIPTS


def test_fresh_blender_installs_the_zip_and_runs_the_flow(run_blender, game, tmp_path):
    if not os.path.isfile(EXE):
        pytest.skip("frozen engine not built (python packaging\\freeze.py)")
    zip_path = load_make_zip().build_zip(out_dir=str(tmp_path / "zip"))
    projects, out, home = tmp_path / "projects", tmp_path / "mods", tmp_path / "home"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "install_flow.py"), [zip_path, game, projects, out, home],
                tmp_path, {"COH2MOD_HOME": str(home)}, timeout=2400)
    proj = projects / "flowtest"
    assert (out / "flowtest" / "mod.ini").is_file()
    report = (proj / ".build" / "report.txt").read_text(encoding="utf-8")
    assert "glTF my_conscript.gltf" in report and "glTF my_t34_76.gltf" in report
