"""Add-on half of the editor's "Open in Blender" in background Blender (COH2_BLENDER_TESTS=1)."""
import os

from test_addon_blender import SCRIPTS, addons_copy


def test_listener_focus_and_editor_command_line(run_blender, tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "listener_focus.py"), [addons_copy(tmp_path), projects], tmp_path)
