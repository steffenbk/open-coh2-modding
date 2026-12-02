"""glTF STEP / CUBICSPLINE samplers (Blender Constant / Bezier keys with force sampling off) read back to .rga keys
(anim_gltf.from_gltf_b, task 5 fix round 1). A tiny hand-made glTF: bone 'arm' under 'root', both at identity, so
glTF space equals .rga space except the X mirror (rotations about X and moves along Y are unchanged by it)."""
import json
import math

import numpy as np
import pytest

from coh2mod import anim_gltf, model_gltf

BONES = [("root", -1, np.eye(3), np.zeros(3)), ("arm", 0, np.eye(3), np.array([0.0, 1.0, 0.0]))]


def _qx(deg):
    h = math.radians(deg) / 2
    return [math.sin(h), 0.0, 0.0, math.cos(h)]


def _gltf(tmp_path, rot_interp="STEP"):
    """arm: rotation keys at 0/1/2 s (0, 90, 45 deg about X), rot_interp; translation CUBICSPLINE keys at 0 and 2 s:
    y 1 -> 2, out-tangent of key 0 = 3 (per second), in-tangent of key 1 = 0."""
    w = model_gltf._Writer()
    rt = w.add(np.array([[0.0], [1.0], [2.0]], np.float32), model_gltf.FLOAT, "SCALAR", minmax=True)
    rv = w.add(np.array([_qx(0), _qx(90), _qx(45)], np.float32), model_gltf.FLOAT, "VEC4")
    tt = w.add(np.array([[0.0], [2.0]], np.float32), model_gltf.FLOAT, "SCALAR", minmax=True)
    tv = w.add(np.array([[0, 9, 0], [0, 1, 0], [0, 3, 0],      # key 0: in-tangent (ignored), value, out-tangent
                         [0, 0, 0], [0, 2, 0], [0, 9, 0]],     # key 1: in-tangent, value, out-tangent (ignored)
                        np.float32), model_gltf.FLOAT, "VEC3")
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": "root", "children": [1]}, {"name": "arm", "translation": [0, 1, 0]}],
         "animations": [{"name": "wave",
                         "samplers": [{"input": rt, "output": rv, "interpolation": rot_interp},
                                      {"input": tt, "output": tv, "interpolation": "CUBICSPLINE"}],
                         "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}},
                                      {"sampler": 1, "target": {"node": 1, "path": "translation"}}]}],
         "accessors": w.accessors, "bufferViews": w.views,
         "buffers": [{"uri": "t.bin", "byteLength": len(w.buf)}]}
    (tmp_path / "t.bin").write_bytes(bytes(w.buf))
    p = tmp_path / "t.gltf"
    p.write_text(json.dumps(g), encoding="utf-8")
    return str(p)


def _keys(tmp_path):
    (a,) = anim_gltf.from_gltf_b(BONES, _gltf(tmp_path), {"wave": ["arm"]})
    (c,) = a.channels
    return a.length, [t * a.length for t in c.times], c.rotations(), c.positions()


def _angle_x(q):
    q = np.asarray(q, float)
    assert abs(q[1]) < 1e-5 and abs(q[2]) < 1e-5
    return math.degrees(2 * math.atan2(q[0], q[3]))


def _at(secs, t):
    k = int(np.argmin([abs(s - t) for s in secs]))
    assert abs(secs[k] - t) < 1e-5, f"no key at {t}"
    return k


def _hermite_y(t):
    s = t / 2.0                                    # key interval d = 2 s scales the tangents
    return (2 * s**3 - 3 * s**2 + 1) * 1 + (s**3 - 2 * s**2 + s) * 2 * 3 + (-2 * s**3 + 3 * s**2) * 2


def test_cubicspline_is_resampled_at_30_fps_on_the_hermite_curve(tmp_path):
    length, secs, _, pos = _keys(tmp_path)
    assert length == pytest.approx(2.0)
    for k in range(61):                            # every 1/30 s from the first to the last key
        _at(secs, k / 30)
    assert _hermite_y(1.0) == pytest.approx(2.25) and _hermite_y(0.5) == pytest.approx(2.0)  # hand-worked
    for t in (0.0, 0.5, 1.0, 1.5, 2.0, 7 / 30):    # at the keys and between them
        assert pos[_at(secs, t)][1] == pytest.approx(_hermite_y(t), abs=1e-5)
        assert pos[_at(secs, t)][0] == pytest.approx(0.0, abs=1e-6)


def test_step_holds_each_value_until_the_next_key(tmp_path):
    _, secs, rots, _ = _keys(tmp_path)
    for t, deg in ((0.0, 0), (0.5, 0), (1.0 - anim_gltf.STEP_HOLD, 0), (1.0, 90), (1.5, 90),
                   (2.0 - anim_gltf.STEP_HOLD, 90), (2.0, 45)):
        assert _angle_x(rots[_at(secs, t)]) == pytest.approx(deg, abs=1e-3), t
    assert all(b > a for a, b in zip(secs, secs[1:]))


def test_linear_channels_keep_their_own_key_times(tmp_path):
    (a,) = anim_gltf.from_gltf_b(BONES, _gltf(tmp_path, "LINEAR"), {"wave": ["arm"]})
    secs = [t * a.length for t in a.channels[0].times]
    assert _angle_x(a.channels[0].rotations()[_at(secs, 0.5)]) == pytest.approx(45, abs=1e-3)   # nlerp midpoint
    assert len(secs) == 61                         # the cubic translation's 30 fps grid, no STEP hold keys


def test_unknown_interpolation_names_the_animation_and_the_bone(tmp_path):
    with pytest.raises(ValueError) as e:
        anim_gltf.from_gltf_b(BONES, _gltf(tmp_path, "SMOOTH"), {"wave": ["arm"]})
    assert "wave" in str(e.value) and "'arm'" in str(e.value) and "SMOOTH" in str(e.value)
