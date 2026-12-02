"""Build: soldier anims from [unit.<squad>.soldier.anims] (spec docs\\superpowers\\specs\\
2026-10-21-coh2-soldier-animations-design.md, Build steps 1-5). Real game files. The glTF's scene extras (the
soldier_anims map and the rig) are written for real; its animations reader (anim_gltf.from_gltf_b) is replaced with
prepared anims, except in the refusal tests, which run it on small real glTFs."""
import base64
import json
import math
import ntpath
import os
import struct

import pytest

from coh2mod import _deps, abp, anim_gltf, build, paths, project, rga, soldier_anims  # noqa: F401
from coh2mod.errors import BuildFailed, RecipeError
from coh2mod.parts import art, guns, stats
from coh2mod.parts import soldier_anims as part
from coh2mod.tests.test_soldier_anims import _bone_chans, _qmul, _reencode
import relic_chunky as rc

CONSCRIPT_ABP = r"art\armies\soviet\soldiers\conscript\conscript_newrifle.abp"
CONSCRIPT_RGM = r"art\armies\soviet\soldiers\conscript\conscript.rgm"
STOCK_ANIMATOR = r"armies\soviet\soldiers\conscript\conscript_newrifle"
RIFLE_NEW = "art\\armies\\Common\\weapons\\rifle_new\\rifle_new"           # as motion_files spells it
BASEMOTION = "art\\armies\\Common\\base\\basemotion\\basemotion"
MG42 = "art\\armies\\german\\weapons\\mg42_light\\mg42_light"
RIFLE = "art\\armies\\Common\\weapons\\rifle\\rifle"           # German tree only: the conscript does not reach it
IDLE = "ready\\stand\\stop\\calm_idles\\stand_idle_01"          # rifle_new, unique on the conscript (Task 1 pick)
IDLE2 = "ready\\stand\\stop\\calm_idles\\stand_idle_02"         # rifle_new, unique on the conscript (Task 1 pick)
DUP = "aim\\crouch\\stop\\pivot\\left_135\\01"                   # in basemotion, rifle_new and mg42_light
NEW_NOTE = "new names play only once a blueprint or event names them"
SIZE = "+18 MB per edited file in the player zip"
OWN_MODEL = 'model = { copy = "armies/soviet/soldiers/conscript/conscript_newrifle", name = "my_cons_art" }'
GUN = '''
[gun.my_mg]
copy = "mg42_light"
unit = "my_cons"
'''


def unit(key="my_cons", soldier="my_cons_soldier_mp", scope="unit", model=""):
    return f'''
[unit.{key}]
copy = "conscript_squad_mp"

[unit.{key}.soldier]
key = "{soldier}"
{model}

[unit.{key}.soldier.anims]
file = "art/{key}/{key}_anims.gltf"
scope = "{scope}"
'''


# ---- stock data (read once) ------------------------------------------------------------------------------------
_CACHE = {}


def stock(fs, group, file):
    k = (group, file.lower())
    if k not in _CACHE:
        _CACHE[k] = rga.read(rc.ChunkyFile.parse(fs.read_group(group, file + ".rga")))
    return _CACHE[k]


def anim(fs, group, file, name):
    return next(a for a in stock(fs, group, file) if a.name == name)


def rig_for(fs, files, rgm=CONSCRIPT_RGM, animator=CONSCRIPT_ABP):
    k = ("rig", rgm.lower()) + tuple(f.lower() for f in files)
    if k not in _CACHE:
        read = lambda rel: fs.read_group("common", rel) if fs.has("common", rel) else None     # noqa: E731
        _CACHE[k] = soldier_anims.rig(soldier_anims.rig_sources(fs, read, rgm, animator, files))
    return _CACHE[k]


def pick(fs, bones, file, in_low=True):
    """The first anim of file with a rig bone channel of 2+ keys (and in art_low when in_low, else not in it)."""
    low = {a.name for a in stock(fs, "art_low", file)}
    return next(a for a in stock(fs, "art_high", file)
                if (a.name in low) == in_low and any(len(c.times) > 1 for c in _bone_chans(bones, a)))


def edit(bones, a, name=None, keep=1, deg=30.0):
    """(anim named name or a.name: its first rig bone channel of 2+ keys turned deg at the last key, plus `keep`
    other rig bone channels exported unchanged (None: all of them); the edited channel's name)."""
    bc = _bone_chans(bones, a)
    ed = next(c for c in bc if len(c.times) > 1)
    h = math.radians(deg) / 2
    quats = [list(q) for q in ed.rotations()]
    quats[-1] = list(_qmul(quats[-1], (0.0, math.sin(h), 0.0, math.cos(h))))
    ch = rga.bone_channel(ed.name, ed.times, quats, ed.positions() if ed.type != 3 else None)
    others = [c for c in bc if c is not ed]
    kept = [_reencode(bones, a, c) for c in (others if keep is None else others[:keep])]
    return rga.Anim(name or a.name, a.length, [ch] + kept), ed.name


def unchanged_export(bones, a, name=None):
    return rga.Anim(name or a.name, a.length, [_reencode(bones, a, c) for c in _bone_chans(bones, a)])


# ---- project + build -------------------------------------------------------------------------------------------
def write_gltf(root, key, mapping, rig, extra=None, rig_files=None):
    p = os.path.join(root, "art", key, f"{key}_anims.gltf")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    coh2 = {"soldier_anims": mapping, "rig": rig}
    if rig_files is not None:
        coh2["rig_files"] = rig_files
    g = {"asset": {"version": "2.0"}, "scene": 0, "nodes": [], "buffers": [], "animations": [],
         "scenes": [{"nodes": [], "extras": {"coh2": coh2}}]}
    g.update(extra or {})
    with open(p, "w", encoding="utf-8", newline="") as f:
        json.dump(g, f)
    return p


def run(make_project, make_ctx, monkeypatch, recipe, gltfs, fake=True, rig_files=None):
    """gltfs: {unit key: (bones, [(file, anim as exported, anim name or None for anim.name)])} -> ctx."""
    root = make_project(recipe)
    store = {}
    for key, (bones, items) in gltfs.items():
        mapping, anims = {}, []
        for file, a, real in items:
            mapping[a.name] = {"file": file, "anim": real or a.name, "bones": [c.name[5:] for c in a.channels]}
            anims.append(a)
        p = write_gltf(root, key, mapping, soldier_anims.rig_extras(bones), rig_files=rig_files)
        store[os.path.normcase(os.path.normpath(p))] = anims
    if fake:
        def from_gltf_b(bones, path, listed):
            return [a for a in store[os.path.normcase(os.path.normpath(path))] if a.name in listed]
        monkeypatch.setattr(anim_gltf, "from_gltf_b", from_gltf_b)
    proj, ctx = make_ctx(root)
    for r in proj.recipes:
        try:
            stats.apply(r, ctx)
            art.apply(r, ctx)
        except RecipeError as e:
            ctx.errors.append(e)
    guns.apply_all(proj, ctx)
    part.apply_all(proj, ctx)
    return ctx


def data(ctx, group, rel):
    hit = [v for k, v in ctx.data[group].items() if k.lower() == rel.lower()]
    assert len(hit) == 1, (group, rel, [k for k in ctx.data[group] if ntpath.basename(rel).lower() in k.lower()])
    return hit[0]


def built(ctx, group, rel):
    return rga.read(rc.ChunkyFile.parse(data(ctx, group, rel + ".rga")))


def sig(a):
    return a.name, a.length, a.info, rga.dump_chrc(a.channels)


def soldier_root(ctx, key="my_cons_soldier_mp"):
    return ctx.rgd(next(r for r in ctx.project.recipes if r.key == key)).root


def animator(ctx, key="my_cons_soldier_mp"):
    return str(paths.resolve(soldier_root(ctx, key), guns.ANIMATOR).value)


def reached(ctx, fs, top, depth=0):
    """Model paths reached from top through .abp lists (this build's copies first)."""
    text = ctx.data["common"].get(top) or fs.read_group("common", top)
    out = []
    for e in abp.entries(text):
        p = abp.resolve(top, e)
        if p.lower().endswith(".abp"):
            if depth < 4 and (p in ctx.data["common"] or fs.has("common", p)):
                out += reached(ctx, fs, p, depth + 1)
        else:
            out.append(p.lower())
    return out


def check_edit(fs, ctx, group, rel, stock_file, name, chan):
    """In the built rel: anim name differs from stock only in channel chan; every other anim byte-equal."""
    st = {a.name: a for a in stock(fs, group, stock_file)}
    got = built(ctx, group, rel)
    assert [a.name for a in got] == [a.name for a in stock(fs, group, stock_file)]
    for a in got:
        s = st[a.name]
        if a.name != name:
            assert sig(a) == sig(s), a.name
            continue
        assert (a.name, a.length, a.info) == (s.name, s.length, s.info)
        assert [c.name for c in a.channels] == [c.name for c in s.channels]
        for c, sc in zip(a.channels, s.channels):
            if c.name == chan:
                assert rga.dump_chrc([c]) != rga.dump_chrc([sc])
            else:
                assert rga.dump_chrc([c]) == rga.dump_chrc([sc]), c.name


# ---- tests -----------------------------------------------------------------------------------------------------
def test_unit_scope_copies_and_chain(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [RIFLE_NEW, BASEMOTION])
    a1, ch1 = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE))
    bm = pick(fs, bones, BASEMOTION)
    a2, ch2 = edit(bones, bm)
    ctx = run(make_project, make_ctx, monkeypatch, unit(model=OWN_MODEL),
              {"my_cons": (bones, [(RIFLE_NEW, a1, None), (BASEMOTION, a2, None)])})
    assert not ctx.errors, ctx.errors
    rn = "art\\armies\\Common\\weapons\\my_cons_art_rifle_new\\my_cons_art_rifle_new"
    bmc = "art\\armies\\Common\\base\\my_cons_art_basemotion\\my_cons_art_basemotion"
    # own copy: every stock file of the stem but textures, the .rgo as-is
    for grp in ("common", "art_high", "art_low"):
        for rel, _ in fs.names(grp, ntpath.dirname(RIFLE_NEW)).items():
            name = ntpath.basename(rel)
            if name.lower().startswith("rifle_new") and not name.lower().endswith(".rgt"):
                dst = rn + name[len("rifle_new"):]
                got = data(ctx, grp, dst)
                if not name.lower().endswith(".rga"):
                    assert got == fs.read_group(grp, rel), dst
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, rn, RIFLE_NEW, IDLE, ch1)
        check_edit(fs, ctx, grp, bmc, BASEMOTION, bm.name, ch2)
    # own .abp chain: the art copy's .abp is reused, one own motion tree copy names both own copies
    assert animator(ctx).lower() == r"armies\soviet\soldiers\my_cons_art\my_cons_art"
    trees = [k for k in ctx.data["common"] if k.lower().endswith("newmotiontree.abp")]
    assert [t.lower() for t in trees] == [r"art\armies\common\my_cons_art_newmotiontree.abp"]
    got = reached(ctx, fs, "art\\" + animator(ctx) + ".abp")
    assert rn.lower() in got and bmc.lower() in got
    assert RIFLE_NEW.lower() not in got and BASEMOTION.lower() not in got
    # stock rels untouched
    for grp, d in ctx.data.items():
        for k in d:
            assert ntpath.dirname(k).lower() not in (ntpath.dirname(RIFLE_NEW).lower(),
                                                     ntpath.dirname(BASEMOTION).lower()), k
            assert ntpath.basename(k).lower() not in ("newmotiontree.abp", "conscript_newrifle.abp"), k
    lines = [x for x in ctx.report if x.startswith("soldier anims")]
    assert "soldier anims my_cons: rifle_new 1 edited, 0 new (own copy my_cons_art_rifle_new); " + SIZE in lines
    assert any(x.startswith("soldier anims my_cons: basemotion 1 edited, 0 new (own copy my_cons_art_basemotion)")
               and x.endswith(SIZE) for x in lines), lines


def test_anims_without_own_model(make_project, make_ctx, monkeypatch, fs):
    """Stock soldier look: the rig comes from the stock soldier .rgm; prefix = the soldier key; own chain from the
    stock soldier .abp."""
    bones = rig_for(fs, [RIFLE_NEW])
    a1, ch1 = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE))
    ctx = run(make_project, make_ctx, monkeypatch, unit(), {"my_cons": (bones, [(RIFLE_NEW, a1, None)])})
    assert not ctx.errors, ctx.errors
    rn = "art\\armies\\Common\\weapons\\my_cons_soldier_mp_rifle_new\\my_cons_soldier_mp_rifle_new"
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, rn, RIFLE_NEW, IDLE, ch1)
    assert animator(ctx).lower() == r"armies\soviet\soldiers\conscript\my_cons_soldier_mp_conscript_newrifle"
    got = reached(ctx, fs, "art\\" + animator(ctx) + ".abp")
    assert rn.lower() in got and RIFLE_NEW.lower() not in got
    assert ("soldier anims my_cons: rifle_new 1 edited, 0 new (own copy my_cons_soldier_mp_rifle_new); " + SIZE
            in ctx.report)


def test_all_scope_writes_stock_rels(make_project, make_ctx, monkeypatch, fs, game, tmp_path):
    bones = rig_for(fs, [RIFLE_NEW])
    a1, ch1 = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE))
    ctx = run(make_project, make_ctx, monkeypatch, unit(scope="all"), {"my_cons": (bones, [(RIFLE_NEW, a1, None)])})
    assert not ctx.errors, ctx.errors
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, RIFLE_NEW, RIFLE_NEW, IDLE, ch1)
    assert animator(ctx) == STOCK_ANIMATOR
    assert not [k for k in ctx.data["common"] if k.lower().endswith(".abp")]
    assert "soldier anims my_cons: rifle_new 1 edited, 0 new (replaces the stock file for every soldier)" in ctx.report
    # wired into build.build (after guns)
    res = build.build(ctx.project.dir, game, out_root=str(tmp_path / "mods"), check_game=False)
    assert "soldier anims my_cons: rifle_new 1 edited, 0 new (replaces the stock file for every soldier)" in res.report


def test_untouched_is_byte_equal(make_project, make_ctx, monkeypatch, fs):
    """Exported-but-unchanged channels, anims and files keep their stock bytes; helper/IK channels (not in the rig)
    stay; a file whose picks are all unchanged is not copied."""
    bones = rig_for(fs, [RIFLE_NEW, BASEMOTION])
    idle = anim(fs, "art_high", RIFLE_NEW, IDLE)
    a1, ch1 = edit(bones, idle, keep=None)
    same = unchanged_export(bones, anim(fs, "art_high", RIFLE_NEW, IDLE2))
    bm = unchanged_export(bones, pick(fs, bones, BASEMOTION))
    ctx = run(make_project, make_ctx, monkeypatch, unit(),
              {"my_cons": (bones, [(RIFLE_NEW, a1, None), (RIFLE_NEW, same, None), (BASEMOTION, bm, None)])})
    assert not ctx.errors, ctx.errors
    rn = "art\\armies\\Common\\weapons\\my_cons_soldier_mp_rifle_new\\my_cons_soldier_mp_rifle_new"
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, rn, RIFLE_NEW, IDLE, ch1)
    assert len(_bone_chans(bones, idle)) < len(idle.channels)          # it has channels the rig lacks
    assert not [k for g in ctx.data.values() for k in g if "basemotion" in k.lower()]
    assert "soldier anims my_cons: rifle_new 1 edited, 0 new (own copy my_cons_soldier_mp_rifle_new); " + SIZE \
        in ctx.report
    assert "soldier anims my_cons: basemotion unchanged (stock kept)" in ctx.report


def test_new_anim_appended_and_count_fixed(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [RIFLE_NEW])
    wave = unchanged_export(bones, anim(fs, "art_high", RIFLE_NEW, IDLE), name="custom\\wave")
    ctx = run(make_project, make_ctx, monkeypatch, unit(), {"my_cons": (bones, [(RIFLE_NEW, wave, None)])})
    assert not ctx.errors, ctx.errors
    rn = "art\\armies\\Common\\weapons\\my_cons_soldier_mp_rifle_new\\my_cons_soldier_mp_rifle_new"
    hi = built(ctx, "art_high", rn)
    st = stock(fs, "art_high", RIFLE_NEW)
    assert len(hi) == len(st) + 1 and hi[-1].name == "custom\\wave"
    assert [sig(a) for a in hi[:-1]] == [sig(a) for a in st]
    assert rga.dump_chrc(hi[-1].channels) == rga.dump_chrc(wave.channels)
    cf = rc.ChunkyFile.parse(data(ctx, "art_high", rn + ".rga"))
    info = next(c for c in rga._modl(cf).children if c.tag == b"INFO")
    assert struct.unpack_from("<I", info.data, 20)[0] == len(hi)
    assert data(ctx, "art_low", rn + ".rga") == fs.read_group("art_low", RIFLE_NEW + ".rga")
    (line,) = [x for x in ctx.report if x.startswith("soldier anims")]
    assert line.startswith("soldier anims my_cons: rifle_new 0 edited, 1 new (own copy my_cons_soldier_mp_rifle_new); "
                           + NEW_NOTE)
    assert 'art_low has no "custom\\wave": not added there' in line and SIZE in line


def test_low_lacks_anim(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [RIFLE_NEW])
    a = pick(fs, bones, RIFLE_NEW, in_low=False)
    e, ch = edit(bones, a)
    ctx = run(make_project, make_ctx, monkeypatch, unit(), {"my_cons": (bones, [(RIFLE_NEW, e, None)])})
    assert not ctx.errors, ctx.errors
    rn = "art\\armies\\Common\\weapons\\my_cons_soldier_mp_rifle_new\\my_cons_soldier_mp_rifle_new"
    check_edit(fs, ctx, "art_high", rn, RIFLE_NEW, a.name, ch)
    assert data(ctx, "art_low", rn + ".rga") == fs.read_group("art_low", RIFLE_NEW + ".rga")
    (line,) = [x for x in ctx.report if x.startswith("soldier anims")]
    assert "rifle_new 1 edited, 0 new" in line and f'art_low has no "{a.name}": not added there' in line


def test_gun_copy_and_edit_share_one_copy(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [MG42])
    a = pick(fs, bones, MG42)
    e, ch = edit(bones, a)
    ctx = run(make_project, make_ctx, monkeypatch, unit() + GUN, {"my_cons": (bones, [(MG42, e, None)])})
    assert not ctx.errors, ctx.errors
    gun = r"art\armies\german\weapons\my_mg\my_mg"
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, gun, MG42, a.name, ch)
    assert not [k for g in ctx.data.values() for k in g if "my_cons_soldier_mp_mg42" in k.lower()]
    got = reached(ctx, fs, "art\\" + animator(ctx) + ".abp")
    assert gun.lower() in got and MG42.lower() not in got
    (line,) = [x for x in ctx.report if x.startswith("soldier anims")]
    assert line.startswith("soldier anims my_cons: mg42_light 1 edited, 0 new (own copy my_mg)")


def test_all_then_unit_same_file(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [RIFLE_NEW])
    a1, ch1 = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE))
    a2, ch2 = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE2))
    recipe = unit("my_a", "my_a_soldier_mp", "all") + unit("my_b", "my_b_soldier_mp", "unit")
    ctx = run(make_project, make_ctx, monkeypatch, recipe,
              {"my_a": (bones, [(RIFLE_NEW, a1, None)]), "my_b": (bones, [(RIFLE_NEW, a2, None)])})
    assert not ctx.errors, ctx.errors
    allv = {a.name: a for a in built(ctx, "art_high", RIFLE_NEW)}
    own = {a.name: a for a in built(ctx, "art_high", "art\\armies\\Common\\weapons\\my_b_soldier_mp_rifle_new\\"
                                    "my_b_soldier_mp_rifle_new")}
    st = {a.name: a for a in stock(fs, "art_high", RIFLE_NEW)}
    assert sig(allv[IDLE]) != sig(st[IDLE]) and sig(allv[IDLE2]) == sig(st[IDLE2])
    assert sig(own[IDLE]) == sig(allv[IDLE]) and sig(own[IDLE2]) != sig(st[IDLE2])
    assert animator(ctx, "my_a_soldier_mp") == STOCK_ANIMATOR
    assert animator(ctx, "my_b_soldier_mp").lower().endswith("my_b_soldier_mp_conscript_newrifle")


def test_two_all_on_one_file_error(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [RIFLE_NEW])
    a1, _ = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE))
    a2, _ = edit(bones, anim(fs, "art_high", RIFLE_NEW, IDLE2))
    recipe = unit("my_a", "my_a_soldier_mp", "all") + unit("my_b", "my_b_soldier_mp", "all")
    ctx = run(make_project, make_ctx, monkeypatch, recipe,
              {"my_a": (bones, [(RIFLE_NEW, a1, None)]), "my_b": (bones, [(RIFLE_NEW, a2, None)])})
    assert any(e.msg.startswith("rifle_new is edited for every soldier by both my_a and my_b") for e in ctx.errors), \
        ctx.errors


def test_all_edit_lands_in_gun_copy(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [MG42])
    a = pick(fs, bones, MG42)
    e, ch = edit(bones, a)
    ctx = run(make_project, make_ctx, monkeypatch, unit(scope="all") + GUN, {"my_cons": (bones, [(MG42, e, None)])})
    assert not ctx.errors, ctx.errors
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, MG42, MG42, a.name, ch)
        check_edit(fs, ctx, grp, r"art\armies\german\weapons\my_mg\my_mg", MG42, a.name, ch)
        assert [sig(x) for x in built(ctx, grp, MG42)] == \
            [sig(x) for x in built(ctx, grp, r"art\armies\german\weapons\my_mg\my_mg")]


def test_duplicate_name_note(make_project, make_ctx, monkeypatch, fs):
    bones = rig_for(fs, [RIFLE_NEW])
    e, _ = edit(bones, anim(fs, "art_high", RIFLE_NEW, DUP))
    ctx = run(make_project, make_ctx, monkeypatch, unit(), {"my_cons": (bones, [(RIFLE_NEW, e, None)])})
    assert not ctx.errors, ctx.errors
    (line,) = [x for x in ctx.report if x.startswith("soldier anims")]
    assert f'"{DUP}" is also in basemotion, mg42_light on this unit (only the copy in the file of the gun the soldier holds plays)' in line


# ---- refusals --------------------------------------------------------------------------------------------------
def _accessor_gltf(bone, values, path):
    """glTF parts: one node for bone and one animation whose `path` channel has one key (time 0) of values."""
    raw = struct.pack("<f", 0.0) + struct.pack(f"<{len(values)}f", *values)
    typ = {3: "VEC3", 4: "VEC4"}[len(values)]
    return {"nodes": [{"name": bone, "extras": {"coh2": {"bone": bone}}}],
            "buffers": [{"uri": "data:application/octet-stream;base64," + base64.b64encode(raw).decode(),
                         "byteLength": len(raw)}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 4},
                            {"buffer": 0, "byteOffset": 4, "byteLength": len(raw) - 4}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 1, "type": "SCALAR"},
                          {"bufferView": 1, "componentType": 5126, "count": 1, "type": typ}],
            "animations": [{"name": IDLE, "samplers": [{"input": 0, "output": 1, "interpolation": "LINEAR"}],
                            "channels": [{"sampler": 0, "target": {"node": 0, "path": path}}]}]}


def _refused(make_project, make_ctx, recipe, mapping, rig, extra=None):
    root = make_project(recipe)
    write_gltf(root, "my_cons", mapping, rig, extra)
    proj, ctx = make_ctx(root)
    for r in proj.recipes:
        stats.apply(r, ctx)
        art.apply(r, ctx)
    guns.apply_all(proj, ctx)
    part.apply_all(proj, ctx)
    assert len(ctx.errors) == 1, ctx.errors
    e = ctx.errors[0]
    assert isinstance(e, RecipeError) and e.file.endswith("units.toml")
    return e.msg


def test_refusals(make_project, make_ctx, fs):
    bones = rig_for(fs, [RIFLE_NEW])
    rig = soldier_anims.rig_extras(bones)
    one = {"file": RIFLE_NEW, "anim": IDLE, "bones": ["metarig_pelvis"]}
    # a scale key that is not 1
    msg = _refused(make_project, make_ctx, unit(), {IDLE: one}, rig,
                   _accessor_gltf("metarig_pelvis", [2.0, 2.0, 2.0], "scale"))
    assert "scale" in msg and IDLE in msg
    # a bone the rig lacks
    msg = _refused(make_project, make_ctx, unit(), {IDLE: dict(one, bones=["nope_bone"])}, rig,
                   _accessor_gltf("nope_bone", [0.0, 0.0, 0.0, 1.0], "rotation"))
    assert "'nope_bone' is not a bone" in msg
    # a file this soldier does not reach
    msg = _refused(make_project, make_ctx, unit(), {IDLE: dict(one, file=RIFLE)}, rig)
    assert msg == f"{RIFLE}: this soldier does not reach that animation file"
    # the same (file, anim) twice
    msg = _refused(make_project, make_ctx, unit(), {IDLE: one, "other": dict(one, file=RIFLE_NEW.lower())}, rig)
    assert msg == f'"{IDLE}" from {RIFLE_NEW} is exported twice'
    # rig changed (one rotation entry off by 0.01)
    bad = json.loads(json.dumps(rig))
    bad[3]["rotation"][0] += 0.01
    msg = _refused(make_project, make_ctx, unit(), {IDLE: one}, bad)
    assert msg.startswith("the animation rig changed since import (soldier model or gear changed): "
                          "import the animations again")
    # gear changed: a rig made without the file's bones
    msg = _refused(make_project, make_ctx, unit(), {IDLE: one}, soldier_anims.rig_extras(rig_for(fs, [BASEMOTION])))
    assert msg.startswith("the animation rig changed since import")
    # anims outside a soldier (on the squad, on a vehicle)
    for recipe in ('[unit.my_cons]\ncopy = "conscript_squad_mp"\n\n[unit.my_cons.anims]\nfile = "a.gltf"\n',
                   '[unit.my_t]\ncopy = "t_34_76_squad_mp"\n\n[unit.my_t.vehicle]\nkey = "my_t_mp"\n\n'
                   '[unit.my_t.vehicle.anims]\nfile = "a.gltf"\n'):
        root = make_project(recipe, files={"a.gltf": b"{}"})
        with pytest.raises(BuildFailed) as e:
            project.load(root)
        assert [x.msg for x in e.value.errors] == ["anims belongs in [unit.<squad>.soldier.anims]"], e.value.errors


def test_recipe_anims_table(make_project):
    root = make_project(unit(), files={"art/my_cons/my_cons_anims.gltf": b"{}"})
    sold = next(r for r in project.load(root).recipes if r.key == "my_cons_soldier_mp")
    assert sold.anims == {"file": os.path.normpath(os.path.join(root, "art/my_cons/my_cons_anims.gltf")),
                          "scope": "unit"}
    root = make_project(unit().replace('scope = "unit"\n', ""), files={"art/my_cons/my_cons_anims.gltf": b"{}"})
    assert next(r for r in project.load(root).recipes if r.key == "my_cons_soldier_mp").anims["scope"] == "unit"
    root = make_project(unit(scope="every"), files={"art/my_cons/my_cons_anims.gltf": b"{}"})
    with pytest.raises(BuildFailed) as e:
        project.load(root)
    assert any('scope must be "unit" or "all"' in x.msg for x in e.value.errors)


# ---- fix round 1: rig_files; [...model] copies of a soldier with its own .rga -----------------------------------
PARA = r"art\armies\aef\soldiers\paratrooper\paratrooper"          # one of the 5 soldiers with an own .rga
PARA_RGM = PARA + ".rgm"
PARA_ABP = PARA + ".abp"
PARA_COPY = r"art\armies\aef\soldiers\my_para\my_para"


def para_unit(scope):
    return f'''
[unit.my_para]
copy = "paratrooper_squad_mp"

[unit.my_para.soldier]
key = "my_para_soldier_mp"
model = {{ copy = "armies/aef/soldiers/paratrooper/paratrooper", name = "my_para" }}

[unit.my_para.soldier.anims]
file = "art/my_para/my_para_anims.gltf"
scope = "{scope}"
'''


def test_import_writes_rig_files(make_project, fs, game, tmp_path):
    """write_import stores the files its rig was built from, in order (extras.coh2.rig_files)."""
    root = make_project(unit(model=OWN_MODEL).split("[unit.my_cons.soldier.anims]")[0])
    bm = pick(fs, rig_for(fs, [RIFLE_NEW, BASEMOTION]), BASEMOTION)
    out = str(tmp_path / "imp.gltf")
    soldier_anims.write_import(fs, game, root, "my_cons", [[RIFLE_NEW, IDLE], [BASEMOTION, bm.name]], out)
    with open(out, encoding="utf-8") as f:
        coh2 = json.load(f)["scenes"][0]["extras"]["coh2"]
    assert coh2["rig_files"] == [RIFLE_NEW, BASEMOTION]
    assert soldier_anims.rig_matches(rig_for(fs, [RIFLE_NEW, BASEMOTION]), coh2["rig"])


def test_rig_files_used_when_a_file_left_the_map(make_project, make_ctx, monkeypatch, fs):
    """The map holds only basemotion (the rifle_new pick was dropped at import); rig_files keeps rifle_new first, so
    the rig check passes. Control: without rig_files the same glTF is refused as a changed rig (rifle_new adds
    rifle_bone and finger bones, so its place in the file list changes the rig)."""
    bones = rig_for(fs, [RIFLE_NEW, BASEMOTION])
    assert [b[0] for b in bones] != [b[0] for b in rig_for(fs, [BASEMOTION])]
    bm = pick(fs, bones, BASEMOTION)
    a1, ch1 = edit(bones, bm)
    ctx = run(make_project, make_ctx, monkeypatch, unit(), {"my_cons": (bones, [(BASEMOTION, a1, None)])},
              rig_files=[RIFLE_NEW.lower(), BASEMOTION])
    assert not ctx.errors, ctx.errors
    check_edit(fs, ctx, "art_high", BASEMOTION.replace("basemotion", "my_cons_soldier_mp_basemotion"), BASEMOTION,
               bm.name, ch1)
    ctx = run(make_project, make_ctx, monkeypatch, unit(), {"my_cons": (bones, [(BASEMOTION, a1, None)])})
    assert [e.msg for e in ctx.errors] == [part.RIG_CHANGED]


def _para(fs):
    bones = rig_for(fs, [PARA], PARA_RGM, PARA_ABP)
    a = pick(fs, bones, PARA)
    e, ch = edit(bones, a)
    return bones, a, e, ch


def test_all_edit_lands_in_model_copy(make_project, make_ctx, monkeypatch, fs):
    bones, a, e, ch = _para(fs)
    ctx = run(make_project, make_ctx, monkeypatch, para_unit("all"), {"my_para": (bones, [(PARA, e, None)])})
    assert not ctx.errors, ctx.errors
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, PARA, PARA, a.name, ch)
        check_edit(fs, ctx, grp, PARA_COPY, PARA, a.name, ch)
    (line,) = [x for x in ctx.report if x.startswith("soldier anims")]
    assert line.startswith("soldier anims my_para: paratrooper 1 edited, 0 new (replaces the stock file for every "
                           "soldier)") and "also in model copy my_para" in line


def test_unit_edit_goes_into_own_model_copy(make_project, make_ctx, monkeypatch, fs):
    bones, a, e, ch = _para(fs)
    ctx = run(make_project, make_ctx, monkeypatch, para_unit("unit"), {"my_para": (bones, [(PARA, e, None)])})
    assert not ctx.errors, ctx.errors
    for grp in ("art_high", "art_low"):
        check_edit(fs, ctx, grp, PARA_COPY, PARA, a.name, ch)
        assert _key_of(ctx, grp, PARA + ".rga") is None
    (line,) = [x for x in ctx.report if x.startswith("soldier anims")]
    assert line.startswith("soldier anims my_para: paratrooper 1 edited, 0 new (own copy my_para)")


def _key_of(ctx, group, rel):
    return next((k for k in ctx.data[group] if k.lower() == rel.lower()), None)
