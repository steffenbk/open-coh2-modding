"""CoH2 skinned merged mesh (.rgm FOLD MRGM, DATA DATA v8) reader/writer + OBJ export.

Layout of the big DATA DATA chunk (measured 2026-10-03 on conscript.rgm, ArtHigh + ArtLow):
  u8 0, u32 part count, then per part:
      u32 index count, u16 indices (into the shared vertex list), 3 x f32 (part center),
      u8 1, u32 name length, name (no NUL)
  u32 element count, per element u32 usage, u32 3, u32 type   (type 4 = 3 x f32, 2 = 4 bytes)
      usage 0 position, 1 bone indices, 2 bone weights (sum 255), 3 normal, 4/5 tangent frame
      (high detail only), 8 texture coordinate
  u32 vertex count, u32 stride, vertices
  rest, on skinned meshes the skin bone table (`skin_bones()`):
      u32 3, u32 len + mesh name, u32 bone count, per bone 24 x f32 + u32 len + name, 5 x 00
      the 24 floats = bind pose (3x3 rotation rows + position, world space) and its inverse
      (same layout). Vertex bone index = slot in THIS table (slot 0 "identity", never weighted),
      not the FOLD SKEL order.
4-byte elements are D3DCOLOR packed (bytes B, G, R, A):
  normal xyz = (R, G, B) / 255 * 2 - 1
  texture coordinate: u = (R << 5 | A & 31) / 8191, v = (G << 5 | B) / 8191  (A's top 3 bits set)
  bone weights are B, G, R, A too, bone indices are NOT: weight of index byte k is weight byte
  [2, 1, 0, 3][k] (conscript foot vertex: index 11 = toe, weight 255 in byte 2)
"""
import struct

import numpy as np

import relic_chunky as rc

USAGE = {0: "position", 1: "bone_index", 2: "bone_weight", 3: "normal", 4: "tangent", 5: "binormal",
         8: "uv"}
SIZE = {4: 12, 2: 4, 3: 8, 5: 16, 13: 4}   # type -> bytes (3/5/13 inferred from stock strides)


class MergedMesh:
    def __init__(self, data):
        self.parts = []   # [name, indices (np u16), center (3 floats), flag]
        p = 0
        if data[0] != 0:
            raise ValueError("merged mesh data does not start with 0")
        p = 1
        count = struct.unpack_from("<I", data, p)[0]
        p += 4
        for _ in range(count):
            n = struct.unpack_from("<I", data, p)[0]
            p += 4
            idx = np.frombuffer(data, "<u2", n, p).copy()
            p += 2 * n
            center = struct.unpack_from("<3f", data, p)
            flag = data[p + 12]
            ln = struct.unpack_from("<I", data, p + 13)[0]
            p += 17
            name = data[p:p + ln].decode("ascii")
            p += ln
            self.parts.append([name, idx, center, flag])
        ne = struct.unpack_from("<I", data, p)[0]
        decl = struct.unpack_from(f"<{3 * ne}I", data, p + 4)
        self.decl = [decl[i:i + 3] for i in range(0, len(decl), 3)]
        p += 4 + 12 * ne
        nv, self.stride = struct.unpack_from("<II", data, p)
        p += 8
        if sum(SIZE[t] for _, _, t in self.decl) != self.stride:
            raise ValueError(f"vertex layout {self.decl} does not add up to stride {self.stride}")
        self.vertices = np.frombuffer(data, np.uint8, nv * self.stride, p).reshape(nv, self.stride).copy()
        p += nv * self.stride
        self.rest = data[p:]

    def to_bytes(self):
        out = [b"\0", struct.pack("<I", len(self.parts))]
        for name, idx, center, flag in self.parts:
            nb = name.encode("ascii")
            out += [struct.pack("<I", len(idx)), idx.astype("<u2").tobytes(), struct.pack("<3f", *center),
                    bytes([flag]), struct.pack("<I", len(nb)), nb]
        out.append(struct.pack("<I", len(self.decl)))
        out += [struct.pack("<3I", *e) for e in self.decl]
        out += [struct.pack("<II", len(self.vertices), self.stride), self.vertices.tobytes(), self.rest]
        return b"".join(out)

    def offset(self, usage):
        off = 0
        for u, _, t in self.decl:
            if u == usage:
                return off
            off += SIZE[t]
        raise KeyError(USAGE.get(usage, usage))

    # decoded views -------------------------------------------------------------------------
    def positions(self):
        o = self.offset(0)
        return self.vertices[:, o:o + 12].copy().view("<f4").reshape(-1, 3)

    def normals(self):
        o = self.offset(3)
        b = self.vertices[:, o:o + 3].astype(np.float32)
        return b[:, ::-1] / 255 * 2 - 1

    def uvs(self):
        o = self.offset(8)
        if next(t for u, _, t in self.decl if u == 8) == 3:     # 2 x f32 (tread meshes)
            return self.vertices[:, o:o + 8].copy().view("<f4").reshape(-1, 2).astype(float)
        b = self.vertices[:, o:o + 4].astype(np.int32)
        return np.stack([(b[:, 2] << 5 | b[:, 3] & 31) / 8191, (b[:, 1] << 5 | b[:, 0]) / 8191], 1)

    def set_positions(self, pos):
        o = self.offset(0)
        self.vertices[:, o:o + 12] = np.ascontiguousarray(pos, "<f4").view(np.uint8).reshape(-1, 12)

    def bones(self):
        """(indices (n,4) into skin_bones(), weights (n,4) as 0..1, same column = same influence)."""
        oi, ow = self.offset(1), self.offset(2)
        return self.vertices[:, oi:oi + 4].copy(), self.vertices[:, ow:ow + 4][:, [2, 1, 0, 3]] / 255.0

    def skin_bones(self):
        """[(name, bind 3x4 world (rows: 3 rotation rows, position), inverse 3x4)] or [] if the
        mesh is not skinned."""
        r = self.rest
        if len(r) < 12 or struct.unpack_from("<I", r, 0)[0] != 3:
            return []
        p = 8 + struct.unpack_from("<I", r, 4)[0]
        n = struct.unpack_from("<I", r, p)[0]
        p += 4
        out = []
        for _ in range(n):
            f = np.array(struct.unpack_from("<24f", r, p), np.float32)
            p += 96
            ln = struct.unpack_from("<I", r, p)[0]
            out.append((r[p + 4:p + 4 + ln].decode("ascii"), f[:12].reshape(4, 3), f[12:].reshape(4, 3)))
            p += 4 + ln
        return out


def find(cf):
    """The MRGM DATA chunk holding the merged mesh (the largest DATA child)."""
    mrgm = next(c for c in cf.walk() if c.tag == b"MRGM")
    return max((c for c in mrgm.children if c.kind == b"DATA" and c.tag == b"DATA"), key=lambda c: len(c.data))


def skeleton(cf):
    """[(name, parent index, 14 floats)] from FOLD SKEL / DATA BONE (64 bytes each; layout of the
    floats not decoded yet)."""
    skel = next(c for c in cf.walk() if c.tag == b"SKEL")
    out = []
    for b in skel.children:
        if b.tag == b"BONE":
            parent = struct.unpack_from("<i", b.data, 0)[0]
            out.append((b.name.rstrip(b"\0").decode(), parent, struct.unpack_from("<14f", b.data, 8)))
    return out


def write_obj(mesh, path, parts=None, mtl_texture=None):
    """OBJ with one object per part (positions, uv with v flipped for OBJ, normals)."""
    pos, nrm, uv = mesh.positions(), mesh.normals(), mesh.uvs()
    with open(path, "w") as f:
        if mtl_texture:
            mtl = path[:-4] + ".mtl"
            with open(mtl, "w") as m:
                m.write(f"newmtl skin\nmap_Kd {mtl_texture}\n")
            f.write(f"mtllib {mtl.replace(chr(92), '/').rsplit('/', 1)[-1]}\n")
        for p_ in pos:
            f.write(f"v {p_[0]:.6f} {p_[1]:.6f} {p_[2]:.6f}\n")
        for t in uv:
            f.write(f"vt {t[0]:.6f} {1 - t[1]:.6f}\n")
        for n in nrm:
            f.write(f"vn {n[0]:.4f} {n[1]:.4f} {n[2]:.4f}\n")
        for name, idx, _, _ in mesh.parts:
            if parts and name not in parts:
                continue
            f.write(f"o {name}\n" + ("usemtl skin\n" if mtl_texture else ""))
            for a, b, c in idx.reshape(-1, 3) + 1:
                f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")


if __name__ == "__main__":
    import sys
    cf = rc.load(sys.argv[1])
    m = MergedMesh(find(cf).data)
    print(f"{len(m.parts)} parts, {len(m.vertices)} vertices x {m.stride} B, layout {m.decl}, rest {len(m.rest)} B")
    for name, idx, center, flag in m.parts:
        print(f"  {name:24s} {len(idx) // 3:5d} triangles")
    if len(sys.argv) > 2:
        write_obj(m, sys.argv[2], mtl_texture=sys.argv[3] if len(sys.argv) > 3 else None)
        print("wrote", sys.argv[2])
