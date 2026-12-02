"""The item-list signature check, re-done in Python, and a CRC fix-up for edited lists (tracker probe 2e).

What RelicCoH2.exe 4.0.24336 does with a signed Relic reply (itemDefinitions, itemBundleItems, ...),
read from the exe 2026-10-04 (callers of the SignatureManager check):
  1. cut the dataSignature text out of the raw JSON (the quotes stay: "dataSignature":""),
  2. zlib crc32 of what is left (standard table), as decimal text "%I32u",
  3. RSA-2048 public key (DER, 294 bytes) decrypts the base64 signature (PKCS#1 v1.5),
  4. compare the 64 bytes with SHA-512 of that decimal text.
Only a 32-bit CRC is signed. An edited list whose crc32 equals the original's passes with the
ORIGINAL signature. fix_crc() makes that happen by choosing a few filler letters.
Proven in game 2026-10-09 (gate commander_gate): a list with item 990001 added this way is accepted.
"""
import base64
import hashlib
import json
import os
import re
import zlib

KEY_RVA, KEY_LEN = 0x241E5A0, 0x126          # RelicCoH2.exe 4.0.24336 (PE timestamp 0x62A8E808)
EXE_TIMESTAMP = 0x62A8E808
FILLER_CHARS = 12                            # 12 letters x 4 free bits = 48 unknowns for 32 CRC bits
FILLER_BASE = 0x60                           # letters '`'..'o' (low 4 bits free), plain JSON string text


def _section_off(d, rva):
    e = int.from_bytes(d[0x3C:0x40], "little")
    nsec = int.from_bytes(d[e + 6:e + 8], "little")
    opt = int.from_bytes(d[e + 20:e + 22], "little")
    o = e + 24 + opt
    for _ in range(nsec):
        vs, va, rs, ra = (int.from_bytes(d[o + 8 + 4 * k:o + 12 + 4 * k], "little") for k in range(4))
        if va <= rva < va + max(vs, rs):
            return ra + rva - va
        o += 40
    raise ValueError("rva not in exe")


def relic_key(game):
    d = open(os.path.join(game, "RelicCoH2.exe"), "rb").read()
    e = int.from_bytes(d[0x3C:0x40], "little")
    if int.from_bytes(d[e + 8:e + 12], "little") != EXE_TIMESTAMP:
        raise ValueError("RelicCoH2.exe is not build 4.0.24336 - key address unknown")
    der = d[_section_off(d, KEY_RVA):][:KEY_LEN]
    i = der.find(b"\x02\x82\x01\x01")            # modulus INTEGER (257 bytes incl. leading 0)
    n = int.from_bytes(der[i + 4:i + 4 + 257], "big")
    rest = der[i + 4 + 257:]
    return n, int.from_bytes(rest[2:2 + rest[1]], "big")


def signed_text(raw):
    """The decimal crc text the game hashes, and the signature string."""
    sig = json.loads(raw)["dataSignature"]
    i = raw.find(sig.encode())
    return str(zlib.crc32(raw[:i] + raw[i + len(sig):])).encode(), sig


def check(raw, key):
    n, e = key
    text, sig = signed_text(raw)
    m = pow(int.from_bytes(base64.b64decode(sig), "big"), e, n).to_bytes(256, "big")
    if m[:2] != b"\x00\x01":
        return False
    return m[m.index(b"\x00", 2) + 1:] == hashlib.sha512(text).digest()


def fix_crc(raw, marker, target):
    """raw holds FILLER_CHARS bytes of FILLER_BASE right after `marker`; set their low 4 bits so that
    crc32(raw) == target. Returns the new bytes. crc32 is affine in the message bits (same length)."""
    at = raw.index(marker) + len(marker)
    assert raw[at:at + FILLER_CHARS] == bytes([FILLER_BASE]) * FILLER_CHARS, "filler not in place"
    base = zlib.crc32(raw)
    cols = []                                   # (crc delta, (char index, bit))
    for c in range(FILLER_CHARS):
        for b in range(4):
            t = bytearray(raw)
            t[at + c] ^= 1 << b
            cols.append((zlib.crc32(bytes(t)) ^ base, (c, b)))
    want = base ^ target
    # Gaussian elimination over GF(2): each row = 32-bit delta + set of variables
    rows = [(v, 1 << k) for k, (v, _) in enumerate(cols)]
    basis = {}
    for v, s in rows:
        for bit in range(31, -1, -1):
            if not v >> bit & 1:
                continue
            if bit in basis:
                v ^= basis[bit][0]
                s ^= basis[bit][1]
            else:
                basis[bit] = (v, s)
                break
    sel = 0
    for bit in range(31, -1, -1):
        if want >> bit & 1:
            if bit not in basis:
                raise ValueError("no solution with this filler size")
            want ^= basis[bit][0]
            sel ^= basis[bit][1]
    out = bytearray(raw)
    for k, (_, (c, b)) in enumerate(cols):
        if sel >> k & 1:
            out[at + c] ^= 1 << b
    assert zlib.crc32(bytes(out)) == target
    return bytes(out)


def add_items(raw, items, key):
    """Stock list bytes + one definition per item (copy of item copy_of, own id and name), inserted after the copied
    item, crc fixed to the stock crc so Relic's signature still passes. The last new item carries the filler."""
    if not items:
        return raw
    crc_text, sig = signed_text(raw)
    defs = json.loads(raw)["itemDefinitions"]
    have = {d["id"] for d in defs}
    names = {d["name"] for d in defs}
    out = raw
    marker = None
    for k, it in enumerate(items):
        if it["id"] in have:
            raise ValueError(f"item id {it['id']} is already in the list")
        if it["name"] in names:
            raise ValueError(f"item name '{it['name']}' is already in the list; pick another commander name")
        m = re.search(rb'\{"id":%d,"name":"[^"]*",.*?"categoryIDs":\[[^\]]*\]\}' % it["copy_of"], out)
        if not m:
            raise ValueError(f"no item {it['copy_of']} to copy in the list")
        src = m.group()
        new = re.sub(rb'^\{"id":\d+,"name":"[^"]*","imageData":"[^"]*"',
                     b'{"id":%d,"name":"%s","imageData":"' % (it["id"], it["name"].encode()) + b'"', src, count=1)
        if new == src or b'"name":"%s","imageData":""' % it["name"].encode() not in new:
            raise ValueError(f"item {it['copy_of']}: layout not id,name,imageData")
        if k == len(items) - 1:
            # anchored on the new id: unique in the list, so fix_crc finds this item and no other
            marker = b'{"id":%d,"name":"%s","imageData":"' % (it["id"], it["name"].encode())
            new = new.replace(marker + b'"', marker + bytes([FILLER_BASE]) * FILLER_CHARS + b'"', 1)
        out = out.replace(src, src + b"," + new, 1)
        have.add(it["id"])
        names.add(it["name"])
    i = out.find(sig.encode())
    body = fix_crc(out[:i] + out[i + len(sig):], marker, int(crc_text))
    out = body[:i] + sig.encode() + body[i:]
    if not check(out, key):
        raise ValueError("bug: list fails the check after the crc fix")
    return out
