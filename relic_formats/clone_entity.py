"""
Clone a CoH2 entity blueprint (EBP) and squad blueprint (SBP) to create a new unit.

Takes a source entity from AttribArchive.sga, clones it with a new name,
and optionally remaps model/animation paths. Outputs the new RGD files
ready for packing into a mod SGA.

Usage:
  py clone_entity.py --source t_34_76_mp --name ha_go_mp --output mod_output
  py clone_entity.py --source t_34_76_mp --name ha_go_mp --output mod_output --model-path armies\\japan\\vehicles\\ha_go\\ha_go

This will create:
  mod_output/attrib/ebps/races/soviet/vehicles/ha_go/ha_go_mp.rgd
  mod_output/attrib/sbps/races/soviet/vehicles/ha_go_squad/ha_go_squad_mp.rgd
"""

import struct
import sys
import os
import copy
import argparse

from rgd_parser import RgdFile, RgdEntry, DT_STRING, DT_INTEGER, DT_TABLE, DT_TABLE_INT, DT_FLOAT
from rgd_hash import get_default_table


def deep_clone_entry(entry):
    """Deep clone an RgdEntry tree."""
    new = RgdEntry(
        hash_val=entry.hash,
        type_id=entry.type,
        value=entry.value,
        name=entry.name,
        ref=entry.ref,
    )
    if entry.type in (DT_TABLE, DT_TABLE_INT) and entry.value:
        new.value = [deep_clone_entry(child) for child in entry.value]
    return new


def replace_strings(entry, old, new):
    """Recursively replace string values containing `old` with `new`."""
    count = 0
    if entry.type == DT_STRING and entry.value and old.lower() in entry.value.lower():
        entry.value = entry.value.replace(old, new).replace(old.lower(), new.lower())
        count += 1
    elif entry.type in (DT_TABLE, DT_TABLE_INT) and entry.value:
        for child in entry.value:
            count += replace_strings(child, old, new)
    return count


def set_entry_value(table_entry, key_path, value, ht):
    """Set a nested value by dot-separated key path. Creates entries if needed."""
    keys = key_path.split(".")
    current = table_entry

    for k in keys[:-1]:
        child = current.get(k)
        if child is None:
            # Create intermediate table
            child = RgdEntry(ht.hash(k), DT_TABLE, [], k)
            current.value.append(child)
        current = child

    final_key = keys[-1]
    child = current.get(final_key)
    if child is not None:
        child.value = value
    else:
        # Determine type from value
        if isinstance(value, float):
            t = DT_FLOAT
        elif isinstance(value, int):
            t = DT_INTEGER
        elif isinstance(value, str):
            t = DT_STRING
        else:
            t = DT_STRING
        new_entry = RgdEntry(ht.hash(final_key), t, value, final_key)
        current.value.append(new_entry)


def clone_ebp(source_rgd, new_name, model_path=None, ht=None):
    """Clone an entity blueprint with a new name and optional model path remap."""
    if ht is None:
        ht = get_default_table()

    cloned = RgdFile()
    cloned.version = source_rgd.version
    cloned.chunk_version = source_rgd.chunk_version
    cloned.descriptor = source_rgd.descriptor
    cloned.hash_table = ht
    cloned.root = deep_clone_entry(source_rgd.root)

    # Extract source name from the entity_blueprint_ext.alternate_sua path
    ebp_ext = cloned.root.get("entity_blueprint_ext")
    source_model_path = None
    if ebp_ext:
        sua = ebp_ext.get("alternate_sua")
        if sua and sua.value:
            source_model_path = sua.value  # e.g. "armies\soviet\vehicles\t34_76\t34_76"

    if model_path and source_model_path:
        # Replace all references to the source model path
        old_path = source_model_path
        new_path = model_path
        count = replace_strings(cloned.root, old_path, new_path)
        print(f"  Replaced {count} model path references: {old_path} -> {new_path}")

        # Also replace with Data: prefix variant
        old_data = "Data:art\\" + old_path
        new_data = "Data:art\\" + new_path
        count2 = replace_strings(cloned.root, old_data, new_data)
        if count2:
            print(f"  Replaced {count2} Data: path references")

    return cloned


def clone_sbp(source_rgd, new_name, source_ebp_name, new_ebp_name, ht=None):
    """Clone a squad blueprint, remapping entity references."""
    if ht is None:
        ht = get_default_table()

    cloned = RgdFile()
    cloned.version = source_rgd.version
    cloned.chunk_version = source_rgd.chunk_version
    cloned.descriptor = source_rgd.descriptor
    cloned.hash_table = ht
    cloned.root = deep_clone_entry(source_rgd.root)

    # Replace entity name references
    count = replace_strings(cloned.root, source_ebp_name, new_ebp_name)
    print(f"  Replaced {count} entity name references: {source_ebp_name} -> {new_ebp_name}")

    # Replace UI icon/portrait references (cosmetic, won't break if missing)
    # These reference icon names like "Icons_vehicles_vehicle_soviet_t34_76_heavy_tank"
    # We keep them as-is since we don't have custom icons yet

    return cloned


def main():
    parser = argparse.ArgumentParser(description="Clone a CoH2 entity as a new unit")
    parser.add_argument("--source", required=True, help="Source entity name (e.g. t_34_76_mp)")
    parser.add_argument("--name", required=True, help="New entity name (e.g. ha_go_mp)")
    parser.add_argument("--output", required=True, help="Output directory for mod files")
    parser.add_argument("--model-path", help="New model/animation path (e.g. armies\\japan\\vehicles\\ha_go\\ha_go)")
    parser.add_argument("--faction", default="soviet", help="Faction folder (default: soviet)")
    parser.add_argument("--attrib-sga", default=None, help="Path to AttribArchive.sga (auto-detected if not specified)")
    parser.add_argument("--extracted", default=None, help="Path to already-extracted attrib folder")

    args = parser.parse_args()

    ht = get_default_table()

    # Find source files
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)

    if args.extracted:
        attrib_dir = args.extracted
    else:
        attrib_dir = os.path.join(base_dir, "extracted_attrib")

    # Locate source EBP
    # Search common vehicle paths
    source_ebp_name = args.source
    ebp_path = None

    # Try direct path first
    for subfolder in ["vehicles", "infantry", "buildings", "team_weapons"]:
        # Search in faction vehicles
        search_dir = os.path.join(attrib_dir, "attrib", "ebps", "races", args.faction, subfolder)
        if os.path.isdir(search_dir):
            for root, dirs, files in os.walk(search_dir):
                for f in files:
                    if f == source_ebp_name + ".rgd":
                        ebp_path = os.path.join(root, f)
                        break
                if ebp_path:
                    break
        if ebp_path:
            break

    if not ebp_path:
        # Try extracting from SGA
        sga_path = args.attrib_sga or r"G:\SteamLibrary\steamapps\common\Company of Heroes 2\CoH2\Archives\AttribArchive.sga"
        if os.path.exists(sga_path):
            print(f"Extracting from {sga_path}...")
            from sga_extract import read_header, read_data_header, build_file_paths, extract_file
            with open(sga_path, "rb") as f:
                hdr = read_header(f)
                parsed = read_data_header(f, hdr)
                file_paths = build_file_paths(parsed)

                for i, path in enumerate(file_paths):
                    if path.lower().endswith(f"\\{source_ebp_name}.rgd"):
                        if "ebps" in path.lower():
                            out_file = os.path.join(attrib_dir, path.replace("\\", os.sep))
                            os.makedirs(os.path.dirname(out_file), exist_ok=True)
                            data = extract_file(f, parsed["files"][i], hdr["data_offset"])
                            with open(out_file, "wb") as of:
                                of.write(data)
                            ebp_path = out_file
                            print(f"  Extracted EBP: {path}")

                        # Also extract SBP
                        sbp_search = source_ebp_name.replace("_mp", "_squad_mp")
                        for j, spath in enumerate(file_paths):
                            if spath.lower().endswith(f"\\{sbp_search}.rgd") and "sbps" in spath.lower():
                                out_file2 = os.path.join(attrib_dir, spath.replace("\\", os.sep))
                                os.makedirs(os.path.dirname(out_file2), exist_ok=True)
                                data2 = extract_file(f, parsed["files"][j], hdr["data_offset"])
                                with open(out_file2, "wb") as of:
                                    of.write(data2)
                                print(f"  Extracted SBP: {spath}")
                                break
                        break

    if not ebp_path:
        print(f"ERROR: Could not find entity blueprint '{source_ebp_name}'")
        sys.exit(1)

    print(f"\nSource EBP: {ebp_path}")

    # Find SBP
    sbp_name = source_ebp_name.replace("_mp", "_squad_mp")
    sbp_path = None
    sbp_search_dir = os.path.join(attrib_dir, "attrib", "sbps", "races", args.faction)
    if os.path.isdir(sbp_search_dir):
        for root, dirs, files in os.walk(sbp_search_dir):
            for f in files:
                if f == sbp_name + ".rgd":
                    sbp_path = os.path.join(root, f)
                    break
            if sbp_path:
                break

    # Also try with source name directly (e.g. t_34_76_squad_mp)
    if not sbp_path:
        sbp_name2 = source_ebp_name.replace("_mp", "") + "_squad_mp"
        if os.path.isdir(sbp_search_dir):
            for root, dirs, files in os.walk(sbp_search_dir):
                for f in files:
                    if f == sbp_name2 + ".rgd":
                        sbp_path = os.path.join(root, f)
                        sbp_name = sbp_name2
                        break
                if sbp_path:
                    break

    print(f"Source SBP: {sbp_path or 'NOT FOUND'}")

    # Load and clone EBP
    print(f"\nCloning EBP: {source_ebp_name} -> {args.name}")
    source_ebp = RgdFile.load(ebp_path, ht)
    cloned_ebp = clone_ebp(source_ebp, args.name, model_path=args.model_path, ht=ht)

    # Determine output paths
    new_name_base = args.name.replace("_mp", "")
    ebp_out_rel = os.path.join("attrib", "ebps", "races", args.faction, "vehicles", new_name_base, args.name + ".rgd")
    ebp_out = os.path.join(args.output, ebp_out_rel)
    os.makedirs(os.path.dirname(ebp_out), exist_ok=True)
    cloned_ebp.save(ebp_out)
    print(f"  Written: {ebp_out_rel}")

    # Clone SBP if found
    if sbp_path:
        new_sbp_name = args.name.replace("_mp", "_squad_mp")
        print(f"\nCloning SBP: {sbp_name} -> {new_sbp_name}")
        source_sbp = RgdFile.load(sbp_path, ht)
        cloned_sbp = clone_sbp(source_sbp, new_sbp_name, source_ebp_name, args.name, ht=ht)

        sbp_out_rel = os.path.join("attrib", "sbps", "races", args.faction, "vehicles", new_name_base + "_squad", new_sbp_name + ".rgd")
        sbp_out = os.path.join(args.output, sbp_out_rel)
        os.makedirs(os.path.dirname(sbp_out), exist_ok=True)
        cloned_sbp.save(sbp_out)
        print(f"  Written: {sbp_out_rel}")
    else:
        print("\nWARNING: No SBP found, skipping squad blueprint clone")

    print(f"\nDone. Mod files in: {args.output}")
    print("Next: pack into SGA with make_v7_sga.py")


if __name__ == "__main__":
    main()
