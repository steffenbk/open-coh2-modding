"""
CoH2 SGA v7 archive generator.
Creates a v7 SGA matching the binary layout of community workshop maps.

Confirmed from reverse engineering 9 community SGAs:
- File header: 152 bytes (magic+ver_u16+plat_u16+NiceName_utf16_128+DataHdrSize+DataOffset+reserved)
- DataOffset = 152 + DataHdrSize + 256 (256-byte zero sig pad -> [Sig:0])
- Data header info block: 5 sections x (u32 offset, u32 count) = 40 bytes
- TOC entry: 148 bytes (alias[64] + name[64] + 5xu32)
- Dir entry: 20 bytes (nameOff[4] + subDirStart[4] + subDirEnd[4] + fileStart[4] + fileEnd[4])
  Dir name = FULL PATH (e.g. 'scenarios\\mp\\community\\testrangemap')
- File entry: 30 bytes (nameOff[4]+dataOff[4]+storeLen[4]+length[4]+modified[4]+verType[1]+storType[1]+crc[4]+pad[4])
  File name = filename only (e.g. 'testrangemap.info')
  crc = CRC32 of STORED (compressed) data
- Section 4 (hash block):
  verType=4: 20-byte SHA1 of compressed data
  verType=2: ceil(uncompressed_len/262144)*4 bytes allocated, CRC32 per 256KB chunk of compressed data
  verType=0,1: no hash entry
  Section 4 count field = 0x00040000 (262144, also = chunk size)

Usage: py make_v7_sga.py <input_folder> <output.sga> [toc_alias] [toc_name]
Example: py make_v7_sga.py C:\\test_assets test.sga data testscenario
"""

import struct, zlib, hashlib, os, sys, time, math


# Section 4 'count' field and chunk size - fixed constant in all observed v7 SGAs
SECTION4_CHUNK_SIZE = 0x40000  # 262144 bytes


def build_dir_tree(files):
    """
    Given list of (rel_path, full_path) with rel_path like 'scenarios/mp/community/map/file.info',
    build the directory tree.

    Returns:
      dirs: list of dir_name strings (full paths, backslash-separated, e.g. 'scenarios\\mp')
            Entry 0 is always '' (root).
      file_dirs: list of dir index for each file
    """
    dir_set = [""]  # root dir always first
    dir_index = {"": 0}

    for rel, _ in files:
        parts = rel.replace("\\", "/").split("/")
        # All path components except last are directory components
        for depth in range(1, len(parts)):
            path = "\\".join(parts[:depth])
            if path not in dir_index:
                dir_index[path] = len(dir_set)
                dir_set.append(path)

    # Sort dirs so parents always come before children (alphabetical works for consistent paths)
    # Keep root at index 0
    sorted_dirs = [""] + sorted(d for d in dir_set if d != "")
    dir_index = {d: i for i, d in enumerate(sorted_dirs)}

    return sorted_dirs, dir_index


def pack_sga_v7(input_folder, output_path, toc_alias="data", toc_name=None):
    if toc_name is None:
        toc_name = "archive_{:.0f}".format(time.time())

    # Collect files (recursive, sorted for determinism)
    files = []
    for root, dirs, fnames in os.walk(input_folder):
        dirs.sort()
        for fname in sorted(fnames):
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, input_folder).replace("\\", "/").lower()
            files.append((rel, full))

    print("Files to pack: {}".format(len(files)))
    if not files:
        print("ERROR: no files found in input folder")
        sys.exit(1)

    # Build directory tree
    dirs, dir_index = build_dir_tree(files)
    dir_count = len(dirs)
    file_count = len(files)

    # Map each file to its parent directory index
    file_parent = []
    for rel, _ in files:
        parts = rel.replace("\\", "/").split("/")
        if len(parts) == 1:
            parent_path = ""
        else:
            parent_path = "\\".join(parts[:-1])
        file_parent.append(dir_index[parent_path])

    # ---- Build name table ----
    # Community SGAs store:
    #   dir names as full backslash paths (root = empty string)
    #   file names as just the filename (no path)
    # Name table: dir names first, then file names.
    name_table = b""
    dir_name_offs = []
    for d in dirs:
        dir_name_offs.append(len(name_table))
        name_table += d.encode("utf-8") + b"\x00"

    file_name_offs = []
    for rel, _ in files:
        fname_only = rel.replace("\\", "/").split("/")[-1]
        file_name_offs.append(len(name_table))
        name_table += fname_only.encode("utf-8") + b"\x00"

    # ---- Layout constants (v7) ----
    DATA_HDR_INFO_SIZE = 40   # 5 sections x 8 bytes
    TOC_ENTRY_SIZE     = 148  # alias[64] + name[64] + 5xu32
    DIR_ENTRY_SIZE     = 20   # nameOff[4] + 4xu32
    FILE_ENTRY_SIZE    = 30   # nameOff[4]+dataOff[4]+storeLen[4]+length[4]+modified[4]+verType[1]+storType[1]+crc[4]+pad[4]

    toc_off  = DATA_HDR_INFO_SIZE
    dir_off  = toc_off  + TOC_ENTRY_SIZE
    file_off = dir_off  + DIR_ENTRY_SIZE  * dir_count
    name_off = file_off + FILE_ENTRY_SIZE * file_count

    name_count = dir_count + file_count

    # ---- Compress and collect file data ----
    file_data_blobs = []
    file_entry_info = []
    data_cursor = 0
    mod_time = int(time.time())

    for (rel, full), fname_off in zip(files, file_name_offs):
        raw = open(full, "rb").read()
        uncompressed_len = len(raw)

        # verType/storType conventions (from observed community SGAs):
        # storType=2, verType=4: text/script files (.info, .options, .scar) — zlib, SHA1 in section4
        # storType=1, verType=2: map geometry (.sgb) — zlib, chunk CRC32 in section4
        # storType=1, verType=1: markers (.scenariomarker) — zlib, no section4 hash
        # storType=1, verType=0: image files (.dds, .tga) — zlib, no section4 hash
        # storType=0, verType=0: uncompressed (when compression doesn't help)
        ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
        if ext == "sgb":
            ver_type = 2
        elif ext == "scenariomarker":
            ver_type = 1
        elif ext in ("dds", "tga", "png"):
            ver_type = 0
        elif ext == "prefabdata":
            ver_type = 0
        else:
            ver_type = 4  # .info, .options, .scar, etc.

        compressed = zlib.compress(raw, 9)
        if len(compressed) < uncompressed_len:
            store_data   = compressed
            store_len    = len(compressed)
            storage_type = 2 if ver_type == 4 else 1
        else:
            store_data   = raw
            store_len    = uncompressed_len
            storage_type = 0

        # crc field = CRC32 of the STORED (compressed or raw) data
        crc32 = zlib.crc32(store_data) & 0xFFFFFFFF

        file_entry_info.append({
            "nameOff":  fname_off,
            "dataOff":  data_cursor,
            "storeLen": store_len,
            "length":   uncompressed_len,
            "modified": mod_time,
            "verType":  ver_type,
            "storType": storage_type,
            "crc":      crc32,
            "store_data": store_data,
        })
        file_data_blobs.append(store_data)
        data_cursor += store_len
        print("  {} ({} -> {} bytes, st={} vt={})".format(
            rel, uncompressed_len, store_len, storage_type, ver_type))

    # ---- Build section 4 (hash block) ----
    # Allocation: verType determines hash type and size
    #   verType=4: 20 bytes (SHA1 of compressed data)
    #   verType=2: ceil(uncompressed_len / 262144) * 4 bytes (CRC32 per 256KB chunk of compressed)
    #   verType=0,1: 0 bytes (no hash)
    # pad field = byte offset into section4 where this file's hash starts
    s4_cursor = 0
    for ei in file_entry_info:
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
    for ei in file_entry_info:
        vt = ei["verType"]
        sd = ei["store_data"]
        if vt == 4:
            # SHA1 of compressed data
            sha1 = hashlib.sha1(sd).digest()
            hash_payload[ei["pad"]:ei["pad"]+20] = sha1
        elif vt == 2:
            # CRC32 per 256KB chunk of compressed data
            off = ei["pad"]
            for chunk_start in range(0, len(sd), SECTION4_CHUNK_SIZE):
                chunk = sd[chunk_start:chunk_start + SECTION4_CHUNK_SIZE]
                struct.pack_into("<I", hash_payload, off, zlib.crc32(chunk) & 0xFFFFFFFF)
                off += 4

    # Clean up store_data references (no longer needed)
    for ei in file_entry_info:
        del ei["store_data"]

    hash_off = name_off + len(name_table)

    # ---- Build data header ----
    data_hdr = bytearray()

    # Info block (40 bytes): 5 sections x (u32 offset, u32 count)
    data_hdr += struct.pack("<II", toc_off,  1)                       # TOC
    data_hdr += struct.pack("<II", dir_off,  dir_count)               # Dirs
    data_hdr += struct.pack("<II", file_off, file_count)              # Files
    data_hdr += struct.pack("<II", name_off, name_count)              # Names
    data_hdr += struct.pack("<II", hash_off, SECTION4_CHUNK_SIZE)     # Hash

    assert len(data_hdr) == DATA_HDR_INFO_SIZE

    # TOC entry (148 bytes)
    alias_b = toc_alias.lower().encode("utf-8")[:63].ljust(64, b"\x00")
    name_b  = toc_name.lower().encode("utf-8")[:63].ljust(64, b"\x00")
    data_hdr += alias_b
    data_hdr += name_b
    data_hdr += struct.pack("<5I",
        0,           # folderStartIndex
        dir_count,   # folderEndIndex
        0,           # fileStartIndex
        file_count,  # fileEndIndex
        0,           # folderRootIndex
    )

    assert len(data_hdr) == DATA_HDR_INFO_SIZE + TOC_ENTRY_SIZE

    # Build per-dir child ranges
    def get_parent(d):
        if "\\" not in d:
            return "" if d else None
        return "\\".join(d.split("\\")[:-1])

    dir_children = [[] for _ in range(dir_count)]
    for i, d in enumerate(dirs):
        if i == 0:
            continue
        p = get_parent(d)
        if p in dir_index:
            dir_children[dir_index[p]].append(i)

    dir_file_lists = [[] for _ in range(dir_count)]
    for fi, di in enumerate(file_parent):
        dir_file_lists[di].append(fi)

    dir_file_start = [-1] * dir_count
    dir_file_end   = [-1] * dir_count
    for fi, di in enumerate(file_parent):
        if dir_file_start[di] == -1:
            dir_file_start[di] = fi
        dir_file_end[di] = fi + 1
    for di in range(dir_count):
        if dir_file_start[di] == -1:
            dir_file_start[di] = 0
            dir_file_end[di]   = 0

    dir_subdir_start = [-1] * dir_count
    dir_subdir_end   = [-1] * dir_count
    for di in range(dir_count):
        children = dir_children[di]
        if children:
            dir_subdir_start[di] = min(children)
            dir_subdir_end[di]   = max(children) + 1
        else:
            dir_subdir_start[di] = dir_count
            dir_subdir_end[di]   = dir_count

    # Dir entries (20 bytes each)
    for i in range(dir_count):
        data_hdr += struct.pack("<5I",
            dir_name_offs[i],
            dir_subdir_start[i],
            dir_subdir_end[i],
            dir_file_start[i],
            dir_file_end[i],
        )

    assert len(data_hdr) == DATA_HDR_INFO_SIZE + TOC_ENTRY_SIZE + DIR_ENTRY_SIZE * dir_count

    # File entries (30 bytes each)
    for ei in file_entry_info:
        data_hdr += struct.pack("<5I",
            ei["nameOff"],
            ei["dataOff"],
            ei["storeLen"],
            ei["length"],
            ei["modified"],
        )
        data_hdr += struct.pack("<BB", ei["verType"], ei["storType"])
        data_hdr += struct.pack("<I",  ei["crc"])
        data_hdr += struct.pack("<I",  ei["pad"])

    assert len(data_hdr) == DATA_HDR_INFO_SIZE + TOC_ENTRY_SIZE + DIR_ENTRY_SIZE * dir_count + FILE_ENTRY_SIZE * file_count

    # Name table
    data_hdr += name_table

    assert len(data_hdr) == hash_off

    # Section 4 (hash block)
    data_hdr += hash_payload

    data_hdr = bytes(data_hdr)

    # ---- Build file header (152 bytes) ----
    HEADER_SIZE         = 152
    SIG_PAD_SIZE        = 256
    data_hdr_size       = len(data_hdr)
    data_offset_in_file = HEADER_SIZE + data_hdr_size + SIG_PAD_SIZE

    hdr = b"_ARCHIVE"
    hdr += struct.pack("<H", 7)                      # version u16 = 7
    hdr += struct.pack("<H", 0)                      # platform u16 = 0 (PC)
    nice = toc_name.encode("utf-16-le")
    hdr += nice[:128].ljust(128, b"\x00")            # NiceName UTF-16 (128 bytes)
    hdr += struct.pack("<I", data_hdr_size)          # DataHdrSize
    hdr += struct.pack("<I", data_offset_in_file)    # DataOffset
    hdr += struct.pack("<I", 1)                      # reserved

    assert len(hdr) == HEADER_SIZE, "Header size wrong: {}".format(len(hdr))

    # ---- Write output ----
    with open(output_path, "wb") as f:
        f.write(hdr)
        f.write(data_hdr)
        f.write(b"\x00" * SIG_PAD_SIZE)
        for blob in file_data_blobs:
            f.write(blob)

    total = os.path.getsize(output_path)
    print("\nWritten: {} ({} bytes)".format(output_path, total))
    print("  Header:      {} bytes".format(HEADER_SIZE))
    print("  Data header: {} bytes".format(data_hdr_size))
    print("  Sig pad:     {} bytes (zeros -> [Sig:0])".format(SIG_PAD_SIZE))
    print("  File data:   {} bytes".format(data_cursor))
    print("  Section4:    {} bytes".format(len(hash_payload)))
    print("  Dirs: {}  Files: {}".format(dir_count, file_count))
    for i, d in enumerate(dirs):
        fs, fe = dir_file_start[i], dir_file_end[i]
        ss, se = dir_subdir_start[i], dir_subdir_end[i]
        print("    dir[{}] {!r} subdirs=[{}..{}] files=[{}..{}]".format(
            i, d, ss, se, fs, fe))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    input_folder = sys.argv[1]
    output_path  = sys.argv[2]
    toc_alias    = sys.argv[3] if len(sys.argv) > 3 else "data"
    toc_name     = sys.argv[4] if len(sys.argv) > 4 else None
    pack_sga_v7(input_folder, output_path, toc_alias, toc_name)
