"""Write a small AS3 SWF holding mod icons, for the game's built-in mod-icon lookup.

How the game finds icons (read from COH2UI.gfx, com.relic.controls.URLLoader, 2026-10-03):
  - a blueprint icon field (icon_name, portraits, ...) is a class name;
  - "Icons_..." names are classes inside COH2UI.gfx;
  - "ModIcons_<domain>_..." names are looked up in the SWFs registered for <domain> with
    URLLoader.addLinkageDomain(domain, urls). The exe registers domains through
    and replays them whenever the UI is rebuilt. The mod loader calls it.
    <domain> is everything up to the next "_", so it must not contain "_".

Each icon becomes: DefineBitsLossless2 (the picture) + a class extending
flash.display.Bitmap bound to it with SymbolClass - the same shape as the stock icons
(mx.core.BitmapAsset subclasses), minus Flex, because the mod SWF loads into its own
ApplicationDomain where Flex classes do not exist.

Usage as a module: build_icon_swf(out_path, {"ModIcons_mymod_icon": PIL.Image, ...})
"""
import struct
import zlib


# ---------------------------------------------------------------- ABC (AVM2 bytecode)

def u30(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


class _Pool:
    def __init__(self):
        self.strings, self.namespaces, self.multinames = [], [], []

    def string(self, s):
        if s not in self.strings:
            self.strings.append(s)
        return self.strings.index(s) + 1

    def ns(self, kind, name):
        key = (kind, self.string(name))
        if key not in self.namespaces:
            self.namespaces.append(key)
        return self.namespaces.index(key) + 1

    def qname(self, package, name):
        key = (self.ns(0x16, package), self.string(name))   # 0x16 = PackageNamespace
        if key not in self.multinames:
            self.multinames.append(key)
        return self.multinames.index(key) + 1

    def bytes(self):
        out = bytearray()
        out += u30(0) + u30(0) + u30(0)                     # int, uint, double: none
        out += u30(len(self.strings) + 1)
        for s in self.strings:
            b = s.encode("utf-8")
            out += u30(len(b)) + b
        out += u30(len(self.namespaces) + 1)
        for kind, name in self.namespaces:
            out += bytes([kind]) + u30(name)
        out += u30(0)                                       # ns sets: none
        out += u30(len(self.multinames) + 1)
        for ns, name in self.multinames:
            out += bytes([0x07]) + u30(ns) + u30(name)      # 0x07 = QName
        return bytes(out)


def build_abc(class_names):
    """One sealed class per name: `public class <name> extends flash.display.Bitmap`."""
    pool = _Pool()
    bitmap = pool.qname("flash.display", "Bitmap")
    classes = [pool.qname("", n) for n in class_names]

    methods, bodies = [], []

    def method(code, max_stack, local_count, init_scope, max_scope):
        idx = len(methods)
        methods.append(u30(0) + u30(0) + u30(0) + b"\x00")  # no params, any return, no name, flags 0
        bodies.append(u30(idx) + u30(max_stack) + u30(local_count) + u30(init_scope) + u30(max_scope)
                      + u30(len(code)) + code + u30(0) + u30(0))
        return idx

    inst, cls = bytearray(), bytearray()
    for mn in classes:
        # iinit: getlocal0 pushscope getlocal0 constructsuper(0) returnvoid
        iinit = method(b"\xD0\x30\xD0\x49\x00\x47", 1, 1, 3, 4)
        # cinit: getlocal0 pushscope returnvoid
        cinit = method(b"\xD0\x30\x47", 1, 1, 2, 3)
        inst += u30(mn) + u30(bitmap) + b"\x01" + u30(0) + u30(iinit) + u30(0)  # sealed, no ifaces/traits
        cls += u30(cinit) + u30(0)

    # script init: getlocal0 pushscope, then per class:
    #   getscopeobject 0, getlex Bitmap, newclass i, initproperty <name>
    code = bytearray(b"\xD0\x30")
    for i, mn in enumerate(classes):
        code += b"\x65\x00" + b"\x60" + u30(bitmap) + b"\x58" + u30(i) + b"\x68" + u30(mn)
    code += b"\x47"
    sinit = method(bytes(code), 2, 1, 1, 2)

    out = bytearray(struct.pack("<HH", 16, 46))             # minor, major
    out += pool.bytes()
    out += u30(len(methods)) + b"".join(methods)
    out += u30(0)                                           # metadata
    out += u30(len(classes)) + inst + cls
    out += u30(1) + u30(sinit) + u30(len(classes))          # one script, one trait per class
    for i, mn in enumerate(classes):
        out += u30(mn) + b"\x04" + u30(i + 1) + u30(i)      # trait Class: slot i+1, class i
    out += u30(len(bodies)) + b"".join(bodies)
    return bytes(out)


# ---------------------------------------------------------------- SWF tags

def _tag(code, body):
    if len(body) < 0x3F:
        return struct.pack("<H", (code << 6) | len(body)) + body
    return struct.pack("<HI", (code << 6) | 0x3F, len(body)) + body


def _rect(xmin, xmax, ymin, ymax):
    vals = (xmin, xmax, ymin, ymax)
    nbits = max(v.bit_length() for v in vals) + 1
    bits = format(nbits, "05b") + "".join(format(v, f"0{nbits}b") for v in vals)
    bits += "0" * (-len(bits) % 8)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))


def _bitmap_tag(char_id, image):
    """DefineBitsLossless2, format 5: rows of premultiplied ARGB."""
    im = image.convert("RGBA")
    w, h = im.size
    px = bytearray()
    raw = im.tobytes()                       # RGBA bytes (getdata() is deprecated in Pillow 12)
    for i in range(0, len(raw), 4):
        r, g, b, a = raw[i:i + 4]
        px += bytes((a, r * a // 255, g * a // 255, b * a // 255))
    return _tag(36, struct.pack("<HBHH", char_id, 5, w, h) + zlib.compress(bytes(px), 9))


def build_icon_swf(path, icons):
    """icons: {class_name: PIL.Image}. Writes an uncompressed SWF 10 file."""
    names = list(icons)
    for n in names:
        if not n.startswith("ModIcons_") or n.count("_") < 2:
            raise ValueError(f"{n}: icon class names must look like ModIcons_<domain>_<name>")
    tags = _tag(69, struct.pack("<I", 0x08))                # FileAttributes: ActionScript 3
    tags += _tag(9, b"\x00\x00\x00")                        # SetBackgroundColor black
    for i, n in enumerate(names):
        tags += _bitmap_tag(i + 1, icons[n])
    tags += _tag(82, struct.pack("<I", 1) + b"\x00" + build_abc(names))   # DoABC, lazy init
    sym = struct.pack("<H", len(names))
    for i, n in enumerate(names):
        sym += struct.pack("<H", i + 1) + n.encode("utf-8") + b"\x00"
    tags += _tag(76, sym)                                   # SymbolClass
    tags += _tag(1, b"") + _tag(0, b"")                     # ShowFrame, End
    body = _rect(0, 200 * 20, 0, 200 * 20) + struct.pack("<HH", 24 << 8, 1) + tags
    data = b"FWS" + bytes([10]) + struct.pack("<I", 8 + len(body)) + body
    with open(path, "wb") as f:
        f.write(data)
    return len(data)
