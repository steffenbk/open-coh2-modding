"""Content graph (editor expansion spec 5.2, Phase 1c): link rules on hand-made blueprint trees, the checks on a
small graph, and the editor's check / links calls on a real project."""
import os
import shutil

import pytest

from coh2mod import graph
from rgd_parser import RgdEntry, DT_TABLE, DT_STRING, DT_BOOL, DT_INTEGER, DT_FLOAT


def T(name, *kids):
    return RgdEntry(0, DT_TABLE, list(kids), name)


def S(name, v):
    return RgdEntry(0, DT_STRING, v, name)


def req(name, lua, *kids):
    return T(name, S("$REF", f"requirements\\{lua}.lua"), *kids)


NAMES = {"conscript_squad_mp", "tier_1", "tier_2", "hq_mp", "ppsh", "barracks_mp"}


def test_links_by_place():
    root = T("GameData",
             T("spawner_ext", T("0xFD9A8BD0", T("entry", S("squad", "sbps\\races\\soviet\\conscript_squad_mp")))),
             T("upgrade_ext", T("standard_upgrades", S("u", "upgrade\\soviet\\tier_1.lua"))),
             T("ui_ext", req("requirements", "required_player_upgrade", S("upgrade_name", "tier_2"))),
             T("combat_ext", S("weapon", "ppsh")),
             S("own", "hq_mp"),                  # its own name: no link
             S("other", "not_a_blueprint"))
    got = sorted((h, n, neg) for h, n, neg, _ in graph.links_of(root, NAMES, "hq_mp"))
    assert got == [("produces", "conscript_squad_mp", False), ("requires", "tier_2", False),
                   ("researches", "tier_1", False), ("uses", "ppsh", False)]


def test_links_negated_requirements():
    root = T("GameData", T("ui_ext",
                           req("r", "required_not", req("inner", "required_player_upgrade", S("upgrade_name", "tier_1"))),
                           req("r2", "required_structure", S("structure_name", "barracks_mp"),
                               RgdEntry(0, DT_BOOL, False, "is_present")),
                           req("r3", "required_player_upgrade", S("upgrade_name", "tier_2"),
                               RgdEntry(0, DT_BOOL, True, "is_present"))))
    got = sorted((n, neg) for h, n, neg, _ in graph.links_of(root, NAMES) if h == "requires")
    assert got == [("barracks_mp", True), ("tier_1", True), ("tier_2", False)]


def test_links_slot_item_max_owned_zero_is_negated():
    # stock pioneer_minesweeper_mp (dump 2026-10-31): required_slot_item min_owned 0 + max_owned 0 = must NOT own it
    F = lambda n, v: RgdEntry(0, DT_FLOAT, v, n)
    root = T("GameData", T("upgrade_bag",
                           req("requirements", "required_all_in_list",
                               req("a", "required_slot_item", S("slot_item", "ppsh"), F("min_owned", 0.0),
                                   F("max_owned", 0.0)),
                               req("b", "required_slot_item", S("slot_item", "tier_1"), F("min_owned", 1.0),
                                   F("max_owned", 1.0)))))
    got = sorted((n, neg) for h, n, neg, _ in graph.links_of(root, NAMES))
    assert got == [("ppsh", True), ("tier_1", False)]


def _graph(nodes, links):
    return graph.Graph({"nodes": {n: [[k, "soviet", f"attrib\\{k}\\{n}.rgd", n.title()]] for n, k in nodes.items()},
                        "links": [[a, h, b, int(neg)] for a, h, b, neg in links]})


def test_check_rules():
    g = _graph({"hq": "ebps", "tier_1": "upgrade", "lonely_up": "upgrade", "mine": "sbps", "orphan": "sbps",
                "loop_a": "upgrade", "loop_b": "upgrade"},
               [("hq", "produces", "mine", False), ("hq", "researches", "tier_1", False),
                ("mine", "requires", "tier_1", False),            # handed out by hq: fine
                ("mine", "requires", "lonely_up", False),         # nothing gives it: warning
                ("mine", "requires", "gone", False),              # not a blueprint: error
                ("orphan", "requires", "lonely_up", True),        # negated: never a problem
                ("hq", "researches", "loop_a", False), ("hq", "researches", "loop_b", False),
                ("loop_a", "requires", "loop_b", False), ("loop_b", "requires", "loop_a", False)])
    for n in ("mine", "orphan", "loop_a"):
        g.nodes[n]["owner"] = "new"
    issues = graph.check(g, {"mine", "orphan", "loop_a"})
    got = sorted((i["level"], i["name"], i["msg"].split(":")[0].split(",")[0]) for i in issues)
    assert got == [("error", "loop_a", "requirement loop"),
                   ("error", "mine", "needs 'gone'"),
                   ("warning", "mine", "needs upgrade 'Lonely_Up' (lonely_up)"),
                   ("warning", "orphan", "nothing in the game makes this unit")]
    loop = next(i for i in issues if i["name"] == "loop_a")
    assert "Loop_A needs Loop_B needs Loop_A" in loop["msg"]


def test_links_view_groups_both_ways():
    g = _graph({"hq": "ebps", "mine": "sbps", "tier_1": "upgrade"},
               [("hq", "produces", "mine", False), ("mine", "requires", "tier_1", False),
                ("mine", "requires", "hq", True)])
    v = g.links("MINE")
    assert v["node"]["name"] == "mine" and v["node"]["kind"] == "sbps" and v["node"]["owner"] == "stock"
    assert [x["name"] for x in v["from"]["produces"]] == ["hq"]
    assert [x["name"] for x in v["to"]["requires"]] == ["tier_1"]
    assert [x["name"] for x in v["to"]["not requires"]] == ["hq"]
    assert [x["name"] for x in g.links("hq")["from"]["not requires"]] == ["mine"]


def test_overlay_marks_owner_and_replaces_links():
    g = _graph({"hq": "ebps", "conscript_squad_mp": "sbps", "tier_1": "upgrade"},
               [("hq", "produces", "conscript_squad_mp", False), ("hq", "researches", "tier_1", False)])

    class R:
        def __init__(self, root):
            self.root = root
    new = T("GameData", T("ui_ext", req("r", "required_player_upgrade", S("upgrade_name", "tier_1"))))
    changed = T("GameData", T("spawner_ext", T("x", S("squad", "my_squad"))),
                T("upgrade_ext", T("standard_upgrades", S("u", "tier_1"))))
    g.overlay({"attrib\\sbps\\races\\soviet\\my_squad.rgd": R(new), "attrib\\ebps\\hq.rgd": R(changed)}, {},
              {"my_squad": "attrib\\sbps\\races\\soviet\\my_squad.rgd", "hq": "attrib\\ebps\\hq.rgd"})
    assert g.nodes["my_squad"]["owner"] == "new" and g.nodes["my_squad"]["faction"] == "soviet"
    assert g.nodes["hq"]["owner"] == "changed"
    # the mod's version replaced the stock links (conscripts no longer in the menu)
    assert g.out["hq"] == [("produces", "my_squad", False), ("researches", "tier_1", False)]
    assert g.made_by("my_squad") == ["hq"] and g.made_by("conscript_squad_mp") == []
    assert graph.check(g, {"my_squad", "hq"}) == []


# real game: the editor's check / links calls -------------------------------------------------------------------------

@pytest.fixture(scope="session")
def graph_dir(game, catalog_dir):
    """The stock graph cache for the session: a copy of the user's one when it is for this game build (reading the
    game takes minutes), else read once."""
    want = os.path.basename(graph.cache_path(game, catalog_dir))
    have = os.path.join(os.environ.get("APPDATA", ""), "coh2mod", want)
    if os.path.isfile(have) and not os.path.isfile(os.path.join(catalog_dir, want)):
        shutil.copy(have, os.path.join(catalog_dir, want))
    graph.load_stock(game, catalog_dir)
    return catalog_dir


@pytest.fixture
def ed(game, make_project, tmp_path, monkeypatch, graph_dir):
    from coh2mod import config
    from coh2mod.editor import api
    monkeypatch.setattr(config, "INI", str(tmp_path / "coh2mod.ini"))
    return api.Editor(game, make_project(""), tools_dir="", cache_dir=graph_dir)


def _new(ed, key="testmod_elite"):
    slot = next(s["slot"] for s in ed.slots("hq_mp") if not s["stock"] and not s["mine"])
    return ed.new_unit("conscript_squad_mp", key, "Elite", "hq_mp", slot)


def test_check_new_unit_in_a_menu(ed):
    _new(ed)
    got = ed.check()
    assert got["built"] is True
    assert [i for i in got["issues"] if i["name"] == "testmod_elite"] == []
    o = next(o for o in got["objects"] if o["node"]["name"] == "testmod_elite")
    assert o["node"]["owner"] == "new" and o["node"]["title"] == "Elite"
    assert "hq_mp" in [x["name"] for x in o["from"]["produces"]]
    assert next(x for x in got["objects"] if x["node"]["name"] == "hq_mp")["node"]["owner"] == "changed"


def test_check_unit_nothing_makes(ed, tmp_path):
    with open(os.path.join(ed.project_dir, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.testmod_lost]\ncopy = "conscript_squad_mp"\n')
    got = ed.check()
    assert got["built"] is True
    assert [i["msg"][:30] for i in got["issues"] if i["name"] == "testmod_lost"] == ["nothing in the game makes this"]


def test_check_lists_build_errors(ed):
    with open(os.path.join(ed.project_dir, "units", "units.toml"), "w", encoding="utf-8") as f:
        f.write('[unit.testmod_bad]\ncopy = "conscript_squad_mp"\nbuild_at = { building = "hq_mp", slot = 99 }\n')
    got = ed.check()
    assert got["built"] is False
    err = next(i for i in got["issues"] if i["level"] == "error")
    assert "slot 99" in err["msg"] and err["where"] == os.path.join("units", "units.toml") + ":3"


def test_check_is_cached_until_a_file_changes(ed):
    _new(ed)
    first = ed._content()
    assert ed._content() is first
    _new(ed, "testmod_two")
    assert ed._content() is not first


def test_links_of_stock_and_missing(ed):
    v = ed.links("conscript_squad_mp")
    assert "hq_mp" in [x["name"] for x in v["from"]["produces"]]
    assert v["node"]["title"] and v["node"]["owner"] == "stock"
    with pytest.raises(Exception, match="no blueprint"):
        ed.links("no_such_thing_xyz")


def test_routes():
    from coh2mod.editor import server
    assert {"check", "links"} <= set(server.GET)
