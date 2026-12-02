"""
Build merged AttribArchive: stock files + ha_go mod .rgd files in ONE SGA.

Solves the "DB -- Unable to load symbols. Archive is corrupt!" crash that
occurs when a second [attrib:common] archive is present. The engine does not
support multiple attrib archives; this script merges everything into one.

Approach:
  1. Extract all files from stock AttribArchive.sga
  2. Add mod .rgd files (skip anything already in stock, e.g. luaconstsauto.scar)
  3. Write merged SGA with alias='attrib', name='attribdata' (required by engine)

Usage:
  py build_merged_attrib.py [mod_attrib_folder] [output_path]

Defaults:
  mod_attrib_folder = C:/tmp/hago_clone (parent folder containing attrib/ subdir)
  output_path       = <game>/mods/hago/Archives/HaGoMod_attrib.sga
"""

import os, sys, time

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS_DIR)

from sga_extract import read_header, read_data_header, build_file_paths, extract_file
from build_gamemode_sga import build_toc_tree, write_sga

STOCK_SGA = "G:/SteamLibrary/steamapps/common/Company of Heroes 2/CoH2/Archives/AttribArchive.sga"
DEFAULT_MOD_FOLDER = "C:/tmp/hago_clone"
DEFAULT_OUTPUT = "G:/SteamLibrary/steamapps/common/Company of Heroes 2/mods/hago/Archives/HaGoMod_attrib.sga"


def main():
    mod_folder = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MOD_FOLDER
    output_path = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUTPUT

    # ---- Step 1: Read stock archive ----
    print(f"Reading stock archive: {STOCK_SGA}")
    t0 = time.time()
    all_rels = []
    all_contents = []

    with open(STOCK_SGA, "rb") as f:
        hdr = read_header(f)
        parsed = read_data_header(f, hdr)
        file_paths = build_file_paths(parsed)
        data_base = hdr["data_offset"]

        for i, path in enumerate(file_paths):
            raw = extract_file(f, parsed["files"][i], data_base)
            rel = path.replace("\\", "/").lower()
            all_rels.append(rel)
            all_contents.append(raw)
            if (i + 1) % 2000 == 0:
                print(f"  Read {i+1}/{len(file_paths)} files...")

    print(f"  Stock: {len(all_rels)} files in {time.time()-t0:.1f}s")

    # ---- Step 2: Add mod .rgd files ----
    existing = {r.lower() for r in all_rels}
    added = 0

    # mod_folder should contain an 'attrib/' subdirectory
    # So relative paths become 'attrib/ebps/.../*.rgd'
    for root, dirs, fnames in os.walk(mod_folder):
        dirs.sort()
        for fname in sorted(fnames):
            if not fname.lower().endswith(".rgd"):
                continue
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, mod_folder).replace("\\", "/").lower()
            if rel in existing:
                print(f"  SKIP (exists): {rel}")
                continue
            with open(full, "rb") as f:
                raw = f.read()
            all_rels.append(rel)
            all_contents.append(raw)
            existing.add(rel)
            added += 1
            print(f"  ADD: {rel} ({len(raw):,} bytes)")

    print(f"  Mod files added: {added}")
    print(f"  Total: {len(all_rels)} files")

    # ---- Step 3: Build tree and write merged SGA ----
    dirs_sorted, dir_index, file_parents = build_toc_tree(all_rels)

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    print(f"\nBuilding merged archive...")
    t1 = time.time()
    write_sga(output_path, "HaGoMod_AttribArchive", [
        {
            "name": "attribdata", "alias": "attrib",
            "dirs": dirs_sorted, "dir_index": dir_index,
            "file_parents": file_parents,
            "file_rels": all_rels,
            "file_indices": list(range(len(all_contents))),
        },
    ], all_contents)
    print(f"  Build time: {time.time()-t1:.1f}s")

    print(f"\nDone: {output_path}")
    print(f"\nUpdate HaGo.module [attrib:common] to:")
    print(f"  archive.01 = mods\\hago\\Archives\\HaGoMod_attrib")
    print(f"  (remove archive.02 line)")


if __name__ == "__main__":
    main()
