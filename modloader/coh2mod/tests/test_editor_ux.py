"""Editor v6 (easier page): building list, project list, mod id and faction in the answers."""
import os

import pytest

from coh2mod.editor import api
from coh2mod.editor import server as editor_server


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def test_buildings_of_one_faction(ed):
    b = ed.buildings("soviet")
    names = [x["building"] for x in b]
    assert "hq_mp" in names and "german_hq_mp" not in names
    assert all(x["faction"] == "soviet" and x["units"] > 0 for x in b)
    assert names.index("hq_mp") < names.index("hq")                     # multiplayer buildings first
    assert len(names) == len(set(names))


def test_buildings_all_factions(ed):
    names = {x["building"] for x in ed.buildings("")}
    assert {"hq_mp", "german_hq_mp", "rifle_command_mp"} <= names


def test_state_has_mod_id(ed):
    assert ed.state()["mod_id"] == "testmod"


def test_unit_has_faction(ed):
    assert ed.unit("conscript_squad_mp")["faction"] == "soviet"


def test_projects_lists_folders_beside_the_open_one(ed, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "mod.toml").write_text('[mod]\nid = "other-mod"\nname = "Other"\nversion = "1"\nauthor = "t"\n',
                                    encoding="utf-8")
    (tmp_path / "not_a_project").mkdir()
    p = ed.projects()
    assert p["folder"] == str(tmp_path)
    assert [(x["dir"], x["id"], x["open"]) for x in p["list"]] == [
        (str(other), "other-mod", False), (ed.project_dir, "testmod", True)]


def test_projects_skips_a_broken_mod_toml(ed, tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "mod.toml").write_text("not toml [", encoding="utf-8")
    assert [x["dir"] for x in ed.projects()["list"]] == [ed.project_dir]


def test_routes():
    assert {"buildings", "projects"} <= set(editor_server.GET)


# test_page_keeps_the_ids_the_script_uses (old page) removed 2026-11-18 with the /classic page;
# the v3 page's copy is test_editor_v3.test_v3_page_keeps_the_ids_the_script_uses.
