"""Verify SGA structure - check if attrib TOC files are correctly stored."""
import struct, sys, zlib

def read_sga(path):
    with open(path, "rb") as f:
        data = f.read()

    # Header
    magic = data[:8]
    print(f"Magic: {magic}")
    version = struct.unpack_from("<H", data, 8)[0]
    print(f"Version: {version}")

    # GUID (UTF-16-LE, 128 bytes at offset 12)
    guid_raw = data[12:140]
    guid = guid_raw.decode("utf-16-le", errors="replace").rstrip("\x00")
    print(f"GUID: {guid}")

    data_hdr_size = struct.unpack_from("<I", data, 140)[0]
    data_offset = struct.unpack_from("<I", data, 144)[0]
    platform = struct.unpack_from("<I", data, 148)[0]
    print(f"Data header size: {data_hdr_size}")
    print(f"Data offset (file data starts): {data_offset}")
    print(f"Platform: {platform}")

    # Data header starts at 152
    dh = 152

    # 5 section info blocks (8 bytes each = offset, count)
    sections = []
    for i in range(5):
        off, cnt = struct.unpack_from("<II", data, dh + i*8)
        sections.append((off, cnt))
        names = ["TOC", "Dir", "File", "Name", "Hash"]
        print(f"  Section {i} ({names[i]}): offset={off} count={cnt}")

    toc_off, toc_count = sections[0]
    dir_off, dir_count = sections[1]
    file_off, file_count = sections[2]
    name_off, name_count = sections[3]
    hash_off, chunk_size = sections[4]

    # Absolute offsets within file (data header starts at 152)
    abs_toc = dh + toc_off
    abs_dir = dh + dir_off
    abs_file = dh + file_off
    abs_name = dh + name_off
    abs_hash = dh + hash_off

    def read_name(name_offset):
        start = abs_name + name_offset
        end = data.index(b"\x00", start)
        return data[start:end].decode("utf-8", errors="replace")

    # Read TOCs
    print(f"\n=== {toc_count} TOCs ===")
    tocs = []
    for i in range(toc_count):
        base = abs_toc + i * 148  # TOC_ENTRY_SIZE
        alias = data[base:base+64].rstrip(b"\x00").decode("utf-8")
        name = data[base+64:base+128].rstrip(b"\x00").decode("utf-8")
        dir_start, dir_end, file_start, file_end, root_dir = struct.unpack_from("<5I", data, base+128)
        print(f"  TOC[{i}] alias='{alias}' name='{name}' dirs=[{dir_start}..{dir_end}) files=[{file_start}..{file_end}) root={root_dir}")
        tocs.append({
            "alias": alias, "name": name,
            "dir_start": dir_start, "dir_end": dir_end,
            "file_start": file_start, "file_end": file_end,
            "root_dir": root_dir
        })

    # Read directories
    print(f"\n=== {dir_count} Directories ===")
    dirs = []
    for i in range(dir_count):
        base = abs_dir + i * 20
        name_o, sub_start, sub_end, f_start, f_end = struct.unpack_from("<5I", data, base)
        dname = read_name(name_o)
        print(f"  Dir[{i}] name='{dname}' subdirs=[{sub_start}..{sub_end}) files=[{f_start}..{f_end})")
        dirs.append({"name": dname, "sub_start": sub_start, "sub_end": sub_end,
                      "f_start": f_start, "f_end": f_end})

    # Read files
    print(f"\n=== {file_count} Files ===")
    files = []
    for i in range(file_count):
        base = abs_file + i * 30
        name_o, data_off, store_len, length, modified = struct.unpack_from("<5I", data, base)
        ver_type, stor_type = struct.unpack_from("<BB", data, base + 20)
        crc, pad = struct.unpack_from("<II", data, base + 22)
        fname = read_name(name_o)

        # Try to read and decompress the file
        abs_data = data_offset + data_off
        stored = data[abs_data:abs_data + store_len]

        status = "OK"
        extracted = None
        if stor_type == 2:  # zlib compressed
            try:
                extracted = zlib.decompress(stored)
                if len(extracted) != length:
                    status = f"SIZE_MISMATCH (got {len(extracted)}, expected {length})"
            except Exception as e:
                status = f"DECOMPRESS_ERROR: {e}"
        elif stor_type == 0:  # uncompressed
            extracted = stored
            if len(extracted) != length:
                status = f"SIZE_MISMATCH"
        else:
            status = f"UNKNOWN_STOR_TYPE={stor_type}"

        # Verify CRC
        actual_crc = zlib.crc32(stored) & 0xFFFFFFFF
        crc_ok = "CRC_OK" if actual_crc == crc else f"CRC_MISMATCH({actual_crc:#x} vs {crc:#x})"

        print(f"  File[{i}] '{fname}' dataOff={data_off} stored={store_len} raw={length} "
              f"ver={ver_type} stor={stor_type} {status} {crc_ok}")

        if extracted and fname.endswith(".rgd"):
            # Show first 32 bytes of RGD for format verification
            print(f"    RGD header: {extracted[:32].hex()}")
            # Check chunky magic
            if extracted[:12] == b"Relic Chunky":
                print(f"    -> Valid Relic Chunky header")
            else:
                print(f"    -> NOT a valid Relic Chunky file!")

        files.append({"name": fname, "data_off": data_off, "store_len": store_len,
                       "length": length, "extracted": extracted})

    # Print full paths for each file
    print(f"\n=== Full paths ===")
    for ti, toc in enumerate(tocs):
        print(f"\nTOC '{toc['alias']}':")
        for fi in range(toc["file_start"], toc["file_end"]):
            # Reconstruct path by finding parent dir
            f = files[fi]
            parent_dir = None
            for di in range(toc["dir_start"], toc["dir_end"]):
                d = dirs[di]
                if d["f_start"] <= fi < d["f_end"]:
                    parent_dir = d["name"]
                    break
            if parent_dir:
                full_path = f"{parent_dir}\\{f['name']}" if parent_dir else f['name']
            else:
                full_path = f['name']
            print(f"  {full_path}")


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "hago_stock_path_test/hago_japanese_test.sga"
    read_sga(path)
