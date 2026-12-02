import io
import struct
import wave

import numpy as np
import pytest

from coh2mod import audio_codec as ac

PAIR = r"sound\wav\abilities\charge\british_cheer_18.smf"   # in SoundHigh and SoundLow (2026-10-04)


def wav_bytes(samples, rate=44100, channels=1, width=2):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def tone(seconds=0.5, rate=44100, freq=440.0):
    t = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * freq * t) * 12000).astype("<i2")


def corr(a, b):
    n = min(len(a), len(b))
    return float(np.corrcoef(a[:n].astype(float), b[:n].astype(float))[0, 1])


def test_decoder_matches_stock_high_twin(fs):
    """Control for the decoder: a stock SoundLow wave decodes to (about) its SoundHigh twin."""
    low = ac.parse_smf(fs.read("SoundLow", PAIR))
    high = ac.parse_smf(fs.read("SoundHigh", PAIR))
    assert low.format == 1 and high.format == 0
    pcm_low = ac.ima_decode(low.wav)[:, 0]
    pcm_high = ac.read_wav(high.wav)[0][:, 0]
    assert corr(pcm_low, ac.resample(pcm_high[:, None], 44100, 22050)[:, 0]) > 0.95


def test_high_layout():
    smf = ac.smf_high(wav_bytes(tone(0.5)))
    magic, ver, fmt, ms = struct.unpack_from("<4sIII", smf)
    assert (magic, ver, fmt, ms) == (b"fssm", 2, 0, 500)
    pcm, rate = ac.read_wav(smf[16:])
    assert rate == 44100 and pcm.shape == (22050, 1)


def test_low_layout_and_roundtrip():
    src = tone(0.5)
    smf = ac.smf_low(wav_bytes(src))
    magic, ver, fmt, ms = struct.unpack_from("<4sIII", smf)
    assert (magic, ver, fmt, ms) == (b"fssm", 2, 1, 500)
    w = smf[16:]
    fmt_off = w.index(b"fmt ") + 8
    tag, ch, rate, _, align, bits, cb, spb = struct.unpack_from("<HHIIHHHH", w, fmt_off)
    assert (tag, ch, rate, align, bits, cb, spb) == (17, 1, 22050, 512, 4, 2, 1017)
    assert b"fact" in w
    out = ac.ima_decode(w)[:, 0]
    ref = ac.resample(src[:, None], 44100, 22050)[:, 0]
    assert len(out) == len(ref)
    assert corr(out, ref) > 0.99


def test_low_stereo_layout():
    st = np.stack([tone(0.3), tone(0.3, freq=660)], 1)
    w = ac.smf_low(wav_bytes(st, channels=2))[16:]
    fmt_off = w.index(b"fmt ") + 8
    _, ch, _, _, align, _, _, spb = struct.unpack_from("<HHIIHHHH", w, fmt_off)
    assert (ch, align, spb) == (2, 1024, 1017)
    out = ac.ima_decode(w)
    ref = ac.resample(st, 44100, 22050)
    assert corr(out[:, 0], ref[:, 0]) > 0.99 and corr(out[:, 1], ref[:, 1]) > 0.99


def test_other_rates_and_widths_are_converted():
    src = tone(0.25, rate=48000)
    pcm, rate = ac.read_wav(ac.smf_high(wav_bytes(src, rate=48000))[16:])
    assert rate == 44100 and abs(len(pcm) - 11025) <= 1
    eight = ((tone(0.1) // 256) + 128).astype("u1")
    assert ac.read_wav(wav_bytes(eight, width=1))[0].dtype == np.int16


def test_bad_wav():
    with pytest.raises(ValueError, match="WAV"):
        ac.smf_high(b"not a wav file at all")
    mono3 = wav_bytes(np.zeros((10, 3), "<i2"), channels=3)
    with pytest.raises(ValueError, match="channels"):
        ac.smf_high(mono3)
