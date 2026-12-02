"""Deferred minors of the soldier animations plan (ledger 2026-10-21-coh2-soldier-anims), fixed 2026-10-22."""
import pytest

from coh2mod import _deps, anim_gltf, soldier_anims  # noqa: F401
from coh2mod.errors import RecipeError
from coh2mod.tests.test_build_soldier_anims import IDLE, OWN_MODEL, RIFLE_NEW, unit


def test_import_with_every_pick_dropped_writes_nothing(make_project, fs, game, tmp_path, monkeypatch):
    """Task 3 minor: all picks dropped gave a glTF with "animations": [] (invalid glTF) and exit 0."""
    root = make_project(unit(model=OWN_MODEL).split("[unit.my_cons.soldier.anims]")[0])
    monkeypatch.setattr(anim_gltf, "tracks_b", lambda bones, a: {})
    out = tmp_path / "imp.gltf"
    with pytest.raises(RecipeError, match="none of the picked animations moves a bone"):
        soldier_anims.write_import(fs, game, root, "my_cons", [[RIFLE_NEW, IDLE]], str(out))
    assert not out.exists() and not (tmp_path / "imp.bin").exists()


def test_odd_stock_file_is_a_build_error_not_a_crash(monkeypatch):
    """Task 4 minor: only RecipeError was caught; a ValueError/KeyError from an odd stock file crashed the build."""
    import types
    from coh2mod.parts import soldier_anims as part
    u = types.SimpleNamespace(key="my_cons", scope="unit", edits={"art\\x\\basemotion": []},
                              err=lambda msg: RecipeError(msg, "units/u.toml", 3))
    monkeypatch.setattr(part, "_read", lambda s, ctx: u)

    def odd(ctx, u, file, picks):
        raise KeyError("FOLD")
    monkeypatch.setattr(part, "_unit", odd)
    proj = types.SimpleNamespace(recipes=[types.SimpleNamespace(parent=object(), anims=True, key="my_cons_soldier")])
    ctx = types.SimpleNamespace(made={"my_cons_soldier"}, errors=[])
    part.apply_all(proj, ctx)
    assert [(e.msg, e.line) for e in ctx.errors] == [
        ("basemotion: the game file could not be read for editing (KeyError 'FOLD')", 3)]


def test_fit_length_with_a_zero_stock_length():
    """Task 2 minor: a stock anim of length 0 divided by zero."""
    assert anim_gltf.fit_length(0.0, 0.02, []) == (0.02, 1.0)
    assert anim_gltf.fit_length(0.0, 0.0, []) == (0.0, 1.0)
