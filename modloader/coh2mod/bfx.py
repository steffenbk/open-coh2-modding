"""Effect files (.bfx): the texture table and a same-length rename (v5 spec 2A, 4). Layout measured 2026-10-08
(Task 1a, build\\v5_effects\\probe_bfx_table.md): 'easb', 5 bytes, 'sbxf' at 9, 3 x u32, str 'textures',
u32 n + n str (list A), u32 m + m str (list B); str = u32 length + latin-1 bytes. The body is not mapped: a copy
changes only renamed name bytes."""
import hashlib
import struct

_U32 = struct.Struct("<I")


def _str(d, p):
    n = _U32.unpack_from(d, p)[0]
    if n > 512 or p + 4 + n > len(d):
        raise ValueError(f"effect file: bad text length {n} at byte {p}")
    return d[p + 4:p + 4 + n].decode("latin-1"), p + 4 + n


def table(data):
    if data[:4] != b"easb" or data[9:13] != b"sbxf":
        raise ValueError("not a .bfx effect file")
    try:
        word, p = _str(data, 25)
        if word != "textures":
            raise ValueError("effect layout not known (no texture table)")
        lists = []
        for _ in range(2):
            n = _U32.unpack_from(data, p)[0]
            p += 4
            if n > 256:
                raise ValueError("effect layout not known (texture count)")
            items = []
            for _ in range(n):
                s, p = _str(data, p)
                items.append(s)
            lists.append(items)
    except struct.error:
        raise ValueError("effect layout not known (file too short)") from None
    except ValueError as x:                          # _str on another layout (casings, combos): say so plainly
        if str(x).startswith("effect layout not known"):
            raise
        raise ValueError("effect layout not known (no texture table where the Mosin layout has it)") from None
    return lists[0], lists[1]


def _prefixed(name):
    b = name.encode("latin-1")
    return _U32.pack(len(b)) + b


def count(data, name):
    return data.count(_prefixed(name))


def rename(data, renames):
    out = bytearray(data)
    for old, new in renames.items():
        if len(new) != len(old):
            raise ValueError(f"new name {new} must have the same length as {old}")
        n = count(data, old)
        if n != 1:
            raise ValueError(f"texture {old} is not in the effect" if n == 0 else
                             f"texture {old} is named {n} times in the effect")
        p = data.index(_prefixed(old)) + 4
        out[p:p + len(old)] = new.encode("latin-1")
    return bytes(out)


def new_name(mod_id, key, name, taken):
    k = min(8, len(name))
    i = 0
    while True:
        salt = f"{mod_id}|{key}|{name}" + (f"|{i}" if i else "")
        new = name[:len(name) - k] + hashlib.sha1(salt.encode()).hexdigest()[:k]
        if new.lower() not in taken and new.lower() != name.lower():
            return new
        i += 1
