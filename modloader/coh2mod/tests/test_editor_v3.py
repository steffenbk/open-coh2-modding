"""Editor v3 page (editor expansion spec 9, Phase 1b): unit state file, overview call, page addresses, routes the
script calls."""
import json
import os
import re
import urllib.error
import urllib.request

import pytest

from coh2mod.editor import api
from coh2mod.editor import server as editor_server
from coh2mod.errors import RecipeError

V3 = os.path.join(editor_server.STATIC, "v3")


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, catalog_dir):
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))     # never the user's ini
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir)


def _new(ed, key="testmod_elite"):
    slot = next(s["slot"] for s in ed.slots("hq_mp") if not s["stock"] and not s["mine"])
    return ed.new_unit("conscript_squad_mp", key, "Elite", "hq_mp", slot)


def test_unit_states_empty_and_bad_file(ed):
    assert ed.unit_states() == {}
    os.makedirs(os.path.join(ed.project_dir, ".coh2editor"))
    with open(os.path.join(ed.project_dir, ".coh2editor", "state.json"), "w", encoding="utf-8") as f:
        f.write("not json")
    assert ed.unit_states() == {}


def test_set_unit_state_writes_and_keeps(ed):
    _new(ed)
    assert ed.set_unit_state("testmod_elite", "progress") == {"testmod_elite": {"state": "progress"}}
    got = ed.set_unit_state("TESTMOD_ELITE", None, tested=True)          # any case; state kept
    assert got["testmod_elite"]["state"] == "progress"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", got["testmod_elite"]["tested"])
    assert ed.set_unit_state("testmod_elite", "finished")["testmod_elite"]["state"] == "finished"
    assert ed.unit_states() == ed.set_unit_state("testmod_elite")       # no change: same file back


def test_set_unit_state_refuses(ed):
    _new(ed)
    with pytest.raises(RecipeError):
        ed.set_unit_state("testmod_elite", "done")
    with pytest.raises(RecipeError):
        ed.set_unit_state("conscript_squad_mp", "progress")             # a stock unit the project does not have


def test_state_file_does_not_reload_the_project(ed):
    _new(ed)
    before = ed._proj()
    ed.set_unit_state("testmod_elite", "progress")
    assert ed._proj() is before                                         # dot folder: not part of the project state


def test_overview_numbers(ed):
    u = _new(ed)
    ed.save("testmod_elite", "entity", {"health_ext.hitpoints": "95"}, u["etags"][u["entity"]["file"]])
    ed.set_unit_state("testmod_elite", "progress")
    rows = ed.overview()
    assert [r["key"] for r in rows] == ["testmod_elite"]
    r = rows[0]
    assert r["state"] == "progress" and r["faction"] == "soviet" and r["mode"] == "new" and "error" not in r
    assert r["hp"][0] == 95 and r["hp"][1] != 95
    assert r["men"][0] == r["men"][1] and r["mp"][0] == r["mp"][1] > 0
    assert r["changed"] == r["stats_changed"] == 1 and r["copies"] == 0 and r["blender"] is False
    assert r["weapon"]["name"] and r["weapon"]["copy"] is None
    assert r["weapon"]["dmg"][0] == r["weapon"]["dmg"][1] and r["weapon"]["range"][0] > 0


def test_overview_counts_weapon_copy(ed):
    _new(ed)
    w = ed.weapons("testmod_elite")["weapons"][0]["weapon"]
    got = ed.weapon("testmod_elite", w)
    ed.save_weapon("testmod_elite", w, {"weapon_bag.range.max": "40"}, got["etags"])
    r = ed.overview()[0]
    assert r["copies"] == 1 and r["weapon"]["copy"] and r["weapon"]["range"][0] == 40
    assert r["stats_changed"] == 0 and r["changed"] == 1         # the soldier's link to the copy is no stat change


def test_overview_unchanged_finished_by_default(ed):
    _new(ed)
    assert ed.overview()[0]["state"] == "finished"                      # no state entry = finished


def test_routes():
    assert {"overview", "unit_states"} <= set(editor_server.GET)
    assert "unit_state" in editor_server.POST
    assert editor_server.PAGES == {"/": "v3/index.html"}                 # /classic removed 2026-11-18


def test_v3_script_calls_only_real_routes():
    from coh2mod.tests import v3js
    js = v3js.script_text()
    used = set(re.findall(r'api\("(\w+)"', js))
    assert used and used - set(editor_server.GET) - set(editor_server.POST) - {"bye"} == set()


def test_v3_page_keeps_the_ids_the_script_uses():
    with open(os.path.join(V3, "index.html"), encoding="utf-8") as f:
        html = f.read()
    from coh2mod.tests import v3js
    js = v3js.script_text()
    static_ids = {"proj-name", "pipeline", "side", "main", "output", "out-body", "out-clear", "out-close", "sb-last",
                  "sb-folders", "sb-project", "sb-version", "toasts", "tip", "projbtn", "b-settings", "b-help"}
    have = set(re.findall(r'id="([\w-]+)"', html))
    assert static_ids <= have
    assert all(f'"#{i}"' in js for i in static_ids - {"output"}) and '"#output"' in js
    for d in ("d-confirm", "d-settings", "d-projects", "d-help", "d-sound", "d-bb"):   # dlg("<id>", ...)
        assert d in have and f'"{d}"' in js


@pytest.fixture
def srv(game, make_project, tmp_path, monkeypatch, catalog_dir):
    import threading
    from coh2mod import config
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    s = editor_server.make_server(api.Editor(game, make_project(""), tools_dir="", cache_dir=catalog_dir))
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def _get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.status, r.headers.get("Content-Type"), r.read().decode("utf-8")


def test_pages_served(srv):
    code, ctype, body = _get(srv + "/")
    assert code == 200 and ctype.startswith("text/html") and "/v3/js/01-names.js" in body and "CoH2 Mod Editor" in body
    for path, ctype in (("/v3/js/01-names.js", "text/javascript"), ("/v3/js/17-start.js", "text/javascript"), ("/v3/app.css", "text/css")):
        assert _get(srv + path)[1].startswith(ctype), path
    for gone in ("/classic", "/app.js", "/app.css", "/index.html"):        # old page removed 2026-11-18
        with pytest.raises(urllib.error.HTTPError) as e:
            _get(srv + gone)
        assert e.value.code == 404, gone


def test_overview_over_http(srv):
    code, _, body = _get(srv + "/api/overview")
    assert code == 200 and json.loads(body) == {"ok": True, "result": []}
