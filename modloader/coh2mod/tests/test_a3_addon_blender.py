"""A3 add-on tests in background Blender (COH2_BLENDER_TESTS=1)."""
import os

from coh2mod.tests.test_addon_blender import SCRIPTS, addons_copy, engine_env


def test_runner_checks(run_blender, game, tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "runner_checks.py"), [addons_copy(tmp_path), game, projects],
                tmp_path, engine_env())


def test_addon_fixes(run_blender, game, tmp_path):
    import sys
    projects, srv, bs = tmp_path / "projects", tmp_path / "srv", tmp_path / "bs"
    for d in (projects, srv, bs):
        d.mkdir()
    fake = tmp_path / "echo_engine.py"
    fake.write_text('import json,sys\nprint(json.dumps({"type":"result","msg":" ".join(sys.argv[1:]),"where":None}))\n',
                    encoding="utf-8")
    run_blender(os.path.join(SCRIPTS, "a3_addon_fixes.py"),
                [addons_copy(tmp_path), game, projects, f'"{sys.executable}" "{fake}"', srv, bs],
                tmp_path, engine_env(), timeout=1800)


def test_listener_commands(run_blender, game, tmp_path):
    projects, out = tmp_path / "projects", tmp_path / "mods"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "listener_cmds.py"), [addons_copy(tmp_path), game, projects, out],
                tmp_path, engine_env(), timeout=1800)
    assert (out / "listentest" / "mod.ini").is_file()
