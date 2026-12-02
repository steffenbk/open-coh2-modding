""".rga anims -> glTF animations on the model glTF's bones (spec 2026-10-09-coh2-rga-animations-design.md, step 2).

A bone key is the bone's local transform; its quat's column-vector matrix is M^T (M = BONE f[0:9] rows)
(build\\anim\\probe_rga_bind_convention.md). open_model's bone nodes carry only a translation, so each key is
rewritten against that rest: rotation B_parent * mir(R_key) * B_bone^T, translation B_parent * mir(p_key), with B the
mirrored bind world rotation. Then world * IBM is the game's skinning mirrored (test_anim_gltf).
"""
import json
import os

import numpy as np

from . import _deps  # noqa: F401
from . import model_gltf, rga
import rgm_mesh

S = np.diag([-1.0, 1.0, 1.0])
SAME_DEG, SAME_POS = 0.1, 1e-4   # an exported anim this close to the stock one keeps its stock bytes (spec step 3)
BIND_POS = 1e-5                  # positions this close to the bind local position: rotation-only channel (type 3)
MIN_LENGTH = 1 / 30              # a one-key anim still lasts one game frame
KEEP_LENGTH = 0.05               # an edited anim ending this close to the stock length keeps the stock length


def bind(cf):
    """[(name, parent, local rotation (column form, 3x3), local position)] from FOLD SKEL."""
    return [(n, p, np.array(f[0:9]).reshape(3, 3).T, np.array(f[9:12])) for n, p, f in rgm_mesh.skeleton(cf)]


def _quat(R):
    """Quat (x, y, z, w) of a column-form rotation matrix."""
    t = R[0, 0] + R[1, 1] + R[2, 2]
    if t > 0:
        s = np.sqrt(t + 1) * 2
        q = [(R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s, s / 4]
    else:
        i = int(np.argmax([R[0, 0], R[1, 1], R[2, 2]]))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(1 + R[i, i] - R[j, j] - R[k, k]) * 2
        q = [0.0] * 4
        q[i], q[j], q[k], q[3] = s / 4, (R[j, i] + R[i, j]) / s, (R[k, i] + R[i, k]) / s, (R[k, j] - R[j, k]) / s
    q = np.array(q)
    return q / np.linalg.norm(q)


def _qmat(q):
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _mirrored_world(bones):
    """Mirrored (X) bind world rotation per bone."""
    B = []
    for _, parent, R, _ in bones:
        Rw = R if parent < 0 else S @ B[parent] @ S @ R
        B.append(S @ Rw @ S)
    return B


def _bone_index(bones, channel):
    """Index of the model bone a channel animates (types 3/4/5 on 'bone:<name>'), else None."""
    if not channel.name.lower().startswith("bone:") or channel.type not in (3, 4, 5):
        return None
    return {n.lower(): k for k, (n, _, _, _) in enumerate(bones)}.get(channel.name[5:].lower())


def tracks(cf, anim):
    """{bone name (as in the .rgm): (seconds, [quat xyzw], [translation])} in glTF space. Channels that are not
    'bone:<a bone of this model>' with a rotation (types 3/4/5) are skipped."""
    return tracks_b(bind(cf), anim)


def tracks_b(bones, anim):
    """tracks() against a bones list [(name, parent, R, p)] (bind() shape, e.g. a soldier anim rig)."""
    B = _mirrored_world(bones)
    out = {}
    for c in anim.channels:
        k = _bone_index(bones, c)
        if k is None:
            continue
        name, parent, _, p_bind = bones[k]
        Bp = B[parent] if parent >= 0 else np.eye(3)
        pos = c.positions() if c.type != 3 else [p_bind] * len(c.times)
        quats, trans, prev = [], [], None
        for q, p in zip(c.rotations(), pos):
            g = _quat(Bp @ S @ _qmat(q) @ S @ B[k].T)
            if prev is not None and g @ prev < 0:
                g = -g
            prev = g
            quats.append(g.tolist())
            trans.append((Bp @ (S @ np.asarray(p, float))).tolist())
        out[name] = ([t * anim.length for t in c.times], quats, trans)
    return out


def write(cf, rel, anims, out_path):
    """Skeleton-only glTF (open_model's bone nodes and skin) with one glTF animation per anim."""
    skel = model_gltf.model_skeleton(cf)
    if not skel:
        raise ValueError(f"{rel} has no skeleton")
    w = model_gltf._Writer()
    flip = model_gltf.FLIP
    nodes = [{"name": "coh2_armature", "children": []}]
    for name, parent, wp in skel:
        local = (wp - skel[parent][2]) if parent >= 0 else wp
        nodes.append({"name": name, "translation": (local * flip).tolist(), "children": [],
                      "extras": {"coh2": {"bone": name}}})
    for k, (_, parent, _) in enumerate(skel):
        (nodes[parent + 1] if parent >= 0 else nodes[0])["children"].append(k + 1)
    ibm = np.zeros((len(skel), 4, 4), np.float32)
    for k, (_, _, wp) in enumerate(skel):
        m = np.eye(4)
        m[:3, 3] = -(wp * flip)
        ibm[k] = m.T
    node_of = {name: k + 1 for k, (name, _, _) in enumerate(skel)}
    animations, skipped = [], 0
    for a in anims:
        tr = tracks(cf, a)
        skipped += len(a.channels) - len(tr)
        samplers, channels = [], []
        for name, (secs, quats, trans) in tr.items():
            t = w.add(np.array(secs, np.float32).reshape(-1, 1), model_gltf.FLOAT, "SCALAR", minmax=True)
            for path, vals, typ in (("rotation", quats, "VEC4"), ("translation", trans, "VEC3")):
                samplers.append({"input": t, "output": w.add(np.array(vals, np.float32), model_gltf.FLOAT, typ),
                                 "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": node_of[name], "path": path}})
        if channels:
            animations.append({"name": a.name, "samplers": samplers, "channels": channels})
    g = {"asset": {"version": "2.0", "generator": "coh2mod anim_gltf"}, "scene": 0,
         "scenes": [{"nodes": [0], "extras": {"coh2": {"anims_for": rel}}}], "nodes": nodes,
         "skins": [{"joints": list(range(1, len(skel) + 1)), "skeleton": 1,
                    "inverseBindMatrices": w.add(ibm.reshape(-1, 16), model_gltf.FLOAT, "MAT4")}],
         "animations": animations, "accessors": w.accessors, "bufferViews": w.views}
    binname = os.path.splitext(os.path.basename(out_path))[0] + ".bin"
    with open(os.path.join(os.path.dirname(os.path.abspath(out_path)), binname), "wb") as f:
        f.write(w.buf)
    g["buffers"] = [{"uri": binname, "byteLength": len(w.buf)}]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(g, f)
    return {"anims": len(animations), "skipped_channels": skipped, "bones": len(skel)}


# ---- glTF animations (Blender actions) back to .rga keys (spec step 3) ---------------------------------------
def _sample(times, vals, t, rot):
    """Linear (rotations: nlerp, sign-continuous) value at t, clamped at both ends."""
    times = np.asarray(times, float)
    vals = np.asarray(vals, float)
    if t <= times[0]:
        return vals[0]
    if t >= times[-1]:
        return vals[-1]
    i = int(np.searchsorted(times, t))
    f = (t - times[i - 1]) / (times[i] - times[i - 1])
    a, b = vals[i - 1], vals[i]
    if rot and a @ b < 0:
        b = -b
    v = a * (1 - f) + b * f
    return v / np.linalg.norm(v) if rot else v


INTERPS = ("LINEAR", "STEP", "CUBICSPLINE")
RESAMPLE_FPS = 30                # a CUBICSPLINE channel is resampled at the game's frame rate (plus every key)
STEP_HOLD = 1e-3                 # a STEP channel gets an extra key this many seconds before each next key
TIME_EPS = 1e-5                  # resampled key times closer than this (seconds) are one key


def _eval(times, vals, interp, t, rot):
    """A glTF sampler's value at t, clamped at both ends. LINEAR: _sample. STEP: the last key at or before t.
    CUBICSPLINE: vals holds (in-tangent, value, out-tangent) per key; the cubic Hermite spline of the glTF 2.0 spec
    (appendix C), tangents scaled by the key interval, rotations normalised."""
    if interp == "LINEAR":
        return _sample(times, vals, t, rot)
    times = np.asarray(times, float)
    vals = np.asarray(vals, float)
    if interp == "STEP":
        i = max(0, int(np.searchsorted(times, t, side="right")) - 1)
        v = vals[i]
        return v / np.linalg.norm(v) if rot else v
    a_in, v, b_out = vals[0::3], vals[1::3], vals[2::3]
    if t <= times[0]:
        p = v[0]
    elif t >= times[-1]:
        p = v[-1]
    else:
        i = int(np.searchsorted(times, t))
        d = times[i] - times[i - 1]
        s = (t - times[i - 1]) / d
        s2, s3 = s * s, s * s * s
        p = ((2 * s3 - 3 * s2 + 1) * v[i - 1] + (s3 - 2 * s2 + s) * d * b_out[i - 1]
             + (-2 * s3 + 3 * s2) * v[i] + (s3 - s2) * d * a_in[i])
    return p / np.linalg.norm(p) if rot else p


def _cubic_times(secs):
    """Every key time plus RESAMPLE_FPS samples between the first and the last key."""
    t0, t1 = float(secs[0]), float(secs[-1])
    n = int(np.floor((t1 - t0) * RESAMPLE_FPS + 1e-9))
    return {float(t) for t in secs} | {t0 + k / RESAMPLE_FPS for k in range(1, n + 1) if t0 + k / RESAMPLE_FPS < t1}


def _channel(bones, B, k, secs, quats, trans, length):
    name, parent, _, p_bind = bones[k]
    Bp = B[parent] if parent >= 0 else np.eye(3)
    qs, ps = [], []
    for g, t in zip(quats, trans):
        qs.append(_quat(S @ Bp.T @ _qmat(g) @ B[k] @ S).tolist())
        ps.append((S @ Bp.T @ np.asarray(t, float)).tolist())
    still = all(np.max(np.abs(np.asarray(p) - p_bind)) < BIND_POS for p in ps)
    times = [min(1.0, max(0.0, s / length)) for s in secs]
    return rga.bone_channel("bone:" + name, times, qs, None if still else ps)


def tracks_to_channel(cf, bone, secs, quats, trans, length):
    """The inverse of one tracks() entry: glTF-space keys of a model bone -> an .rga channel."""
    bones = bind(cf)
    k = {n.lower(): i for i, (n, _, _, _) in enumerate(bones)}[bone.lower()]
    return _channel(bones, _mirrored_world(bones), k, secs, quats, trans, length)


def from_gltf(cf, path):
    """[rga.Anim] from a glTF's animations named in scene extras coh2.anims ({anim: [bone names]}), with only the
    listed bones' channels. Raises ValueError (one plain sentence) for scale keys or a bone the model lacks."""
    g = model_gltf.Gltf(path).g
    listed = (g["scenes"][g.get("scene", 0)].get("extras", {}).get("coh2") or {}).get("anims") or {}
    return from_gltf_b(bind(cf), path, listed)


def from_gltf_b(bones, path, listed):
    """from_gltf() against a bones list, for the animations in listed ({glTF anim name: [bone names]})."""
    gl = model_gltf.Gltf(path)
    g = gl.g
    B = _mirrored_world(bones)
    index = {n.lower(): k for k, (n, _, _, _) in enumerate(bones)}
    node_of = {}
    for i, n in enumerate(g["nodes"]):
        node_of.setdefault(n.get("name"), i)
    out = []
    for an in g.get("animations", []):
        if an.get("name") not in listed:
            continue
        name = an["name"]
        want = {}
        for b in listed[name]:
            i = node_of.get(b)
            bone = (g["nodes"][i].get("extras", {}).get("coh2", {}).get("bone") or b) if i is not None else b
            if i is None or bone.lower() not in index:
                raise ValueError(f"animation {name}: '{b}' is not a bone of this model")
            want[i] = index[bone.lower()]
        per = {}
        for ch in an["channels"]:
            i, kind = ch["target"].get("node"), ch["target"]["path"]
            if i not in want:
                continue
            s = an["samplers"][ch["sampler"]]
            secs, vals = gl.accessor(s["input"])[:, 0].astype(float), gl.accessor(s["output"]).astype(float)
            interp = s.get("interpolation", "LINEAR")
            bname = g["nodes"][i].get("name")
            if interp not in INTERPS:
                raise ValueError(f"animation {name}: bone '{bname}' uses interpolation '{interp}'; "
                                 f"use Linear, Constant or Bezier keys")
            if len(vals) != len(secs) * (3 if interp == "CUBICSPLINE" else 1) or not len(secs):
                raise ValueError(f"animation {name}: bone '{bname}' has {len(vals)} values for {len(secs)} "
                                 f"{interp} keys (a broken glTF)")
            if kind == "scale":
                keyed = vals[1::3] if interp == "CUBICSPLINE" else vals
                if np.max(np.abs(keyed - 1.0)) > 1e-4:
                    raise ValueError(f"animation {name}: bone '{bname}' has scale keys; "
                                     f"CoH2 bones do not scale (set its scale back to 1)")
                continue
            per.setdefault(i, {})[kind] = (secs, vals, interp)
        if not per:
            continue
        length = max(MIN_LENGTH, max(float(s[-1]) for d in per.values() for s, _, _ in d.values()))
        chans = []
        for i in sorted(per, key=lambda i: want[i]):
            d = per[i]
            ts = set()
            for s, _, interp in d.values():
                ts |= {float(t) for t in s}
                if interp == "CUBICSPLINE":
                    ts |= _cubic_times(s)
                elif interp == "STEP":        # .rga keys are linear: hold each value until just before the next
                    ts |= {float(b) - STEP_HOLD for a, b in zip(s[:-1], s[1:]) if b - a > 2 * STEP_HOLD}
            secs = sorted(ts)
            if any(x != "LINEAR" for _, _, x in d.values()):
                secs = [t for k, t in enumerate(secs)   # a 30 fps sample a float off a key time is that key
                        if k == 0 or t - secs[k - 1] > TIME_EPS]
            rest_t = g["nodes"][i].get("translation", [0.0, 0.0, 0.0])
            quats = [_eval(*d["rotation"], t, True) if "rotation" in d else [0.0, 0.0, 0.0, 1.0] for t in secs]
            trans = [_eval(*d["translation"], t, False) if "translation" in d else rest_t for t in secs]
            chans.append(_channel(bones, B, want[i], secs, quats, trans, length))
        out.append(rga.Anim(name, length, chans))
    return out


def _keys(bones, c, length):
    """(seconds, quats, positions) of a model bone channel; a type 3 channel keeps the bind local position."""
    k = _bone_index(bones, c)
    pos = c.positions() if c.type != 3 else [bones[k][3]] * len(c.times)
    return [t * length for t in c.times], c.rotations(), pos


def unchanged(cf, stock, new, deg=SAME_DEG, pos=SAME_POS):
    """True when new animates the same model bones as stock and every key of new (in seconds) is within deg /
    pos of stock sampled at that time."""
    return unchanged_b(bind(cf), stock, new, deg, pos)


def unchanged_b(bones, stock, new, deg=SAME_DEG, pos=SAME_POS):
    """unchanged() against a bones list."""
    s = {c.name.lower(): c for c in stock.channels if _bone_index(bones, c) is not None}
    n = {c.name.lower(): c for c in new.channels if _bone_index(bones, c) is not None}
    if set(s) != set(n):
        return False
    return all(_keys_close(bones, s[key], c, stock.length, new.length, deg, pos) for key, c in n.items())


def _keys_close(bones, stock_ch, new_ch, length_stock, length_new, deg, pos):
    """Every key of new_ch (in seconds) within deg / pos of stock_ch sampled at that time (both model bone
    channels of bones)."""
    lim = np.cos(np.radians(deg) / 2)
    st, sq, sp = _keys(bones, stock_ch, length_stock)
    for t, q, p in zip(*_keys(bones, new_ch, length_new)):
        q = np.asarray(q, float) / np.linalg.norm(q)
        if abs(float(_sample(st, sq, t, True) @ q)) < lim:
            return False
        if np.max(np.abs(_sample(st, sp, t, False) - np.asarray(p, float))) > pos:
            return False
    return True


def channel_unchanged(bones, stock_ch, new_ch, length_stock, length_new, deg=SAME_DEG, pos=SAME_POS):
    """One channel's version of unchanged(): same name (any case), and for a model bone channel of bones every key
    of new_ch within deg / pos of stock_ch sampled at that time; any other channel only when its type, weight,
    times and key bytes are equal."""
    if stock_ch.name.lower() != new_ch.name.lower():
        return False
    sb, nb = _bone_index(bones, stock_ch), _bone_index(bones, new_ch)
    if sb is None or nb is None:
        raw = lambda c: (c.type, c.weight, tuple(c.times), c.data)     # noqa: E731
        return sb is None and nb is None and raw(stock_ch) == raw(new_ch)
    return _keys_close(bones, stock_ch, new_ch, length_stock, length_new, deg, pos)


def fit_length(stock_len, new_len, channels):
    """(length, scale) for key times of channels: the stock length is kept when new_len is within KEEP_LENGTH of it
    (times scaled by new_len / stock_len, renormalised if the last key would pass 1.0), else new_len and scale 1."""
    if abs(new_len - stock_len) >= KEEP_LENGTH or stock_len <= 0:     # a 0-length stock anim has nothing to keep
        return new_len, 1.0
    scale = new_len / stock_len
    last = max((t for c in channels for t in c.times), default=0.0) * scale
    if last > 1.0:
        scale /= last
    return stock_len, scale


def _replace(cf, stock, new):
    """new's bone channels + the stock channels the export cannot carry (non-bone channels, bones the model lacks);
    the stock length is kept when new ends within KEEP_LENGTH of it."""
    bones = bind(cf)
    length, scale = fit_length(stock.length, new.length, new.channels)
    spelling = {c.name.lower(): c.name for c in stock.channels}
    chans = [rga.Channel(spelling.get(c.name.lower(), c.name), c.type, c.weight,
                         tuple(min(1.0, t * scale) for t in c.times), c.data) for c in new.channels]
    chans += [c for c in stock.channels if _bone_index(bones, c) is None]
    return rga.Anim(stock.name, length, chans, stock.info, stock.info_version)


def merge(cf, stock_anims, new_anims):
    """(anims, edited names, added names): stock order kept; an anim unchanged() keeps its stock object (bytes);
    an edited one is replaced (_replace); new names are appended in export order."""
    by = {a.name.lower(): a for a in new_anims}
    out, edited = [], []
    for s in stock_anims:
        n = by.pop(s.name.lower(), None)
        if n is None or unchanged(cf, s, n):
            out.append(s)
        else:
            out.append(_replace(cf, s, n))
            edited.append(s.name)
    added = [a for a in new_anims if a.name.lower() in by]
    return out + added, edited, [a.name for a in added]
