"""
Build a CoH2 tuning pack SGA with proper multi-TOC structure.

Tuning packs require:
  TOC 'attrib' -> attrib/ebps/..., attrib/sbps/... (entity RGDs)
  TOC 'info'   -> <guid>.info (mod metadata)

Usage:
  py build_tuning_sga.py <attrib_folder> <output.sga> <mod_name> [mod_description]
"""

import struct, zlib, hashlib, os, sys, time, math, uuid


SECTION4_CHUNK_SIZE = 0x40000  # 262144 bytes
HEADER_SIZE = 152
SIG_PAD_SIZE = 256
DATA_HDR_INFO_SIZE = 40
TOC_ENTRY_SIZE = 148
DIR_ENTRY_SIZE = 20
FILE_ENTRY_SIZE = 30


def collect_files(folder):
    """Collect files recursively, return list of (rel_path, full_path)."""
    files = []
    for root, dirs, fnames in os.walk(folder):
        dirs.sort()
        for fname in sorted(fnames):
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, folder).replace("\\", "/").lower()
            files.append((rel, full))
    return files


def build_tuning_sga(attrib_folder, output_path, mod_name, mod_description=""):
    guid = uuid.uuid4().hex

    # Collect attrib files
    attrib_files = collect_files(attrib_folder)
    if not attrib_files:
        print("ERROR: no files in attrib folder")
        sys.exit(1)

    # Create .info content
    info_content = (
        f'hidden = false\n'
        f'name = "{mod_name}"\n'
        f'description = "{mod_description}"\n'
        f'dependencies =\n{{\n}}\n'
    ).encode("utf-8")

    info_filename = f"{guid}.info"

    print(f"GUID: {guid}")
    print(f"Attrib files: {len(attrib_files)}")

    # ---- Build directory trees for each TOC ----

    # TOC 0: attrib
    attrib_dirs = [""]
    attrib_dir_index = {"": 0}
    for rel, _ in attrib_files:
        parts = rel.split("/")
        for depth in range(1, len(parts)):
            path = "\\".join(parts[:depth])
            if path not in attrib_dir_index:
                attrib_dir_index[path] = len(attrib_dirs)
                attrib_dirs.append(path)
    attrib_dirs_sorted = [""] + sorted(d for d in attrib_dirs if d)
    attrib_dir_index = {d: i for i, d in enumerate(attrib_dirs_sorted)}
    attrib_dirs = attrib_dirs_sorted

    # TOC 1: info (single file, single dir)
    info_dirs = [""]

    total_dirs = len(attrib_dirs) + len(info_dirs)
    total_files = len(attrib_files) + 1  # +1 for .info

    # ---- Build name table ----
    name_table = b""

    # Attrib dir names
    attrib_dir_name_offs = []
    for d in attrib_dirs:
        attrib_dir_name_offs.append(len(name_table))
        name_table += d.encode("utf-8") + b"\x00"

    # Attrib file names
    attrib_file_name_offs = []
    for rel, _ in attrib_files:
        fname_only = rel.split("/")[-1]
        attrib_file_name_offs.append(len(name_table))
        name_table += fname_only.encode("utf-8") + b"\x00"

    # Info dir names
    info_dir_name_offs = []
    for d in info_dirs:
        info_dir_name_offs.append(len(name_table))
        name_table += d.encode("utf-8") + b"\x00"

    # Info file names
    info_file_name_off = len(name_table)
    name_table += info_filename.encode("utf-8") + b"\x00"

    total_name_count = len(attrib_dirs) + len(attrib_files) + len(info_dirs) + 1

    # ---- Compute layout ----
    toc_count = 2
    toc_off = DATA_HDR_INFO_SIZE
    dir_off = toc_off + TOC_ENTRY_SIZE * toc_count
    file_off = dir_off + DIR_ENTRY_SIZE * total_dirs
    name_off = file_off + FILE_ENTRY_SIZE * total_files

    # ---- Compress files ----
    mod_time = int(time.time())
    all_file_entries = []
    all_file_blobs = []
    data_cursor = 0

    # Attrib files
    for (rel, full), fname_off in zip(attrib_files, attrib_file_name_offs):
        raw = open(full, "rb").read()
        compressed = zlib.compress(raw, 9)
        if len(compressed) < len(raw):
            store_data = compressed
            stor_type = 2
        else:
            store_data = raw
            stor_type = 0

        ver_type = 4  # SHA1 for attrib files
        crc32 = zlib.crc32(store_data) & 0xFFFFFFFF

        all_file_entries.append({
            "nameOff": fname_off,
            "dataOff": data_cursor,
            "storeLen": len(store_data),
            "length": len(raw),
            "modified": mod_time,
            "verType": ver_type,
            "storType": stor_type,
            "crc": crc32,
            "store_data": store_data,
            "toc": 0,
        })
        all_file_blobs.append(store_data)
        data_cursor += len(store_data)

    # Info file
    info_compressed = zlib.compress(info_content, 9)
    if len(info_compressed) < len(info_content):
        info_store = info_compressed
        info_stor_type = 2
    else:
        info_store = info_content
        info_stor_type = 0
    info_crc = zlib.crc32(info_store) & 0xFFFFFFFF

    all_file_entries.append({
        "nameOff": info_file_name_off,
        "dataOff": data_cursor,
        "storeLen": len(info_store),
        "length": len(info_content),
        "modified": mod_time,
        "verType": 4,
        "storType": info_stor_type,
        "crc": info_crc,
        "store_data": info_store,
        "toc": 1,
    })
    all_file_blobs.append(info_store)
    data_cursor += len(info_store)

    # ---- Build section 4 (hash block) ----
    s4_cursor = 0
    for ei in all_file_entries:
        vt = ei["verType"]
        if vt == 4:
            ei["pad"] = s4_cursor
            s4_cursor += 20
        elif vt == 2:
            ei["pad"] = s4_cursor
            s4_cursor += math.ceil(ei["length"] / SECTION4_CHUNK_SIZE) * 4
        else:
            ei["pad"] = 0

    hash_payload = bytearray(s4_cursor)
    for ei in all_file_entries:
        sd = ei["store_data"]
        if ei["verType"] == 4:
            sha1 = hashlib.sha1(sd).digest()
            hash_payload[ei["pad"]:ei["pad"]+20] = sha1
        elif ei["verType"] == 2:
            off = ei["pad"]
            for cs in range(0, len(sd), SECTION4_CHUNK_SIZE):
                chunk = sd[cs:cs + SECTION4_CHUNK_SIZE]
                struct.pack_into("<I", hash_payload, off, zlib.crc32(chunk) & 0xFFFFFFFF)
                off += 4

    for ei in all_file_entries:
        del ei["store_data"]

    hash_off = name_off + len(name_table)

    # ---- Build data header ----
    data_hdr = bytearray()

    # Info block (5 sections)
    data_hdr += struct.pack("<II", toc_off, toc_count)
    data_hdr += struct.pack("<II", dir_off, total_dirs)
    data_hdr += struct.pack("<II", file_off, total_files)
    data_hdr += struct.pack("<II", name_off, total_name_count)
    data_hdr += struct.pack("<II", hash_off, SECTION4_CHUNK_SIZE)

    # TOC 0: attrib
    alias_b = b"attrib".ljust(64, b"\x00")
    name_b = b"attrib".ljust(64, b"\x00")
    data_hdr += alias_b + name_b
    data_hdr += struct.pack("<5I",
        0,                          # folderStartIndex
        len(attrib_dirs),           # folderEndIndex
        0,                          # fileStartIndex
        len(attrib_files),          # fileEndIndex
        0,                          # folderRootIndex
    )

    # TOC 1: info
    alias_b2 = b"info".ljust(64, b"\x00")
    name_b2 = b"info".ljust(64, b"\x00")
    data_hdr += alias_b2 + name_b2
    attrib_dir_count = len(attrib_dirs)
    attrib_file_count = len(attrib_files)
    data_hdr += struct.pack("<5I",
        attrib_dir_count,               # folderStartIndex
        attrib_dir_count + 1,           # folderEndIndex
        attrib_file_count,              # fileStartIndex
        attrib_file_count + 1,          # fileEndIndex
        attrib_dir_count,               # folderRootIndex
    )

    # ---- Dir entries ----

    # Attrib dirs: build parent/child relationships
    attrib_file_parents = []
    for rel, _ in attrib_files:
        parts = rel.split("/")
        if len(parts) == 1:
            parent_path = ""
        else:
            parent_path = "\\".join(parts[:-1])
        attrib_file_parents.append(attrib_dir_index[parent_path])

    def get_parent(d):
        if "\\" not in d:
            return "" if d else None
        return "\\".join(d.split("\\")[:-1])

    a_dir_children = [[] for _ in range(len(attrib_dirs))]
    for i, d in enumerate(attrib_dirs):
        if i == 0:
            continue
        p = get_parent(d)
        if p in attrib_dir_index:
            a_dir_children[attrib_dir_index[p]].append(i)

    a_dir_file_start = [-1] * len(attrib_dirs)
    a_dir_file_end = [-1] * len(attrib_dirs)
    for fi, di in enumerate(attrib_file_parents):
        if a_dir_file_start[di] == -1:
            a_dir_file_start[di] = fi
        a_dir_file_end[di] = fi + 1
    for di in range(len(attrib_dirs)):
        if a_dir_file_start[di] == -1:
            a_dir_file_start[di] = 0
            a_dir_file_end[di] = 0

    a_dir_sub_start = [-1] * len(attrib_dirs)
    a_dir_sub_end = [-1] * len(attrib_dirs)
    for di in range(len(attrib_dirs)):
        children = a_dir_children[di]
        if children:
            a_dir_sub_start[di] = min(children)
            a_dir_sub_end[di] = max(children) + 1
        else:
            a_dir_sub_start[di] = len(attrib_dirs)
            a_dir_sub_end[di] = len(attrib_dirs)

    for i in range(len(attrib_dirs)):
        data_hdr += struct.pack("<5I",
            attrib_dir_name_offs[i],
            a_dir_sub_start[i],
            a_dir_sub_end[i],
            a_dir_file_start[i],
            a_dir_file_end[i],
        )

    # Info dir (1 dir: root, contains 1 file)
    data_hdr += struct.pack("<5I",
        info_dir_name_offs[0],
        attrib_dir_count + 1,   # no subdirs (point past end)
        attrib_dir_count + 1,
        attrib_file_count,      # file start
        attrib_file_count + 1,  # file end
    )

    # ---- File entries ----
    for ei in all_file_entries:
        data_hdr += struct.pack("<5I",
            ei["nameOff"], ei["dataOff"], ei["storeLen"], ei["length"], ei["modified"])
        data_hdr += struct.pack("<BB", ei["verType"], ei["storType"])
        data_hdr += struct.pack("<I", ei["crc"])
        data_hdr += struct.pack("<I", ei["pad"])

    # Name table
    data_hdr += name_table

    # Hash block
    data_hdr += hash_payload

    data_hdr = bytes(data_hdr)
    data_hdr_size = len(data_hdr)
    data_offset = HEADER_SIZE + data_hdr_size + SIG_PAD_SIZE

    # ---- File header ----
    nice = guid.encode("utf-16-le")
    hdr = b"_ARCHIVE"
    hdr += struct.pack("<H", 7)
    hdr += struct.pack("<H", 0)
    hdr += nice[:128].ljust(128, b"\x00")
    hdr += struct.pack("<I", data_hdr_size)
    hdr += struct.pack("<I", data_offset)
    hdr += struct.pack("<I", 1)

    # ---- Write ----
    with open(output_path, "wb") as f:
        f.write(hdr)
        f.write(data_hdr)
        f.write(b"\x00" * SIG_PAD_SIZE)
        for blob in all_file_blobs:
            f.write(blob)

    total = os.path.getsize(output_path)
    print(f"\nWritten: {output_path} ({total:,} bytes)")
    print(f"  GUID: {guid}")
    print(f"  TOC 'attrib': {len(attrib_dirs)} dirs, {len(attrib_files)} files")
    print(f"  TOC 'info': 1 dir, 1 file ({info_filename})")
    print(f"  Install to: mods/tuning/ or mods/tuning/subscriptions/")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    attrib_folder = sys.argv[1]
    output_path = sys.argv[2]
    mod_name = sys.argv[3] if len(sys.argv) > 3 else "Test Mod"
    mod_desc = sys.argv[4] if len(sys.argv) > 4 else ""

    build_tuning_sga(attrib_folder, output_path, mod_name, mod_desc)
