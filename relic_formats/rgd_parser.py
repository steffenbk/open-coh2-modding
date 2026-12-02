"""
RGD (Relic Game Data) binary parser and writer for CoH1/CoH2.

Reads/writes the DATAAEGD chunk inside Relic Chunky v3 containers.
Entity blueprints, squad blueprints, weapons, etc. are all RGD files.

Usage:
  py rgd_parser.py <file.rgd>                     # Dump as readable tree
  py rgd_parser.py <file.rgd> --lua               # Dump as Lua
  py rgd_parser.py <file.rgd> --lua -o out.lua    # Write Lua to file

As module:
  from rgd_parser import RgdFile
  rgd = RgdFile.load("t_34_76_mp.rgd")
  print(rgd.root)
  rgd.save("modified.rgd")
"""

import struct
import zlib
import sys
import os
import io

from rgd_hash import RgdHashTable, get_default_table, REF_HASH


# Data types (from IMetaTable.h)
DT_FLOAT = 0
DT_INTEGER = 1
DT_BOOL = 2
DT_STRING = 3
DT_WSTRING = 4
DT_TABLE = 100
DT_TABLE_INT = 101

TYPE_NAMES = {
    DT_FLOAT: "float",
    DT_INTEGER: "int",
    DT_BOOL: "bool",
    DT_STRING: "string",
    DT_WSTRING: "wstring",
    DT_TABLE: "table",
    DT_TABLE_INT: "table_int",
}


class RgdEntry:
    """A single key-value entry in an RGD table."""

    def __init__(self, hash_val=0, type_id=DT_FLOAT, value=None, name=None, ref=None):
        self.hash = hash_val
        self.type = type_id
        self.value = value  # float, int, bool, str, or list of RgdEntry for tables
        self.name = name    # resolved name (or hex string)
        self.ref = ref      # reference/inherit path string (for tables)

    def __repr__(self):
        if self.type in (DT_TABLE, DT_TABLE_INT):
            ref_str = f" Ref={self.ref!r}" if self.ref else ""
            return f"<Table {self.name!r} ({len(self.value)} entries){ref_str}>"
        return f"<{TYPE_NAMES.get(self.type, '?')} {self.name!r} = {self.value!r}>"

    def get(self, key):
        """Get child entry by name (for tables)."""
        if self.type not in (DT_TABLE, DT_TABLE_INT):
            return None
        for entry in self.value:
            if entry.name == key:
                return entry
        return None

    def __getitem__(self, key):
        entry = self.get(key)
        if entry is None:
            raise KeyError(key)
        return entry

    def __contains__(self, key):
        return self.get(key) is not None

    def keys(self):
        """List child key names (for tables)."""
        if self.type not in (DT_TABLE, DT_TABLE_INT):
            return []
        return [e.name for e in self.value]


class RgdFile:
    """Parser/writer for RGD (Relic Game Data) files."""

    def __init__(self):
        self.version = 3  # chunky version
        self.chunk_version = 1
        self.descriptor = ""
        self.root = None   # RgdEntry (table)
        self.hash_table = None

    @staticmethod
    def load(path, hash_table=None):
        """Load an RGD file from disk."""
        with open(path, "rb") as f:
            data = f.read()
        return RgdFile.parse(data, hash_table)

    @staticmethod
    def parse(data, hash_table=None):
        """Parse RGD from bytes."""
        if hash_table is None:
            hash_table = get_default_table()

        rgd = RgdFile()
        rgd.hash_table = hash_table
        buf = io.BytesIO(data)

        # --- Chunky header ---
        magic = buf.read(16)
        if magic != b"Relic Chunky\x0d\x0a\x1a\x00":
            raise ValueError(f"Not a Relic Chunky file")

        rgd.version = struct.unpack("<I", buf.read(4))[0]
        _unk3 = struct.unpack("<I", buf.read(4))[0]

        if rgd.version >= 3:
            _unk4, _unk5, _unk6 = struct.unpack("<III", buf.read(12))

        # --- Find DATAAEGD chunk ---
        while buf.tell() < len(data):
            chunk_type = buf.read(8)
            if len(chunk_type) < 8:
                break

            chunk_ver = struct.unpack("<I", buf.read(4))[0]
            chunk_len = struct.unpack("<I", buf.read(4))[0]
            str_len = struct.unpack("<I", buf.read(4))[0]

            desc_str = buf.read(str_len).decode("ascii", errors="replace") if str_len > 0 else ""

            if rgd.version >= 3:
                _cu1, _cu2 = struct.unpack("<II", buf.read(8))

            if chunk_type == b"DATAAEGD":
                rgd.chunk_version = chunk_ver
                rgd.descriptor = desc_str

                # CRC + data length + data
                crc = struct.unpack("<I", buf.read(4))[0]
                data_len = struct.unpack("<I", buf.read(4))[0]
                payload = buf.read(data_len)

                # Parse the table structure
                rgd.root = _parse_table(io.BytesIO(payload), hash_table)
                rgd.root.name = "GameData"
                rgd.root.hash = hash_table.hash("GameData")
                break
            else:
                # Skip non-DATAAEGD chunks
                remaining = chunk_len - str_len
                if rgd.version >= 3:
                    remaining -= 8
                if remaining > 0:
                    buf.seek(remaining, 1)

        if rgd.root is None:
            raise ValueError("No DATAAEGD chunk found")

        return rgd

    def save(self, path):
        """Save RGD to disk."""
        data = self.to_bytes()
        with open(path, "wb") as f:
            f.write(data)

    def to_bytes(self):
        """Serialize RGD to bytes."""
        buf = io.BytesIO()

        # --- Chunky header ---
        buf.write(b"Relic Chunky\x0d\x0a\x1a\x00")
        buf.write(struct.pack("<I", self.version))
        buf.write(struct.pack("<I", 1))  # unk3

        if self.version >= 3:
            buf.write(struct.pack("<III", 0x24, 0x1C, 0x01))

        # --- DATAAEGD chunk ---
        payload = _write_table(self.root, self.hash_table)
        crc = zlib.crc32(payload) & 0xFFFFFFFF

        desc_bytes = self.descriptor.encode("ascii") if self.descriptor else b""

        buf.write(b"DATAAEGD")
        # chunk_len = str_len + 4(crc) + 4(data_len) + data
        chunk_len = len(desc_bytes) + 4 + 4 + len(payload)
        buf.write(struct.pack("<I", self.chunk_version))
        buf.write(struct.pack("<I", chunk_len))
        buf.write(struct.pack("<I", len(desc_bytes)))
        buf.write(desc_bytes)

        if self.version >= 3:
            buf.write(struct.pack("<II", 0xFFFFFFFF, 0x00000000))

        buf.write(struct.pack("<I", crc))
        buf.write(struct.pack("<I", len(payload)))
        buf.write(payload)

        return buf.getvalue()

    def dump_tree(self, out=None, indent=0):
        """Dump the RGD as a readable tree."""
        if out is None:
            out = sys.stdout
        _dump_entry(self.root, out, indent)

    def dump_lua(self, out=None):
        """Dump the RGD as Lua assignments."""
        if out is None:
            out = sys.stdout
        _dump_lua(self.root, "GameData", out, 0)

    def find_entries(self, name):
        """Find all entries with a given name (recursive)."""
        results = []
        _find_entries(self.root, name, results)
        return results


# ---- Internal parsing ----

def _parse_table(buf, ht):
    """Parse a table from the RGD data payload."""
    key_count = struct.unpack("<I", buf.read(4))[0]
    dir_start = buf.tell()
    data_start = dir_start + key_count * 12

    entries = []
    ref_string = None
    ref_layout = None

    for i in range(key_count):
        buf.seek(dir_start + i * 12)
        h, type_id, offset = struct.unpack("<III", buf.read(12))

        name = ht.lookup(h)
        abs_offset = data_start + offset

        buf.seek(abs_offset)
        entry = _parse_value(buf, type_id, h, name, ht)
        entry.hash = h
        entry.name = name
        # Original layout, so writing an unchanged file reproduces it byte for byte.
        entry.orig_dir_index = i
        entry.orig_data_offset = offset

        # Check for special $dow_mod_studio reference key
        if h == REF_HASH:
            if entry.type == DT_STRING:
                ref_string = entry.value
            elif entry.type == DT_WSTRING:
                ref_string = entry.value
            ref_layout = (i, offset)
            continue  # Don't include in children list

        entries.append(entry)

    table_entry = RgdEntry(
        type_id=DT_TABLE,
        value=entries,
        ref=ref_string,
    )
    table_entry.ref_layout = ref_layout
    return table_entry


def _parse_value(buf, type_id, h, name, ht):
    """Parse a single value from the data section."""
    if type_id == DT_FLOAT:
        val = struct.unpack("<f", buf.read(4))[0]
        return RgdEntry(h, DT_FLOAT, val, name)

    elif type_id == DT_INTEGER:
        val = struct.unpack("<I", buf.read(4))[0]
        return RgdEntry(h, DT_INTEGER, val, name)

    elif type_id == DT_BOOL:
        val = struct.unpack("<B", buf.read(1))[0] != 0
        return RgdEntry(h, DT_BOOL, val, name)

    elif type_id == DT_STRING:
        chars = []
        while True:
            c = buf.read(1)
            if c == b"\x00" or c == b"":
                break
            chars.append(c)
        return RgdEntry(h, DT_STRING, b"".join(chars).decode("ascii", errors="replace"), name)

    elif type_id == DT_WSTRING:
        chars = []
        while True:
            c = buf.read(2)
            if len(c) < 2 or c == b"\x00\x00":
                break
            chars.append(c)
        return RgdEntry(h, DT_WSTRING, b"".join(chars).decode("utf-16-le", errors="replace"), name)

    elif type_id in (DT_TABLE, DT_TABLE_INT):
        table = _parse_table(buf, ht)
        table.type = type_id
        return table

    else:
        raise ValueError(f"Unknown data type {type_id} for key {name} (0x{h:08X})")


# ---- Internal writing ----

def _write_table(entry, ht):
    """Write a table entry to bytes."""
    children = list(entry.value) if entry.value else []

    # Add reference key if present
    if entry.ref:
        ref_entry = RgdEntry(REF_HASH, DT_STRING, entry.ref, "$dow_mod_studio")
        layout = getattr(entry, "ref_layout", None)
        if layout:
            ref_entry.orig_dir_index, ref_entry.orig_data_offset = layout
        children = [ref_entry] + children

    # Keep the original key and data order (Relic's files are NOT sorted by hash, and
    # table_int entries are lists whose order matters). Entries without an original
    # position (added by a tool) go after the original ones, in list order.
    big = 1 << 40
    dir_order = sorted(range(len(children)),
                       key=lambda k: (getattr(children[k], "orig_dir_index", big), k))
    data_order = sorted(range(len(children)),
                        key=lambda k: (getattr(children[k], "orig_data_offset", big), k))
    position = {k: n for n, k in enumerate(dir_order)}
    children = [children[k] for k in dir_order]
    data_order = [position[k] for k in data_order]

    key_count = len(children)
    buf = io.BytesIO()
    buf.write(struct.pack("<I", key_count))

    # Reserve space for key directory
    dir_start = buf.tell()
    buf.write(b"\x00" * (key_count * 12))
    data_start = buf.tell()

    # Write values in the original data order and record offsets
    offsets = [0] * key_count
    for k in data_order:
        child = children[k]
        # Align based on type
        pos = buf.tell() - data_start
        aligned = _align_offset(pos, child.type)
        if aligned > pos:
            buf.write(b"\x00" * (aligned - pos))

        offsets[k] = buf.tell() - data_start
        _write_value(buf, child, ht)

    # Go back and fill in key directory
    buf.seek(dir_start)
    for i, child in enumerate(children):
        buf.write(struct.pack("<III", child.hash, child.type, offsets[i]))

    return buf.getvalue()


def _align_offset(offset, type_id):
    """Compute aligned offset for a data type."""
    if type_id == DT_FLOAT:
        return (offset + 3) & ~3
    elif type_id == DT_INTEGER:
        return (offset + 3) & ~3
    elif type_id == DT_BOOL:
        return offset  # no alignment
    elif type_id == DT_STRING:
        return offset  # no alignment
    elif type_id == DT_WSTRING:
        return offset  # no alignment (Relic stores wstrings at odd offsets too)
    elif type_id in (DT_TABLE, DT_TABLE_INT):
        return (offset + 3) & ~3
    return offset


def _write_value(buf, entry, ht):
    """Write a single value."""
    if entry.type == DT_FLOAT:
        buf.write(struct.pack("<f", entry.value))
    elif entry.type == DT_INTEGER:
        buf.write(struct.pack("<I", entry.value & 0xFFFFFFFF))
    elif entry.type == DT_BOOL:
        buf.write(struct.pack("<B", 1 if entry.value else 0))
    elif entry.type == DT_STRING:
        buf.write(entry.value.encode("ascii", errors="replace") + b"\x00")
    elif entry.type == DT_WSTRING:
        buf.write(entry.value.encode("utf-16-le") + b"\x00\x00")
    elif entry.type in (DT_TABLE, DT_TABLE_INT):
        buf.write(_write_table(entry, ht))
    else:
        raise ValueError(f"Unknown type {entry.type}")


# ---- Dump helpers ----

def _dump_entry(entry, out, indent):
    """Dump an entry as a readable tree."""
    prefix = "  " * indent

    if entry.type in (DT_TABLE, DT_TABLE_INT):
        tname = "table_int" if entry.type == DT_TABLE_INT else "table"
        ref_str = f"  Ref=[[{entry.ref}]]" if entry.ref else ""
        count = len(entry.value) if entry.value else 0
        out.write(f"{prefix}{entry.name} ({tname}, {count} entries){ref_str}\n")
        if entry.value:
            for child in entry.value:
                _dump_entry(child, out, indent + 1)
    elif entry.type == DT_FLOAT:
        out.write(f"{prefix}{entry.name} = {entry.value:.10g}\n")
    elif entry.type == DT_INTEGER:
        # Check if it's a UCS string ref (starts with $)
        out.write(f"{prefix}{entry.name} = ${entry.value}\n")
    elif entry.type == DT_BOOL:
        out.write(f"{prefix}{entry.name} = {str(entry.value).lower()}\n")
    elif entry.type == DT_STRING:
        out.write(f"{prefix}{entry.name} = [[{entry.value}]]\n")
    elif entry.type == DT_WSTRING:
        out.write(f"{prefix}{entry.name} = L[[{entry.value}]]\n")
    else:
        out.write(f"{prefix}{entry.name} = <unknown type {entry.type}>\n")


def _dump_lua(entry, path, out, indent):
    """Dump entry as Lua assignments."""
    prefix = "  " * indent

    if entry.type in (DT_TABLE, DT_TABLE_INT):
        if indent == 0 and entry.ref:
            out.write(f"GameData = Inherit([[{entry.ref}]])\n\n")
        elif indent > 0 and entry.ref:
            out.write(f"{prefix}{path} = Reference([[{entry.ref}]])\n")

        if entry.value:
            for child in entry.value:
                child_path = f'{path}["{child.name}"]'
                _dump_lua(child, child_path, out, indent + 1)
    elif entry.type == DT_FLOAT:
        out.write(f"{prefix}{path} = {entry.value:.10g}\n")
    elif entry.type == DT_INTEGER:
        out.write(f"{prefix}{path} = ${entry.value}\n")
    elif entry.type == DT_BOOL:
        out.write(f"{prefix}{path} = {str(entry.value).lower()}\n")
    elif entry.type == DT_STRING:
        out.write(f"{prefix}{path} = [[{entry.value}]]\n")
    elif entry.type == DT_WSTRING:
        out.write(f"{prefix}{path} = L[[{entry.value}]]\n")


def _find_entries(entry, name, results):
    """Recursively find entries by name."""
    if entry.name == name:
        results.append(entry)
    if entry.type in (DT_TABLE, DT_TABLE_INT) and entry.value:
        for child in entry.value:
            _find_entries(child, name, results)


# ---- CLI ----

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    path = sys.argv[1]
    mode = "tree"
    out_path = None

    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "--lua":
            mode = "lua"
        elif sys.argv[i] == "-o" and i + 1 < len(sys.argv):
            out_path = sys.argv[i + 1]
            i += 1
        i += 1

    rgd = RgdFile.load(path)
    print(f"Loaded: {path}")
    print(f"  Chunky v{rgd.version}, chunk v{rgd.chunk_version}")
    print(f"  Descriptor: {rgd.descriptor!r}")
    print()

    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            if mode == "lua":
                rgd.dump_lua(f)
            else:
                rgd.dump_tree(f)
        print(f"Written to {out_path}")
    else:
        if mode == "lua":
            rgd.dump_lua()
        else:
            rgd.dump_tree()

    # Report unknown hashes
    unknowns = rgd.hash_table.get_unknown_hashes()
    if unknowns:
        print(f"\n{len(unknowns)} unknown hashes")
