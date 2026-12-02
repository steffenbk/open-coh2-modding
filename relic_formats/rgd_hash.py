"""
Bob Jenkins hash function and RGD hash dictionary.

Port of hash.c (Bob Jenkins, 1996, Public Domain) used in Relic's RGD files.
Dictionary loaded from dictionaries/RGD_DIC.TXT to resolve hashes to names.

Usage as module:
  from rgd_hash import RgdHashTable
  ht = RgdHashTable("dictionaries/RGD_DIC.TXT")
  h = ht.hash_string("hitpoints")
  name = ht.lookup(h)  # -> "hitpoints"
"""

import os
import re

MASK = 0xFFFFFFFF


def _mix(a, b, c):
    """Bob Jenkins mix() macro - mix 3 32-bit values."""
    a = (a - b - c ^ (c >> 13)) & MASK
    b = (b - c - a ^ (a << 8) & MASK) & MASK
    c = (c - a - b ^ (b >> 13)) & MASK
    a = (a - b - c ^ (c >> 12)) & MASK
    b = (b - c - a ^ (a << 16) & MASK) & MASK
    c = (c - a - b ^ (b >> 5)) & MASK
    a = (a - b - c ^ (c >> 3)) & MASK
    b = (b - c - a ^ (a << 10) & MASK) & MASK
    c = (c - a - b ^ (b >> 15)) & MASK
    return a, b, c


def bob_jenkins_hash(key: bytes, initval: int = 0) -> int:
    """
    Bob Jenkins hash function (1996).
    Exact port of hash() from hash.c used in Relic RGD files.
    """
    length = len(key)
    a = b = 0x9e3779b9  # golden ratio
    c = initval & MASK
    i = 0
    remaining = length

    # Process 12 bytes at a time
    while remaining >= 12:
        a = (a + (key[i] + (key[i+1] << 8) + (key[i+2] << 16) + (key[i+3] << 24))) & MASK
        b = (b + (key[i+4] + (key[i+5] << 8) + (key[i+6] << 16) + (key[i+7] << 24))) & MASK
        c = (c + (key[i+8] + (key[i+9] << 8) + (key[i+10] << 16) + (key[i+11] << 24))) & MASK
        a, b, c = _mix(a, b, c)
        i += 12
        remaining -= 12

    # Handle last 11 bytes (fall-through switch)
    c = (c + length) & MASK
    if remaining >= 11: c = (c + (key[i+10] << 24)) & MASK
    if remaining >= 10: c = (c + (key[i+9] << 16)) & MASK
    if remaining >= 9:  c = (c + (key[i+8] << 8)) & MASK
    if remaining >= 8:  b = (b + (key[i+7] << 24)) & MASK
    if remaining >= 7:  b = (b + (key[i+6] << 16)) & MASK
    if remaining >= 6:  b = (b + (key[i+5] << 8)) & MASK
    if remaining >= 5:  b = (b + key[i+4]) & MASK
    if remaining >= 4:  a = (a + (key[i+3] << 24)) & MASK
    if remaining >= 3:  a = (a + (key[i+2] << 16)) & MASK
    if remaining >= 2:  a = (a + (key[i+1] << 8)) & MASK
    if remaining >= 1:  a = (a + key[i]) & MASK

    a, b, c = _mix(a, b, c)
    return c


def hash_string(s: str, initval: int = 0) -> int:
    """Hash a string using Bob Jenkins hash (ASCII encoding)."""
    return bob_jenkins_hash(s.encode("ascii"), initval)


# Special hash for the $dow_mod_studio reference/inherit metadata key
REF_HASH = hash_string("$dow_mod_studio")  # 0x49D60FAE


class RgdHashTable:
    """Hash table with dictionary lookup for RGD key names."""

    def __init__(self, dict_path=None):
        self._hash_to_name = {}
        self._name_to_hash = {}
        self._unknown_hashes = set()

        # Pre-seed numeric strings 0-9999
        for i in range(10000):
            s = str(i)
            h = hash_string(s)
            self._hash_to_name[h] = s
            self._name_to_hash[s] = h

        if dict_path and os.path.exists(dict_path):
            self.load_dictionary(dict_path)

    def load_dictionary(self, path):
        """Load hash dictionary from RGD_DIC.TXT format."""
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.split("#")[0].strip()
                if "=" not in line:
                    continue
                code_str, name = line.split("=", 1)
                code_str = code_str.strip()
                name = name.strip()
                if not code_str or not name:
                    continue
                try:
                    h = int(code_str, 16)
                    self._hash_to_name[h] = name
                    self._name_to_hash[name] = h
                except ValueError:
                    continue

    def lookup(self, h: int) -> str:
        """Resolve hash to name. Returns hex string if unknown."""
        name = self._hash_to_name.get(h)
        if name is None:
            self._unknown_hashes.add(h)
            return f"0x{h:08X}"
        return name

    def hash(self, name: str) -> int:
        """Hash a name and register it in the table."""
        if name in self._name_to_hash:
            return self._name_to_hash[name]
        # Check if it's a raw hex hash
        if re.match(r'^0x[0-9A-Fa-f]{8}$', name):
            return int(name, 16)
        h = hash_string(name)
        self._hash_to_name[h] = name
        self._name_to_hash[name] = h
        return h

    def get_unknown_hashes(self):
        """Return set of hashes that couldn't be resolved."""
        return self._unknown_hashes.copy()

    def __len__(self):
        return len(self._hash_to_name)


# Default dictionary path (relative to this script)
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_DICT = os.path.join(_SCRIPT_DIR, "dictionaries", "RGD_DIC.TXT")


_BUILT = {}     # dictionary path -> the table built from it (never handed out itself)


def get_default_table():
    """Get a hash table loaded with the default dictionary.

    Building one costs about 25 ms (10,000 hashes in Python + the dictionary file), and every parsed
    .rgd asks for one, so the table is built once per dictionary path and each caller gets its own copy
    (0.6 ms): hash() adds names and lookup() notes unknown hashes, and those must stay per caller."""
    path = _DEFAULT_DICT
    base = _BUILT.get(path)
    if base is None:
        base = _BUILT[path] = RgdHashTable(path)
    table = RgdHashTable.__new__(RgdHashTable)
    table._hash_to_name = dict(base._hash_to_name)
    table._name_to_hash = dict(base._name_to_hash)
    table._unknown_hashes = set()
    return table


if __name__ == "__main__":
    import sys
    ht = get_default_table()
    print(f"Loaded {len(ht)} hash entries")

    # Test known hashes
    test_keys = ["hitpoints", "GameData", "entity_blueprint_ext", "1", "2", "3"]
    for k in test_keys:
        h = ht.hash(k)
        resolved = ht.lookup(h)
        print(f"  {k} -> 0x{h:08X} -> {resolved}")

    # Interactive mode
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            if arg.startswith("0x"):
                h = int(arg, 16)
                print(f"  {arg} -> {ht.lookup(h)}")
            else:
                h = ht.hash(arg)
                print(f"  {arg} -> 0x{h:08X}")
