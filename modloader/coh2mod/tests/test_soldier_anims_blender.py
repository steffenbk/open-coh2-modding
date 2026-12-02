"""Add-on soldier animations: list, import, export (spec docs\\superpowers\\specs\\
2026-10-21-coh2-soldier-animations-design.md, Design > Add-on + Recipe). The round trip runs background Blender
(COH2_BLENDER_TESTS=1) and then builds the project for real; the recipe writer test is plain."""
import json
import math
import ntpath
import os
import tomllib

import numpy as np

from coh2mod import _deps, rga  # noqa: F401
from coh2mod.tests.test_addon_blender import SCRIPTS, addons_copy, engine_env
import relic_chunky as rc

RIFLE_NEW = "art\\armies\\Common\\weapons\\rifle_new\\rifle_new"
BASEMOTION = "art\\armies\\Common\\base\\basemotion\\basemotion"
IDLE = "ready\\stand\\stop\\calm_idles\\stand_idle_01"
IDLE2 = "ready\\stand\\stop\\calm_idles\\stand_idle_02"
BONE = "metarig_rarmupper1"


def _deg(q0, q1):
    d = abs(float(np.dot(np.asarray(q0) / np.linalg.norm(q0), np.asarray(q1) / np.linalg.norm(q1))))
    return math.degrees(2 * math.acos(min(1.0, d)))


def _stock(fs, group, file):
    return rga.read(rc.ChunkyFile.parse(fs.read_group(group, file + ".rga")))


def _built(ctx, group, stem):
    hit = [v for k, v in ctx.data[group].items() if ntpath.basename(k).lower() == stem.lower() + ".rga"]
    assert len(hit) == 1, (group, stem, [k for k in ctx.data[group] if k.lower().endswith(".rga")])
    return rga.read(rc.ChunkyFile.parse(hit[0]))


def _sig(a):
    return a.name, a.length, a.info, rga.dump_chrc(a.channels)


def _build(proj_dir, make_ctx):
    from coh2mod.errors import RecipeError
    from coh2mod.parts import art, guns, stats
    from coh2mod.parts import soldier_anims as part
    proj, ctx = make_ctx(proj_dir)
    for r in proj.recipes:
        try:
            stats.apply(r, ctx)
            art.apply(r, ctx)
        except RecipeError as e:
            ctx.errors.append(e)
    guns.apply_all(proj, ctx)
    part.apply_all(proj, ctx)
    return ctx


def test_soldier_anim_round_trip(run_blender, game, fs, make_ctx, tmp_path):
    projects, note = tmp_path / "projects", tmp_path / "note.json"
    projects.mkdir()
    run_blender(os.path.join(SCRIPTS, "soldier_anims.py"), [addons_copy(tmp_path), game, projects, note],
                tmp_path, engine_env(), timeout=1800)
    info = json.loads(note.read_text(encoding="utf-8"))
    third = info["third"]
    proj = projects / "animtest"
    art_dir = proj / "art" / "my_conscript"

    # the anims glTF: skeleton + actions only, the map in import order (the list's order: basemotion is reached
    # first) then the new action, rig copied
    g = json.loads((art_dir / "my_conscript_anims.gltf").read_text(encoding="utf-8"))
    x = g["scenes"][0]["extras"]["coh2"]
    m = x["soldier_anims"]
    assert list(m) == [third, IDLE, IDLE2, "custom\\wave"], list(m)
    assert {k: (v["file"], v["anim"]) for k, v in m.items()} == {
        IDLE: (RIFLE_NEW, IDLE), IDLE2: (RIFLE_NEW, IDLE2), third: (BASEMOTION, third),
        "custom\\wave": (RIFLE_NEW, "custom\\wave")}
    assert BONE in m[IDLE]["bones"] and all(v["bones"] for v in m.values())
    assert x["rig_files"] == [BASEMOTION, RIFLE_NEW] and isinstance(x["rig"], list) and x["rig"]
    assert {a["name"] for a in g["animations"]} == set(m)
    assert not any("mesh" in n for n in g["nodes"]) and not g.get("meshes")
    assert not set(info["other"]) & {a["name"] for a in g["animations"]}

    # the mesh glTF carries none of the rig's actions
    mg = json.loads((art_dir / "my_conscript.gltf").read_text(encoding="utf-8"))
    listed = mg["scenes"][0]["extras"]["coh2"].get("anims") or {}
    rig_names = set(m) | set(info["other"])
    assert not set(listed) & rig_names and not {a["name"] for a in mg.get("animations", [])} & rig_names

    # the recipe table
    text = (proj / "units" / "my_conscript.toml").read_text(encoding="utf-8")
    t = tomllib.loads(text)["unit"]["my_conscript_mp"]["soldier"]["anims"]
    assert t == {"file": "art/my_conscript/my_conscript_anims.gltf", "scope": "unit"}

    # build: IDLE differs from stock only in BONE's channel (+30 deg at the last key), custom\wave appended,
    # every other channel and anim byte-equal; basemotion unchanged
    ctx = _build(str(proj), make_ctx)
    assert not ctx.errors, ctx.errors
    (line,) = [r for r in ctx.report if r.startswith("soldier anims") and "rifle_new" in r]
    assert "rifle_new 1 edited, 1 new (own copy " in line, line
    copy = line.split("(own copy ")[1].split(")")[0]
    assert "soldier anims my_conscript_mp: basemotion unchanged (stock kept)" in ctx.report, ctx.report
    for grp in ("art_high", "art_low"):
        st, got = _stock(fs, grp, RIFLE_NEW), _built(ctx, grp, copy)
        names = [a.name for a in st] + (["custom\\wave"] if grp == "art_high" else [])
        assert [a.name for a in got] == names
        for a, s in zip(got, st):
            if a.name != IDLE:
                assert _sig(a) == _sig(s), (grp, a.name)
                continue
            assert (a.name, a.length, a.info) == (s.name, s.length, s.info)
            assert [c.name for c in a.channels] == [c.name for c in s.channels]
            for c, sc in zip(a.channels, s.channels):
                if c.name.lower() == "bone:" + BONE:
                    assert abs(_deg(c.rotations()[-1], sc.rotations()[-1]) - 30.0) < 0.1, (grp, c.name)
                else:
                    assert rga.dump_chrc([c]) == rga.dump_chrc([sc]), (grp, c.name)
    wave = _built(ctx, "art_high", copy)[-1]
    assert wave.name == "custom\\wave" and wave.channels

    # fix round 1: the Bezier keys went out unsampled as CUBICSPLINE; the built channel matches Blender's evaluated
    # pose (its force-sampled export of the same action) within 0.1 deg at keys and between them
    fresh = info["fresh"]
    node = next(i for i, n in enumerate(g["nodes"]) if n.get("name") == fresh)
    (wa,) = [a for a in g["animations"] if a["name"] == "custom\\wave"]
    (smp,) = [wa["samplers"][c["sampler"]] for c in wa["channels"]
              if c["target"]["node"] == node and c["target"]["path"] == "rotation"]
    assert smp["interpolation"] == "CUBICSPLINE", smp
    assert fresh in m["custom\\wave"]["bones"]
    from coh2mod import anim_gltf, model_gltf
    by = {e["name"]: k for k, e in enumerate(x["rig"])}
    bones = [(e["name"], by[e["parent"]] if e["parent"] else -1, np.array(e["rotation"], float).reshape(3, 3),
              np.array(e["position"], float)) for e in x["rig"]]
    secs, quats, _ = anim_gltf.tracks_b(bones, wave)[fresh]
    ref = model_gltf.Gltf(info["ref"])
    rn = next(i for i, n in enumerate(ref.g["nodes"]) if n.get("name") == fresh)
    (ra,) = ref.g["animations"]
    (rs,) = [ra["samplers"][c["sampler"]] for c in ra["channels"]
             if c["target"]["node"] == rn and c["target"]["path"] == "rotation"]
    rt, rq = ref.accessor(rs["input"])[:, 0].astype(float), ref.accessor(rs["output"]).astype(float)
    worst = []
    for f in (0, 3, 5, 10, 14, 17, 20):
        t = f / info["fps"]
        k = int(np.argmin(np.abs(rt - t)))
        assert abs(rt[k] - t) < 1e-4, (f, rt[:5])
        worst.append(_deg(anim_gltf._sample(secs, quats, t, True), rq[k]))
    assert max(worst) < 0.1, worst
    assert max(_deg(rq[0], rq[k]) for k in range(len(rq))) > 30       # the bone really moves


def test_recipe_anims_table_written_and_kept(tmp_path):
    """import-art --anims: the add-on's table gets file; scope only when missing; hand lines and comments stay."""
    from coh2mod import recipe_edit
    p = tmp_path / "u.toml"
    u = {"key": "my_c_mp", "kind": "soldier", "copy": "conscript_squad_mp", "name": "C", "entity_key": "my_c_mp_soldier",
         "model_copy": "armies/x/y", "model_name": "my_c", "mesh": "art/my_c/my_c.gltf", "textures": {},
         "anims": "art/my_c/my_c_anims.gltf"}
    recipe_edit.write_unit(str(p), u)
    t = tomllib.loads(p.read_text(encoding="utf-8"))["unit"]["my_c_mp"]["soldier"]["anims"]
    assert t == {"file": "art/my_c/my_c_anims.gltf", "scope": "unit"}
    text = p.read_text(encoding="utf-8").replace('scope = "unit"', 'scope = "all"   # mine') + "# tail note\n"
    p.write_text(text, encoding="utf-8")
    recipe_edit.write_unit(str(p), dict(u, anims="art/my_c/other.gltf"))
    new = p.read_text(encoding="utf-8")
    assert 'scope = "all"   # mine' in new and "# tail note" in new
    assert tomllib.loads(new)["unit"]["my_c_mp"]["soldier"]["anims"] == {"file": "art/my_c/other.gltf",
                                                                         "scope": "all"}
    recipe_edit.write_unit(str(p), {k: v for k, v in u.items() if k != "anims"})     # no anims: table untouched
    assert tomllib.loads(p.read_text(encoding="utf-8"))["unit"]["my_c_mp"]["soldier"]["anims"]["scope"] == "all"
