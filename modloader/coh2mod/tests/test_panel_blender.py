"""Blender panel in numbered steps (easier panel, 2026-10-22) in background Blender (COH2_BLENDER_TESTS=1): draws
cleanly, polls, project picker."""
import os

from test_addon_blender import SCRIPTS, addons_copy


def test_panels_draw_and_project_picker(run_blender, tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "panel_draw.py"), [addons_copy(tmp_path), projects], tmp_path)
