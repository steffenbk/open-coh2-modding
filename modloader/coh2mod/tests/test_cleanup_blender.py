"""Cleanup batch 2026-10-06 in real Blender: no cost boxes, export keeps the recipe's cost."""
import os

from coh2mod.tests.test_addon_blender import SCRIPTS, addons_copy, engine_env


def test_export_keeps_recipe_cost(run_blender, game, tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "cost_kept.py"), [addons_copy(tmp_path), game, projects], tmp_path, engine_env())


def test_play_with_empty_prefs_uses_stored_folders(run_blender, tmp_path):
    run_blender(os.path.join(SCRIPTS, "play_prefs.py"), [addons_copy(tmp_path)], tmp_path, engine_env())
