"""Sound events (sound\\...\\*.bsc): wave names (v3 spec 2). Strings are u32 length + text (measured 2026-10-06 on
the Mosin fire event). A string is a wave when sound\\wav\\<string>.smf exists (is_wave decides)."""
import re
import struct

_U32 = struct.Struct("<I")
_TEXT = re.compile(rb"[\x20-\x7e]{1,260}")


def strings(bsc):
    """[(offset of the u32 length, text)] for every printable run that has its exact length just before it."""
    out = []
    for m in _TEXT.finditer(bsc):
        p = m.start()
        if p < 4:
            continue
        n = _U32.unpack_from(bsc, p - 4)[0]
        if 0 < n <= len(m.group()):
            out.append((p - 4, bsc[p:p + n].decode("latin-1")))
    return out


def waves(bsc, is_wave):
    return [t for _, t in strings(bsc) if is_wave(t)]


# Container words of stock gun sound events (probe_gun_sound_events.py, 2026-10-23, 425 events): the waves after
# one of them up to the next form a layer; a random word picks one wave of its layer per play.
CONTAINERS = {"Normal", "Sequential", "Random", "RandomPlaylist", "PersistentRandomPlaylist", "Distance", "Time"}
RANDOM = {"Random", "RandomPlaylist", "PersistentRandomPlaylist"}


def layers(bsc, is_wave):
    """[(container word or None, [wave text, ...])] in file order; waves before any container word get None."""
    out = []
    for _, t in strings(bsc):
        if t in CONTAINERS:
            out.append((t, []))
        elif is_wave(t):
            if not out:
                out.append((None, []))
            out[-1][1].append(t)
    return [x for x in out if x[1]]


def replace_waves(bsc, is_wave, new_name):
    """new_name: one wave name (every wave), or a list: each random layer takes them in turn, other waves the first."""
    names = [new_name] if isinstance(new_name, str) else list(new_name)
    if not names:
        raise ValueError("no wave names given")
    hits, cur, n = [], None, 0
    for p, t in strings(bsc):
        if t in CONTAINERS:
            cur, n = t, 0
        elif is_wave(t):
            hits.append((p, t, names[n % len(names)] if cur in RANDOM else names[0]))
            n += 1
    if not hits:
        raise ValueError("this sound event has no waves to replace")
    out, last = [], 0
    for p, t, name in hits:
        b = name.encode("latin-1")
        out.append(bsc[last:p])
        out.append(_U32.pack(len(b)) + b)
        last = p + 4 + len(t)
    out.append(bsc[last:])
    return b"".join(out)
