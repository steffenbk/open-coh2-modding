""".rga animations: read, write and pack bone keys (spec 2026-10-09-coh2-rga-animations-design.md).

Layout (all proven on the 1206 stock files, build\\anim\\rga_format_notes.md): FBIF + FOLD MODL v1 > DATA INFO v1
(28 B, u32 at 20 = ANIM count) + per animation FOLD ANIM v3 > FOLD CMPS v3 (same name) > DATA INFO v1/v2 (52 B:
f32 length + two unused boxes) + DATA CHRC v1 'Channels'. CHRC: u32 channels, u32 blob size, per channel
(u32 len, name, u32 type, u32 keys, u32 data offset, u32 time offset, f32 weight), then the blob = per channel its
key data then its key-count f32 times (0..1 of the length).
Key data per type: 0 f32, 1 position xyz, 2 16 B (raw), 3 quat xyzw, 4 quat xyzw + position xyz,
5 packed rotation + one position (Burn.exe writes it, RelicCoH2.exe reads it)."""
import math
import struct
from dataclasses import dataclass, field

from . import _deps  # noqa: F401
import relic_chunky as rc

U32 = struct.Struct("<I")
REC = struct.Struct("<4If")
MAX_KEYS = 65535                # the game keeps the key count as u16 (RelicCoH2.exe)
BOXES = (-1.0, -1.0, -1.0, 1.0, 1.0, 1.0) * 2   # 14595 stock INFO v2 hold these; the game does not use them
KEY_SIZE = {0: 4, 1: 12, 2: 16, 3: 16, 4: 28}


@dataclass
class Channel:
    name: str
    type: int
    weight: float
    times: tuple
    data: bytes                 # raw key bytes: kept so stock files write back byte-equal

    def rotations(self):
        if self.type == 5:
            return _decode5(self.data, len(self.times))
        if self.type in (3, 4):
            step = KEY_SIZE[self.type]
            return [struct.unpack_from("<4f", self.data, i * step) for i in range(len(self.times))]
        raise ValueError(f"channel {self.name} type {self.type} has no rotations")

    def positions(self):
        if self.type == 5:
            return [struct.unpack_from("<3f", self.data, 32)] * len(self.times)
        if self.type in (1, 4):
            step, at = KEY_SIZE[self.type], (16 if self.type == 4 else 0)
            return [struct.unpack_from("<3f", self.data, i * step + at) for i in range(len(self.times))]
        raise ValueError(f"channel {self.name} type {self.type} has no positions")

    def floats(self):
        if self.type != 0:
            raise ValueError(f"channel {self.name} type {self.type} has no float keys")
        return list(struct.unpack_from(f"<{len(self.times)}f", self.data, 0))


def _key_bytes(t, nk):
    return 48 + 4 * nk if t == 5 else KEY_SIZE[t] * nk


def parse_chrc(d):
    try:
        nch, size = struct.unpack_from("<2I", d, 0)
        p, recs = 8, []
        for _ in range(nch):
            nl = U32.unpack_from(d, p)[0]
            if p + 4 + nl > len(d):
                raise ValueError(f"CHRC channel name at {p} runs past the end")
            name = d[p + 4:p + 4 + nl].decode("latin-1")
            p += 4 + nl
            recs.append((name,) + REC.unpack_from(d, p))
            p += REC.size
    except struct.error as e:
        raise ValueError(f"CHRC too short: {e}") from None
    blob = d[p:]
    if len(blob) != size:
        raise ValueError(f"CHRC blob is {len(blob)} bytes, header says {size}")
    out = []
    for name, t, nk, oa, ob, w in recs:
        if t not in (0, 1, 2, 3, 4, 5) or ob - oa != _key_bytes(t, nk) or ob + 4 * nk > size:
            raise ValueError(f"CHRC channel {name}: type {t}, {nk} keys does not fit its data")
        out.append(Channel(name, t, w, struct.unpack_from(f"<{nk}f", blob, ob), bytes(blob[oa:ob])))
    return out


def dump_chrc(channels):
    head, blob = [], bytearray()
    for c in channels:
        nb = c.name.encode("latin-1")
        oa = len(blob)
        blob += c.data
        ob = len(blob)
        blob += struct.pack(f"<{len(c.times)}f", *c.times)
        head.append(U32.pack(len(nb)) + nb + REC.pack(c.type, len(c.times), oa, ob, c.weight))
    return struct.pack("<2I", len(channels), len(blob)) + b"".join(head) + bytes(blob)


@dataclass
class Anim:
    name: str
    length: float
    channels: list
    info: bytes = field(default=None)       # the 52 INFO bytes; f32 0 is replaced by length on write
    info_version: int = 2

    def __post_init__(self):
        if self.info is None:
            self.info = struct.pack("<13f", self.length, *BOXES)


def _modl(cf):
    ms = [c for c in cf.chunks if c.tag == b"MODL"]
    if len(ms) != 1:
        raise ValueError(f"expected one MODL chunk, found {len(ms)}")
    return ms[0]


def read(cf):
    out = []
    for a in (c for c in _modl(cf).children if c.tag == b"ANIM"):
        cmps = [c for c in a.children if c.tag == b"CMPS"]
        if len(cmps) != 1:
            raise ValueError(f"ANIM {a.name!r} has {len(cmps)} CMPS chunks")
        info = next((c for c in cmps[0].children if c.tag == b"INFO"), None)
        chrc = next((c for c in cmps[0].children if c.tag == b"CHRC"), None)
        if info is None or chrc is None or len(info.data) != 52:
            raise ValueError(f"ANIM {a.name!r} lacks INFO (52 B) or CHRC")
        out.append(Anim(a.name.rstrip(b"\0").decode("latin-1"), struct.unpack_from("<f", info.data)[0],
                        parse_chrc(chrc.data), bytes(info.data), info.version))
    return out


def _anim_chunk(a):
    name = a.name.encode("latin-1") + b"\0"
    info = rc.Chunk(b"DATA", b"INFO", a.info_version, b"", 1 if a.info_version == 2 else 0xFFFFFFFF, 0,
                    struct.pack("<f", a.length) + a.info[4:])
    chrc = rc.Chunk(b"DATA", b"CHRC", 1, b"Channels\0", 0xFFFFFFFF, 0, dump_chrc(a.channels))
    cmps = rc.Chunk(b"FOLD", b"CMPS", 3, name, 0, 0, children=[info, chrc])
    return rc.Chunk(b"FOLD", b"ANIM", 3, name, 0, 0, children=[cmps])


def write(cf, anims):
    """Replace the animations of cf's MODL with anims (in place) and fix the ANIM count in MODL INFO."""
    modl = _modl(cf)
    keep = [c for c in modl.children if c.tag != b"ANIM"]
    info = next((c for c in keep if c.tag == b"INFO"), None)
    if info is None or len(info.data) != 28:
        raise ValueError("MODL lacks its 28 byte INFO")
    info.data = info.data[:20] + U32.pack(len(anims)) + info.data[24:]
    modl.children = keep + [_anim_chunk(a) for a in anims]


# ---- type 5 packed rotations -------------------------------------------------------------------------------

def _decode5(d, nk):
    q = list(struct.unpack_from("<4f", d, 0))
    rng = struct.unpack_from("<4f", d, 16)
    bits = d[44:48]
    out = [tuple(q)]
    for i in range(1, nk):
        w0 = U32.unpack_from(d, 48 + 4 * i)[0]
        w, ss = w0, 0.0
        for p in range(4):
            b = bits[p]
            if b == 255:
                continue
            if b:
                m = (w & ((1 << b) - 1)) / ((1 << b) - 1) * rng[p]
                q[p] += m if w0 & (0x10000000 << p) else -m
                w >>= b
            ss += q[p] * q[p]
        for p in range(4):
            if bits[p] == 255:
                v = math.sqrt(1.0 - ss) if ss < 1.0 else 0.0
                q[p] = v if w0 & (0x10000000 << p) else -v
        out.append(tuple(q))
    return out


def encode5(quats, position):
    """Pack rotation keys like Burn.exe: deltas from the reconstructed previous key; one part is rebuilt
    from unit length (marked 255 - the game breaks without one); 28 bits shared greedily; round half up; sign of
    part p in bit 28 + p. Unlike Burn (which rebuilds the part with the smallest max delta, often a part near 0,
    where sqrt(1 - sum) adds ~0.5 deg noise - seen in stock t34 engine_red) this tries each part as the rebuilt
    one and keeps the smallest worst error; the game's sampler takes any part. Still lossy where every part
    passes near 0 (stock gunner_m36_left larmpalm: ~2 deg): bone_channel then falls back to type 4 like Burn."""
    best = None
    for k in range(4):
        d = _encode5_part(quats, position, k)
        err = max(_half_angle(a, b) for a, b in zip(quats, _decode5(d, len(quats))))
        if best is None or err < best[0]:
            best = (err, d)
    return best[1]


def _encode5_part(quats, position, k):
    n = len(quats)
    rng = [max((abs(quats[i][p] - quats[i - 1][p]) for i in range(1, n)), default=0.0) for p in range(4)]
    rng[k] = 0.0
    bits = [0, 0, 0, 0]
    if any(rng):
        for _ in range(28):
            m = max(range(4), key=lambda p: (rng[p] / (2 << bits[p]), -p))
            bits[m] += 1
    steps = [(1 << b) - 1 for b in bits]
    words, r = [0], list(quats[0])
    for i in range(1, n):
        w, shift = 0, 0
        for p in range(4):
            if p == k:
                if quats[i][p] > 0.0:
                    w |= 0x10000000 << p
                continue
            delta = quats[i][p] - r[p]
            if abs(delta) > rng[p]:
                delta = math.copysign(rng[p], delta)
            if delta > 0.0:
                w |= 0x10000000 << p
            if steps[p] and rng[p] > 0.0:
                f = math.floor(steps[p] * abs(delta) / rng[p] + 0.5)
                w |= f << shift
                r[p] += math.copysign(f * rng[p] / steps[p], delta)
            shift += bits[p]
        words.append(w)
    bits[k] = 255
    return (struct.pack("<4f", *quats[0]) + struct.pack("<4f", *rng) + struct.pack("<3f", *position)
            + bytes(bits) + struct.pack(f"<{n}I", *words))


def _half_angle(a, b):
    dot = abs(sum(x * y for x, y in zip(a, b))) / math.sqrt(sum(x * x for x in a) * sum(x * x for x in b))
    return math.acos(min(1.0, dot))


def bone_channel(name, times, quats, positions=None, tolerance_deg=0.5):
    """One bone channel, typed the way Burn.exe does: rotation only -> 3; one constant position and
    more than 4 keys and packed error inside the tolerance (max half-angle < 2x, mean < 1x, as Burn) -> 5;
    else 4. times: rising, 0..1 of the animation length."""
    n = len(times)
    if n < 1 or len(quats) != n or (positions is not None and len(positions) != n):
        raise ValueError(f"{name}: key count differs between times, rotations and positions")
    if n > MAX_KEYS:
        raise ValueError(f"{name}: {n} keys, the game stores at most {MAX_KEYS}")
    vals = [*times, *(x for q in quats for x in q), *(x for p in positions or () for x in p)]
    if not all(math.isfinite(x) for x in vals):
        raise ValueError(f"{name}: keys must be finite numbers")
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError(f"{name}: key times must be rising")
    if times[0] < 0.0 or times[-1] > 1.0:
        raise ValueError(f"{name}: key times must be 0..1 of the animation length")
    qs = []
    for q in quats:
        ln = math.sqrt(sum(x * x for x in q))
        if ln < 1e-6:
            raise ValueError(f"{name}: zero length rotation")
        q = tuple(x / ln for x in q)
        if qs and sum(x * y for x, y in zip(q, qs[-1])) < 0.0:   # Burn: sign-continuous keys
            q = tuple(-x for x in q)
        qs.append(q)
    times = tuple(float(t) for t in times)
    if positions is None:
        return Channel(name, 3, 1.0, times, b"".join(struct.pack("<4f", *q) for q in qs))
    const = all(max(abs(a - b) for a, b in zip(p, positions[0])) < 1e-5 for p in positions)
    if const and n > 4:
        c = Channel(name, 5, 1.0, times, encode5(qs, positions[0]))
        errs = [_half_angle(a, b) for a, b in zip(qs, c.rotations())]
        tol = math.radians(tolerance_deg)
        if max(errs) < 2 * tol and sum(errs) / n < tol:
            return c
    return Channel(name, 4, 1.0, times, b"".join(struct.pack("<7f", *q, *p) for q, p in zip(qs, positions)))
