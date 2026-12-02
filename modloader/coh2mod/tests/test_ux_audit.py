"""UX audit 2026-10-24 (docs/superpowers/specs/2026-10-24-ui-ux-audit.md): Sound & look without a fake stat edit,
multiplayer-only stock list, Settings for the play folders, build answers with one headline."""
import os

import pytest

from coh2mod import config
from coh2mod.editor import server as editor_server
from coh2mod.errors import RecipeError
from coh2mod.tests.test_editor_api import _free, ed  # noqa: F401  (fixture)

W = "mosin_nagant_rifle_conscript_mp"


@pytest.fixture
def ini(tmp_path, monkeypatch):
    p = tmp_path / "coh2mod.ini"
    monkeypatch.setattr(config, "INI", str(p))                 # never the user's ini
    return p


def test_make_copy_without_a_stat_change(ed):  # noqa: F811
    ed.new_unit("conscript_squad_mp", "my_cons", "", "hq_mp", _free(ed))
    w = ed.weapon("my_cons", W)
    assert w["copy"] is None
    assert ed.save_weapon("my_cons", W, {}, w["etags"])["copy"] is None       # plain empty save: still no copy
    w = ed.save_weapon("my_cons", W, {}, w["etags"], make_copy=True)
    assert w["copy"] == "my_cons_" + W
    s = ed.sound_look("my_cons", W)
    assert not s["readonly"]                                   # Sound & look opens now


def test_stock_list_multiplayer_by_default(ed):  # noqa: F811
    some = ed.units()["stock"]
    assert some and all(x["squad"].lower().endswith("_mp") for x in some)
    every = ed.units(every=True)["stock"]
    assert any(not x["squad"].lower().endswith("_mp") for x in every)


def test_settings_round_trip(ed, ini, tmp_path):  # noqa: F811
    s = ed.settings()
    assert s["server"]["dir"] == "" and not s["server"]["ok"] and s["game"] == ed.game
    srv, bs = tmp_path / "srv", tmp_path / "bs"
    srv.mkdir()
    bs.mkdir()
    with pytest.raises(RecipeError) as e:
        ed.save_settings(str(srv), str(bs))
    assert "server.exe" in str(e.value)
    (srv / "server.exe").write_bytes(b"")
    (bs / "BattleServer.exe").write_bytes(b"")
    s = ed.save_settings(f'"{srv}"', str(bs))
    assert s["server"] == {**s["server"], "dir": str(srv), "ok": True} and s["battleserver"]["ok"]
    assert config.play_dirs(ini=str(ini), ask=None) == (str(srv), str(bs))


def test_play_without_folders_points_at_settings(ed, ini):  # noqa: F811
    with pytest.raises(RecipeError) as e:
        ed.play()
    assert "Settings" in str(e.value) and "terminal" not in str(e.value)


def test_build_answers_with_a_headline(ed, tmp_path):  # noqa: F811
    ed.new_unit("conscript_squad_mp", "my_cons", "", "hq_mp", _free(ed))
    msgs = ed.build(out_root=str(tmp_path / "out"))["messages"]
    assert msgs[0]["type"] == "result" and msgs[0]["msg"].startswith("Build OK")
    assert len(msgs) > 1 and all(m["type"] == "detail" for m in msgs[1:])


def test_routes_and_page():
    assert "settings" in editor_server.GET and "settings" in editor_server.POST
    from coh2mod.tests import v3js                     # the old page's app.js was removed 2026-11-18
    js = v3js.script_text()
    assert "make_copy: true" in js and 'all: "1"' in js and '"detail"' in js


def test_state_tells_the_engine_version(ed):  # noqa: F811
    from coh2mod import VERSION
    assert ed.state()["version"] == VERSION                    # shown next to the editor's name
