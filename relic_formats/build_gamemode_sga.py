"""
Build CoH2 gamemode mod SGAs for adding new entity blueprints.

Produces TWO archives:
  <output>_attrib.sga  -> for [attrib:common] (attrib + info + locale TOCs)
  <output>_data.sga    -> for [data:common]   (data TOC only)

Split is required because [attrib:common] validates ALL TOCs and only
permits .rgd in the attrib TOC, and .dds/.gfx/.ai/.squadai/.abp in
the data TOC.  Win condition files (.win, .scar) are NOT permitted
there, so they must live in a separate archive loaded via [data:common].

Usage:
  py build_gamemode_sga.py <attrib_folder> <output_base> <mod_name> [mod_description]

Example:
  py build_gamemode_sga.py attrib_src mods/gamemode/hago_japanese "Ha-Go Test"
  -> mods/gamemode/hago_japanese_attrib.sga
  -> mods/gamemode/hago_japanese_data.sga
"""

# CONFIRMED (2026-03-19): Stock AttribArchive.sga stores files at
# attrib\ebps\races\soviet\vehicles\t_34\t_34_76_mp.rgd  (prefix is "attrib\")
# All .rgd files in stock SGA start with "attrib\" inside the attrib TOC.
# build_gamemode_sga.py attrib_folder arg must point to: the PARENT folder that
# contains the "attrib/" subdirectory (e.g. C:\tmp\hago_mod\), NOT to attrib/ itself.
# If pointed at the parent, collect_files() produces rel="attrib/ebps/..." -> stored
# as "attrib\ebps\..." inside the TOC, matching stock. Pointing at attrib/ itself
# would produce rel="ebps/..." which does NOT match stock and will not be found.

import struct, zlib, hashlib, os, sys, time, math, uuid


SECTION4_CHUNK_SIZE = 0x40000  # 262144 bytes
HEADER_SIZE = 152
SIG_PAD_SIZE = 256
DATA_HDR_INFO_SIZE = 40
TOC_ENTRY_SIZE = 148
DIR_ENTRY_SIZE = 20
FILE_ENTRY_SIZE = 30


def sga_order_key(rel):
    """Sort key giving Relic's SGA file order (measured on the stock AttribArchive, 2026-10-03):
    pre-order walk of the folder tree, each folder's own files first, then its subfolders,
    alphabetically. Every folder's files and every folder's subfolders end up contiguous."""
    parts = rel.lower().split("/")
    return tuple((1, p) for p in parts[:-1]) + ((0, parts[-1]),)


def collect_files(folder):
    """Collect files recursively, return list of (rel_path, full_path) in SGA order."""
    files = []
    for root, dirs, fnames in os.walk(folder):
        for fname in fnames:
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, folder).replace("\\", "/").lower()
            files.append((rel, full))
    files.sort(key=lambda f: sga_order_key(f[0]))
    return files


def build_toc_tree(file_rels):
    """Build directory tree from file rel paths. Returns (dirs, dir_index, file_parents).
    All indices are LOCAL to this TOC (0-based).

    Layout matches Relic's archives: walking the tree from the root, each folder's direct
    subfolders get one contiguous block of indices, handed out as the folder is visited.
    file_rels must already be in SGA order (sga_order_key); this is checked, because a
    folder whose files or subfolders are not contiguous makes the game see a broken tree
    (the old alphabetical layout did exactly that once a folder had two subfolders)."""
    if [sga_order_key(r) for r in file_rels] != sorted(sga_order_key(r) for r in file_rels):
        raise ValueError("file_rels are not in SGA order - sort them with sga_order_key first")

    children = {"": set()}
    for rel in file_rels:
        parts = rel.lower().split("/")
        parent = ""
        for depth in range(1, len(parts)):
            path = "\\".join(parts[:depth])
            children.setdefault(parent, set()).add(path)
            children.setdefault(path, set())
            parent = path

    dirs = [""]

    def visit(d):
        kids = sorted(children[d], key=lambda p: p.split("\\")[-1])
        dirs.extend(kids)
        for k in kids:
            visit(k)

    visit("")
    dir_index = {d: i for i, d in enumerate(dirs)}

    file_parents = []
    for rel in file_rels:
        parts = rel.lower().split("/")
        file_parents.append(dir_index["\\".join(parts[:-1]) if len(parts) > 1 else ""])

    # Self-check: each folder's files and subfolders must be contiguous.
    for di, d in enumerate(dirs):
        own = [fi for fi, p in enumerate(file_parents) if p == di]
        if own and own != list(range(own[0], own[-1] + 1)):
            raise ValueError(f"files of folder '{d}' are not contiguous")
        kids = sorted(dir_index[k] for k in children[d])
        if kids and kids != list(range(kids[0], kids[-1] + 1)):
            raise ValueError(f"subfolders of '{d}' are not contiguous")
    return dirs, dir_index, file_parents


def build_dir_entries(dirs, dir_index, file_parents, dir_name_offs,
                      global_dir_offset, global_file_offset):
    """Build directory entry bytes for a TOC.
    global_dir_offset: added to all sub-dir indices
    global_file_offset: added to all file indices
    """
    def get_parent(d):
        if "\\" not in d:
            return "" if d else None
        return "\\".join(d.split("\\")[:-1])

    # Build child lists (local indices)
    children = [[] for _ in range(len(dirs))]
    for i, d in enumerate(dirs):
        if i == 0:
            continue
        p = get_parent(d)
        if p in dir_index:
            children[dir_index[p]].append(i)

    # File ranges per dir (local file indices)
    file_start = [-1] * len(dirs)
    file_end = [-1] * len(dirs)
    for fi, di in enumerate(file_parents):
        if file_start[di] == -1:
            file_start[di] = fi
        file_end[di] = fi + 1
    for di in range(len(dirs)):
        if file_start[di] == -1:
            file_start[di] = 0
            file_end[di] = 0

    # Subdir ranges per dir (local dir indices)
    sub_start = [0] * len(dirs)
    sub_end = [0] * len(dirs)
    for di in range(len(dirs)):
        ch = children[di]
        if ch:
            sub_start[di] = min(ch)
            sub_end[di] = max(ch) + 1
        else:
            # Point to past-end of this TOC's dirs
            sub_start[di] = len(dirs)
            sub_end[di] = len(dirs)

    # Write entries with global offsets
    result = bytearray()
    for i in range(len(dirs)):
        result += struct.pack("<5I",
            dir_name_offs[i],
            sub_start[i] + global_dir_offset,
            sub_end[i] + global_dir_offset,
            file_start[i] + global_file_offset,
            file_end[i] + global_file_offset,
        )
    return result


def write_sga(output_path, guid, toc_specs, file_contents):
    """Write a complete SGA v7 archive.

    toc_specs: list of {
        "name": str, "alias": str,
        "dirs": list[str], "dir_index": dict, "file_parents": list[int],
        "file_rels": list[str],  # for name table (filename only)
        "file_indices": list[int],  # indices into file_contents
    }
    file_contents: list of bytes (raw uncompressed data), indexed by file_indices
    """
    mod_time = int(time.time())

    # Compute global counts
    total_dirs = sum(len(t["dirs"]) for t in toc_specs)
    total_files = sum(len(t["file_indices"]) for t in toc_specs)

    # Build name table and collect per-TOC name offsets
    name_table = b""
    for t in toc_specs:
        t["_dir_name_offs"] = []
        for d in t["dirs"]:
            t["_dir_name_offs"].append(len(name_table))
            name_table += d.encode("utf-8") + b"\x00"
        t["_file_name_offs"] = []
        for rel in t["file_rels"]:
            fname_only = rel.split("/")[-1]
            t["_file_name_offs"].append(len(name_table))
            name_table += fname_only.encode("utf-8") + b"\x00"

    total_name_count = sum(len(t["dirs"]) + len(t["file_indices"]) for t in toc_specs)

    # Layout
    toc_count = len(toc_specs)
    toc_off = DATA_HDR_INFO_SIZE
    dir_off = toc_off + TOC_ENTRY_SIZE * toc_count
    file_off = dir_off + DIR_ENTRY_SIZE * total_dirs
    name_off = file_off + FILE_ENTRY_SIZE * total_files

    # Compress files (deduplicate by index)
    compressed_cache = {}
    all_file_entries = []
    all_file_blobs = []
    data_cursor = 0

    for t in toc_specs:
        for local_fi, global_fi in enumerate(t["file_indices"]):
            raw_data = file_contents[global_fi]
            if global_fi in compressed_cache:
                entry = dict(compressed_cache[global_fi])
                entry["nameOff"] = t["_file_name_offs"][local_fi]
                all_file_entries.append(entry)
                continue

            # SGA v7 uses zlib-wrapped deflate (same as stock archives).
            # CRC is of the compressed/stored data (verified against stock AttribArchive.sga).
            compressed = zlib.compress(raw_data, 9)
            if len(compressed) < len(raw_data):
                store_data = compressed
                stor_type = 2
            else:
                store_data = raw_data
                stor_type = 0
            crc32 = zlib.crc32(store_data) & 0xFFFFFFFF
            entry = {
                "nameOff": t["_file_name_offs"][local_fi],
                "dataOff": data_cursor,
                "storeLen": len(store_data),
                "length": len(raw_data),
                "modified": mod_time,
                "verType": 4,
                "storType": stor_type,
                "crc": crc32,
                "store_data": store_data,
            }
            compressed_cache[global_fi] = dict(entry)
            all_file_entries.append(entry)
            all_file_blobs.append(store_data)
            data_cursor += len(store_data)

    # Section 4 (SHA1 hashes) - verified against stock AttribArchive.sga (2026-03-19).
    # Each file gets ceil(rawLen / blocksize) hash slots (20 bytes each).
    # SHA-1 is computed per blocksize chunk of STORED (on-disk) data.
    # For compressed files where storeLen < blocksize but rawLen > blocksize,
    # only slot[0] has a real hash; remaining slots are zero-filled.
    s4_cursor = 0
    for ei in all_file_entries:
        ei["pad"] = s4_cursor
        raw_len = ei["length"]
        num_slots = max(1, math.ceil(raw_len / SECTION4_CHUNK_SIZE)) if raw_len > 0 else 0
        ei["_num_slots"] = num_slots
        s4_cursor += num_slots * 20

    hash_payload = bytearray(s4_cursor)
    for ei in all_file_entries:
        sd = ei["store_data"]
        num_slots = ei["_num_slots"]
        if num_slots == 0:
            continue
        # Hash each blocksize chunk of stored data
        for slot in range(num_slots):
            chunk_start = slot * SECTION4_CHUNK_SIZE
            chunk_end = min(chunk_start + SECTION4_CHUNK_SIZE, len(sd))
            if chunk_start < len(sd):
                sha1 = hashlib.sha1(sd[chunk_start:chunk_end]).digest()
            else:
                sha1 = b"\x00" * 20  # zero-fill past stored data
            off = ei["pad"] + slot * 20
            hash_payload[off:off+20] = sha1

    for ei in all_file_entries:
        del ei["store_data"]
        del ei["_num_slots"]

    hash_off = name_off + len(name_table)

    # Data header
    data_hdr = bytearray()
    data_hdr += struct.pack("<II", toc_off, toc_count)
    data_hdr += struct.pack("<II", dir_off, total_dirs)
    data_hdr += struct.pack("<II", file_off, total_files)
    data_hdr += struct.pack("<II", name_off, total_name_count)
    data_hdr += struct.pack("<II", hash_off, SECTION4_CHUNK_SIZE)

    # TOC entries
    g_dir = 0
    g_file = 0
    for t in toc_specs:
        nd = len(t["dirs"])
        nf = len(t["file_indices"])
        data_hdr += t["alias"].encode("utf-8").ljust(64, b"\x00")
        data_hdr += t["name"].encode("utf-8").ljust(64, b"\x00")
        data_hdr += struct.pack("<5I", g_dir, g_dir + nd, g_file, g_file + nf, g_dir)
        t["_g_dir"] = g_dir
        t["_g_file"] = g_file
        g_dir += nd
        g_file += nf

    # Dir entries
    for t in toc_specs:
        data_hdr += build_dir_entries(
            t["dirs"], t["dir_index"], t["file_parents"],
            t["_dir_name_offs"], t["_g_dir"], t["_g_file"])

    # File entries
    for ei in all_file_entries:
        data_hdr += struct.pack("<5I",
            ei["nameOff"], ei["dataOff"], ei["storeLen"], ei["length"], ei["modified"])
        data_hdr += struct.pack("<BB", ei["verType"], ei["storType"])
        data_hdr += struct.pack("<I", ei["crc"])
        data_hdr += struct.pack("<I", ei["pad"])

    data_hdr += name_table
    data_hdr += hash_payload
    data_hdr = bytes(data_hdr)
    data_hdr_size = len(data_hdr)
    data_offset = HEADER_SIZE + data_hdr_size + SIG_PAD_SIZE

    # File header
    nice = guid.encode("utf-16-le")
    hdr = b"_ARCHIVE"
    hdr += struct.pack("<H", 7)
    hdr += struct.pack("<H", 0)
    hdr += nice[:128].ljust(128, b"\x00")
    hdr += struct.pack("<I", data_hdr_size)
    hdr += struct.pack("<I", data_offset)
    hdr += struct.pack("<I", 1)

    with open(output_path, "wb") as f:
        f.write(hdr)
        f.write(data_hdr)
        f.write(b"\x00" * SIG_PAD_SIZE)
        for blob in all_file_blobs:
            f.write(blob)

    total = os.path.getsize(output_path)
    print(f"  Written: {output_path} ({total:,} bytes)")
    for t in toc_specs:
        print(f"    TOC '{t['name']}': {len(t['dirs'])} dirs, {len(t['file_indices'])} files")


def build_gamemode_sga(attrib_folder, output_base, mod_name, mod_description=""):
    guid = uuid.uuid4().hex

    attrib_files = collect_files(attrib_folder)
    if not attrib_files:
        print("ERROR: no files in attrib folder")
        sys.exit(1)

    # ---- Generate data files (win condition + SCAR) ----
    wc_name = "ha_go_mod_vp"
    win_content = (
        f'name = "{wc_name}"\n'
        f'scar_file = "data:scar/winconditions/{wc_name}.scar"\n'
        f'fe_name = "{mod_name} (Victory Point)"\n'
        f'fe_priority = 0\n'
        f'score_display = vp_ticker\n'
        f'show_time = true\n'
        f'requires_vp_ticker = true\n'
    ).encode("utf-8")

    scar_content = (
        '-- Minimal win condition: just test blueprint registration\n'
        '-- Avoids importing ScarUtil which triggers LuaConstsAuto errors\n'
        '\n'
        'local function HaGo_Init()\n'
        '\tlocal ebp = BP_GetEntityBlueprint("ha_go_mp")\n'
        '\tlocal sbp = BP_GetSquadBlueprint("ha_go_squad_mp")\n'
        '\tprint("HAGO_TEST: EBP = " .. tostring(ebp))\n'
        '\tprint("HAGO_TEST: SBP = " .. tostring(sbp))\n'
        'end\n'
        '\n'
        'Scar_AddInit(HaGo_Init)\n'
    ).encode("utf-8")

    info_content = (
        f'hidden = false\n'
        f'name = "{mod_name}"\n'
        f'description = "{mod_description}"\n'
        f'dependencies =\n{{\n}}\n'
    ).encode("utf-8")
    info_filename = f"{guid}.info"

    locale_content = b"\xff\xfe"
    locale_filename = "english.ucs"

    print(f"GUID: {guid}")
    print(f"Attrib files: {len(attrib_files)}")
    print(f"Data files: 2 (.win, .scar)")

    # ---- All raw file contents (global index) ----
    all_contents = []
    # 0,1: data files
    data_vfiles = [
        ("game/winconditions/" + wc_name + ".win", win_content),
        ("scar/winconditions/" + wc_name + ".scar", scar_content),
    ]
    for _, content in data_vfiles:
        all_contents.append(content)
    data_file_indices = [0, 1]

    # 2: info file
    all_contents.append(info_content)
    info_file_index = 2

    # 3..N: attrib files
    attrib_file_indices = []
    for rel, full in attrib_files:
        attrib_file_indices.append(len(all_contents))
        all_contents.append(open(full, "rb").read())

    # N+1: locale file
    locale_file_index = len(all_contents)
    all_contents.append(locale_content)

    # ---- Build trees ----
    data_rels = [r for r, _ in data_vfiles]
    data_dirs, data_dir_index, data_file_parents = build_toc_tree(data_rels)

    attrib_rels = [r for r, _ in attrib_files]
    attrib_dirs, attrib_dir_index, attrib_file_parents = build_toc_tree(attrib_rels)

    locale_rels = ["english/" + locale_filename]
    locale_dirs, locale_dir_index, locale_file_parents = build_toc_tree(locale_rels)

    # ---- Build ATTRIB SGA (attrib only) for [attrib:common] ----
    attrib_sga_path = output_base + "_attrib.sga"
    print(f"\n--- Attrib SGA (for [attrib:common]) ---")
    # IMPORTANT: attrib SGA must contain ONLY the attrib TOC with .rgd files.
    # [attrib:common] validator rejects any non-.rgd files — adding info/locale
    # TOCs here caused CRSH (see Task 3 investigation).
    # info and locale TOCs live in the data SGA only.
    write_sga(attrib_sga_path, guid, [
        {
            "name": "attribdata", "alias": "attrib",
            "dirs": attrib_dirs, "dir_index": attrib_dir_index,
            "file_parents": attrib_file_parents,
            "file_rels": attrib_rels,
            "file_indices": attrib_file_indices,
        },
    ], all_contents)

    # ---- Build DATA SGA (data + info + locale) for [data:common] ----
    data_sga_path = output_base + "_data.sga"
    print(f"\n--- Data SGA (for [data:common]) ---")
    write_sga(data_sga_path, guid, [
        {
            "name": "data", "alias": "data",
            "dirs": data_dirs, "dir_index": data_dir_index,
            "file_parents": data_file_parents,
            "file_rels": data_rels,
            "file_indices": data_file_indices,
        },
        {
            "name": "info", "alias": "info",
            "dirs": [""], "dir_index": {"": 0},
            "file_parents": [0],
            "file_rels": [info_filename],
            "file_indices": [info_file_index],
        },
        {
            "name": "locale", "alias": "locale",
            "dirs": locale_dirs, "dir_index": locale_dir_index,
            "file_parents": locale_file_parents,
            "file_rels": locale_rels,
            "file_indices": [locale_file_index],
        },
    ], all_contents)

    print(f"\nModule file entries:")
    base_name = os.path.splitext(os.path.basename(output_base))[0]
    mod_dir = os.path.dirname(output_base).replace("\\", "/")
    if mod_dir:
        base_ref = mod_dir + "/" + base_name
    else:
        base_ref = base_name
    print(f"  [attrib:common]")
    print(f"  archive.02 = {base_ref}_attrib")
    print(f"")
    print(f"  [data:common:03]")
    print(f"  archive.01 = {base_ref}_data")


def build_stripped_attrib_sga(attrib_folder, output_path):
    """Build attrib-only SGA (no info/locale TOCs) for CRSH investigation.

    Task 3 Step 4: If this loads without CRSH, the validator is rejecting info/locale.
    """
    guid = "test_stripped_attrib"
    attrib_files = collect_files(attrib_folder)
    if not attrib_files:
        print("ERROR: no files in attrib folder")
        return

    all_contents = []
    attrib_rels = [r for r, _ in attrib_files]
    for _, full in attrib_files:
        all_contents.append(open(full, "rb").read())
    attrib_file_indices = list(range(len(attrib_files)))
    attrib_dirs, attrib_dir_index, attrib_file_parents = build_toc_tree(attrib_rels)

    if not output_path.endswith(".sga"):
        output_path += ".sga"
    write_sga(output_path, guid, [
        {
            "name": "attribdata", "alias": "attrib",
            "dirs": attrib_dirs, "dir_index": attrib_dir_index,
            "file_parents": attrib_file_parents,
            "file_rels": attrib_rels,
            "file_indices": attrib_file_indices,
        },
    ], all_contents)
    print(f"Stripped attrib SGA written: {output_path}")

def build_data_sga(data_folder, output_path, toc_name="moddata"):
    """Data archive for a module [data:...] section. Stock data archives use TOC
    alias "data" with their own name (UIHigh.sga: name 'uihighcoh2', alias 'data') and
    paths without a "data\\" prefix (ui\\bin\\coh2ui.gfx is DATA:UI\\Bin\\COH2UI.gfx)."""
    files = collect_files(data_folder)
    if not files:
        raise ValueError(f"no files in {data_folder}")
    rels = [r for r, _ in files]
    contents = [open(full, "rb").read() for _, full in files]
    dirs, dir_index, parents = build_toc_tree(rels)
    if not output_path.endswith(".sga"):
        output_path += ".sga"
    write_sga(output_path, toc_name, [{
        "name": toc_name, "alias": "data",
        "dirs": dirs, "dir_index": dir_index, "file_parents": parents,
        "file_rels": rels, "file_indices": list(range(len(files))),
    }], contents)
    print(f"Data SGA written: {output_path} ({len(files)} files)")


if __name__ == "__main__" and len(sys.argv) > 0 and sys.argv[0].endswith('build_stripped.py'):
    # Usage: py -c "..." (this block is for reference only)
    pass


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    attrib_folder = sys.argv[1]
    output_base = sys.argv[2]
    mod_name = sys.argv[3] if len(sys.argv) > 3 else "Ha-Go Test Mod"
    mod_desc = sys.argv[4] if len(sys.argv) > 4 else ""

    build_gamemode_sga(attrib_folder, output_base, mod_name, mod_desc)
