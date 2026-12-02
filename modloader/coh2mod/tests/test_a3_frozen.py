"""A3 Task 3: the frozen engine (packaging/freeze.py) behaves like `python -m coh2mod`: same JSON lines,
same catalog, byte-identical builds (builds are repeatable: measured 2026-10-04)."""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

from coh2mod import cli

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXE = os.path.join(MODLOADER, "build", "pyinstaller", "dist", "coh2mod", "coh2mod.exe")
EXAMPLES = os.path.join(MODLOADER, "coh2mod", "examples")


@pytest.fixture(scope="module")
def exe():
    if not os.path.isfile(EXE):
        pytest.skip("frozen engine not built (python packaging\\freeze.py)")
    return EXE


def run(exe, args, home, timeout=900):
    env = dict(os.environ, COH2MOD_HOME=str(home))
    env.pop("PYTHONPATH", None)               # the exe must not need the source tree
    return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", env=env,
                          timeout=timeout, cwd=str(home.parent))


def lines(p):
    return [json.loads(x) for x in p.stdout.splitlines() if x.strip()]


def tree_sha1(root):
    out = {}
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            out[os.path.relpath(p, root)] = hashlib.sha1(open(p, "rb").read()).hexdigest()
    return out


def test_help(exe, tmp_path):
    p = run(exe, ["--help"], tmp_path / "home")
    assert p.returncode == 0 and "import-art" in p.stdout


def test_bad_command_line_is_json(exe, tmp_path):
    p = run(exe, ["build", "--json"], tmp_path / "home")
    assert p.returncode == 1 and [x["type"] for x in lines(p)] == ["error"]


def test_catalog_matches_python(exe, tmp_path, game, catalog_rows):
    home = tmp_path / "home"
    p = run(exe, ["catalog", "--game", game, "--json"], home)
    assert p.returncode == 0, p.stdout + p.stderr
    assert lines(p)[-1]["rows"] == catalog_rows
    assert [f for f in os.listdir(home) if f.startswith("catalog-")]          # cache in the config folder
    assert not [f for f in os.listdir(os.path.dirname(exe)) if f.endswith((".ini", ".log", ".json"))]


@pytest.mark.parametrize("example", ["eliteconscripts", "blenderflow"])
def test_build_is_byte_identical_to_python(exe, tmp_path, game, example):
    from coh2mod.tests.test_examples import missing_art
    if missing_art(example):
        pytest.skip(f"art not on this PC: {missing_art(example)[0]}")
    p1, p2 = tmp_path / "py" / example, tmp_path / "exe" / example
    shutil.copytree(os.path.join(EXAMPLES, example), p1)
    shutil.copytree(os.path.join(EXAMPLES, example), p2)
    assert cli.main(["build", str(p1), "--game", game, "--out", str(tmp_path / "m_py")]) == 0
    p = run(exe, ["build", str(p2), "--game", game, "--out", str(tmp_path / "m_exe"), "--json"], tmp_path / "home")
    assert p.returncode == 0, p.stdout + p.stderr
    a, b = tree_sha1(tmp_path / "m_py"), tree_sha1(tmp_path / "m_exe")
    assert a and a == b
