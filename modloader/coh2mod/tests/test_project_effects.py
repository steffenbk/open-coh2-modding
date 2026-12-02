"""v5 recipe [effect.*] (spec 3)."""
import pytest

from coh2mod import project
from coh2mod.errors import BuildFailed

OK = '''
[effect.my_fx]
copy = "fx_weapons/muzzles/rifle_mosin_nagant_muzzle"

[effect.my_fx.textures]
mosin_nagant_muzzle = "effects/my_fx/mosin_nagant_muzzle.png"
'''


def _errors(make_project, text, files=None):
    with pytest.raises(BuildFailed) as e:
        project.load(make_project(text, files=files))
    return " | ".join(map(str, e.value.errors))


def test_effect_parsed(make_project):
    d = make_project(OK, files={"effects/my_fx/mosin_nagant_muzzle.png": b"x"})
    (e,) = project.load(d).effects
    assert e.key == "my_fx" and e.copy == r"fx_weapons\muzzles\rifle_mosin_nagant_muzzle"
    assert e.textures["mosin_nagant_muzzle"].endswith(r"effects\my_fx\mosin_nagant_muzzle.png")
    assert e.line_of("copy") == e.line + 1


@pytest.mark.parametrize("text,msg", [
    ('[effect.My-fx]\ncopy = "a/b"\n', "lower-case letters, digits and _ only"),
    ('[effect.x]\ntextures = {}\n', 'needs copy = "<stock effect'),
    ('[effect.x]\ncopy = "a/b.bfx"\n', "no extension"),
    ('[effect.x]\ncopy = "a/b"\nsize = 2\n', "unknown field 'size'"),
    ('[effect.x]\ncopy = "a/b"\n[effect.x.textures]\nt = "effects/x/t.png"\n', "file not found"),
    ('[effect.x]\ncopy = "a/b"\n[effect.x.textures]\nt = "../t.png"\n', "inside the project"),
])
def test_effect_errors(make_project, text, msg):
    assert msg in _errors(make_project, text)


def test_effect_twice(make_project, tmp_path):
    text = '[effect.x]\ncopy = "a/b"\n'
    d = make_project(text)
    (tmp_path / "proj" / "units" / "b.toml").write_text(text, encoding="utf-8")
    with pytest.raises(BuildFailed) as e:
        project.load(d)
    (err,) = e.value.errors                  # str(BuildFailed) is "N error(s)": check the error itself
    assert "effect 'x' is made twice" in str(err)
