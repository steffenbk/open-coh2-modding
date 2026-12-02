"""
RGM Debugger / Validator.
Parses a Relic Chunky v3 file and dumps the full chunk tree with all field values.
Can compare two RGM files side-by-side to highlight structural differences.

Usage:
  py rgm_debugger.py <file.rgm>                  # dump single file
  py rgm_debugger.py <test.rgm> <reference.rgm>  # compare two files
"""

import struct
import sys
import os


# ---------------------------------------------------------------------------
# Chunk parser
# ---------------------------------------------------------------------------

class Chunk:
    def __init__(self):
        self.type4 = ""      # "DATA" or "FOLD"
        self.tag4 = ""
        self.version = 0
        self.data_size = 0
        self.name_len = 0
        self.unk_a = 0
        self.unk_b = 0
        self.name = ""
        self.offset = 0       # offset of chunk header in file
        self.data_offset = 0  # offset of payload data
        self.raw_data = b""   # payload bytes (for DATA chunks)
        self.children = []    # child Chunk list (for FOLD chunks)

    @property
    def full_tag(self):
        return f"{self.type4}{self.tag4}"

    def __repr__(self):
        return f"<{self.full_tag} v{self.version} size={self.data_size} name={self.name!r} unk_a=0x{self.unk_a:08x}>"


def parse_file_header(data):
    """Parse 36-byte Relic Chunky file header. Returns dict of fields."""
    if len(data) < 36:
        return None
    magic = data[:16]
    version, platform, hdr_size, chunk_hdr_size, unk = struct.unpack_from("<5I", data, 16)
    return {
        "magic": magic,
        "magic_text": magic[:12].decode("ascii", errors="replace"),
        "version": version,
        "platform": platform,
        "hdr_size": hdr_size,
        "chunk_hdr_size": chunk_hdr_size,
        "unk": unk,
    }


def parse_chunks(data, offset, end, depth=0):
    """Recursively parse chunks from data[offset:end]. Returns list of Chunk."""
    chunks = []
    pos = offset
    while pos + 28 <= end:
        c = Chunk()
        c.offset = pos
        c.type4 = data[pos:pos+4].decode("ascii", errors="replace")
        c.tag4 = data[pos+4:pos+8].decode("ascii", errors="replace")
        c.version = struct.unpack_from("<I", data, pos+8)[0]
        c.data_size = struct.unpack_from("<I", data, pos+12)[0]
        c.name_len = struct.unpack_from("<I", data, pos+16)[0]
        c.unk_a = struct.unpack_from("<I", data, pos+20)[0]
        c.unk_b = struct.unpack_from("<I", data, pos+24)[0]

        name_start = pos + 28
        c.name = data[name_start:name_start+c.name_len].decode("ascii", errors="replace")
        c.data_offset = name_start + c.name_len

        if c.type4 == "FOLD":
            c.children = parse_chunks(data, c.data_offset, c.data_offset + c.data_size, depth+1)
        else:
            c.raw_data = data[c.data_offset:c.data_offset + c.data_size]

        chunks.append(c)
        pos = c.data_offset + c.data_size

    return chunks


# ---------------------------------------------------------------------------
# Field decoders for specific chunk types
# ---------------------------------------------------------------------------

def decode_fbif(data):
    """Decode DATAFBIF payload."""
    fields = {}
    pos = 0
    if len(data) < 4:
        return {"error": "too short"}
    slen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["tool_name"] = data[pos:pos+slen].decode("ascii", errors="replace"); pos += slen
    if pos + 4 <= len(data):
        glen = struct.unpack_from("<I", data, pos)[0]; pos += 4
        fields["guid_hex"] = data[pos:pos+glen].hex(); pos += glen
    return fields


def decode_modl_info(data):
    """Decode DATAINFO inside FOLDMODL (28 bytes)."""
    if len(data) < 28:
        return {"error": f"expected 28 bytes, got {len(data)}"}
    fields = {}
    fields["flag_u16"] = struct.unpack_from("<H", data, 0)[0]
    fields["tset_count"] = struct.unpack_from("<I", data, 2)[0]
    fields["mtrl_count"] = struct.unpack_from("<I", data, 6)[0]
    fields["unk_u32_3"] = struct.unpack_from("<I", data, 10)[0]
    fields["unk_u32_4"] = struct.unpack_from("<I", data, 14)[0]
    fields["unk_u32_5"] = struct.unpack_from("<I", data, 18)[0]
    fields["unk_u32_6"] = struct.unpack_from("<I", data, 22)[0]
    fields["unk_u16_7"] = struct.unpack_from("<H", data, 26)[0]
    fields["raw_hex"] = data.hex()
    return fields


def decode_tset_data(data):
    """Decode DATADATA v3 inside FOLDTSET."""
    fields = {}
    pos = 0
    if len(data) < 4:
        return {"error": "too short"}
    slen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["string"] = data[pos:pos+slen].decode("ascii", errors="replace"); pos += slen
    fields["string_len"] = slen
    fields["has_null_terminator"] = slen > 0 and data[pos-1:pos] == b"\x00"
    if pos + 4 <= len(data):
        fields["trailing_u32"] = struct.unpack_from("<I", data, pos)[0]
    return fields


def decode_mtrl_info(data):
    """Decode DATAINFO inside FOLDMTRL."""
    fields = {}
    pos = 0
    slen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["shader_name"] = data[pos:pos+slen].decode("ascii", errors="replace")
    return fields


def decode_mesh_datadata_v8(data):
    """Decode DATADATA v8 mesh geometry. Returns dict of all parsed fields."""
    fields = {}
    pos = 0

    fields["unk_byte"] = data[pos]; pos += 1
    fields["num_objects"] = struct.unpack_from("<I", data, pos)[0]; pos += 4

    objects = []
    for oi in range(fields["num_objects"]):
        obj = {}
        obj["num_indices"] = struct.unpack_from("<I", data, pos)[0]; pos += 4
        obj["indices_sample"] = list(struct.unpack_from(f"<{min(12, obj['num_indices'])}H", data, pos))
        pos += obj["num_indices"] * 2

        obj["center"] = struct.unpack_from("<3f", data, pos); pos += 12
        obj["unk_u8"] = data[pos]; pos += 1

        name_len = struct.unpack_from("<I", data, pos)[0]; pos += 4
        obj["name"] = data[pos:pos+name_len].decode("ascii", errors="replace"); pos += name_len
        objects.append(obj)

    fields["objects"] = objects

    # Vertex layout
    num_elements = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["num_layout_elements"] = num_elements

    SEMANTIC_NAMES = {0: "POSITION", 1: "BLENDINDICES", 2: "BLENDWEIGHT",
                      3: "NORMAL", 4: "BINORMAL", 5: "TANGENT",
                      8: "TEXCOORD0", 9: "TEXCOORD1"}
    DXGI_NAMES = {2: "B8G8R8A8_UNORM", 3: "R32G32_FLOAT", 4: "R32G32B32_FLOAT",
                  13: "R8G8B8A8_UINT", 28: "R32G32B32A32_FLOAT", 6: "R16G16_FLOAT"}

    layout = []
    for i in range(num_elements):
        sem, unk, fmt = struct.unpack_from("<III", data, pos); pos += 12
        sem_name = SEMANTIC_NAMES.get(sem, f"SEM_{sem}")
        fmt_name = DXGI_NAMES.get(fmt, f"DXGI_{fmt}")
        layout.append({"semantic": sem, "semantic_name": sem_name,
                       "unk": unk, "dxgi": fmt, "dxgi_name": fmt_name})
    fields["layout"] = layout

    # Vertices
    fields["num_vertices"] = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["stride"] = struct.unpack_from("<I", data, pos)[0]; pos += 4

    vdata_start = pos
    vdata_size = fields["num_vertices"] * fields["stride"]
    pos += vdata_size

    # Dump first vertex
    if fields["num_vertices"] > 0 and fields["stride"] == 40:
        v = data[vdata_start:vdata_start+40]
        px, py, pz = struct.unpack_from("<3f", v, 0)
        bi = struct.unpack_from("<4B", v, 12)
        bw = struct.unpack_from("<4B", v, 16)
        nm = struct.unpack_from("<4B", v, 20)
        bn = struct.unpack_from("<4B", v, 24)
        tg = struct.unpack_from("<4B", v, 28)
        u, vt = struct.unpack_from("<2f", v, 32)
        fields["vertex0"] = {
            "position": (px, py, pz),
            "blend_indices_raw": bi,
            "blend_weight_raw": bw,
            "normal_raw": nm,
            "binormal_raw": bn,
            "tangent_raw": tg,
            "uv": (u, vt),
        }

    # After vertex data
    if pos + 4 <= len(data):
        fields["unk_after_verts"] = struct.unpack_from("<I", data, pos)[0]; pos += 4

    # Material name
    if pos + 4 <= len(data):
        mlen = struct.unpack_from("<I", data, pos)[0]; pos += 4
        fields["material_name"] = data[pos:pos+mlen].decode("ascii", errors="replace"); pos += mlen

    # Bones
    if pos + 4 <= len(data):
        fields["num_bones"] = struct.unpack_from("<I", data, pos)[0]; pos += 4
        bones = []
        for bi in range(fields.get("num_bones", 0)):
            bone = {}
            bone["matrix"] = struct.unpack_from("<12f", data, pos); pos += 48
            bone["inv_matrix"] = struct.unpack_from("<12f", data, pos); pos += 48
            bname_len = struct.unpack_from("<I", data, pos)[0]; pos += 4
            bone["name"] = data[pos:pos+bname_len].decode("ascii", errors="replace"); pos += bname_len
            bones.append(bone)
        fields["bones"] = bones

    # Trailer
    fields["trailer_hex"] = data[pos:].hex()
    fields["remaining_bytes"] = len(data) - pos

    return fields


def decode_bvol(data):
    """Decode DATABVOL v2."""
    fields = {}
    if len(data) < 1:
        return {"error": "empty"}
    fields["flag"] = data[0]
    if len(data) >= 61:
        floats = struct.unpack_from("<15f", data, 1)
        fields["center"] = floats[0:3]
        fields["half_extent"] = floats[3:6]
        fields["rotation_matrix"] = floats[6:15]
    fields["raw_hex"] = data.hex()
    return fields


def decode_node(data):
    """Decode DATANODE v1."""
    fields = {}
    pos = 0
    slen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["mesh_name1"] = data[pos:pos+slen].decode("ascii", errors="replace"); pos += slen
    slen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["mesh_name2"] = data[pos:pos+slen].decode("ascii", errors="replace"); pos += slen
    slen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["bone_name"] = data[pos:pos+slen].decode("ascii", errors="replace"); pos += slen
    fields["bone_name_len"] = slen
    if pos + 48 <= len(data):
        fields["matrix"] = struct.unpack_from("<12f", data, pos)
    return fields


def decode_bone(data):
    """Decode DATABONE v7."""
    fields = {}
    pos = 0
    fields["parent"] = struct.unpack_from("<i", data, pos)[0]; pos += 4
    fields["unk_i32"] = struct.unpack_from("<i", data, pos)[0]; pos += 4
    fields["matrix"] = struct.unpack_from("<12f", data, pos); pos += 48
    if pos + 4 <= len(data):
        fields["unk_u32_a"] = struct.unpack_from("<I", data, pos)[0]; pos += 4
    if pos + 4 <= len(data):
        fields["unk_u32_b"] = struct.unpack_from("<I", data, pos)[0]; pos += 4
    return fields


def decode_skel_info(data):
    """Decode DATAINFO inside FOLDSKEL."""
    if len(data) >= 4:
        return {"bone_count": struct.unpack_from("<I", data, 0)[0]}
    return {"error": "too short"}


def decode_mrfm(data):
    """Decode DATAMRFM."""
    if len(data) >= 4:
        return {"value": struct.unpack_from("<I", data, 0)[0], "raw_hex": data.hex()}
    return {"raw_hex": data.hex()}


def decode_idxl(data):
    """Decode DATAIDXL."""
    fields = {"size": len(data), "raw_hex": data[:32].hex()}
    if len(data) >= 4:
        fields["first_u32"] = struct.unpack_from("<I", data, 0)[0]
    return fields


def decode_mrks(data):
    """Decode DATAMRKS."""
    fields = {}
    if len(data) >= 4:
        fields["num_markers"] = struct.unpack_from("<I", data, 0)[0]
    return fields


def decode_var(data):
    """Decode DATA\\x00VAR."""
    fields = {}
    pos = 0
    nlen = struct.unpack_from("<I", data, pos)[0]; pos += 4
    fields["var_name"] = data[pos:pos+nlen].decode("ascii", errors="replace"); pos += nlen
    if pos + 4 <= len(data):
        fields["var_type"] = struct.unpack_from("<I", data, pos)[0]; pos += 4
    if pos + 4 <= len(data):
        vlen = struct.unpack_from("<I", data, pos)[0]; pos += 4
        fields["value_len"] = vlen
        val = data[pos:pos+vlen]
        if fields.get("var_type") == 9:
            fields["value"] = val.decode("ascii", errors="replace").rstrip("\x00")
        else:
            fields["value_hex"] = val.hex()
    return fields


# ---------------------------------------------------------------------------
# Pretty printer
# ---------------------------------------------------------------------------

def get_decoder(chunk, parent_tag=""):
    """Return appropriate decoder for chunk type."""
    tag = chunk.full_tag
    if tag == "DATAFBIF":
        return decode_fbif
    if tag == "DATAINFO" and parent_tag == "FOLDMODL":
        return decode_modl_info
    if tag == "DATAINFO" and parent_tag == "FOLDMTRL":
        return decode_mtrl_info
    if tag == "DATAINFO" and parent_tag == "FOLDSKEL":
        return decode_skel_info
    if tag == "DATADATA" and chunk.version == 3:
        return decode_tset_data
    if tag == "DATADATA" and chunk.version == 8:
        return decode_mesh_datadata_v8
    if tag == "DATABVOL":
        return decode_bvol
    if tag == "DATANODE":
        return decode_node
    if tag == "DATABONE":
        return decode_bone
    if tag == "DATAMRFM":
        return decode_mrfm
    if tag == "DATAIDXL":
        return decode_idxl
    if tag == "DATAMRKS":
        return decode_mrks
    if "VAR" in tag:
        return decode_var
    return None


def dump_chunk_tree(chunks, depth=0, parent_tag="", limit_children=20):
    """Print chunk tree with decoded fields."""
    for i, c in enumerate(chunks):
        indent = "  " * depth
        print(f"{indent}{c.full_tag} v{c.version}  size={c.data_size}  "
              f"name={c.name!r}  unk_a=0x{c.unk_a:08x}  unk_b=0x{c.unk_b:08x}  "
              f"@0x{c.offset:x}")

        if c.type4 == "DATA":
            decoder = get_decoder(c, parent_tag)
            if decoder:
                try:
                    fields = decoder(c.raw_data)
                    for k, v in fields.items():
                        if k == "layout":
                            print(f"{indent}  {k}:")
                            for el in v:
                                print(f"{indent}    {el['semantic_name']}(sem={el['semantic']}) "
                                      f"unk={el['unk']} dxgi={el['dxgi']}={el['dxgi_name']}")
                        elif k == "objects":
                            for oi, obj in enumerate(v):
                                print(f"{indent}  object[{oi}]: indices={obj['num_indices']} "
                                      f"center=({obj['center'][0]:.3f},{obj['center'][1]:.3f},{obj['center'][2]:.3f}) "
                                      f"name={obj['name']!r}")
                        elif k == "vertex0":
                            vx = v
                            print(f"{indent}  vertex0:")
                            print(f"{indent}    pos=({vx['position'][0]:.4f}, {vx['position'][1]:.4f}, {vx['position'][2]:.4f})")
                            print(f"{indent}    blend_idx={vx['blend_indices_raw']}  blend_wt={vx['blend_weight_raw']}")
                            print(f"{indent}    normal={vx['normal_raw']}  binormal={vx['binormal_raw']}  tangent={vx['tangent_raw']}")
                            print(f"{indent}    uv=({vx['uv'][0]:.4f}, {vx['uv'][1]:.4f})")
                        elif k == "bones":
                            for bi, bone in enumerate(v):
                                print(f"{indent}  bone[{bi}]: name={bone['name']!r}")
                        elif k == "center":
                            print(f"{indent}  {k}=({v[0]:.4f}, {v[1]:.4f}, {v[2]:.4f})")
                        elif k == "half_extent":
                            print(f"{indent}  {k}=({v[0]:.4f}, {v[1]:.4f}, {v[2]:.4f})")
                        elif k == "rotation_matrix":
                            print(f"{indent}  {k}=[{', '.join(f'{f:.1f}' for f in v)}]")
                        elif k == "matrix":
                            pass  # skip verbose matrices
                        elif k == "inv_matrix":
                            pass
                        else:
                            print(f"{indent}  {k}={v}")
                except Exception as e:
                    print(f"{indent}  DECODE ERROR: {e}")
            else:
                # Unknown data chunk - show hex preview
                preview = c.raw_data[:32].hex()
                if len(c.raw_data) > 32:
                    preview += "..."
                print(f"{indent}  hex: {preview}")

        if c.type4 == "FOLD":
            # Limit children for very large files
            if len(c.children) > limit_children:
                dump_chunk_tree(c.children[:limit_children], depth+1, c.full_tag, limit_children)
                print(f"{indent}  ... and {len(c.children) - limit_children} more children")
            else:
                dump_chunk_tree(c.children, depth+1, c.full_tag, limit_children)


# ---------------------------------------------------------------------------
# Comparison mode
# ---------------------------------------------------------------------------

def flatten_chunks(chunks, parent_tag="", path=""):
    """Flatten chunk tree into list of (path, chunk, parent_tag) tuples."""
    result = []
    counts = {}
    for c in chunks:
        tag = c.full_tag
        idx = counts.get(tag, 0)
        counts[tag] = idx + 1
        cpath = f"{path}/{tag}[{idx}]"
        result.append((cpath, c, parent_tag))
        if c.type4 == "FOLD":
            result.extend(flatten_chunks(c.children, c.full_tag, cpath))
    return result


def compare_files(file_a, file_b):
    """Compare two RGM files and highlight differences."""
    data_a = open(file_a, "rb").read()
    data_b = open(file_b, "rb").read()

    print(f"=== COMPARISON ===")
    print(f"  A (test): {file_a} ({len(data_a)} bytes)")
    print(f"  B (ref):  {file_b} ({len(data_b)} bytes)")
    print()

    # Headers
    hdr_a = parse_file_header(data_a)
    hdr_b = parse_file_header(data_b)
    print("--- File Headers ---")
    for key in hdr_a:
        va, vb = hdr_a[key], hdr_b[key]
        marker = " <<<< DIFF" if va != vb else ""
        if isinstance(va, int):
            print(f"  {key}: A=0x{va:x}  B=0x{vb:x}{marker}")
        elif isinstance(va, bytes):
            if va == vb:
                print(f"  {key}: (match)")
            else:
                print(f"  {key}: DIFFER{marker}")
        else:
            print(f"  {key}: A={va}  B={vb}{marker}")
    print()

    # Parse chunks
    chunks_a = parse_chunks(data_a, 36, len(data_a))
    chunks_b = parse_chunks(data_b, 36, len(data_b))

    flat_a = flatten_chunks(chunks_a)
    flat_b = flatten_chunks(chunks_b)

    # Build path->chunk maps (first occurrence only for comparison)
    map_a = {}
    for path, chunk, ptag in flat_a:
        if path not in map_a:
            map_a[path] = (chunk, ptag)

    map_b = {}
    for path, chunk, ptag in flat_b:
        if path not in map_b:
            map_b[path] = (chunk, ptag)

    # Compare matching paths
    all_paths = sorted(set(map_a.keys()) | set(map_b.keys()))

    issues = []
    for path in all_paths:
        in_a = path in map_a
        in_b = path in map_b

        if not in_a:
            issues.append(f"MISSING in test: {path}")
            continue
        if not in_b:
            # Skip extra children in ref (ref has way more data)
            continue

        ca, ptag_a = map_a[path]
        cb, ptag_b = map_b[path]

        # Compare chunk header fields
        diffs = []
        if ca.version != cb.version:
            diffs.append(f"version: A={ca.version} B={cb.version}")
        if ca.unk_a != cb.unk_a:
            diffs.append(f"unk_a: A=0x{ca.unk_a:08x} B=0x{cb.unk_a:08x}")
        if ca.unk_b != cb.unk_b:
            diffs.append(f"unk_b: A=0x{ca.unk_b:08x} B=0x{cb.unk_b:08x}")

        # For DATA chunks, compare decoded fields
        if ca.type4 == "DATA" and cb.type4 == "DATA":
            dec = get_decoder(ca, ptag_a)
            if dec:
                try:
                    fa = dec(ca.raw_data)
                    fb = dec(cb.raw_data)
                    # Compare structural fields (skip data-dependent ones)
                    skip_keys = {"raw_hex", "guid_hex", "tool_name", "matrix", "inv_matrix",
                                 "center", "half_extent", "rotation_matrix", "vertex0",
                                 "indices_sample", "objects", "bones", "value", "value_hex",
                                 "trailer_hex", "remaining_bytes"}
                    for key in set(fa.keys()) | set(fb.keys()):
                        if key in skip_keys:
                            continue
                        va = fa.get(key)
                        vb = fb.get(key)
                        if va != vb:
                            diffs.append(f"{key}: A={va} B={vb}")
                except Exception:
                    pass

        if diffs:
            issues.append(f"DIFF at {path}:")
            for d in diffs:
                issues.append(f"    {d}")

    print(f"--- Structural Differences ({len(issues)} issues) ---")
    for issue in issues:
        print(f"  {issue}")

    if not issues:
        print("  No structural differences found!")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    file_a = sys.argv[1]

    if len(sys.argv) >= 3:
        file_b = sys.argv[2]
        compare_files(file_a, file_b)
        print()
        print("=" * 60)

    # Always dump the test file
    print(f"\n=== FULL DUMP: {file_a} ===")
    data = open(file_a, "rb").read()
    print(f"File size: {len(data)} bytes")

    hdr = parse_file_header(data)
    print(f"\nFile Header:")
    for k, v in hdr.items():
        if isinstance(v, int):
            print(f"  {k} = {v} (0x{v:x})")
        elif isinstance(v, bytes):
            print(f"  {k} = {v!r}")
        else:
            print(f"  {k} = {v}")

    chunks = parse_chunks(data, 36, len(data))
    print(f"\nChunk tree ({len(data)} bytes, {sum(1 for _ in flatten_chunks(chunks))} total chunks):")
    dump_chunk_tree(chunks)


if __name__ == "__main__":
    main()
