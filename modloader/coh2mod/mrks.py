"""MRKS v1 markers in a gun .rgm (layout read exactly on 150/150 art_high guns, spec 2 B):
u32 n; marker = str name, str parent bone, 12 x f32, u32 k, k x (str key, u32 type, value);
value = str when type is 11, else 4 bytes. The 12 floats: see LAYOUT (decided by probes\\probe_mrks.py, spec 10)."""
import re
import struct
from dataclasses import dataclass, replace

import numpy as np

from . import _deps  # noqa: F401

U32 = struct.Struct("<I")
F12 = struct.Struct("<12f")


@dataclass(frozen=True)
class Marker:
    name: str
    parent: str
    floats: tuple
    raw: bytes      # the 48 stored bytes: written back as they were when the marker did not move
    tail: bytes     # u32 k + k properties, verbatim


def _str(d, p):
    n = U32.unpack_from(d, p)[0]
    if p + 4 + n > len(d):
        raise ValueError(f"MRKS string at {p} runs past the end")
    return d[p + 4:p + 4 + n].decode("latin-1"), p + 4 + n


def _pstr(s):
    b = s.encode("latin-1")
    return U32.pack(len(b)) + b


def parse(d):
    try:
        n = U32.unpack_from(d, 0)[0]
        p, out = 4, []
        for _ in range(n):
            name, p = _str(d, p)
            parent, p = _str(d, p)
            raw = bytes(d[p:p + 48])
            p += 48
            t0 = p
            k = U32.unpack_from(d, p)[0]
            p += 4
            for _ in range(k):
                _, p = _str(d, p)
                t = U32.unpack_from(d, p)[0]
                p += 4
                p = _str(d, p)[1] if t == 11 else p + 4
            out.append(Marker(name, parent, F12.unpack(raw), raw, bytes(d[t0:p])))
    except struct.error as e:
        raise ValueError(f"MRKS too short: {e}") from None
    if p != len(d):
        raise ValueError(f"MRKS read {p} of {len(d)} bytes")
    return out


def dump(markers):
    out = bytearray(U32.pack(len(markers)))
    for m in markers:
        out += _pstr(m.name) + _pstr(m.parent) + m.raw + m.tail
    return bytes(out)


def chunk(cf):
    return next((c for c in cf.walk() if c.tag == b"MRKS"), None)


def bones(cf):
    """{bone name: 4x4 world matrix, row-vector form (rows 0-2 axes, row 3 position)} from FOLD SKEL, built the
    same way as rgm_to_gltf.skeleton_world (world = local x parent). Empty when the .rgm has no skeleton."""
    import rgm_mesh
    if not any(c.tag == b"SKEL" for c in cf.walk()):
        return {}
    out, world = {}, []
    for name, parent, f in rgm_mesh.skeleton(cf):
        loc = np.eye(4)
        loc[:3, :3] = np.array(f[0:9]).reshape(3, 3)
        loc[3, :3] = f[9:12]
        w = loc if parent < 0 else loc @ world[parent]
        world.append(w)
        out[name] = w
    return out


_MUA_NAME = re.compile(r'^\s*name\s*=\s*"([^"]*)"')
_MUA_T = re.compile(r"^\s*transform_m(\d)(\d)\s*=\s*(-?[0-9.]+)")


def parse_mua(text):
    """.mua text: Markers = { MarkerNNN = { name = "...", transform_m00 = ..., ... } } -> name -> 12 values
    in the order m00 m01 m02 m10 m11 m12 m20 m21 m22 m30 m31 m32."""
    out, cur, vals = {}, None, {}
    for line in text.splitlines():
        if m := _MUA_NAME.match(line):
            cur = m.group(1)
        elif m := _MUA_T.match(line):
            vals[(int(m.group(1)), int(m.group(2)))] = float(m.group(3))
            if len(vals) == 12:
                if cur is None:
                    raise ValueError("a .mua marker has transforms before its name")
                out[cur] = [vals[(r, c)] for r in range(4) for c in range(3)]
                cur, vals = None, {}
    return out


def _mua_matrix(v):
    """.mua 12 values (rows 0-2 axes, row 3 translation, row vectors) -> 4x4 column-vector matrix."""
    M = np.eye(4)
    M[:3, :3] = np.array(v[:9]).reshape(3, 3).T
    M[:3, 3] = v[9:12]
    return M


# Candidate layouts of the 12 MRKS floats. Each: decode(floats, W) -> 4x4 model-space matrix (column vectors),
# encode(M, W) -> 12 floats; W = the parent bone's world matrix from bones() (row-vector form), identity when the
# parent is not a bone. probes\probe_mrks.py tests every rule against the .mua of each gun.
def _rows(f, W):
    return _mua_matrix(f)


def _rows_enc(M, W):
    return tuple(M[:3, :3].T.ravel()) + tuple(M[:3, 3])


def _cols(f, W):
    M = np.eye(4)
    M[:3, :] = np.array(f).reshape(3, 4)
    return M


def _cols_enc(M, W):
    return tuple(M[:3, :].ravel())


def _bone(dec):
    def d(f, W):
        M = dec(f, W)
        M[:3, 3] += W[3, :3]
        return M
    return d


def _bone_enc(enc):
    def e(M, W):
        M = M.copy()
        M[:3, 3] -= W[3, :3]
        return enc(M, W)
    return e


def _row_form(f):
    L = np.eye(4)
    L[:3, :3] = np.array(f[:9]).reshape(3, 3)
    L[3, :3] = f[9:12]
    return L


def _rows_world(f, W):
    """Bone-local rows times the bone's whole world matrix (row vectors: model = local x W), like SKEL bones."""
    return (_row_form(f) @ W).T


def _rows_world_enc(M, W):
    L = np.asarray(M, float).T @ np.linalg.inv(W)
    return tuple(L[:3, :3].ravel()) + tuple(L[3, :3])


RULES = {"rows_model": (_rows, _rows_enc), "cols_model": (_cols, _cols_enc),
         "rows_bone": (_bone(_rows), _bone_enc(_rows_enc)), "cols_bone": (_bone(_cols), _bone_enc(_cols_enc)),
         # added after the first probe run: every bone-parented marker missed the 4 rules above (spec 10)
         "rows_bone_world": (_rows_world, _rows_world_enc)}
# proven by probes\probe_mrks.py 2026-10-08: 148/148 clean markers (54 guns) and 551/551 other markers fit within
# 1e-4 of the .mua; the four position-only rules miss every rotated bone (best: rows_bone 51/148). See spec 10.
LAYOUT = "rows_bone_world"


def _rule():
    if LAYOUT is None:
        raise RuntimeError("MRKS float layout not decided (plan Task 1)")
    return RULES[LAYOUT]


def _w(m, bone_world):
    return np.asarray(bone_world.get(m.parent, np.eye(4)), float)


def to_matrix(m, bone_world):
    """Marker -> 4x4 model-space matrix (game space, column vectors); bone_world = bones(cf)."""
    return _rule()[0](m.floats, _w(m, bone_world))


def with_matrix(m, M, bone_world):
    f = tuple(float(x) for x in _rule()[1](np.asarray(M, float), _w(m, bone_world)))
    return replace(m, floats=F12.unpack(F12.pack(*f)), raw=F12.pack(*f))
