"""Mod fingerprint, byte-equal twin of mod_fingerprint.c / tools\\mod_fingerprint.py (loader spec, same-mods check):
FNV-1a 64 over the files sorted by lower-case backslash path; per file: path + NUL, bytes, NUL."""
import os

OFFSET, PRIME, MASK = 0xcbf29ce484222325, 0x100000001b3, 0xFFFFFFFFFFFFFFFF


def fnv(data, h=OFFSET):
    for x in data:
        h = ((h ^ x) * PRIME) & MASK
    return h


def folder(root):
    """(16 hex chars, file count) of every file under root."""
    files = []
    for d, _, fs in os.walk(root):
        for f in fs:
            files.append(os.path.relpath(os.path.join(d, f), root))
    norm = lambda p: p.replace("/", "\\").lower()
    h = OFFSET
    for rel in sorted(files, key=norm):
        h = fnv(norm(rel).encode() + b"\0", h)
        with open(os.path.join(root, rel), "rb") as f:
            h = fnv(f.read(), h)
        h = fnv(b"\0", h)
    return f"{h:016x}", len(files)
