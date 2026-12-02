"""CoH2 .rgt texture reader/writer (DXT1 / DXT5 with mip chain).

Layout (measured 2026-10-03 on conscript_dif/_nrm/_tem.rgt, ArtSovietEF):
  DATA FBIF                    burn info (kept from the stock file we replace)
  FOLD TSET                    name: "" or source path; DATA DATA 8 bytes (kept)
    FOLD TXTR "tool:<path>.tga"
      FOLD DXTC
        DATA TFMT  u32 width, u32 height, u32 1, u32 2, u32 format, u32 0, u8 1
                   format 13 = DXT1 (8-byte blocks), 15 = DXT5 (16-byte blocks)
        DATA TMAN  u32 mip count, then per mip (smallest first): u32 size, u32 stored size
        DATA TDAT  per mip, smallest first: a blob of u32 level, u32 w, u32 h, u32 data size
                   + DXT blocks; stored zlib-compressed when stored size != size
Pixel encode/decode goes through Pillow's DDS support (Pillow >= 11.2 writes DXT1/DXT5).
"""
import io
import struct
import zlib

from PIL import Image

import relic_chunky as rc

# 22: 8-byte blocks (0.5 B/px), decodes as DXT1 (measured 2026-10-03)
# 24: fx textures, 1 B/px in the biggest mip (594 of 594), decodes as DXT5 (v5 probe_fmt24, 2026-10-08); written
#     back as DXT5 bytes under the format-24 header shows in game (v5 gate G3, user 2026-10-08 19:07)
FORMATS = {13: "DXT1", 15: "DXT5", 22: "DXT1", 24: "DXT5"}
BLOCK = {13: 8, 15: 16, 22: 8, 24: 16}
TFMT = struct.Struct("<6IB")
MIP_HDR = struct.Struct("<4I")


class UnsupportedTexture(ValueError):
    pass


class Rgt:
    def __init__(self, cf):
        self.cf = cf
        tags = {c.tag: c for c in cf.walk()}
        if not all(t in tags for t in (b"TXTR", b"TFMT", b"TMAN", b"TDAT")):
            # 48 stock files (2026-10-03) use an uncompressed FOLD IMAG layout instead
            raise UnsupportedTexture("not a DXTC texture (IMAG layout?)")
        self.txtr, self.tfmt, self.tman, self.tdat = (tags[t] for t in (b"TXTR", b"TFMT", b"TMAN", b"TDAT"))
        w, h, a, b, fmt, z, one = TFMT.unpack(self.tfmt.data)
        if fmt not in FORMATS:   # 13/15/22/24 read (22 and 24 measured, see FORMATS)
            raise UnsupportedTexture(f"unsupported texture format {fmt}")
        self.width, self.height, self.format = w, h, fmt
        self._tfmt_rest = (a, b, z, one)
        self.mips = self._read_mips()   # [(level, w, h, dxt bytes, stored zlib blob or None)] smallest first

    @classmethod
    def parse(cls, buf):
        return cls(rc.ChunkyFile.parse(buf))

    def _read_mips(self):
        n = struct.unpack_from("<I", self.tman.data, 0)[0]
        sizes = struct.unpack_from(f"<{2 * n}I", self.tman.data, 4)
        mips, pos = [], 0
        for i in range(n):
            size, stored = sizes[2 * i], sizes[2 * i + 1]
            blob = self.tdat.data[pos:pos + stored]
            pos += stored
            packed = blob if stored != size else None   # kept as is, so unchanged mips write back exactly
            if packed:
                blob = zlib.decompress(blob)
            if len(blob) != size:
                raise ValueError(f"mip {i}: {len(blob)} bytes, table says {size}")
            level, w, h, dsize = MIP_HDR.unpack_from(blob, 0)
            mips.append((level, w, h, blob[16:16 + dsize], packed))
        if pos != len(self.tdat.data):
            raise ValueError("texture data longer than the mip table")
        return mips

    def _write_mips(self, mips):
        table, data = [struct.pack("<I", len(mips))], []
        for level, w, h, dxt, packed in mips:
            blob = MIP_HDR.pack(level, w, h, len(dxt)) + dxt
            stored = packed if packed is not None else blob
            table.append(struct.pack("<II", len(blob), len(stored)))
            data.append(stored)
        self.tman.data = b"".join(table)
        self.tdat.data = b"".join(data)
        self.tfmt.data = TFMT.pack(self.width, self.height, self._tfmt_rest[0], self._tfmt_rest[1],
                                   self.format, self._tfmt_rest[2], self._tfmt_rest[3])

    def to_bytes(self):
        return self.cf.to_bytes()

    def image(self):
        """Largest mip as an RGBA Pillow image."""
        level, w, h, dxt, _ = max(self.mips, key=lambda m: m[1] * m[2])
        return _decode(dxt, w, h, self.format)

    def replace_image(self, img, source_name=None):
        """Replace the pixels with img (same format as before, full mip chain, stored raw).
        source_name: new tool path shown in the TXTR chunk, e.g. 'tool:...\\\\x_dif.tga'."""
        img = img.convert("RGBA")
        w, h = img.size
        if w & (w - 1) or h & (h - 1):
            raise ValueError(f"texture size {w}x{h} is not a power of two")
        chain, level = [], 0
        while True:
            chain.append((level, w, h, _encode(img.resize((w, h), Image.LANCZOS) if level else img,
                                               self.format), None))
            if w == 1 and h == 1:
                break
            w, h, level = max(1, w // 2), max(1, h // 2), level + 1
        self.width, self.height = img.size
        self._write_mips(list(reversed(chain)))
        self.mips = self._read_mips()
        if source_name is not None:
            self.txtr.name = source_name.encode() + b"\0"


def _dds_header(w, h, fmt, size):
    four_cc = FORMATS[fmt].encode()
    # DDSD_CAPS|HEIGHT|WIDTH|PIXELFORMAT|LINEARSIZE, DDPF_FOURCC, DDSCAPS_TEXTURE
    return (b"DDS " + struct.pack("<7I", 124, 0x81007, h, w, size, 0, 1) + b"\0" * 44 +
            struct.pack("<2I4s5I", 32, 4, four_cc, 0, 0, 0, 0, 0) + struct.pack("<5I", 0x1000, 0, 0, 0, 0))


def _decode(dxt, w, h, fmt):
    return Image.open(io.BytesIO(_dds_header(w, h, fmt, len(dxt)) + dxt)).convert("RGBA")


def _encode(img, fmt):
    buf = io.BytesIO()
    img.save(buf, "DDS", pixel_format=FORMATS[fmt])
    raw = buf.getvalue()
    blocks = max(1, (img.width + 3) // 4) * max(1, (img.height + 3) // 4)
    data = raw[128:]
    if len(data) != blocks * BLOCK[fmt]:
        raise ValueError(f"DDS encode gave {len(data)} bytes, expected {blocks * BLOCK[fmt]}")
    return data


def load(path):
    with open(path, "rb") as f:
        return Rgt.parse(f.read())
