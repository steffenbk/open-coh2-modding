"""UX audit second pass (2026-10-25): items #11 onwards. #9 lives in test_sanity.py."""
import os

import pytest

from coh2mod.editor import api, recipe_stats, server
from coh2mod.errors import RecipeError


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def test_etags_of_project_files_only(ed, tmp_path):
    """#11: the page polls the versions of the files it holds and notices a Blender export / hand edit."""
    own = os.path.join(ed.project_dir, "units", "units.toml")
    outside = tmp_path / "elsewhere.toml"
    outside.write_text("x", encoding="utf-8")
    got = ed.etags([own, str(outside), ""])
    assert got == {own: recipe_stats.etag(own)}
    with open(own, "a", encoding="utf-8") as f:
        f.write("\n# hand edit\n")
    assert ed.etags([own])[own] != got[own]
    assert "etags" in server.GET


UNIT = {"key": "my_conscripts_mp", "kind": "soldier", "copy": "conscript_squad_mp", "name": "My Conscripts",
        "building": "hq_mp", "slot": 3, "entity_key": "my_conscripts_mp_soldier", "cost": {"manpower": 45},
        "model_copy": "armies/soviet/soldiers/conscript/conscript_newrifle", "model_name": "my_conscript",
        "mesh": "art/my_conscript/my_conscript.gltf", "textures": {}}


def test_export_keeps_editor_fields(tmp_path):
    """#10: with keep_editor_fields (the add-on) an existing unit keeps the editor's name, build menu place and cost;
    a new unit still gets them from Blender, and the model still updates."""
    import tomllib
    from coh2mod import recipe_edit
    p = str(tmp_path / "u.toml")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(recipe_edit.render_unit(p, UNIT, keep_editor_fields=True))
    with open(p, "rb") as f:
        u = tomllib.load(f)["unit"]["my_conscripts_mp"]
    assert u["name"] == "My Conscripts" and u["build_at"]["slot"] == 3 and u["soldier"]["cost"] == {"manpower": 45}
    again = dict(UNIT, name="Blender Name", slot=7, cost={"manpower": 99}, mesh="art/my_conscript/new.gltf")
    text = recipe_edit.render_unit(p, again, keep_editor_fields=True)    # read the old file before writing
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with open(p, "rb") as f:
        u = tomllib.load(f)["unit"]["my_conscripts_mp"]
    assert u["name"] == "My Conscripts" and u["build_at"]["slot"] == 3 and u["soldier"]["cost"] == {"manpower": 45}
    assert u["soldier"]["model"]["mesh"] == "art/my_conscript/new.gltf"


def test_open_folder_inside_project_only(ed, tmp_path):
    """#21: Open folder for the repaint PNGs and the sounds folder; nothing outside the project."""
    seen = []
    got = ed.open_folder("sounds", opener=seen.append)
    assert seen == [os.path.join(ed.project_dir, "sounds")] and os.path.isdir(seen[0])
    assert got["messages"][0]["msg"] == "Opened sounds"
    ed.open_folder("units/units.toml", opener=seen.append)              # a file: its folder
    assert seen[-1] == os.path.join(ed.project_dir, "units")
    with pytest.raises(RecipeError, match="inside the project"):
        ed.open_folder("../..", opener=seen.append)
    with pytest.raises(RecipeError, match="not there"):
        ed.open_folder("effects/none", opener=seen.append)
    assert "open_folder" in server.POST
