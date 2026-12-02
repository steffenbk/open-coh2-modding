"""WAV -> the game's .smf waves (sound\\wav\\...\\*.smf).

.smf = 16-byte header "fssm", u32 2, u32 format, u32 length in ms, then a RIFF file. Stock layout,
measured 2026-10-04 (build 4.0.24336, every 25th wave of SoundHigh/SoundLow/-XP2):
- SoundHigh: format 0, PCM 16-bit 44,100 Hz, mono or stereo; ms = floor(duration).
- SoundLow:  format 1, IMA ADPCM (tag 17) 22,050 Hz, block align 512 per channel, 1017 samples per
  block, chunks fmt/fact/data, last block cut short (not padded); ms = the high wave's ms.
"""
import struct
from dataclasses import dataclass

import numpy as np

HIGH_RATE, LOW_RATE = 44100, 22050
BLOCK = 512                              # bytes per channel per ADPCM block
SPB = (BLOCK - 4) * 2 + 1                # 1017 samples per block
STEPS = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66,
         73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408,
         449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
         2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630,
         9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
INDEX = [-1, -1, -1, -1, 2, 4, 6, 8]


@dataclass
class Smf:
    format: int
    ms: int
    wav: bytes


def parse_smf(data):
    magic, ver, fmt, ms = struct.unpack_from("<4sIII", data)
    if magic != b"fssm":
        raise ValueError("not an .smf file (no fssm header)")
    return Smf(fmt, ms, data[16:])


def _chunks(w):
    if len(w) < 12 or w[:4] != b"RIFF" or w[8:12] != b"WAVE":
        raise ValueError("not a WAV file (no RIFF/WAVE header)")
    out, i = {}, 12
    while i + 8 <= len(w):
        cid, n = w[i:i + 4], struct.unpack_from("<I", w, i + 4)[0]
        out.setdefault(cid, w[i + 8:i + 8 + n])
        i += 8 + n + (n & 1)
    if b"fmt " not in out or b"data" not in out:
        raise ValueError("WAV file has no fmt or data chunk")
    return out


def read_wav(w):
    """WAV bytes -> (int16 array [frames, channels], rate). PCM 8/16/24/32-bit or float 32/64."""
    ch = _chunks(w)
    fmt, data = ch[b"fmt "], ch[b"data"]
    tag, nch, rate, _, align, bits = struct.unpack_from("<HHIIHH", fmt)
    if tag == 0xFFFE and len(fmt) >= 26:                 # WAVE_FORMAT_EXTENSIBLE: real tag in the GUID
        tag = struct.unpack_from("<H", fmt, 24)[0]
    if nch not in (1, 2):
        raise ValueError(f"WAV has {nch} channels; use mono or stereo")
    data = data[:len(data) // align * align]
    if tag == 1 and bits == 8:
        pcm = (np.frombuffer(data, "u1").astype(np.int32) - 128) << 8
    elif tag == 1 and bits == 16:
        pcm = np.frombuffer(data, "<i2").astype(np.int32)
    elif tag == 1 and bits == 24:
        b = np.frombuffer(data, "u1").reshape(-1, 3).astype(np.int32)
        pcm = ((b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)) << 8) >> 16
    elif tag == 1 and bits == 32:
        pcm = np.frombuffer(data, "<i4") >> 16
    elif tag == 3 and bits in (32, 64):
        pcm = np.round(np.clip(np.frombuffer(data, "<f4" if bits == 32 else "<f8"), -1, 1) * 32767)
    elif tag == 17:
        return ima_decode(w), rate
    else:
        raise ValueError(f"WAV format {tag} with {bits} bits is not supported; save as 16-bit PCM WAV")
    return pcm.astype(np.int16).reshape(-1, nch), rate


def resample(pcm, src, dst):
    """Linear resample of int16 [frames, channels]."""
    if src == dst or len(pcm) == 0:
        return pcm.astype(np.int16)
    n = max(1, round(len(pcm) * dst / src))
    x = np.arange(n) * (src / dst)
    idx = np.arange(len(pcm))
    out = np.stack([np.interp(x, idx, pcm[:, c].astype(float)) for c in range(pcm.shape[1])], 1)
    return np.round(out).astype(np.int16)


def _riff(fmt, *chunks):
    body = b"WAVE" + b"".join(cid + struct.pack("<I", len(d)) + d + (b"\0" if len(d) & 1 else b"")
                              for cid, d in ((b"fmt ", fmt),) + chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _header(fmt, ms):
    return struct.pack("<4sIII", b"fssm", 2, fmt, ms)


def _high_pcm(wav):
    pcm, rate = read_wav(wav)
    return resample(pcm, rate, HIGH_RATE)


def _ms(frames, rate):
    return frames * 1000 // rate


def smf_high(wav):
    pcm = _high_pcm(wav)
    nch = pcm.shape[1]
    fmt = struct.pack("<HHIIHH", 1, nch, HIGH_RATE, HIGH_RATE * nch * 2, nch * 2, 16)
    return _header(0, _ms(len(pcm), HIGH_RATE)) + _riff(fmt, (b"data", pcm.astype("<i2").tobytes()))


def _encode_channel(samples, pred, index):
    """IMA ADPCM nibbles for samples, starting from (pred, index). Returns (codes, pred, index)."""
    codes = np.empty(len(samples), np.uint8)
    for i, s in enumerate(samples.tolist()):
        step = STEPS[index]
        delta = s - pred
        code = 0
        if delta < 0:
            code, delta = 8, -delta
        diff = step >> 3
        if delta >= step:
            code |= 4
            delta -= step
            diff += step
        if delta >= step >> 1:
            code |= 2
            delta -= step >> 1
            diff += step >> 1
        if delta >= step >> 2:
            code |= 1
            diff += step >> 2
        pred = max(-32768, min(32767, pred - diff if code & 8 else pred + diff))
        index = max(0, min(88, index + INDEX[code & 7]))
        codes[i] = code
    return codes, pred, index


def _pack(codes):
    """Nibbles -> bytes, low nibble first, padded with 0 to whole 4-byte words."""
    pad = (-len(codes)) % 8
    c = np.concatenate([codes, np.zeros(pad, np.uint8)])
    return (c[0::2] | (c[1::2] << 4)).astype(np.uint8)


def ima_encode(pcm):
    """int16 [frames, channels] -> Microsoft IMA ADPCM data chunk (stock block layout)."""
    nch = pcm.shape[1]
    index = [0] * nch
    out = bytearray()
    for start in range(0, len(pcm), SPB):
        block = pcm[start:start + SPB].astype(np.int32)
        packed = []
        for c in range(nch):
            first = int(block[0, c])
            out += struct.pack("<hBB", first, index[c], 0)
            codes, _, index[c] = _encode_channel(block[1:, c], first, index[c])
            packed.append(_pack(codes).reshape(-1, 4))
        if len(block) > 1:
            out += np.stack(packed, 1).tobytes()         # 4 bytes ch0, 4 bytes ch1, ...
    return bytes(out)


def ima_decode(w):
    """IMA ADPCM WAV bytes -> int16 [frames, channels] (for checks)."""
    ch = _chunks(w)
    tag, nch, _, _, align, _ = struct.unpack_from("<HHIIHH", ch[b"fmt "])
    if tag != 17:
        raise ValueError(f"not IMA ADPCM (format {tag})")
    total = struct.unpack_from("<I", ch[b"fact"])[0] if b"fact" in ch else None
    data = ch[b"data"]
    cols = []
    for start in range(0, len(data), align):
        blk = data[start:start + align]
        chans = []
        for c in range(nch):
            pred, index = struct.unpack_from("<hB", blk, 4 * c)
            words = np.frombuffer(blk[4 * nch:len(blk) - (len(blk) - 4 * nch) % (4 * nch)], np.uint8)
            mine = words.reshape(-1, nch, 4)[:, c, :].reshape(-1)
            codes = np.stack([mine & 15, mine >> 4], 1).reshape(-1)
            out = [pred]
            for code in codes.tolist():
                step = STEPS[index]
                diff = step >> 3
                if code & 4:
                    diff += step
                if code & 2:
                    diff += step >> 1
                if code & 1:
                    diff += step >> 2
                pred = max(-32768, min(32767, pred - diff if code & 8 else pred + diff))
                index = max(0, min(88, index + INDEX[code & 7]))
                out.append(pred)
            chans.append(out)
        cols.append(np.array(chans, np.int16).T)
    pcm = np.concatenate(cols) if cols else np.zeros((0, nch), np.int16)
    return pcm[:total] if total is not None else pcm


def smf_low(wav):
    high = _high_pcm(wav)
    pcm = resample(high, HIGH_RATE, LOW_RATE)
    nch = pcm.shape[1]
    align = BLOCK * nch
    fmt = struct.pack("<HHIIHHHH", 17, nch, LOW_RATE, LOW_RATE * align // SPB, align, 4, 2, SPB)
    riff = _riff(fmt, (b"fact", struct.pack("<I", len(pcm))), (b"data", ima_encode(pcm)))
    return _header(1, _ms(len(high), HIGH_RATE)) + riff
