"""Cheap checks that run the shipped page code a little instead of only reading it (improvement plan 2026-11-11,
Task 4): every .js file parses, and the page and the server agree on the route names."""
import glob
import os
import re
import shutil
import subprocess

import pytest

from coh2mod.editor import server
from coh2mod.launcher import api as launcher_api  # noqa: F401  (keeps the launcher importable from here)

EDITOR = server.STATIC
LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(EDITOR)), "launcher", "static")
BUILT_IN = {"bye"}                 # routes coh2mod.webpage answers itself


def _js_files():
    found = []
    for root in (EDITOR, LAUNCHER):
        found += glob.glob(os.path.join(root, "**", "*.js"), recursive=True)
    return sorted(found)


def _v3_source():
    """All of the v3 page's script text, in the order index.html loads it."""
    from coh2mod.tests import v3js
    return v3js.script_text()


def test_there_are_js_files_to_check():
    names = {os.path.relpath(p, os.path.dirname(os.path.dirname(EDITOR))).replace(os.sep, "/") for p in _js_files()}
    assert {"editor/static/v3/js/01-names.js", "editor/static/v3/js/17-start.js",
            "launcher/static/app.js"} <= names


def test_v3_page_loads_every_part_once_in_order():
    """app.js was split into static\\v3\\js\\NN-*.js (2026-11-14): index.html must load each part exactly once,
    in name order, and no other .js may sit unused in the v3 folder."""
    from coh2mod.tests import v3js
    loaded = [os.path.normcase(p) for p in v3js.script_paths()]
    on_disk = sorted(os.path.normcase(p) for p in glob.glob(os.path.join(EDITOR, "v3", "**", "*.js"), recursive=True))
    assert len(on_disk) > 1 and loaded == on_disk


def test_every_v3_part_is_strict():
    """"use strict" covers only its own file: each part must start with it, as the single app.js did."""
    from coh2mod.tests import v3js
    for path in v3js.script_paths():
        with open(path, encoding="utf-8") as f:
            assert f.readline().strip() == '"use strict";', path


@pytest.mark.parametrize("path", _js_files(), ids=lambda p: os.path.relpath(p, os.path.dirname(EDITOR)))
def test_js_parses(path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "--check", path], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr


def test_node_check_catches_a_broken_file(tmp_path):
    """Control: the check above can fail."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    bad = tmp_path / "bad.js"
    bad.write_text("function x( { return 1; }\n", encoding="utf-8")
    assert subprocess.run([node, "--check", str(bad)], capture_output=True, stdin=subprocess.DEVNULL).returncode != 0


def test_page_only_calls_routes_the_server_has():
    src = _v3_source()
    called = set(re.findall(r'\bapi\(\s*"([a-z_]+)"', src))
    assert len(called) > 50                                   # the pattern still finds the calls
    known = set(server.GET) | set(server.POST) | BUILT_IN
    assert called - known == set()


NOT_ON_V3 = set()     # routes only a tool or the old /classic page uses; none today (measured 2026-11-11)


def test_every_route_is_named_in_the_page():
    """A route nothing on the page names is dead, or the page lost a feature. Names picked at run time
    (play ? "play" : "build") still appear as quoted words. NOT_ON_V3 is exact, so a new unused route is a
    decision, not an accident."""
    quoted = set(re.findall(r'"([a-z_]+)"', _v3_source()))
    assert (set(server.GET) | set(server.POST)) - quoted == NOT_ON_V3
