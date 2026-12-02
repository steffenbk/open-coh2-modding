"""Relic Chunky (v3, CoH2) reader/writer: .rgm, .rgo, .rgt, .muax.

Layout (measured on CoH2 conscript.rgm, 2026-10-03):
  file header 36 bytes: "Relic Chunky\\r\\n\\x1a\\0", version 3, platform 1, header size 36,
                        chunk header size 28, 1
  chunk header 28 bytes + name: kind ("FOLD"/"DATA"), tag (4 chars), version, data size,
                        name length (incl. NUL, 0 = no name), unk_a, unk_b, name bytes
A FOLD's data is its children back to back; its size is recomputed on write.
"""
import struct

MAGIC = b"Relic Chunky\r\n\x1a\x00"
FILE_HDR = struct.Struct("<16s5I")
CHUNK_HDR = struct.Struct("<4s4s5I")


class Chunk:
    def __init__(self, kind, tag, version, name, unk_a, unk_b, data=b"", children=None):
        self.kind, self.tag, self.version = kind, tag, version
        self.name, self.unk_a, self.unk_b = name, unk_a, unk_b   # name: raw bytes incl. NUL
        self.data = data
        self.children = children if children is not None else []

    @property
    def is_fold(self):
        return self.kind == b"FOLD"

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def __repr__(self):
        return f"<{self.kind.decode()}{self.tag.decode()} {self.name.rstrip(b'\\0').decode(errors='replace')!r}>"


class ChunkyFile:
    def __init__(self, header, chunks):
        self.header = header   # the 5 ints after the magic
        self.chunks = chunks

    def walk(self):
        for c in self.chunks:
            yield from c.walk()

    @classmethod
    def parse(cls, buf):
        magic, *header = FILE_HDR.unpack_from(buf, 0)
        if magic != MAGIC:
            raise ValueError("not a Relic Chunky file")
        version, _platform, hdr_size, chunk_hdr_size, _ = header
        if version != 3 or chunk_hdr_size != CHUNK_HDR.size:
            raise ValueError(f"unsupported chunky version {version} / chunk header {chunk_hdr_size}")
        return cls(header, _parse_chunks(buf, hdr_size, len(buf)))

    def to_bytes(self):
        return FILE_HDR.pack(MAGIC, *self.header) + b"".join(_chunk_bytes(c) for c in self.chunks)


def _parse_chunks(buf, pos, end):
    out = []
    while pos < end:
        kind, tag, version, size, name_len, unk_a, unk_b = CHUNK_HDR.unpack_from(buf, pos)
        if kind not in (b"FOLD", b"DATA"):
            raise ValueError(f"bad chunk kind {kind!r} at {pos:#x}")
        pos += CHUNK_HDR.size
        name = buf[pos:pos + name_len]
        pos += name_len
        if pos + size > end:
            raise ValueError(f"chunk {kind + tag!r} at {pos:#x} runs past its parent")
        if kind == b"FOLD":
            out.append(Chunk(kind, tag, version, name, unk_a, unk_b,
                             children=_parse_chunks(buf, pos, pos + size)))
        else:
            out.append(Chunk(kind, tag, version, name, unk_a, unk_b, data=buf[pos:pos + size]))
        pos += size
    return out


def _chunk_bytes(c):
    body = b"".join(_chunk_bytes(x) for x in c.children) if c.is_fold else c.data
    return CHUNK_HDR.pack(c.kind, c.tag, c.version, len(body), len(c.name), c.unk_a, c.unk_b) + c.name + body


def _swap_prefix(s, old, new):
    if not s.lower().startswith(old.lower()):
        raise ValueError(f"texture path {s!r} does not start with {old!r}")
    return new + s[len(old):]


def retexture(cf, old_prefix, new_prefix, keep_foreign=False):
    """Point every texture of an .rgm at new_prefix instead of old_prefix (both like
    'art\\\\armies\\\\...\\\\conscript\\\\conscript'). Texture paths live in three places
    (measured on conscript.rgm high + low, 2026-10-03):
      FOLD TSET  name = path + NUL
        DATA DATA  u32 len, "GENERIC:" + path (no NUL), rest unchanged
      DATA "\\0VAR" u32 len, var name, u32 type (9 = texture), u32 len, path + NUL
    Raises if any texture path does not start with old_prefix, unless keep_foreign (then shared
    textures such as a vehicle's badge stay as they are). Returns the changed paths."""
    old_b, new_b = old_prefix.encode(), new_prefix.encode()

    def foreign(path):
        return keep_foreign and not path.lower().startswith(old_b.lower())
    changed = []
    for ch in cf.walk():
        if ch.kind == b"FOLD" and ch.tag == b"TSET":
            path = ch.name.rstrip(b"\0")
            if foreign(path):
                continue
            ch.name = _swap_prefix(path, old_b, new_b) + b"\0"
            changed.append(path.decode())
            for d in ch.children:
                if d.kind == b"DATA" and d.tag == b"DATA":
                    n = struct.unpack_from("<I", d.data, 0)[0]
                    s = d.data[4:4 + n]
                    if s[:8].upper() != b"GENERIC:":   # map buildings write "Generic:" (2026-10-22)
                        raise ValueError(f"unexpected TSET data {s[:40]!r}")
                    s = s[:8] + _swap_prefix(s[8:], old_b, new_b)
                    d.data = struct.pack("<I", len(s)) + s + d.data[4 + n:]
        elif ch.kind == b"DATA" and ch.tag == b"\0VAR":
            n = struct.unpack_from("<I", ch.data, 0)[0]
            p = 4 + n
            vtype, vlen = struct.unpack_from("<II", ch.data, p)
            if vtype != 9:
                continue
            path = ch.data[p + 8:p + 8 + vlen].rstrip(b"\0")
            if foreign(path):
                continue
            s = _swap_prefix(path, old_b, new_b) + b"\0"
            ch.data = ch.data[:p] + struct.pack("<II", vtype, len(s)) + s + ch.data[p + 8 + vlen:]
    return changed


def rename_material(cf, old, new):
    """Rename FOLD MTRL old to new (same length: the name sits in length-prefixed strings). Spots (measured on
    mg42_light.rgm high + low, 2026-10-08): the MTRL name; 'merged material-[<mesh>,<old>]' as FOLD MESH and MRGM
    names and twice in DATA NODE; u32 len + old in MRGM DATA DATA. Returns the number of spots changed."""
    old_b, new_b = old.encode(), new.encode()
    if len(old_b) != len(new_b):
        raise ValueError(f"material name {new!r} must have the length of {old!r}")
    mtrl = [c for c in cf.walk() if c.kind == b"FOLD" and c.tag == b"MTRL" and c.name.rstrip(b"\0") == old_b]
    if len(mtrl) != 1:
        raise ValueError(f"{len(mtrl)} materials named {old!r}")
    pairs = ((b"," + old_b + b"]", b"," + new_b + b"]"),
             (struct.pack("<I", len(old_b)) + old_b, struct.pack("<I", len(new_b)) + new_b))
    n = 0
    for ch in cf.walk():
        if ch is mtrl[0]:
            ch.name = new_b + b"\0"
            n += 1
        for a, b in pairs:
            n += ch.name.count(a)
            ch.name = ch.name.replace(a, b)
            if not ch.is_fold:
                n += ch.data.count(a)
                ch.data = ch.data.replace(a, b)
    return n


def load(path):
    with open(path, "rb") as f:
        return ChunkyFile.parse(f.read())
