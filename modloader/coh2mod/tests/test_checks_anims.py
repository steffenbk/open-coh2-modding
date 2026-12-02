"""Check (Blender Check button) also reads the glTF's animations, so a scale key or a missing bone shows there and
not only at build (rga-export ledger, deferred minor 3)."""
import json

from coh2mod import _deps  # noqa: F401
from coh2mod import anim_gltf, checks
from coh2mod.tests.test_model_gltf_a2 import T34, opened


def _with_anims(path):
    g = json.loads(path.read_text())
    g["scenes"][0]["extras"]["coh2"]["anims"] = {"x": ["y"]}
    path.write_text(json.dumps(g))
    return path


def test_check_reports_an_animation_the_build_would_refuse(fs, tmp_path, monkeypatch):
    seen = []

    def bad(cf, path):
        seen.append(path)
        raise ValueError("animation x: bone 'y' has scale keys; the game cannot scale bones")
    monkeypatch.setattr(anim_gltf, "from_gltf", bad)
    path = _with_anims(opened(fs, tmp_path, T34, "t"))
    rep = checks.check(fs, str(path))
    assert seen == [str(path)]
    assert [(i.level, i.msg) for i in rep.issues if "scale keys" in i.msg] == [
        ("error", "animation x: bone 'y' has scale keys; the game cannot scale bones")]


def test_check_skips_animations_when_the_glTF_lists_none(fs, tmp_path, monkeypatch):
    monkeypatch.setattr(anim_gltf, "from_gltf", lambda cf, path: (_ for _ in ()).throw(AssertionError("called")))
    assert checks.check(fs, str(opened(fs, tmp_path, T34, "t"))).issues == []
