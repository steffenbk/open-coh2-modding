"""Check stock attrib SGA to see how paths are structured inside TOCs."""
import struct, sys, os

def check_sga(path):
    with open(path, "rb") as f:
        data = f.read(65536)  # Read first 64KB (enough for headers/metadata)

    if data[:8] != b"_ARCHIVE":
        print(f"Not an SGA file: {path}")
        return

    version = struct.unpack_from("<H", data, 8)[0]
    print(f"\n{'='*60}")
    print(f"File: {os.path.basename(path)}")
    print(f"Size: {os.path.getsize(path):,} bytes")
    print(f"Version: {version}")

    data_hdr_size = struct.unpack_from("<I", data, 140)[0]
    data_offset = struct.unpack_from("<I", data, 144)[0]
    print(f"Data header size: {data_hdr_size}")
    print(f"Data offset: {data_offset}")

    dh = 152  # data header start

    # 5 section info blocks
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

    abs_toc = dh + toc_off
    abs_dir = dh + dir_off
    abs_file = dh + file_off
    abs_name = dh + name_off

    # Try to determine TOC entry size
    if toc_count > 0:
        toc_total_bytes = dir_off - toc_off
        toc_entry_size = toc_total_bytes // toc_count
        print(f"\n  TOC entry size: {toc_entry_size} bytes ({toc_total_bytes} / {toc_count})")
        print(f"  (148 = 64+64+20, 212 = 64+64+64+20)")

    def read_name(name_offset):
        if dh + name_off + name_offset >= len(data):
            return "<out of range>"
        start = abs_name + name_offset
        end = data.index(b"\x00", start) if b"\x00" in data[start:start+256] else start+256
        return data[start:end].decode("utf-8", errors="replace")

    # Read TOCs based on detected entry size
    print(f"\n=== {toc_count} TOCs ===")
    for i in range(toc_count):
        base = abs_toc + i * toc_entry_size
        if base + toc_entry_size > len(data):
            print(f"  TOC[{i}] - beyond read range")
            continue

        # Try both formats
        field1 = data[base:base+64].rstrip(b"\x00").decode("utf-8", errors="replace")
        field2 = data[base+64:base+128].rstrip(b"\x00").decode("utf-8", errors="replace")

        if toc_entry_size == 148:
            indices = struct.unpack_from("<5I", data, base + 128)
            print(f"  TOC[{i}] field1='{field1}' field2='{field2}' "
                  f"dirs=[{indices[0]}..{indices[1]}) files=[{indices[2]}..{indices[3]}) root={indices[4]}")
        elif toc_entry_size == 212:
            field3 = data[base+128:base+192].rstrip(b"\x00").decode("utf-8", errors="replace")
            indices = struct.unpack_from("<5I", data, base + 192)
            print(f"  TOC[{i}] field1='{field1}' field2='{field2}' field3='{field3}' "
                  f"dirs=[{indices[0]}..{indices[1]}) files=[{indices[2]}..{indices[3]}) root={indices[4]}")
        else:
            # Dump raw bytes to analyze
            print(f"  TOC[{i}] field1='{field1}' field2='{field2}'")
            remaining = data[base+128:base+toc_entry_size]
            print(f"    Raw remaining ({len(remaining)} bytes): {remaining.hex()}")

    # Read first 10 dirs
    dir_entry_size = 20  # standard
    print(f"\n=== First 10 of {dir_count} Dirs ===")
    for i in range(min(10, dir_count)):
        base = abs_dir + i * dir_entry_size
        if base + dir_entry_size > len(data):
            break
        name_o, sub_start, sub_end, f_start, f_end = struct.unpack_from("<5I", data, base)
        dname = read_name(name_o)
        print(f"  Dir[{i}] name='{dname}' subdirs=[{sub_start}..{sub_end}) files=[{f_start}..{f_end})")

    # Read first 10 files
    file_entry_size = 30
    print(f"\n=== First 10 of {file_count} Files ===")
    for i in range(min(10, file_count)):
        base = abs_file + i * file_entry_size
        if base + file_entry_size > len(data):
            break
        name_o = struct.unpack_from("<I", data, base)[0]
        fname = read_name(name_o)
        print(f"  File[{i}] '{fname}'")


# Check stock SGAs
stock_paths = [
    r"G:\SteamLibrary\steamapps\common\Company of Heroes 2\Archives\CoH2\GameData\attrib\attrib.sga",
    r"G:\SteamLibrary\steamapps\common\Company of Heroes 2\Archives\CoH2\Engine\Locale\English\English.sga",
]

# Also check any mod SGAs
mod_paths = [
    r"G:\SteamLibrary\steamapps\common\Company of Heroes 2\mods\gamemode\hago_japanese_test.sga",
]

for p in stock_paths + mod_paths:
    if os.path.exists(p):
        check_sga(p)
    else:
        print(f"\nNot found: {p}")
