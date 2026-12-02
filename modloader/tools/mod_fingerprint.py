"""Python twin of mod_fingerprint.c: python mod_fingerprint.py <mod folder>  (compare with modloader.log [FP])."""
import os
import sys


def fingerprint(root):
    files = []
    for d, _, fs in os.walk(root):
        for f in fs:
            files.append(os.path.relpath(os.path.join(d, f), root))
    norm = lambda p: p.replace("/", "\\").lower()
    h = 0xcbf29ce484222325

    def upd(b):
        nonlocal h
        for x in b:
            h = ((h ^ x) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    for rel in sorted(files, key=norm):
        upd(norm(rel).encode() + b"\0")
        upd(open(os.path.join(root, rel), "rb").read())
        upd(b"\0")
    return f"{h:016x}", len(files)


if __name__ == "__main__":
    print(*fingerprint(sys.argv[1]))
