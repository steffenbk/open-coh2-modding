"""Project history (editor expansion spec 14): steps, undo / redo, outside edits, snapshots, what stays out."""
import os

import pytest

from coh2mod import history, project
from coh2mod.errors import BuildFailed, RecipeError

A = '[unit.h_a_mp]\ncopy = "conscript_squad_mp"\nname = "A"\n'
B = '[unit.h_a_mp]\ncopy = "conscript_squad_mp"\nname = "B"\n'
C = '[unit.h_a_mp]\ncopy = "conscript_squad_mp"\nname = "C"\n'


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "p"
    (r / "units").mkdir(parents=True)
    (r / "mod.toml").write_text('[mod]\nid = "hist"\nname = "N"\nversion = "1.0"\nauthor = "a"\n', encoding="utf-8")
    (r / "units" / "a.toml").write_text(A, encoding="utf-8")
    return r


def _unit(root):
    return (root / "units" / "a.toml").read_text(encoding="utf-8")


def _change(root, text, label="edit"):
    h = history.History(str(root))
    h.before()
    (root / "units" / "a.toml").write_text(text, encoding="utf-8")
    h.record(label)
    return h


def test_undo_redo_walks_the_steps(root):
    _change(root, B, "to B")
    _change(root, C, "to C")
    h = history.History(str(root))
    assert h.undo() == {"undone": "to C"}
    assert _unit(root) == B
    assert history.History(str(root)).undo() == {"undone": "to B"}
    assert _unit(root) == A
    with pytest.raises(RecipeError, match="nothing to undo"):
        history.History(str(root)).undo()
    assert history.History(str(root)).redo() == {"redone": "to B"}
    assert _unit(root) == B
    assert history.History(str(root)).redo() == {"redone": "to C"}
    assert _unit(root) == C
    with pytest.raises(RecipeError, match="nothing to redo"):
        history.History(str(root)).redo()


def test_no_change_makes_no_step(root):
    h = _change(root, B)
    assert h.record("same") is False
    assert len(h.listing()["steps"]) == 2


def test_new_change_after_undo_drops_redo(root):
    _change(root, B, "to B")
    history.History(str(root)).undo()
    _change(root, C, "to C")
    h = history.History(str(root))
    assert h.listing()["redo"] == ""
    assert [s["label"] for s in h.listing()["steps"]] == ["to C", history.FIRST]
    # the content only the dropped step used is gone from the store
    used = {s for t in h.data["steps"] for s in t["files"].values()}
    assert set(os.listdir(os.path.join(h.dir, "objects"))) == used


def test_outside_edit_becomes_a_step_and_undo_can_return(root):
    _change(root, B, "to B")
    (root / "units" / "a.toml").write_text(C, encoding="utf-8")      # Blender export or a hand edit
    h = history.History(str(root))
    assert h.listing()["outside"] is True
    assert h.undo() == {"undone": history.OUTSIDE}
    assert _unit(root) == B
    assert history.History(str(root)).listing()["redo"] == history.OUTSIDE
    history.History(str(root)).redo()
    assert _unit(root) == C


def test_a_recipe_file_made_later_goes_away_on_undo_and_comes_back(root):
    h = history.History(str(root))
    h.before()
    other = root / "units" / "b.toml"
    other.write_text('[unit.h_b_mp]\ncopy = "conscript_squad_mp"\n', encoding="utf-8")
    h.record("new unit")
    history.History(str(root)).undo()
    assert not other.exists()
    history.History(str(root)).redo()
    assert other.exists()


def test_bytes_stay_exact(root):
    crlf = A.replace("\n", "\r\n").encode("utf-8")
    (root / "units" / "a.toml").write_bytes(crlf)
    _change(root, B)
    history.History(str(root)).undo()
    assert (root / "units" / "a.toml").read_bytes() == crlf


def test_state_that_no_longer_loads_is_refused_and_put_back(root):
    art = root / "sounds"
    art.mkdir()
    (art / "s.wav").write_bytes(b"wav")
    (root / "units" / "a.toml").write_text(A + '[sounds]\n"weapons/x" = "sounds/s.wav"\n', encoding="utf-8")
    project.load(str(root))
    _change(root, B)
    (art / "s.wav").unlink()
    with pytest.raises((BuildFailed, RecipeError)):
        history.History(str(root)).undo()
    assert _unit(root) == B
    assert history.History(str(root)).listing()["steps"][0]["here"] is True


def test_restore_is_a_new_step_one_undo_returns(root):
    _change(root, B, "to B")
    _change(root, C, "to C")
    h = history.History(str(root))
    first = h.listing()["steps"][-1]["id"]
    assert h.restore(first) == {"restored": history.FIRST}
    assert _unit(root) == A
    h = history.History(str(root))
    assert [s["label"] for s in h.listing()["steps"]][:2] == [f"Back to: {history.FIRST}", "to C"]
    h.undo()
    assert _unit(root) == C


def test_snapshot_survives_pruning_and_restores(root, monkeypatch):
    monkeypatch.setattr(history, "KEEP", 3)
    h = history.History(str(root))
    assert h.take_snapshot(" start ") == {"name": "start"}
    with pytest.raises(RecipeError, match="already"):
        h.take_snapshot("start")
    for i in range(6):
        _change(root, B + f"# {i}\n", f"step {i}")
    h = history.History(str(root))
    assert len(h.data["steps"]) == 3
    assert h.listing()["snapshots"][0]["same"] is False
    assert h.restore_snapshot("start") == {"restored": "start"}
    assert _unit(root) == A
    assert history.History(str(root)).listing()["snapshots"][0]["same"] is True


def test_snapshot_name_rules_and_delete(root):
    h = history.History(str(root))
    for bad in ("", "   ", "x" * 61):
        with pytest.raises(RecipeError, match="name"):
            h.take_snapshot(bad)
    h.take_snapshot("one")
    _change(root, B)
    h = history.History(str(root))
    h.delete_snapshot("one")
    assert h.listing()["snapshots"] == []
    with pytest.raises(RecipeError, match="no snapshot"):
        h.delete_snapshot("one")


def test_step_diff_and_snapshot_diff(root):
    h = history.History(str(root))
    h.take_snapshot("start")
    _change(root, B, "to B")
    h = history.History(str(root))
    d = h.step_diff(h.listing()["steps"][0]["id"])
    assert [x["file"] for x in d] == ["units/a.toml"]
    assert d[0]["state"] == "changed"
    assert '-name = "A"' in d[0]["lines"] and '+name = "B"' in d[0]["lines"]
    d = h.snapshot_diff("start")
    assert '-name = "B"' in d[0]["lines"] and '+name = "A"' in d[0]["lines"]


def test_listing_names_changed_files(root):
    _change(root, B, "to B")
    rows = history.History(str(root)).listing()["steps"]
    assert rows[0]["files"] == ["units/a.toml"] and rows[1]["files"] == []


def test_lock_and_art_stay_out(root):
    (root / "mod.lock").write_text("before\n", encoding="utf-8")
    (root / "icon.png").write_bytes(b"png1")
    _change(root, B)
    (root / "mod.lock").write_text("after\n", encoding="utf-8")
    (root / "icon.png").write_bytes(b"png2")
    h = history.History(str(root))
    assert h.listing()["outside"] is False                  # neither counts as a change
    h.undo()
    assert (root / "mod.lock").read_text(encoding="utf-8") == "after\n"
    assert (root / "icon.png").read_bytes() == b"png2"


def test_damaged_index_starts_again(root):
    _change(root, B)
    h = history.History(str(root))
    with open(os.path.join(h.dir, history.INDEX), "w", encoding="utf-8") as f:
        f.write("{not json")
    h = history.History(str(root))
    assert h.listing()["steps"] == []
    assert h.before() is True
    assert h.listing()["steps"][0]["label"] == history.FIRST


def test_project_load_does_not_see_the_history_folder(root):
    _change(root, B)
    assert [r.key for r in project.load(str(root)).recipes] == ["h_a_mp"]
