"""Gun model (.rgo) actions: the sound/effect slots, and a copy with slots rewritten (v3 spec 2 and 5).
DATAACTN data (measured 2026-10-06, all 3,562 actions of the 300 weapon .rgo read exactly): u32 n, then n entries;
entry = str type, u32 k, k x (str key, str value), u32 tail (0 or float bits, kept raw); str = u32 length + bytes."""
import struct
from dataclasses import dataclass

from . import _deps  # noqa: F401
import relic_chunky as rc
from .stock import suggest

KINDS = {"sound_attach": "sound", "sound_orphan": "sound", "fx_attach": "fx", "fx_orphan": "fx"}
PATH_KEY = {"sound": "patch", "fx": "fx"}
_U32 = struct.Struct("<I")


@dataclass
class Entry:
    type: str
    params: list
    tail: bytes


@dataclass
class Slot:
    action: str
    entry: int
    kind: str
    type: str
    path: str
    marker: str

    @property
    def key(self):
        return f"{self.action}[{self.entry}]"


def _str(d, p):
    n = _U32.unpack_from(d, p)[0]
    return d[p + 4:p + 4 + n].decode("latin-1"), p + 4 + n


def parse_actn(data):
    p, out = 4, []
    for _ in range(_U32.unpack_from(data, 0)[0]):
        t, p = _str(data, p)
        k = _U32.unpack_from(data, p)[0]
        p += 4
        params = []
        for _ in range(k):
            a, p = _str(data, p)
            b, p = _str(data, p)
            params.append((a, b))
        out.append(Entry(t, params, data[p:p + 4]))
        p += 4
    if p != len(data):
        raise ValueError(f"action data: read {p} of {len(data)} bytes")
    return out


def _pstr(s):
    b = s.encode("latin-1")
    return _U32.pack(len(b)) + b


def dump_actn(entries):
    out = [_U32.pack(len(entries))]
    for e in entries:
        out.append(_pstr(e.type) + _U32.pack(len(e.params)))
        out.extend(_pstr(a) + _pstr(b) for a, b in e.params)
        out.append(e.tail)
    return b"".join(out)


def _actions(cf):
    return [c for c in cf.walk() if c.kind == b"DATA" and c.tag == b"ACTN"]


def slots(rgo):
    out = []
    for c in _actions(rc.ChunkyFile.parse(rgo)):
        name = c.name.rstrip(b"\0").decode("latin-1")
        for i, e in enumerate(parse_actn(c.data)):
            kind = KINDS.get(e.type)
            if kind is None:
                continue
            d = dict(e.params)
            out.append(Slot(name, i, kind, e.type, d.get(PATH_KEY[kind], ""), d.get("marker", "")))
    return out


def resolve_slot(all_slots, key, kind):
    """key '<action>[<n>]' or a bare action name (only when it has one entry of this kind)."""
    by_key = {s.key.lower(): s for s in all_slots}
    if "[" in key:
        s = by_key.get(key.lower())
        if s is None:
            raise ValueError(f"no slot {key}" + suggest(key, [x.key for x in all_slots if x.kind == kind]))
    else:
        same = [s for s in all_slots if s.action.lower() == key.lower() and s.kind == kind]
        if len(same) > 1:
            raise ValueError(f"{key} has {len(same)} {kind} entries; name one: "
                             + ", ".join(s.key for s in same))
        if not same:
            raise ValueError(f"no {kind} slot {key}" + suggest(key, [x.action for x in all_slots if x.kind == kind]))
        s = same[0]
    if s.kind != kind:
        raise ValueError(f"{s.key} is {'an effect' if s.kind == 'fx' else 'a sound'} slot")
    return s


def rewrite(rgo, changes):
    """changes: {slot key: new path}. Only those paths change; every other byte stays."""
    cf = rc.ChunkyFile.parse(rgo)
    all_slots = slots(rgo)
    todo = {}
    for key, path in changes.items():
        s = next((x for x in all_slots if x.key.lower() == key.lower()), None)
        if s is None:
            raise ValueError(f"no slot {key}" + suggest(key, [x.key for x in all_slots]))
        todo[(s.action.lower(), s.entry)] = (PATH_KEY[s.kind], path)
    for c in _actions(cf):
        name = c.name.rstrip(b"\0").decode("latin-1").lower()
        entries = parse_actn(c.data)
        hit = False
        for i, e in enumerate(entries):
            if (name, i) in todo:
                k, path = todo.pop((name, i))
                e.params = [(a, path if a == k else b) for a, b in e.params]
                hit = True
        if hit:
            c.data = dump_actn(entries)
    return cf.to_bytes()
