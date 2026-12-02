"""Editor "Open in Blender" (2026-10-24): a new unit the add-on exported shows its asset; the call reaches
blender_link with the open project."""
import importlib.util
import os

from coh2mod import blender_link
from coh2mod.tests.test_editor_api import ed  # noqa: F401  (fixture)
from coh2mod.tests.test_editor_soundfx import ed_unit  # noqa: F401  (fixture)

ADDON = os.path.join(os.path.dirname(__file__), "..", "..", "blender_addon", "coh2_tools")


def _remember(*a):
    spec = importlib.util.spec_from_file_location("coh2_blend_index", os.path.join(ADDON, "blend_index.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.remember(*a)


def test_unit_shows_its_blender_asset(ed_unit, tmp_path):  # noqa: F811
    ed, key = ed_unit
    assert ed.unit(key)["blender_asset"] is None
    blend = tmp_path / "x.blend"
    blend.write_bytes(b"B")
    _remember(ed.project_dir, "my_asset", key, str(blend))
    assert ed.unit(key)["blender_asset"] == "my_asset"


def test_open_blender_passes_project_and_unit(ed_unit, monkeypatch):  # noqa: F811
    ed, key = ed_unit
    seen = []

    def fake(project_dir, unit_key=None, **kw):
        seen.append((project_dir, unit_key))
        return {"how": "running", "msg": "Blender shows project x"}
    monkeypatch.setattr(blender_link, "open_in_blender", fake)
    assert ed.open_blender(key) == {"messages": [{"type": "result", "msg": "Blender shows project x"}]}
    ed.open_blender()
    assert seen == [(ed.project_dir, key), (ed.project_dir, None)]


def test_open_blender_route_and_buttons():
    from coh2mod.editor import server
    assert "open_blender" in server.POST
    from coh2mod.tests import v3js                     # the old page (index.html + app.js) was removed 2026-11-18
    js = v3js.script_text()
    assert 'api("open_blender"' in js and "data.blender_asset" in js and 'data-act="model-open"' in js
