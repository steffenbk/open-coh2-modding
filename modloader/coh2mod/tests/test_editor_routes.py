"""One route table (improvement plan 2026-11-11, Task 5): routes are declared on the Editor methods with
@routes.get / @routes.post, and server.py builds GET / POST / RECORDED / NOT_RECORDED from them."""
import pytest

from coh2mod.editor import routes, server
from coh2mod.editor.api import Editor


def test_no_route_is_declared_twice():
    """Built from the real Editor without error; the count matches the declarations one to one."""
    declared = [(m, n) for a in dir(Editor) for m, n, *_ in getattr(getattr(Editor, a, None), routes._ATTR, ())]
    assert len(declared) == len(set(declared))
    assert len([d for d in declared if d[0] == "GET"]) == len(server.GET)
    assert len([d for d in declared if d[0] == "POST"]) + 1 == len(server.POST)       # + open_launcher


def test_a_route_declared_twice_is_refused():
    class Two:
        @routes.get("same", "key")
        def one(self, key):
            return 1

        @routes.get("same", "key")
        def two(self, key):
            return 2
    with pytest.raises(ValueError, match="declared twice"):
        routes.tables(Two)


def test_extra_route_clashing_with_a_method_is_refused():
    class One:
        @routes.post("open_launcher", record=False)
        def x(self):
            return 1
    with pytest.raises(ValueError, match="declared twice"):
        routes.tables(One, extra_post={"open_launcher": (lambda ed, b: None, False)})


def test_post_needs_a_record_decision():
    with pytest.raises(TypeError):
        routes.post("x", "key")                          # record is keyword-only and required
    with pytest.raises(TypeError, match="record must be"):
        routes.post("x", "key", record=None)


def test_arguments_labels_and_omit():
    class Ed:
        @routes.get("g", "key", ("q", "dflt"), lambda q: q.get("all") == "1")
        def g(self, key, q, all_):
            return (key, q, all_)

        @routes.post("p", "key", flag=lambda b: True if b.get("flag") else routes.OMIT, const=7,
                     record="Saved {key}")
        def p(self, key, flag=False, const=0):
            return (key, flag, const)

        @routes.post("n", record=False)
        def n(self):
            return "n"
    get_t, post_t, rec, not_rec = routes.tables(Ed)
    ed = Ed()
    assert get_t["g"](ed, {"key": "k"}) == ("k", "dflt", False)
    assert get_t["g"](ed, {"key": "k", "q": "s", "all": "1"}) == ("k", "s", True)
    with pytest.raises(KeyError):
        get_t["g"](ed, {})
    assert post_t["p"](ed, {"key": "k"}) == ("k", False, 7)
    assert post_t["p"](ed, {"key": "k", "flag": 1}) == ("k", True, 7)
    assert rec["p"]({"key": "k"}) == "Saved k" and not_rec == {"n"}


def test_server_tables_keep_their_shape():
    assert set(server.POST) == set(server.RECORDED) | set(server.NOT_RECORDED)
    assert not set(server.RECORDED) & set(server.NOT_RECORDED)
    assert "open_launcher" in server.NOT_RECORDED
    assert server.RECORDED["save_upgrade"]({"key": "k"}) == "Saved upgrade k"
