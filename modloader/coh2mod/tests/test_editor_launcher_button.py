import os
import sys

from coh2mod.editor import server as editor_server
from coh2mod.launcher import api

MODLOADER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(api.__file__))))


def test_editor_open_launcher_frozen():
    seen = []
    res = api.open_launcher(run=lambda argv, cwd, mini: seen.append((argv, cwd, mini)), frozen=True, exe=r"C:\x\coh2mod.exe")
    assert seen == [([r"C:\x\coh2mod.exe", "launcher"], r"C:\x", False)] and res == {"opened": True}


def test_editor_open_launcher_source():
    seen = []
    api.open_launcher(run=lambda argv, cwd, mini: seen.append((argv, cwd, mini)), frozen=False)
    assert seen == [([sys.executable, "-m", "coh2mod", "launcher"], MODLOADER, False)]


def test_editor_route_and_button():
    assert "open_launcher" in editor_server.POST
    from coh2mod.tests import v3js                     # the old page's #open-launcher was removed 2026-11-18
    assert 'api("open_launcher"' in v3js.script_text()
