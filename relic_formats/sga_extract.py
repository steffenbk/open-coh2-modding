"""
SGA v7 archive extractor for Company of Heroes 2.

Parses the SGA v7 header, TOC, directory tree, and file entries.
Supports listing contents, extracting all or filtered files.

Usage:
  py sga_extract.py <archive.sga> --list                    # List all files
  py sga_extract.py <archive.sga> --list "*.rgd"            # List matching files
  py sga_extract.py <archive.sga> --extract <output_dir>    # Extract all
  py sga_extract.py <archive.sga> --extract <output_dir> "*.rgd"  # Extract matching
  py sga_extract.py <archive.sga> --info                    # Show archive info
"""

import struct
import zlib
import sys
import os
import fnmatch


# ---- SGA v7 constants ----
HEADER_SIZE = 152
SIG_PAD_SIZE = 256
DATA_HDR_INFO_SIZE = 40
TOC_ENTRY_SIZE = 148
DIR_ENTRY_SIZE = 20
FILE_ENTRY_SIZE = 30


def read_header(f):
    """Parse the 152-byte SGA v7 file header."""
    f.seek(0)
    buf = f.read(HEADER_SIZE)
    if len(buf) < HEADER_SIZE:
        raise ValueError(f"File too small for SGA header ({len(buf)} bytes)")

    magic = buf[0:8]
    if magic != b"_ARCHIVE":
        raise ValueError(f"Not an SGA file (magic: {magic!r})")

    version = struct.unpack_from("<H", buf, 8)[0]
    platform = struct.unpack_from("<H", buf, 10)[0]

    # NiceName: 128 bytes UTF-16LE at offset 12
    nice_raw = buf[12:140]
    null_pos = nice_raw.find(b"\x00\x00")
    if null_pos >= 0 and null_pos % 2 == 0:
        nice_name = nice_raw[:null_pos].decode("utf-16-le", errors="replace")
    else:
        nice_name = nice_raw.decode("utf-16-le", errors="replace").rstrip("\x00")

    data_hdr_size = struct.unpack_from("<I", buf, 140)[0]
    data_offset = struct.unpack_from("<I", buf, 144)[0]
    reserved = struct.unpack_from("<I", buf, 148)[0]

    return {
        "version": version,
        "platform": platform,
        "nice_name": nice_name,
        "data_hdr_size": data_hdr_size,
        "data_offset": data_offset,
        "reserved": reserved,
    }


def read_data_header(f, hdr):
    """Parse data header: info block, TOC, dirs, files, names."""
    f.seek(HEADER_SIZE)
    data_hdr = f.read(hdr["data_hdr_size"])

    # Info block: 5 sections x (u32 offset, u32 count)
    sections = []
    for i in range(5):
        off, cnt = struct.unpack_from("<II", data_hdr, i * 8)
        sections.append((off, cnt))

    toc_off, toc_count = sections[0]
    dir_off, dir_count = sections[1]
    file_off, file_count = sections[2]
    name_off, name_count = sections[3]
    hash_off, hash_chunk_size = sections[4]

    # Parse TOC entries
    tocs = []
    for i in range(toc_count):
        base = toc_off + i * TOC_ENTRY_SIZE
        alias = data_hdr[base:base+64].split(b"\x00")[0].decode("utf-8", errors="replace")
        name = data_hdr[base+64:base+128].split(b"\x00")[0].decode("utf-8", errors="replace")
        folder_start, folder_end, file_start, file_end, folder_root = struct.unpack_from("<5I", data_hdr, base + 128)
        tocs.append({
            "alias": alias,
            "name": name,
            "folder_start": folder_start,
            "folder_end": folder_end,
            "file_start": file_start,
            "file_end": file_end,
            "folder_root": folder_root,
        })

    # Parse directory entries
    dirs = []
    for i in range(dir_count):
        base = dir_off + i * DIR_ENTRY_SIZE
        name_offset, subdir_start, subdir_end, fstart, fend = struct.unpack_from("<5I", data_hdr, base)
        dirs.append({
            "name_offset": name_offset,
            "subdir_start": subdir_start,
            "subdir_end": subdir_end,
            "file_start": fstart,
            "file_end": fend,
        })

    # Parse file entries
    files = []
    for i in range(file_count):
        base = file_off + i * FILE_ENTRY_SIZE
        name_offset, data_off, store_len, length, modified = struct.unpack_from("<5I", data_hdr, base)
        ver_type, stor_type = struct.unpack_from("<BB", data_hdr, base + 20)
        crc, pad = struct.unpack_from("<II", data_hdr, base + 22)
        files.append({
            "name_offset": name_offset,
            "data_offset": data_off,
            "store_len": store_len,
            "length": length,
            "modified": modified,
            "ver_type": ver_type,
            "stor_type": stor_type,
            "crc": crc,
            "hash_offset": pad,
        })

    # Parse name table (null-terminated UTF-8 strings)
    name_data = data_hdr[name_off:]

    def get_name(offset):
        end = name_data.find(b"\x00", offset)
        if end < 0:
            end = len(name_data)
        return name_data[offset:end].decode("utf-8", errors="replace")

    # Resolve directory names
    for d in dirs:
        d["name"] = get_name(d["name_offset"])

    # Resolve file names
    for fl in files:
        fl["name"] = get_name(fl["name_offset"])

    return {
        "tocs": tocs,
        "dirs": dirs,
        "files": files,
        "data_offset": hdr["data_offset"],
    }


def build_file_paths(parsed):
    """Build full paths for each file by combining directory path + filename."""
    dirs = parsed["dirs"]
    files = parsed["files"]

    # Build dir index: which dir owns which files
    file_paths = [""] * len(files)

    for d in dirs:
        dir_path = d["name"]
        for fi in range(d["file_start"], d["file_end"]):
            if fi < len(files):
                if dir_path:
                    file_paths[fi] = dir_path + "\\" + files[fi]["name"]
                else:
                    file_paths[fi] = files[fi]["name"]

    return file_paths


def extract_file(f, file_entry, data_base_offset):
    """Extract a single file, decompressing if needed."""
    abs_offset = data_base_offset + file_entry["data_offset"]
    f.seek(abs_offset)
    stored = f.read(file_entry["store_len"])

    if file_entry["stor_type"] == 0:
        # Uncompressed
        return stored
    elif file_entry["stor_type"] in (1, 2):
        # zlib compressed
        try:
            return zlib.decompress(stored)
        except zlib.error as e:
            # Try raw deflate (no header)
            try:
                return zlib.decompress(stored, -15)
            except zlib.error:
                raise ValueError(f"Failed to decompress {file_entry['name']}: {e}")
    else:
        raise ValueError(f"Unknown storage type {file_entry['stor_type']} for {file_entry['name']}")


def match_pattern(path, pattern):
    """Match a file path against a glob pattern (case-insensitive)."""
    path_lower = path.lower().replace("\\", "/")
    pattern_lower = pattern.lower().replace("\\", "/")

    # Support both "*.rgd" and "attrib/*.rgd" style patterns
    if "/" not in pattern_lower:
        # Match against filename only
        filename = path_lower.rsplit("/", 1)[-1]
        return fnmatch.fnmatch(filename, pattern_lower)
    else:
        return fnmatch.fnmatch(path_lower, pattern_lower)


def cmd_info(sga_path):
    """Show archive info."""
    with open(sga_path, "rb") as f:
        hdr = read_header(f)
        parsed = read_data_header(f, hdr)

    print(f"Archive: {sga_path}")
    print(f"  Version: {hdr['version']}")
    print(f"  Platform: {hdr['platform']}")
    print(f"  NiceName: {hdr['nice_name']}")
    print(f"  DataHdrSize: {hdr['data_hdr_size']}")
    print(f"  DataOffset: 0x{hdr['data_offset']:x}")
    print()

    for i, toc in enumerate(parsed["tocs"]):
        print(f"  TOC[{i}]: alias={toc['alias']!r} name={toc['name']!r}")
        print(f"    Dirs: {toc['folder_start']}-{toc['folder_end']} ({toc['folder_end']-toc['folder_start']})")
        print(f"    Files: {toc['file_start']}-{toc['file_end']} ({toc['file_end']-toc['file_start']})")

    print(f"\n  Total dirs: {len(parsed['dirs'])}")
    print(f"  Total files: {len(parsed['files'])}")

    # Size stats
    total_stored = sum(fe["store_len"] for fe in parsed["files"])
    total_uncomp = sum(fe["length"] for fe in parsed["files"])
    print(f"  Total stored: {total_stored:,} bytes")
    print(f"  Total uncompressed: {total_uncomp:,} bytes")
    if total_uncomp > 0:
        print(f"  Compression ratio: {total_stored/total_uncomp:.1%}")


def cmd_list(sga_path, pattern=None):
    """List files in the archive."""
    with open(sga_path, "rb") as f:
        hdr = read_header(f)
        parsed = read_data_header(f, hdr)

    file_paths = build_file_paths(parsed)
    count = 0

    for i, path in enumerate(file_paths):
        if pattern and not match_pattern(path, pattern):
            continue
        fe = parsed["files"][i]
        st = "raw" if fe["stor_type"] == 0 else "zlib"
        print(f"  [{i:5d}] {path}  ({fe['length']:,} bytes, {st})")
        count += 1

    print(f"\n{count} files" + (f" matching '{pattern}'" if pattern else ""))


def cmd_extract(sga_path, output_dir, pattern=None):
    """Extract files from the archive."""
    with open(sga_path, "rb") as f:
        hdr = read_header(f)
        parsed = read_data_header(f, hdr)
        file_paths = build_file_paths(parsed)
        data_base = hdr["data_offset"]

        count = 0
        errors = 0

        for i, path in enumerate(file_paths):
            if pattern and not match_pattern(path, pattern):
                continue

            fe = parsed["files"][i]
            out_path = os.path.join(output_dir, path.replace("\\", os.sep))
            out_dir = os.path.dirname(out_path)

            os.makedirs(out_dir, exist_ok=True)

            try:
                data = extract_file(f, fe, data_base)

                # Verify length
                if len(data) != fe["length"]:
                    print(f"  WARNING: {path} expected {fe['length']} bytes, got {len(data)}")

                with open(out_path, "wb") as out:
                    out.write(data)

                count += 1
                if count % 500 == 0:
                    print(f"  Extracted {count} files...")

            except Exception as e:
                print(f"  ERROR: {path}: {e}")
                errors += 1

    print(f"\nExtracted {count} files to {output_dir}")
    if errors:
        print(f"  {errors} errors")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    sga_path = sys.argv[1]

    if sys.argv[2] == "--info":
        cmd_info(sga_path)
    elif sys.argv[2] == "--list":
        pattern = sys.argv[3] if len(sys.argv) > 3 else None
        cmd_list(sga_path, pattern)
    elif sys.argv[2] == "--extract":
        if len(sys.argv) < 4:
            print("Usage: sga_extract.py <archive.sga> --extract <output_dir> [pattern]")
            sys.exit(1)
        output_dir = sys.argv[3]
        pattern = sys.argv[4] if len(sys.argv) > 4 else None
        cmd_extract(sga_path, output_dir, pattern)
    else:
        print(__doc__)
        sys.exit(1)
