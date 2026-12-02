"""Read every stock .rgd and write it back unchanged: the bytes must be identical.

Guards rgd_parser's writer against reordering keys or list entries (it used to sort by
hash, which scrambled table_int lists - found 2026-10-03 while adding a new unit).

Usage: python test_rgd_roundtrip.py [attrib_extract_dir=C:\\tmp\\attrib_full]
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "relic_formats"))
import rgd_parser  # noqa: E402

root = sys.argv[1] if len(sys.argv) > 1 else r"C:\tmp\attrib_full"
same = differ = failed = empty = 0
examples = []
for dirpath, _, files in os.walk(root):
    for fn in files:
        if not fn.endswith(".rgd"):
            continue
        path = os.path.join(dirpath, fn)
        data = open(path, "rb").read()
        if not data:  # Relic ships 484 empty placeholder .rgd files
            empty += 1
            continue
        try:
            out = rgd_parser.RgdFile.parse(data).to_bytes()
        except Exception as e:  # noqa: BLE001 - report and keep going
            failed += 1
            examples.append(f"FAIL {path}: {e}")
            continue
        if out == data:
            same += 1
        else:
            differ += 1
            if len(examples) < 10:
                examples.append(f"DIFF {path} ({len(data)} vs {len(out)} bytes)")
total = same + differ + failed + empty
print(f"{same} identical, {differ} different, {failed} failed, {empty} empty (skipped), {total} total")
for e in examples:
    print(" ", e)
sys.exit(0 if differ == 0 and failed == 0 else 1)
